import os
import jieba
import requests
import json
import re
import warnings
import threading
import socket
from datetime import datetime
from flask import Flask, request, jsonify
from flask_cors import CORS
from zhipuai import ZhipuAI
from dotenv import load_dotenv

# GraphRAG 组件
from graphrag.storage.neo4j import Neo4jStore
from graphrag.query.retrievers import KeywordRetriever
from graphrag.storage.config import ConfigLoader

# 网络请求增强组件
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from urllib3 import disable_warnings
from urllib3.exceptions import InsecureRequestWarning

# 禁用不安全请求警告
disable_warnings(InsecureRequestWarning)

# ===================== 预处理：过滤警告 =====================
warnings.filterwarnings("ignore", category=UserWarning, message=".*pkg_resources is deprecated.*")
warnings.filterwarnings("ignore", category=DeprecationWarning)
warnings.filterwarnings("ignore", category=UserWarning)

# 初始化Flask应用
app = Flask(__name__)
CORS(app)

# ===================== 环境变量与配置过滤 =====================
def replace_env_variables(config_data):
    if isinstance(config_data, dict):
        return {k: replace_env_variables(v) for k, v in config_data.items()}
    elif isinstance(config_data, list):
        return [replace_env_variables(item) for item in config_data]
    elif isinstance(config_data, str):
        return re.sub(r"\$\{(\w+)\}", lambda m: os.getenv(m.group(1), m.group(0)), config_data)
    else:
        return config_data

def filter_driver_config(driver_config):
    supported_driver_keys = ["encrypted", "ssl_context", "max_connection_lifetime", 
                             "max_connection_pool_size", "connection_timeout"]
    filtered = {}
    for key, value in driver_config.items():
        if key in supported_driver_keys and value is not None:
            filtered[key] = value
    return filtered

def filter_neo4j_config(config):
    supported_top_keys = ["uri", "username", "password", "database",
                          "max_connection_pool_size", "driver_config"]
    filtered_config = {}
    for key, value in config.items():
        if key not in supported_top_keys or value is None:
            continue
        if key == "driver_config" and isinstance(value, dict):
            filtered_config[key] = filter_driver_config(value)
        else:
            filtered_config[key] = value
    return filtered_config

# 加载配置
load_dotenv()
TARGET_ENDPOINT = os.getenv("TARGET_ENDPOINT")
SECOND_TARGET_ENDPOINT = os.getenv("SECOND_TARGET_ENDPOINT")
PARTNER_BASE_URL = os.getenv("PARTNER_BASE_URL")
GRAPH_SERVICE_URL = os.getenv("GRAPH_SERVICE_URL")

config_loader = ConfigLoader("graphrag_config.yaml")
raw_config = config_loader.load()
GRAPH_CONFIG_RAW = replace_env_variables(raw_config)
GRAPH_CONFIG = {
    **GRAPH_CONFIG_RAW,
    "store": {
        **GRAPH_CONFIG_RAW.get("store", {}),
        "config": filter_neo4j_config(GRAPH_CONFIG_RAW.get("store", {}).get("config", {}))
    }
}

# ===================== 核心检索+问答逻辑 =====================
class OceanGraphQA:
    def __init__(self):
        neo4j_config = GRAPH_CONFIG["store"]["config"]
        self.graph_store = Neo4jStore(
            uri=neo4j_config["uri"],
            username=neo4j_config["username"],
            password=neo4j_config["password"],
            database=neo4j_config.get("database", "neo4j"),
            max_connection_pool_size=neo4j_config.get("max_connection_pool_size", 100),
            driver_config=neo4j_config.get("driver_config", {})
        )
        self.driver = self.graph_store.driver
        print("✅ 成功连接到Neo4j知识图谱")
        
        self.retriever = KeywordRetriever(
            graph=self.graph_store,
            node_label="Event",
            properties=["title", "summary", "content"],
            similarity_threshold=0.01,
            limit=10000 
        )
        self.zhipu_client = ZhipuAI(api_key=os.getenv("ZHIPUAI_API_KEY"))
        self.model = os.getenv("ZHIPUAI_MODEL", "glm-4.5-flash")
        print(f"✅ 初始化智谱LLM：{self.model}")

        # 【修改】增强版停用词表
        self.stop_words = {
            # 原有基础词
            "新闻", "海洋", "事件", "数据", "报告", "情况", "关于", "以及", 
            "进行", "发布", "近日", "显示", "暂未明确", "本所", "更多", "概括", 
            "动态", "文章", "信息", "查询", "分析", "有哪些", "什么", "怎么",
            
            # 新增：会话/功能性词汇
            "了解", "方面", "相关", "具体", "介绍", "描述", "提供", "告诉", 
            "帮忙", "一下", "能否", "需要", "包含", "涉及", "知道", "看到",
            "内容", "结果", "细节", "问题", "例子", "范围", "针对", "对于",
            "最近", "最新", "所有", "全部", "有没有", "是不是", "可以", "帮助"
        }

    def preprocess_text(self, text: str) -> str:
        if not text or text == "暂未明确" or not isinstance(text, str):
            return ""
        text = text.replace(" ", "").replace("　", "")
        text = text.lower()
        text = re.sub(r"[^\u4e00-\u9fa5a-zA-Z0-9]", "", text)
        return text
    
    def calculate_match_score(self, event: dict, keywords: list) -> int:
        """
        计算事件与关键词的匹配得分（得分越高越优先）
        评分规则：
        1. 标题包含关键词：+3分/个
        2. 摘要包含关键词：+2分/个
        3. 内容包含关键词：+1分/个
        4. 发布时间加分：最新的事件最多+10分（每30天减1分）
        """
        score = 0
        if not keywords or not event:
            return score
        
        # 预处理文本
        title = self.preprocess_text(event.get("title", ""))
        summary = self.preprocess_text(event.get("summary", ""))
        content = self.preprocess_text(event.get("content", ""))
        
        # 标题匹配（权重最高）
        for kw in keywords:
            if kw in title:
                score += 3
        
        # 摘要匹配（权重次之）
        for kw in keywords:
            if kw in summary:
                score += 2
        
        # 内容匹配（权重最低）
        for kw in keywords:
            if kw in content:
                score += 1
        
        # 发布时间加分（最新优先）
        publish_time = event.get("publish_time", "")
        if publish_time and publish_time != "暂未明确":
            try:
                # 兼容 "2025-12-15" 或 "2025-12-15 10:30:00" 格式
                dt = datetime.strptime(publish_time.split()[0], "%Y-%m-%d")
                days_diff = (datetime.now() - dt).days
                # 最多加10分，每30天减1分（超过300天不加分）
                time_score = max(0, 10 - (days_diff // 30))
                score += time_score
            except (ValueError, TypeError):
                # 时间格式解析失败，不加分
                pass
        
        return score

    def enrich_events_batch(self, event_ids: list) -> dict:
        if not event_ids:
            return {"sea_areas": [], "event_types": [], "indicators": [], "locations": []}

        cypher = """
        MATCH (e:Event)
        WHERE e.id IN $event_ids
        OPTIONAL MATCH (e)-[:OCCUR_IN]->(s:SeaArea)
        WITH e, s
        OPTIONAL MATCH (e)-[:BELONG_TO]->(t:EventType)
        WITH e, s, t
        OPTIONAL MATCH (e)-[:LOCATED_AT]->(l:Location)
        WITH e, s, t, l
        OPTIONAL MATCH (e)-[:HAS_INDICATOR]->(i:Indicator)
        WITH e, s, t, l, {name: i.name, value: i.value, unit: i.unit} AS ind
        RETURN e.id AS event_id,
               s.name AS sea_name,
               t.name AS type_name,
               l.longitude AS longitude,
               l.latitude AS latitude,
               collect(ind) AS indicators
        """
        try:
            with self.driver.session() as session:
                results = session.run(cypher, event_ids=event_ids).data()
            enriched_data = {"sea_areas": [], "event_types": [], "indicators": [], "locations": []}
            for row in results:
                eid = row["event_id"]
                if row.get("sea_name"):
                    enriched_data["sea_areas"].append({"sea_name": row["sea_name"], "event_id": eid})
                if row.get("type_name"):
                    enriched_data["event_types"].append({"type_name": row["type_name"], "event_id": eid})
                lon = row.get("longitude", "暂未明确")
                lat = row.get("latitude", "暂未明确")
                def clean_coord(c):
                    if c is None or c == "暂未明确": return "暂未明确"
                    if isinstance(c, (int, float)): return c
                    c_str = str(c).replace(" ", "").replace("　", "")
                    if c_str.replace('.', '').isdigit():
                        return float(c_str) if '.' in c_str else int(c_str)
                    return c
                enriched_data["locations"].append({
                    "longitude": clean_coord(lon),
                    "latitude": clean_coord(lat),
                    "event_id": eid
                })
                valid_inds = [x for x in row["indicators"] if x and x.get("name") and x.get("value")]
                for ind in valid_inds: 
                    enriched_data["indicators"].append({
                        "name": ind.get("name", "暂未明确"),
                        "value": ind.get("value", "暂未明确"),
                        "unit": ind.get("unit", "暂未明确"),
                        "event_id": eid
                    })
            return enriched_data
        except Exception as e:
            print(f"❌ 批量查询详情失败：{e}")
            return {"sea_areas": [], "event_types": [], "indicators": [], "locations": []}

    def retrieve_events_by_cypher(self, keywords: list) -> list:
        processed_keywords = [self.preprocess_text(k) for k in keywords if self.preprocess_text(k)]
        if not processed_keywords:
            return []
        cypher = """
        MATCH (e:Event)
        WHERE any(keyword IN $keywords 
            WHERE toLower(replace(e.title, ' ', '')) CONTAINS keyword
            OR toLower(replace(e.summary, ' ', '')) CONTAINS keyword
            OR toLower(replace(e.content, ' ', '')) CONTAINS keyword
        )
        RETURN e.id AS id, e.title AS title, e.content AS content,
               e.source AS source, e.source_link AS source_link,
               e.publish_time AS publish_time, e.event_time AS event_time,
               e.summary AS summary, e.main_body AS main_body
        """ 
        try:
            with self.driver.session() as session:
                results = session.run(cypher, keywords=processed_keywords).data()
            print(f"🔍 纯Cypher匹配到 {len(results)} 条Event")
            return results
        except Exception as e:
            print(f"❌ Event查询失败：{e}")
            return []

    def retrieve_by_keyword(self, user_query: str) -> dict:
        jieba_result = list(jieba.cut(user_query))
        
        # 关键词过滤逻辑
        keywords = []
        for word in jieba_result:
            word_clean = word.strip()
            # 长度大于1 且 不在停用词表中
            if len(word_clean) > 1 and word_clean not in self.stop_words:
                keywords.append(word_clean)
        
        print(f"\n📌 收到问题：{user_query}")
        print(f"🧹 过滤后关键词：{keywords}")

        if not keywords:
            print("⚠️ 关键词均被过滤，未执行检索。")
            return {
                "events": [], 
                "sea_areas": [], 
                "event_types": [], 
                "indicators": [], 
                "locations": [],
                "keywords": []  # 新增返回过滤后的关键词
            }

        event_data_list = self.retrieve_events_by_cypher(keywords)
        events_map = {}
        for data in event_data_list:
            if data and data.get("id") != "暂未明确":
                events_map[data["id"]] = data

        print("🔍 正在追加 GraphRAG 检索结果...")
        retrieval_text = " ".join(keywords)
        try:
            event_hits = self.retriever.search(query=retrieval_text, limit=10000)
            for hit in event_hits:
                if not hit or not hasattr(hit, "node") or not hit.node: continue
                prop = hit.node.properties or {}
                eid = prop.get("id", "暂未明确")
                if eid != "暂未明确" and eid not in events_map:
                    events_map[eid] = {
                        "id": eid,
                        "title": prop.get("title", "暂未明确"),
                        "content": prop.get("content", "暂未明确"),
                        "source": prop.get("source", "暂未明确"),
                        "source_link": prop.get("source_link", "暂未明确"),
                        "publish_time": prop.get("publish_time", "暂未明确"),
                        "event_time": prop.get("event_time", "暂未明确"),
                        "summary": prop.get("summary", "暂未明确"),
                        "main_body": prop.get("main_body", "暂未明确")
                    }
        except Exception as e:
            print(f"⚠️ GraphRAG检索轻微异常（已忽略）：{e}")

        events = list(events_map.values())
        print(f"🔍 最终处理 {len(events)} 条Event")
        event_ids = [e["id"] for e in events]
        enriched_info = self.enrich_events_batch(event_ids)

        return {
            "events": events,
            "sea_areas": enriched_info["sea_areas"],
            "event_types": enriched_info["event_types"],
            "indicators": enriched_info["indicators"],
            "locations": enriched_info["locations"],
            "keywords": keywords  # 新增返回关键词
        }

    # ===================== 超长超时发送逻辑（修复socket保活错误） =====================
    def send_data_with_long_timeout(self, endpoint: str, data: any, endpoint_name: str = "目标接口"):
        """
        超长超时发送逻辑（1天超时），无分批次，修复socket保活兼容性问题
        :param endpoint: 目标接口地址
        :param data: 要发送的完整数据
        :param endpoint_name: 接口名称（用于日志）
        """
        def _background_send():
            if not endpoint or not data:
                print(f"⚠️ [{endpoint_name}] 地址或数据为空，跳过发送")
                return
            
            # 1. 构建超强重试策略
            retry_strategy = Retry(
                total=10,  # 最多重试10次
                backoff_factor=5,  # 重试间隔：5s→10s→20s→40s...（指数退避）
                status_forcelist=[408, 500, 502, 503, 504],  # 需重试的状态码
                allowed_methods=["POST"],  # 允许POST重试（确保接口幂等）
                raise_on_status=False  # 不抛出状态码异常，自行处理
            )

            # 2. 初始化会话并配置适配器
            session = requests.Session()
            adapter = HTTPAdapter(
                max_retries=retry_strategy,
                pool_connections=10,  # 连接池数量
                pool_maxsize=100,     # 连接池最大大小
                pool_block=False      # 连接池满时不阻塞
            )
            session.mount("http://", adapter)
            session.mount("https://", adapter)

            # 3. 配置会话级别的超时和头部
            session.headers.update({
                "Content-Type": "application/json",
                "Connection": "keep-alive",  # 强制保持连接
                "Accept-Encoding": "gzip, deflate",  # 启用压缩减少传输时间
                "User-Agent": "OceanGraphQA/1.0 LongTimeout"
            })

            try:
                # 序列化数据（确保中文正常）
                payload_data = json.dumps(data, ensure_ascii=False)
                payload = {"id": 1, "data": payload_data}

                # 4. 超长超时配置：1天（86400秒）
                # timeout=(连接超时, 读取超时)
                LONG_TIMEOUT = (60, 86400)  # 60秒连接超时，86400秒（1天）读取超时

                # 5. 发送请求（移除不稳定的socket保活钩子）
                response = session.post(
                    endpoint,
                    json=payload,
                    timeout=LONG_TIMEOUT,
                    verify=False,  # 忽略SSL证书验证（如需验证可改为True）
                    stream=False   # 关闭流式传输，确保完整发送
                )

                # 6. 结果处理
                if response.status_code == 200:
                    print(f"✅ [{endpoint_name}] 超长超时发送成功，数据量：{len(payload_data)} 字符")
                else:
                    print(f"⚠️ [{endpoint_name}] 返回错误：{response.status_code}，响应：{response.text[:500]}")

            except requests.exceptions.Timeout:
                print(f"❌ [{endpoint_name}] 发送失败: 请求超时（已等待1天）")
            except requests.exceptions.ConnectionError as e:
                print(f"❌ [{endpoint_name}] 发送失败: 连接异常 - {str(e)[:200]}")
            except requests.exceptions.RequestException as e:
                print(f"❌ [{endpoint_name}] 发送失败: 请求异常 - {str(e)[:200]}")
            except Exception as e:
                print(f"❌ [{endpoint_name}] 发送失败: 未知异常 - {str(e)[:200]}")
            finally:
                # 确保会话关闭
                session.close()
                print(f"🔌 [{endpoint_name}] 会话已关闭")

        # 启动后台线程执行发送（不阻塞主流程）
        thread = threading.Thread(target=_background_send)
        thread.daemon = True
        thread.name = f"LongTimeoutSender-{endpoint_name}"
        thread.start()

    def send_data_to_endpoint(self, endpoint: str, data: any, endpoint_name: str = "目标接口", serialize_data: bool = True):
        """原有发送方法（用于第二个图谱接口，保持不变）"""
        def _background_send():
            if not endpoint or not data:
                return
            
            # 使用 Session + Retry
            session = requests.Session()
            retry_strategy = Retry(
                total=3,
                backoff_factor=1,
                status_forcelist=[500, 502, 503, 504],
                allowed_methods=["POST"]
            )
            adapter = HTTPAdapter(max_retries=retry_strategy)
            session.mount("http://", adapter)
            session.mount("https://", adapter)

            try:
                payload_data = json.dumps(data, ensure_ascii=False) if serialize_data else data
                payload = {"id": 1, "data": payload_data}
                
                # 5秒连接超时，30秒读取超时
                response = session.post(
                    endpoint,
                    json=payload,
                    headers={"Content-Type": "application/json"},
                    timeout=(5, 30) 
                )
                
                if response.status_code == 200:
                    print(f"✅ [后台] 成功推送数据到 {endpoint_name}")
                else:
                    print(f"⚠️ [后台] {endpoint_name}返回错误：{response.status_code}")
            
            except requests.exceptions.Timeout:
                 print(f"⚠️ [后台] 推送数据到 {endpoint_name} 失败: 请求超时")
            except requests.exceptions.ConnectionError:
                 print(f"⚠️ [后台] 推送数据到 {endpoint_name} 失败: 连接被拒绝")
            except Exception as e:
                 print(f"⚠️ [后台] 推送数据到 {endpoint_name} 失败: {str(e)}")
            finally:
                session.close()

        thread = threading.Thread(target=_background_send)
        thread.daemon = True
        thread.start()

    def _format_context(self, formatted_data_list):
        if not formatted_data_list:
            return "无有效海洋事件数据"
        
        sorted_data = sorted(
            formatted_data_list,
            key=lambda x: x["时间"] if x["时间"] != "暂未明确" else "1970-01-01",
            reverse=True
        )
        
        context = "相关海洋事件信息如下：\n"
        for i, data in enumerate(sorted_data[:50], 1):
            indicator_info = data.get("所有指标", "")
            if not indicator_info:
                 indicator_info = f"{data['主要指标1的名字']}为{data['主要指标1的值']}" if data['主要指标1的名字'] != "暂未明确" else "暂未明确核心指标"
            
            context += f"事件{i} [ID:{data['ID']}]：{data['时间']} - {data['标题']}，位于{data['海域']}，指标情况[{indicator_info}]。概述：{data['核心事件概述']}\n"
        return context

    def process_query(self, user_query: str, base_url: str) -> tuple[str, list[dict]]:
        retrieval_result = self.retrieve_by_keyword(user_query)
        events = retrieval_result["events"]
        keywords = retrieval_result.get("keywords", [])  # 获取过滤后的关键词

        if not events:
            return "抱歉呀，暂时没有检索到与你查询相关的海洋事件数据，请尝试更具体的提问～", []

        # ========== 核心修改：按匹配度排序，仅保留前50条 ==========
        if len(events) > 50:
            print(f"⚠️ 检索到{len(events)}条数据，超过50条阈值")
            # 计算每条数据的匹配得分
            events_with_score = [
                (event, self.calculate_match_score(event, keywords))
                for event in events
            ]
            # 按得分降序排序（得分相同则按发布时间降序）
            events_with_score.sort(
                key=lambda x: (x[1], x[0].get("publish_time", "1970-01-01")),
                reverse=True
            )
            # 截取前50条
            events = [item[0] for item in events_with_score[:50]]
            print(f"✅ 已筛选出得分最高的50条数据，最高得分：{events_with_score[0][1]}")
        # =========================================================

        formatted_data_list = []
        sea_map = {x["event_id"]: x["sea_name"] for x in retrieval_result["sea_areas"]}
        # 修正原代码错误：type_map应从event_types获取，而非sea_areas
        type_map = {x["event_id"]: x["type_name"] for x in retrieval_result["event_types"]}
        loc_map = {x["event_id"]: x for x in retrieval_result["locations"]}
        ind_map = {}
        for ind in retrieval_result["indicators"]:
            eid = ind["event_id"]
            if eid not in ind_map: ind_map[eid] = []
            ind_map[eid].append(ind)

        for event in events:
            event_id = event["id"]
            sea_name = sea_map.get(event_id, "暂未明确")
            type_name = type_map.get(event_id, "暂未明确")
            loc = loc_map.get(event_id, {"longitude": "暂未明确", "latitude": "暂未明确"})
            event_inds = ind_map.get(event_id, [])

            indicator_text_parts = []
            for i, ind in enumerate(event_inds):
                name = ind.get("name", "未知")
                val = ind.get("value", "未知")
                indicator_text_parts.append(f"{name}:{val}")
            
            formatted_data = {
                "ID": event["id"],
                "标题": event["title"],
                "原文": event["content"],
                "来源": event["source"],
                "原文链接": event["source_link"],
                "发布时间": event["publish_time"],
                "经度": loc["longitude"],
                "纬度": loc["latitude"],
                "主要指标1的名字": event_inds[0]["name"] if len(event_inds)>=1 else "暂未明确",
                "主要指标1的值": event_inds[0]["value"] if len(event_inds)>=1 else "暂未明确",
                "主要指标2的名字": event_inds[1]["name"] if len(event_inds)>=2 else "暂未明确",
                "主要指标2的值": event_inds[1]["value"] if len(event_inds)>=2 else "暂未明确",
                "所有指标": "; ".join(indicator_text_parts),
                "海域": sea_name,
                "主体": event["main_body"],
                "时间": event["event_time"],
                "核心事件概述": event["summary"],
                "事件类型": type_name
            }
            formatted_data_list.append(formatted_data)

        # ------------------- 核心发送逻辑 -------------------
        # 1. 业务接口：使用超长超时发送（1天超时，无分批次）
        if formatted_data_list:
            self.send_data_with_long_timeout(
                endpoint=TARGET_ENDPOINT,
                data=formatted_data_list,
                endpoint_name="第一个目标接口(业务方-超长超时)"
            )

        # 2. 图谱接口：保持原有逻辑不变
        lite_data_for_graph = [{"ID": item["ID"]} for item in formatted_data_list]
        print(f"🚀 [优化] 准备向图谱服务推送 {len(lite_data_for_graph)} 条ID数据")
        self.send_data_to_endpoint(SECOND_TARGET_ENDPOINT, lite_data_for_graph, "第二个目标接口(图谱)", serialize_data=False)
        # ----------------------------------------------------

        context = self._format_context(formatted_data_list)
        
        if not base_url.endswith("/"):
            base_url += "/"
        
        link_template = f"{base_url}api/highlight/"

        try:
            prompt = f"""
            你是一个智能、逻辑清晰且亲切的海洋数据分析师。请利用提供的【参考数据】来回答【用户问题】。
            
            【核心指令：链接格式】
            为了防止页面刷新，请必须生成**绝对路径**的 HTML 链接，并**设置颜色为青蓝色**（#00FFFF）以适配深色背景：
            
            1.  **链接生成规则**：
                必须使用 HTML `<a>` 标签。
                必须包含内联样式 `style="color: #00FFFF;"`。
                URL 必须拼接为：`{link_template}事件ID`
                
            2.  **格式示例**：
                `<a href="{link_template}12345" style="color: #00FFFF;">舟山海洋报告发布</a>`
                
            3.  **禁止**：
                *   不要使用 `download` 属性。
                *   不要使用 `target` 属性。
                *   不要使用 Markdown 格式 `[]()`。

            【回答结构要求】
            ### 第一部分：综合分析 (## 📝 综合分析)
            *   直接回答用户疑问。

            ### 第二部分：详细事件记录 (## 📅 详细记录)
            *   使用无序列表。
            *   示例：
                - 2025-11-10：<a href="{link_template}12345" style="color: #00FFFF;">舟山海洋报告发布</a> - 关键指标：xxx

            ### 第三部分：猜你想问 (# 💡 您可能还想问)
            *   生成 3 个相关后续问题。

            参考数据：
            {context}

            用户问题：{user_query}
            """
            
            response = self.zhipu_client.chat.completions.create(
                model=self.model,
                messages=[{"role": "user", "content": prompt}],
                temperature=0.4
            )
            return response.choices[0].message.content.strip(), formatted_data_list
        except Exception as e:
            return f"生成回答错误：{str(e)}", formatted_data_list

    # ===================== 最新新闻获取逻辑（直接使用宽松模式） =====================
    def get_latest_news(self, page: int = 1, page_size: int = 30) -> dict:
        skip = (page - 1) * page_size
        
        # 直接使用宽松模式
        loose_cypher = """
        MATCH (e:Event)
        WHERE e.title IS NOT NULL AND e.title <> ''
          AND NOT e.title CONTAINS '本所'
          AND e.publish_time IS NOT NULL AND e.publish_time <> ''
          AND NOT e.publish_time STARTS WITH '2026'
        OPTIONAL MATCH (e)-[:LOCATED_AT]->(l:Location)
        RETURN DISTINCT e.id AS id, e.title AS title, 
               e.content AS content, 
               e.source AS source, e.source_link AS source_link,
               e.publish_time AS publish_time, e.event_time AS event_time,
               e.summary AS summary
        ORDER BY e.publish_time DESC, e.id DESC
        SKIP $skip
        LIMIT $limit
        """

        try:
            with self.driver.session() as session:
                print(f"🔍 [News] 宽松模式获取第 {page} 页数据...")
                # 直接执行宽松模式查询
                results = session.run(loose_cypher, skip=skip, limit=page_size).data()
                
                # 宽松模式对应的总数查询
                count_cypher = """
                MATCH (e:Event) 
                WHERE e.title IS NOT NULL AND e.title <> '' 
                  AND NOT e.title CONTAINS '本所概括更多'
                  AND e.publish_time IS NOT NULL AND e.publish_time <> ''
                  AND NOT e.publish_time STARTS WITH '2026'
                RETURN count(DISTINCT e) AS total
                """
                count_result = session.run(count_cypher).single()
                total_count = count_result["total"] if count_result else 0
            
            if not results:
                return {"list": [], "total": total_count, "page": page, "page_size": page_size}

            event_ids = [r["id"] for r in results if r.get("id")]
            enriched_info = self.enrich_events_batch(event_ids)
            
            sea_map = {x["event_id"]: x["sea_name"] for x in enriched_info["sea_areas"]}
            type_map = {x["event_id"]: x["type_name"] for x in enriched_info["event_types"]}
            loc_map = {x["event_id"]: x for x in enriched_info["locations"]}
            ind_map = {}
            for ind in enriched_info["indicators"]:
                eid = ind["event_id"]
                if eid not in ind_map: ind_map[eid] = []
                ind_map[eid].append(ind)

            latest_news = []
            for news_data in results:
                eid = news_data.get("id")
                loc = loc_map.get(eid, {"longitude": "", "latitude": ""}) 
                event_inds = ind_map.get(eid, [])
                
                raw_content = news_data.get("content")
                if not raw_content or raw_content == "":
                    raw_content = news_data.get("summary")
                final_content = raw_content if raw_content else "" 

                def get_clean_val(val):
                    if val is None: return ""
                    s_val = str(val).strip()
                    if s_val == "" or s_val == "暂未明确": return ""
                    return s_val

                formatted_news = {
                    "ID": eid,
                    "标题": get_clean_val(news_data.get("title")),
                    "原文": final_content, 
                    "来源": get_clean_val(news_data.get("source")),
                    "原文链接": get_clean_val(news_data.get("source_link")),
                    "发布时间": get_clean_val(news_data.get("publish_time")),
                    "经度": loc["longitude"], 
                    "纬度": loc["latitude"],
                    "主要指标1的名字": event_inds[0]["name"] if len(event_inds)>=1 else "",
                    "主要指标1的值": event_inds[0]["value"] if len(event_inds)>=1 else "",
                    "主要指标2的名字": event_inds[1]["name"] if len(event_inds)>=2 else "",
                    "主要指标2的值": event_inds[1]["value"] if len(event_inds)>=2 else "",
                    "海域": get_clean_val(sea_map.get(eid)),
                    "主体": get_clean_val(news_data.get("main_body")),
                    "时间": get_clean_val(news_data.get("event_time")),
                    "核心事件概述": get_clean_val(news_data.get("summary")),
                    "事件类型": get_clean_val(type_map.get(eid))
                }
                latest_news.append(formatted_news)
            
            return {"list": latest_news, "total": total_count, "page": page, "page_size": page_size}
        except Exception as e:
            print(f"❌ 获取最新新闻失败: {e}")
            return {"list": [], "total": 0, "page": page, "error": str(e)}

try:
    qa_system = OceanGraphQA()
except Exception as e:
    print(f"\n❌ 初始化失败：{str(e)}")
    exit(1)

@app.route("/api/highlight/<event_id>", methods=["GET"])
def highlight_event_endpoint(event_id):
    try:
        print(f"🔗 [Highlight] 用户点击 ID: {event_id}")

        if PARTNER_BASE_URL:
            def _call_partner():
                try:
                    target_url = f"{PARTNER_BASE_URL.rstrip('/')}/highlight/{event_id}"
                    requests.get(target_url, timeout=5)
                    print(f"✅ 已通知业务方: {target_url}")
                except Exception as e:
                    print(f"⚠️ 通知业务方失败: {e}")
            threading.Thread(target=_call_partner).start()
        
        def _notify_graph_service():
            try:
                graph_api = f"{GRAPH_SERVICE_URL}/api/graph/internal/set-highlight/{event_id}"
                requests.post(graph_api, timeout=3)
                print(f"✅ 已通知图谱高亮: {event_id}")
            except Exception as e:
                print(f"⚠️ 通知图谱失败 (服务可能未启动): {e}")

        thread_graph = threading.Thread(target=_notify_graph_service)
        thread_graph.daemon = True
        thread_graph.start()

        return '', 204
    except Exception as e:
        print(f"❌ 错误: {e}")
        return '', 204

@app.route("/api/query", methods=["POST"])
def handle_query():
    try:
        if not request.is_json:
            return jsonify({"code": 400, "message": "仅支持JSON", "events": []}), 400
        data = request.get_json()
        user_query = data.get("query", "").strip()
        if not user_query:
            return jsonify({"code": 400, "message": "内容为空", "events": []}), 400
        
        base_url = request.url_root
        
        llm_answer, formatted_events = qa_system.process_query(user_query, base_url)
        
        return jsonify({
            "code": 200,
            "message": "成功",
            "answer": llm_answer,
            "event_count": len(formatted_events), 
            "events": formatted_events
        })
    except Exception as e:
        return jsonify({"code": 500, "message": str(e), "events": []}), 500

@app.route("/api/latest-news", methods=["GET"])
def get_latest_news_api():
    try:
        page = request.args.get("page", 1, type=int)
        page_size = request.args.get("page_size", 30, type=int)
        result_data = qa_system.get_latest_news(page=page, page_size=page_size)
        return jsonify({
            "code": 200, 
            "message": "成功", 
            "latest_news": result_data["list"], 
            "total": result_data["total"],
            "page": result_data["page"],
            "page_size": result_data["page_size"]
        })
    except Exception as e:
        return jsonify({"code": 500, "message": str(e), "latest_news": [], "total": 0}), 500

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5002, debug=True, threaded=True)
