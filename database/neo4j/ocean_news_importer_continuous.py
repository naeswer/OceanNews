import json
import time
import signal
from py2neo import Graph, Node, Relationship, Transaction
import logging
from dotenv import load_dotenv
import os
import ijson
from decimal import Decimal

# 配置日志
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# 加载环境变量
load_dotenv()

class OceanNewsGraphImporter:
    def __init__(self):
        """初始化Neo4j连接和状态变量"""
        self.graph = Graph(
            os.getenv("NEO4J_URI", "bolt://localhost:7687"),
            auth=(os.getenv("NEO4J_USER", "neo4j"), 
                  os.getenv("NEO4J_PASSWORD", "zzx1390880"))
        )
        logger.info("成功连接到Neo4j数据库")
        
        # 定义实体标签和关系类型
        self.entity_labels = {
            "事件": "Event",
            "海域": "SeaArea",
            "机构": "Organization",
            "事件类型": "EventType",
            "地理位置": "Location"
        }
        self.relationships = {
            "发生在": "OCCUR_IN",
            "由...发布": "PUBLISHED_BY",
            "属于类型": "BELONG_TO",
            "位于": "LOCATED_AT",
            "包含指标": "HAS_INDICATOR"
        }
        
        # 记录已处理的最大事件ID
        self.processed_max_id = self._get_existing_max_event_id()
        logger.info(f"已处理的最大事件ID：{self.processed_max_id}")
        
        # 配置循环参数
        self.check_interval = int(os.getenv("CHECK_INTERVAL", 60))
        self.running = True
        self.max_single_import = 100

    def _convert_supported_type(self, value):
        """类型转换工具"""
        if isinstance(value, Decimal):
            return int(value) if value == value.to_integral_value() else float(value)
        elif isinstance(value, (int, float, str, bool, type(None))):
            return value
        else:
            return str(value)

    def _get_existing_max_event_id(self):
        """获取已存在的最大Event ID"""
        try:
            result = self.graph.run("MATCH (e:Event) RETURN COALESCE(MAX(toInteger(e.id)), -1) AS max_id").data()
            if result and result[0]["max_id"] is not None:
                return result[0]["max_id"]
            return -1
        except Exception as e:
            logger.warning(f"获取最大事件ID失败，默认从-1开始：{e}")
            return -1

    def clear_existing_data(self):
        """【修复版】清空现有数据（分批删除防止内存溢出）"""
        confirm = input("是否清空数据库中现有数据？(y/n): ")
        if confirm.lower() == 'y':
            logger.info("开始分批清空数据库...")
            
            total_deleted = 0
            while True:
                # 每次只删除 5000 个节点及其关系，避免事务过大导致内存溢出
                query = """
                MATCH (n)
                WITH n LIMIT 5000
                DETACH DELETE n
                RETURN count(n) as c
                """
                try:
                    result = self.graph.run(query).data()
                    count = result[0]['c']
                    total_deleted += count
                    logger.info(f"已删除批次: {count} 个节点 (累计: {total_deleted})")
                    
                    # 如果这一批删除了0个，说明数据库空了，退出循环
                    if count == 0:
                        break
                except Exception as e:
                    logger.error(f"删除过程中发生错误: {e}")
                    time.sleep(2)
                    break

            self.processed_max_id = -1
            logger.info("数据库已清空，重置增量标识")
        else:
            logger.info("保留现有数据，将增量导入新数据")

    def create_unique_constraints(self):
        """创建唯一约束"""
        constraints = [
            ("Event", "id"),
            ("SeaArea", "name"),
            ("Organization", "name"),
            ("EventType", "name"),
            ("Location", "coordinate")
        ]
        for label, prop in constraints:
            try:
                self.graph.run(f"CREATE CONSTRAINT IF NOT EXISTS FOR (n:{label}) REQUIRE n.{prop} IS UNIQUE")
                logger.info(f"已创建{label}节点的{prop}唯一约束")
            except Exception as e:
                logger.warning(f"创建约束失败：{e}")

    def process_news_item(self, news, tx: Transaction, cache: dict):
        """处理单条新闻"""
        
        # 1. 创建事件节点
        event_id = news["ID"]
        
        event_node = Node(
            self.entity_labels["事件"],
            id=event_id,
            title=self._convert_supported_type(news.get("标题", "")),
            content=self._convert_supported_type(news.get("原文", "")),
            source_link=self._convert_supported_type(news.get("原文链接", "")),
            publish_time=self._convert_supported_type(news.get("发布时间", "")),
            summary=self._convert_supported_type(news.get("核心事件概述", "")),
            main_body=self._convert_supported_type(news.get("主体", "")),
            event_time=self._convert_supported_type(news.get("时间", news.get("发布时间", "")))
        )
        tx.create(event_node)
        logger.debug(f"创建事件节点：{event_id} - {news.get('标题', '无标题')}")

        # 2. 海域节点+关系
        sea_area_name = news.get("海域")
        if sea_area_name:
            if sea_area_name in cache["sea_areas"]:
                sea_area_node = cache["sea_areas"][sea_area_name]
            else:
                existing_sea = self.graph.nodes.match(self.entity_labels["海域"], name=sea_area_name).first()
                sea_area_node = existing_sea or Node(self.entity_labels["海域"], name=self._convert_supported_type(sea_area_name))
                if not existing_sea:
                    tx.create(sea_area_node)
                    cache["sea_areas"][sea_area_name] = sea_area_node
            tx.create(Relationship(event_node, self.relationships["发生在"], sea_area_node))

        # 3. 机构节点+关系
        org_name = news.get("来源")
        if org_name:
            if org_name in cache["organizations"]:
                org_node = cache["organizations"][org_name]
            else:
                existing_org = self.graph.nodes.match(self.entity_labels["机构"], name=org_name).first()
                org_node = existing_org or Node(
                    self.entity_labels["机构"],
                    name=self._convert_supported_type(org_name),
                    link=self._convert_supported_type(news.get("原文链接", ""))
                )
                if not existing_org:
                    tx.create(org_node)
                    cache["organizations"][org_name] = org_node
            tx.create(Relationship(event_node, self.relationships["由...发布"], org_node))

        # 4. 事件类型节点+关系
        event_type_name = news.get("事件类型")
        if event_type_name:
            if event_type_name in cache["event_types"]:
                type_node = cache["event_types"][event_type_name]
            else:
                existing_type = self.graph.nodes.match(self.entity_labels["事件类型"], name=event_type_name).first()
                type_node = existing_type or Node(self.entity_labels["事件类型"], name=self._convert_supported_type(event_type_name))
                if not existing_type:
                    tx.create(type_node)
                    cache["event_types"][event_type_name] = type_node
            tx.create(Relationship(event_node, self.relationships["属于类型"], type_node))

        # 5. 地理位置节点+关系
        lon = news.get("经度")
        lat = news.get("纬度")
        if lon is not None and lat is not None:
            lon = self._convert_supported_type(lon)
            lat = self._convert_supported_type(lat)
            coordinate = f"{lon},{lat}"
            
            if coordinate in cache["locations"]:
                location_node = cache["locations"][coordinate]
            else:
                existing_location = self.graph.nodes.match(self.entity_labels["地理位置"], coordinate=coordinate).first()
                location_node = existing_location or Node(
                    self.entity_labels["地理位置"],
                    coordinate=coordinate,
                    longitude=lon,
                    latitude=lat
                )
                if not existing_location:
                    tx.create(location_node)
                    cache["locations"][coordinate] = location_node
            tx.create(Relationship(event_node, self.relationships["位于"], location_node))

        # 6. 指标节点+关系
        for i in [1, 2]:
            indicator_name_key = f"主要指标{i}的名字"
            indicator_value_key = f"主要指标{i}的值"
            indicator_name = news.get(indicator_name_key)
            indicator_value = news.get(indicator_value_key)
            
            if indicator_name and indicator_value is not None:
                indicator_name = self._convert_supported_type(indicator_name)
                indicator_value = self._convert_supported_type(indicator_value)
                
                # 尝试提取单位
                indicator_name_str = str(indicator_name)
                unit = ""
                if "（" in indicator_name_str and "）" in indicator_name_str:
                    unit = indicator_name_str.split("（")[-1].split("）")[0]
                elif "(" in indicator_name_str and ")" in indicator_name_str:
                    unit = indicator_name_str.split("(")[-1].split(")")[0]

                indicator_node = Node(
                    "Indicator",
                    name=indicator_name,
                    value=indicator_value,
                    unit=unit
                )
                tx.create(indicator_node)
                tx.create(Relationship(event_node, self.relationships["包含指标"], indicator_node))

    def _get_new_news(self, json_path):
        """流式解析JSON文件"""
        try:
            new_news = []
            with open(json_path, 'r', encoding='utf-8') as f:
                for news in ijson.items(f, 'item'):
                    # 获取ID
                    event_id_str = news.get("ID")
                    if not event_id_str:
                        continue
                    
                    try:
                        event_id = int(event_id_str)
                    except ValueError:
                        try:
                            event_id = float(event_id_str)
                        except ValueError:
                            logger.warning(f"ID格式错误：{event_id_str}")
                            continue
                    
                    # 确保处理过的数据不再处理
                    if event_id > self.processed_max_id:
                        # 【逻辑保持】每50条数据存入一条 (50, 100, 150...)
                        if event_id % 50 == 0:
                            news["ID"] = event_id
                            new_news.append(news)
                    
                    # 这里的数量限制只针对待导入列表
                    if len(new_news) >= self.max_single_import:
                        logger.info(f"已达到单次最大导入数量（{self.max_single_import}条）")
                        break
            
            new_news.sort(key=lambda x: x["ID"])
            if len(new_news) > 0:
                logger.info(f"检测到 {len(new_news)} 条需导入数据")
            return new_news
        except FileNotFoundError:
            logger.error(f"JSON文件不存在：{json_path}")
            return []
        except Exception as e:
            logger.error(f"流式解析JSON失败：{e}")
            return []

    def import_batch(self, new_news):
        """批量导入"""
        if not new_news:
            return
        
        batch_size = 50 
        for batch_start in range(0, len(new_news), batch_size):
            batch_end = min(batch_start + batch_size, len(new_news))
            batch_news = new_news[batch_start:batch_end]
            
            cache = {
                "sea_areas": {},
                "organizations": {},
                "event_types": {},
                "locations": {}
            }
            
            tx = self.graph.begin()
            try:
                for i, news in enumerate(batch_news, 1):
                    self.process_news_item(news, tx, cache)
                
                self.graph.commit(tx)
                
                # 更新最大ID
                current_batch_max_id = max(n["ID"] for n in batch_news)
                self.processed_max_id = max(self.processed_max_id, current_batch_max_id)
                logger.info(f"批次导入成功（{len(batch_news)}条），当前已处理的最大ID：{self.processed_max_id}")
                
            except Exception as e:
                self.graph.rollback(tx)
                logger.error(f"导入批次失败，已回滚：{e}", exc_info=True)
                return 

    def continuous_import(self, json_path):
        """持续导入主循环"""
        self.create_unique_constraints()
        
        logger.info(f"开始监控数据源：{json_path}")
        logger.info(f"模式：每50条ID存入一条 (ID=50,100...)，无等待间隔")
        
        while self.running:
            try:
                new_news = self._get_new_news(json_path)
                
                if new_news:
                    self.import_batch(new_news)
                
                # 【逻辑保持】移除了 sleep，全速运行
                
            except Exception as e:
                logger.error(f"主循环异常：{e}")
                # 异常时进行短暂休眠防止日志刷屏
                time.sleep(1)

    def stop(self, signum, frame):
        """优雅停止"""
        logger.info("\n收到停止信号，正在退出...")
        self.running = False

if __name__ == "__main__":
    importer = OceanNewsGraphImporter()
    
    # 首次运行清空选择（已修复Crash问题）
    importer.clear_existing_data()
    
    # 信号注册
    signal.signal(signal.SIGINT, importer.stop)
    signal.signal(signal.SIGTERM, importer.stop)
    
    # 请确保路径正确
    json_file_path = "/home/ubuntu/OceanNews/spider/数据爬虫/ocean.json"
    
    importer.continuous_import(json_file_path)
    logger.info("程序已退出")
