import os
import json
import subprocess
import requests
import time
import re
from datetime import datetime

# ===== 配置 =====
SPIDER_DIR = "spiders"  # 爬虫脚本文件夹
OUTPUT_FILE = "ocean_news.json"  # 原始新闻数据文件
SUMMARIZED_FILE = "ocean.json"  # 总结后的数据文件
EVENT_SCHEMA_FILE = "event_schema.json"  # 事件类型表
QWEN_API_URL = "https://dashscope.aliyuncs.com/api/v1/services/aigc/text-generation/generation"  # 通义千问API
QWEN_API_KEY = "sk-1e357a5fc0ba402c9946909c03fb34cc"  # 通义千问API密钥

# ===== 工具函数 =====
def load_json(filename):
    """加载JSON文件"""
    if not os.path.exists(filename):
        return []
    with open(filename, "r", encoding="utf-8") as f:
        try:
            return json.load(f)
        except json.JSONDecodeError:
            print(f"⚠️ {filename} 格式错误，忽略。")
            return []

def save_json(filename, data):
    """保存JSON文件"""
    with open(filename, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

def load_event_schema():
    """加载事件类型表"""
    if not os.path.exists(EVENT_SCHEMA_FILE):
        return {}
    with open(EVENT_SCHEMA_FILE, "r", encoding="utf-8") as f:
        try:
            return json.load(f)
        except json.JSONDecodeError:
            print(f"⚠️ {EVENT_SCHEMA_FILE} 格式错误，重新创建。")
            return {}

def save_event_schema(schema):
    """保存事件类型表"""
    with open(EVENT_SCHEMA_FILE, "w", encoding="utf-8") as f:
        json.dump(schema, f, ensure_ascii=False, indent=2)

def call_qwen_api_for_event_type(news_item):
    """调用通义千问API确定事件类型和基于常识的主要指标"""
    prompt = f"""
请根据以下新闻内容，确定最合适的事件类型，并基于常识为该事件类型定义两个主要指标：

新闻标题: {news_item.get('title', '')}
新闻内容: {news_item.get('content', '')}

请按照以下要求：
1. 确定一个合适的事件类型（使用笼统的类别，如：自然灾害、事故灾难、公共卫生、社会安全、经济金融、科技发展、文化教育、体育娱乐等）
2. 基于常识为该事件类型定义两个主要指标名称（不要从新闻中提取具体数值，而是定义通用的指标名称）
3. 这两个指标应该能够衡量该类型事件的重要特征
4. 主要指标的值必须是数字类型

请以JSON格式返回，结构如下：
{{
    "事件类型": "",
    "主要指标1的名字": "",
    "主要指标2的名字": ""
}}

例如，对于自然灾害，指标可以是："影响面积(km²)"和"严重程度(1-10)"
对于事故灾难，指标可以是："伤亡人数(人)"和"事故等级(1-10)"

请确保事件类型和指标名称基于常识，适合该事件类型的所有类似事件，并且指标值必须是数字。
"""

    headers = {
        "Authorization": f"Bearer {QWEN_API_KEY}",
        "Content-Type": "application/json"
    }
    
    data = {
        "model": "qwen-turbo",
        "input": {
            "messages": [
                {
                    "role": "user",
                    "content": prompt
                }
            ]
        },
        "parameters": {
            "result_format": "message"
        }
    }
    
    try:
        response = requests.post(QWEN_API_URL, headers=headers, json=data, timeout=30)
        if response.status_code == 200:
            result = response.json()
            content = result["output"]["choices"][0]["message"]["content"]
            
            # 提取JSON部分
            json_match = re.search(r'\{.*\}', content, re.DOTALL)
            if json_match:
                json_str = json_match.group()
                return json.loads(json_str)
            else:
                print(f"❌ 无法从API响应中提取JSON: {content}")
                return None
        else:
            print(f"❌ 通义千问API调用失败: {response.status_code}")
            return None
    except Exception as e:
        print(f"❌ 调用通义千问API异常: {e}")
        return None

def call_qwen_api_for_indicators(news_item, event_type_info):
    """调用通义千问API提取指标值和其他信息"""
    prompt = f"""
请从以下新闻中提取信息：

新闻标题: {news_item.get('title', '')}
发布时间: {news_item.get('time', '')}
来源: {news_item.get('resource', '')}
内容: {news_item.get('content', '')}

事件类型: {event_type_info['事件类型']}
主要指标1: {event_type_info['主要指标1的名字']}
主要指标2: {event_type_info['主要指标2的名字']}

请提取以下信息：
1. 海域（具体海域名称，如黄海、东海、南海、太平洋等，如果不涉及海域就空着）
2. 经度和纬度（根据新闻中的地点推测大致坐标）
3. 主体（涉及的国家、地区、机构或个人）
4. 事件发生时间（新闻中描述的事件发生时间）
5. 核心事件概述（100字以内的简要概述）
6. {event_type_info['主要指标1的名字']}的值（必须是数字类型）
7. {event_type_info['主要指标2的名字']}的值（必须是数字类型）

重要提示：请务必为两个主要指标提供数字值。如果新闻中没有直接的数字信息，请根据新闻描述估算一个合理的数字。

例如：
- 如果指标是"影响面积(km²)"，请根据描述估算面积
- 如果指标是"严重程度(1-10)"，请根据描述评估严重程度并给出1-10的数字
- 如果指标是"伤亡人数(人)"，请根据描述估算人数
- 如果指标是"持续时间(天)"，请根据描述估算天数

请以JSON格式返回，结构如下：
{{
    "海域": "",
    "经度": null,
    "纬度": null,
    "主体": "",
    "事件发生时间": "",
    "核心事件概述": "",
    "主要指标1的值": 0,
    "主要指标2的值": 0
}}

请确保主要指标的值是数字类型，不能是null。
"""

    headers = {
        "Authorization": f"Bearer {QWEN_API_KEY}",
        "Content-Type": "application/json"
    }
    
    data = {
        "model": "qwen-turbo",
        "input": {
            "messages": [
                {
                    "role": "user",
                    "content": prompt
                }
            ]
        },
        "parameters": {
            "result_format": "message"
        }
    }
    
    try:
        response = requests.post(QWEN_API_URL, headers=headers, json=data, timeout=30)
        if response.status_code == 200:
            result = response.json()
            content = result["output"]["choices"][0]["message"]["content"]
            
            # 提取JSON部分
            json_match = re.search(r'\{.*\}', content, re.DOTALL)
            if json_match:
                json_str = json_match.group()
                try:
                    indicators_data = json.loads(json_str)
                    
                    # 确保主要指标的值是数字类型
                    if "主要指标1的值" in indicators_data and indicators_data["主要指标1的值"] is not None:
                        try:
                            indicators_data["主要指标1的值"] = float(indicators_data["主要指标1的值"])
                        except (ValueError, TypeError):
                            indicators_data["主要指标1的值"] = 0
                    
                    if "主要指标2的值" in indicators_data and indicators_data["主要指标2的值"] is not None:
                        try:
                            indicators_data["主要指标2的值"] = float(indicators_data["主要指标2的值"])
                        except (ValueError, TypeError):
                            indicators_data["主要指标2的值"] = 0
                    
                    return indicators_data
                except json.JSONDecodeError as e:
                    print(f"❌ JSON解析错误: {e}")
                    return None
            else:
                print(f"❌ 无法从API响应中提取JSON: {content}")
                return None
        else:
            print(f"❌ 通义千问API调用失败: {response.status_code}")
            return None
    except Exception as e:
        print(f"❌ 调用通义千问API异常: {e}")
        return None

def find_matching_event_type(news_content, event_schema):
    """在事件类型表中查找匹配的事件类型"""
    content_lower = news_content.lower()
    
    for event_type, schema in event_schema.items():
        # 简单检查事件类型关键词是否在内容中
        if schema['事件类型'].lower() in content_lower:
            return schema
    
    return None

def create_summarized_item(news_item, indicators_data, event_type_info, item_id):
    """创建总结后的数据项"""
    return {
        "ID": item_id,
        "标题": news_item.get("title", ""),
        "原文": news_item.get("content", ""),
        "来源": news_item.get("resource", ""),
        "原文链接": news_item.get("link", ""),
        "发布时间": news_item.get("time", ""),
        "经度": indicators_data.get("经度"),
        "纬度": indicators_data.get("纬度"),
        "主要指标1的名字": event_type_info["主要指标1的名字"],
        "主要指标1的值": indicators_data.get("主要指标1的值"),
        "主要指标2的名字": event_type_info["主要指标2的名字"],
        "主要指标2的值": indicators_data.get("主要指标2的值"),
        "海域": indicators_data.get("海域", ""),
        "主体": indicators_data.get("主体", ""),
        "事件发生时间": indicators_data.get("事件发生时间", ""),
        "核心事件概述": indicators_data.get("核心事件概述", ""),
        "事件类型": event_type_info["事件类型"]
    }

def create_default_indicators():
    """创建默认指标"""
    return {
        "事件类型": "一般事件",
        "主要指标1的名字": "影响程度(1-10)",
        "主要指标2的名字": "持续时间(天)"
    }

# ===== 主流程 =====
def run_all_spiders():
    """执行 spiders 文件夹中的所有爬虫"""
    print("🕷️ 正在运行所有爬虫...")
    for file in os.listdir(SPIDER_DIR):
        if file.endswith(".py"):
            path = os.path.join(SPIDER_DIR, file)
            print(f"▶️ 运行爬虫：{file}")
            subprocess.run(["python3", path], check=False)
            time.sleep(2)
    print("✅ 所有爬虫运行完毕。")

def merge_to_ocean_json():
    """确保所有结果都在 ocean_news.json"""
    combined = load_json(OUTPUT_FILE)
    unique_links = {item.get("link") for item in combined}

    # 检查是否有爬虫误写到独立文件
    for file in os.listdir("."):
        if file.endswith(".json") and file != OUTPUT_FILE and file != SUMMARIZED_FILE and file != EVENT_SCHEMA_FILE:
            data = load_json(file)
            new_data = [d for d in data if d.get("link") not in unique_links]
            if new_data:
                combined.extend(new_data)
                unique_links.update([d.get("link") for d in new_data])
            os.remove(file)
            print(f"🧹 已合并并删除多余文件 {file}")

    save_json(OUTPUT_FILE, combined)
    print(f"✅ ocean_news.json 共 {len(combined)} 条新闻。")

def summarize_news():
    """总结新闻数据"""
    print("🤖 开始总结新闻数据...")
    
    # 加载原始新闻数据
    original_news = load_json(OUTPUT_FILE)
    if not original_news:
        print("ℹ️ 没有需要总结的新闻数据。")
        return
    
    # 加载已总结的数据和事件类型表
    summarized_data = load_json(SUMMARIZED_FILE)
    event_schema = load_event_schema()
    
    # 创建已总结新闻的标题索引
    summarized_titles = {item.get("标题") for item in summarized_data}
    
    new_summarized_count = 0
    
    for i, news_item in enumerate(original_news):
        # 检查是否已经总结过
        if news_item.get("title") in summarized_titles:
            continue
        
        # 生成ID
        item_id = f"{len(summarized_data) + 1:03d}"
        
        print(f"📝 处理新闻 [{item_id}]: {news_item.get('title', '')[:50]}...")
        
        # 查找匹配的事件类型
        matched_event_type = find_matching_event_type(
            news_item.get("content", ""), 
            event_schema
        )
        
        if matched_event_type:
            # 使用已有事件类型
            event_type_info = matched_event_type
            print(f"✅ 匹配到事件类型: {matched_event_type['事件类型']}")
        else:
            # 调用API确定新事件类型和基于常识的指标
            print("🔍 未匹配到事件类型，调用API确定事件类型和指标...")
            event_type_result = call_qwen_api_for_event_type(news_item)
            
            if event_type_result:
                event_type_info = event_type_result
                # 保存新事件类型到事件类型表
                event_type = event_type_info["事件类型"]
                if event_type not in event_schema:
                    event_schema[event_type] = event_type_info
                    save_event_schema(event_schema)
                    print(f"✅ 新增事件类型: {event_type}")
            else:
                # API调用失败，使用默认事件类型和指标
                event_type_info = create_default_indicators()
                print("❌ API确定事件类型失败，使用默认事件类型")
        
        # 调用API提取指标值和其他信息
        print(f"📊 提取指标值和其他信息...")
        indicators_data = call_qwen_api_for_indicators(news_item, event_type_info)
        
        if indicators_data:
            summarized_item = create_summarized_item(
                news_item, indicators_data, event_type_info, item_id
            )
            print(f"✅ 提取到指标值: {event_type_info['主要指标1的名字']}={indicators_data.get('主要指标1的值')}, {event_type_info['主要指标2的名字']}={indicators_data.get('主要指标2的值')}")
        else:
            # API调用失败，创建默认结构
            print("❌ API提取指标失败，使用默认结构")
            summarized_item = create_summarized_item(news_item, {
                "海域": "",
                "经度": None,
                "纬度": None,
                "主体": "",
                "事件发生时间": news_item.get("time", ""),
                "核心事件概述": news_item.get("content", "")[:100],
                "主要指标1的值": 0,
                "主要指标2的值": 0
            }, event_type_info, item_id)
        
        # 添加到总结后的数据
        summarized_data.append(summarized_item)
        new_summarized_count += 1
        
        # 每处理一条数据后暂停一下，避免API限制
        time.sleep(1)
    
    # 保存总结后的数据
    if new_summarized_count > 0:
        save_json(SUMMARIZED_FILE, summarized_data)
        print(f"✅ 成功总结 {new_summarized_count} 条新新闻数据")
        print(f"📊 事件类型表现有 {len(event_schema)} 种事件类型")
    else:
        print("ℹ️ 没有需要总结的新新闻数据")

def job():
    """定时任务"""
    current_time = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    print(f"\n{'='*50}")
    print(f"🕐 开始执行定时任务 - {current_time}")
    print(f"{'='*50}")
    
    try:
        # 运行爬虫
        run_all_spiders()
        
        # 合并爬取的数据
        merge_to_ocean_json()
        
        # 总结新闻数据
        summarize_news()
        
        print(f"\n{'='*50}")
        print(f"✅ 定时任务完成 - {current_time}")
        print(f"{'='*50}\n")
        
        return True
    except Exception as e:
        print(f"❌ 定时任务执行失败: {e}")
        print(f"{'='*50}\n")
        return False

def main():
    """主函数"""
    print("🚀 启动新闻自动采集与分析系统")
    print("⏰ 系统将每96小时自动运行一次")
    print("💡 按 Ctrl+C 可退出程序")
    
    # 96小时对应的秒数
    interval_seconds = 96 * 60 * 60  # 96小时
    
    # 立即执行一次
    job()
    
    try:
        # 循环执行，每96小时一次
        while True:
            print(f"⏰ 下次执行时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
            print("💤 等待96小时...")
            
            # 等待96小时
            time.sleep(interval_seconds)
            
            # 执行任务
            job()
            
    except KeyboardInterrupt:
        print("\n\n👋 程序已手动停止")

if __name__ == "__main__":
    main()
