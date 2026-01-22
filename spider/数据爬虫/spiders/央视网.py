import requests
import json
import re
from bs4 import BeautifulSoup
from datetime import datetime
import time
import os
from typing import List, Dict, Optional
from urllib.parse import urljoin
import hashlib

class OceanNewsSpider:
    def __init__(self):
        self.base_url = "https://ocean.cctv.com"
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Referer': 'https://ocean.cctv.com/',
            'Accept': 'application/json, text/javascript, */*; q=0.01',
            'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
        })
        
        # 各栏目的API ID
        self.section_apis = {
            "首页": "PAGEw85MGeiDm3iIKTvZXn3g220224",
            "海洋资讯": "PAGE7U0uHmMJiw1Y6oqEtI15210512", 
            "海城传播": "PAGEfuc66k2r9fySH7epyZVM210512",
            "海洋智库": "PAGEB4tjuJPJdJ6KQ6jMdAcS210513",
        }
    
    def get_news_from_api_safe(self, section_name: str, page: int = 1, page_size: int = 50) -> List[Dict]:
        """安全地从API获取新闻数据"""
        api_id = self.section_apis.get(section_name)
        if not api_id:
            print(f"未找到栏目 {section_name} 的API ID")
            return []
        
        api_url = "https://api.cntv.cn/newList/getMixListByPageId"
        params = {
            'serviceId': 'pcocean',
            'id': api_id,
            'p': page,
            'n': page_size,
        }
        
        try:
            response = self.session.get(api_url, params=params, timeout=15)
            
            if response.status_code != 200:
                print(f"API请求失败，状态码: {response.status_code}")
                return []
            
            # 尝试解析JSON
            try:
                data = response.json()
            except json.JSONDecodeError:
                print(f"JSON解析失败")
                return []
            
            # 检查数据结构
            if not isinstance(data, dict):
                print(f"API返回的数据不是字典")
                return []
            
            # 检查是否有错误信息
            if 'message' in data and data.get('code') != 1:
                print(f"API返回错误: {data.get('message')}")
                return []
            
            # 提取新闻列表
            if 'data' in data and 'list' in data['data']:
                news_list = data['data']['list']
                print(f"成功获取 {section_name} 第{page}页 {len(news_list)} 条新闻")
                return news_list
            else:
                print(f"API返回数据格式异常")
                return []
                
        except Exception as e:
            print(f"API请求异常: {e}")
            return []
    
    def get_all_news_from_api(self, section_name: str, max_pages: int = 5) -> List[Dict]:
        """从API获取指定栏目的所有新闻数据"""
        print(f"开始获取 {section_name} 栏目的所有新闻数据...")
        
        all_news = []
        
        for page in range(1, max_pages + 1):
            news_list = self.get_news_from_api_safe(section_name, page, 50)
            if not news_list:
                print(f"{section_name} 第{page}页没有数据，停止翻页")
                break
            
            all_news.extend(news_list)
            print(f"{section_name} 已累计获取 {len(all_news)} 条新闻")
            
            # 如果当前页返回的数据少于请求的数量，说明没有更多数据了
            if len(news_list) < 50:
                print(f"{section_name} 第{page}页只有{len(news_list)}条数据，可能是最后一页")
                break
            
            time.sleep(1)  # 礼貌爬取
        
        print(f"{section_name} 栏目总共获取到 {len(all_news)} 条新闻数据")
        return all_news
    
    def get_news_from_homepage(self) -> List[Dict]:
        """从首页HTML提取新闻数据（备用方案）"""
        print("从首页HTML提取新闻数据...")
        
        news_list = []
        
        try:
            response = self.session.get(self.base_url, timeout=10)
            response.encoding = 'utf-8'
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # 提取轮播图新闻
            carousel_items = soup.select('.plantingimg .swiper-slide')
            for item in carousel_items:
                link = item.select_one('a[href*=".shtml"]')
                if link:
                    href = link.get('href')
                    title_elem = item.select_one('.text p a')
                    title = title_elem.get_text().strip() if title_elem else "未知标题"
                    
                    if href and title:
                        if href.startswith('/'):
                            href = urljoin(self.base_url, href)
                        
                        news_list.append({
                            'title': title,
                            'url': href,
                            'brief': '',
                            'focus_date': ''
                        })
            
            # 提取其他新闻链接
            news_links = soup.find_all('a', href=re.compile(r'/\d{4}/\d{2}/\d{2}/ARTI.*\.shtml'))
            for link in news_links:
                href = link.get('href')
                title = link.get_text().strip()
                
                if href and title and len(title) > 5:
                    if href.startswith('/'):
                        href = urljoin(self.base_url, href)
                    
                    # 避免重复
                    if not any(n['url'] == href for n in news_list):
                        news_list.append({
                            'title': title,
                            'url': href,
                            'brief': '',
                            'focus_date': ''
                        })
            
            print(f"从首页提取到{len(news_list)}条新闻")
            
        except Exception as e:
            print(f"从首页提取新闻失败: {e}")
        
        return news_list
    
    def parse_news_detail_complete(self, news_item: Dict) -> Optional[Dict]:
        """完整解析新闻详情，确保获取完整内容"""
        try:
            url = news_item.get('url')
            if not url:
                return None
            
            print(f"正在完整解析新闻详情: {url}")
            
            response = self.session.get(url, timeout=15)
            response.encoding = 'utf-8'
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # 检查是否是错误页面
            if soup.title and "ERROR" in soup.title.string:
                print(f"跳过错误页面: {url}")
                return None
            
            # 提取标题
            title = news_item.get('title', '').strip()
            if not title:
                title_selectors = ['h1', '.article-title', '.title', '.news-title', '.content-title']
                for selector in title_selectors:
                    title_elem = soup.select_one(selector)
                    if title_elem:
                        title = title_elem.get_text().strip()
                        if title and title not in ["央视网", "CCTV"]:
                            break
            
            if not title:
                title_elem = soup.find('title')
                if title_elem:
                    title = title_elem.get_text().strip()
                else:
                    title = "未知标题"
            
            # 提取时间
            time_str = ""
            time_selectors = [
                '.time', '.date', '.p-time', '.article-time', '.news-time',
                '.pub-time', '.source-time', '.info-time', '.timer'
            ]
            for selector in time_selectors:
                time_elem = soup.select_one(selector)
                if time_elem:
                    time_str = time_elem.get_text().strip()
                    break
            
            # 从URL中提取时间
            if not time_str:
                date_match = re.search(r'/(\d{4})/(\d{2})/(\d{2})/', url)
                if date_match:
                    year, month, day = date_match.groups()
                    time_str = f"{year}-{month}-{day} 00:00:00"
            
            formatted_time = self.format_time(time_str)
            
            # 提取内容 - 使用多种策略确保获取完整内容
            content = ""
            
            # 策略1: 查找常见的内容容器
            content_selectors = [
                '.article-content', '.content', '.article-text', '.text', 
                'article', '.news-content', '.detail-content', '.content-main',
                '.main-content', '.body-content', '.TRS_Editor'
            ]
            
            for selector in content_selectors:
                content_elem = soup.select_one(selector)
                if content_elem:
                    # 清理无关元素
                    for elem in content_elem(["script", "style", "iframe", "nav", "header", "footer", "aside", "a"]):
                        elem.decompose()
                    
                    content = content_elem.get_text().strip()
                    content = re.sub(r'\s+', ' ', content)
                    
                    if content and len(content) > 200:  # 确保内容足够长
                        break
            
            # 策略2: 如果没有找到内容容器，尝试提取所有段落
            if not content or len(content) < 200:
                paragraphs = soup.find_all('p')
                content_parts = []
                for p in paragraphs:
                    text = p.get_text().strip()
                    # 过滤掉太短的段落和可能不是正文的段落
                    if len(text) > 50 and not any(keyword in text for keyword in ['相关阅读', '推荐阅读', '上一篇', '下一篇']):
                        content_parts.append(text)
                
                if content_parts:
                    content = ' '.join(content_parts)
            
            # 策略3: 如果内容仍然不完整，尝试提取整个正文区域
            if not content or len(content) < 200:
                # 尝试找到包含大量文本的区域
                body_elem = soup.find('body')
                if body_elem:
                    # 移除导航、页脚等非内容区域
                    for elem in body_elem(["nav", "header", "footer", "aside", "script", "style"]):
                        elem.decompose()
                    
                    # 提取所有文本
                    all_text = body_elem.get_text()
                    # 分割成段落
                    paragraphs = re.split(r'\n\s*\n', all_text)
                    content_parts = []
                    for p in paragraphs:
                        text = p.strip()
                        if len(text) > 50 and not any(keyword in text for keyword in ['相关阅读', '推荐阅读', '上一篇', '下一篇', '首页', '导航']):
                            content_parts.append(text)
                    
                    if content_parts:
                        content = ' '.join(content_parts)
            
            # 如果还是没找到足够的内容，使用API提供的摘要作为补充
            if not content or len(content) < 100:
                brief = news_item.get('brief', '')
                if brief:
                    content = brief + " " + (content if content else "")
            
            if not content:
                content = "无法提取完整内容"
            
            # 清理内容
            content = re.sub(r'\s+', ' ', content).strip()
            
            news_data = {
                "title": title,
                "time": formatted_time,
                "resource": "央视网",
                "content": content,
                "link": url
            }
            
            content_length = len(content)
            print(f"完整解析: {title[:50]}... (内容长度: {content_length}字符)")
            
            return news_data
            
        except Exception as e:
            print(f"完整解析新闻详情失败 {url}: {e}")
            # 返回基本数据
            return {
                "title": news_item.get('title', '未知标题'),
                "time": self.format_time(news_item.get('focus_date', '')),
                "resource": "央视网",
                "content": news_item.get('brief', '无法提取内容'),
                "link": news_item.get('url', '')
            }
    
    def format_time(self, time_str: str) -> str:
        """格式化时间字符串"""
        try:
            if not time_str:
                return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            
            # 如果是时间戳（毫秒）
            if time_str.isdigit() and len(time_str) == 13:
                timestamp = int(time_str) / 1000
                return datetime.fromtimestamp(timestamp).strftime("%Y-%m-%d %H:%M:%S")
            
            time_str = time_str.strip()
            
            # 处理各种时间格式
            time_patterns = [
                (r'(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})', '%Y-%m-%d %H:%M:%S'),
                (r'(\d{4}-\d{2}-\d{2} \d{2}:\d{2})', '%Y-%m-%d %H:%M'),
                (r'(\d{4}年\d{1,2}月\d{1,2}日\s*(\d{1,2}):(\d{2}:\d{2})', '%Y年%m月%d日 %H:%M:%S'),
                (r'(\d{4}年\d{1,2}月\d{1,2}日\s*(\d{1,2}):(\d{2})', '%Y年%m月%d日 %H:%M'),
                (r'(\d{4}年\d{1,2}月\d{1,2}日)', '%Y年%m月%d日'),
                (r'(\d{4})/(\d{1,2})/(\d{1,2}) (\d{1,2}):(\d{2})', '%Y/%m/%d %H:%M')
            ]
            
            for pattern, fmt in time_patterns:
                match = re.match(pattern, time_str)
                if match:
                    if fmt == '%Y-%m-%d %H:%M:%S':
                        return time_str
                    elif fmt == '%Y-%m-%d %H:%M':
                        return time_str + ':00'
                    else:
                        groups = match.groups()
                        if fmt == '%Y年%m月%d日 %H:%M:%S':
                            return f"{groups[0]}-{groups[1].zfill(2)}-{groups[2].zfill(2)} {groups[3].zfill(2)}:{groups[4]}:{groups[5]}"
                        elif fmt == '%Y年%m月%d日 %H:%M':
                            return f"{groups[0]}-{groups[1].zfill(2)}-{groups[2].zfill(2)} {groups[3].zfill(2)}:{groups[4]}:00"
                        elif fmt == '%Y年%m月%d日':
                            return f"{groups[0]}-{groups[1].zfill(2)}-{groups[2].zfill(2)} 00:00:00"
                        elif fmt == '%Y/%m/%d %H:%M':
                            return f"{groups[0]}-{groups[1].zfill(2)}-{groups[2].zfill(2)} {groups[3].zfill(2)}:{groups[4]}:00"
            
            return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            
        except Exception:
            return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    def load_existing_data(self, filename: str) -> List[Dict]:
        """加载已有的数据"""
        if os.path.exists(filename):
            try:
                with open(filename, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except Exception as e:
                print(f"读取现有文件失败: {e}")
                return []
        return []
    
    def save_news_data(self, news_list: List[Dict], filename: str):
        """保存新闻数据到JSON文件"""
        try:
            with open(filename, 'w', encoding='utf-8') as f:
                json.dump(news_list, f, ensure_ascii=False, indent=2)
            print(f"成功保存{len(news_list)}条新闻到 {filename}")
        except Exception as e:
            print(f"保存文件失败: {e}")
    
    def generate_news_id(self, news_item: Dict) -> str:
        """生成新闻的唯一ID"""
        url = news_item.get('link', '')
        title = news_item.get('title', '')
        return hashlib.md5(f"{url}_{title}".encode()).hexdigest()[:16]
    
    def crawl_news_complete_content(self, output_file: str = "ocean_news.json"):
        """爬取新闻数据，确保内容完整"""
        print("开始爬取央视网海洋频道新闻（确保内容完整）...")
        
        # 加载现有数据
        existing_news = self.load_existing_data(output_file)
        existing_ids = {self.generate_news_id(news) for news in existing_news}
        print(f"现有数据中有{len(existing_news)}条新闻")
        
        all_new_news = []
        
        # 从API获取各栏目新闻
        print("\n=== 从API获取各栏目新闻 ===")
        for section_name in self.section_apis.keys():
            print(f"\n开始获取 {section_name} 栏目新闻...")
            api_news = self.get_all_news_from_api(section_name, max_pages=3)
            
            if api_news:
                print(f"开始完整解析 {section_name} 栏目的 {len(api_news)} 条新闻...")
                for i, news_item in enumerate(api_news):
                    # 使用完整解析模式，确保获取完整内容
                    news_detail = self.parse_news_detail_complete(news_item)
                    if news_detail:
                        news_id = self.generate_news_id(news_detail)
                        if news_id not in existing_ids:
                            all_new_news.append(news_detail)
                            existing_ids.add(news_id)
                    
                    # 每5条新闻显示一次进度
                    if (i + 1) % 5 == 0:
                        print(f"已解析 {section_name} {i+1}/{len(api_news)} 条新闻")
                    
                    # 延迟避免请求过快
                    time.sleep(1)
                
                print(f"{section_name} 栏目新增 {len([n for n in all_new_news if n.get('link', '').startswith('http')])} 条新闻")
            else:
                print(f"无法从API获取 {section_name} 栏目新闻")
        
        # 从首页HTML提取新闻（备用方案）
        print("\n=== 从首页HTML提取新闻 ===")
        homepage_news = self.get_news_from_homepage()
        for i, news_item in enumerate(homepage_news):
            news_detail = self.parse_news_detail_complete(news_item)
            if news_detail:
                news_id = self.generate_news_id(news_detail)
                if news_id not in existing_ids:
                    all_new_news.append(news_detail)
                    existing_ids.add(news_id)
            
            # 延迟避免请求过快
            time.sleep(1)
        
        # 合并数据
        if all_new_news:
            updated_news = existing_news + all_new_news
            updated_news.sort(key=lambda x: x['time'], reverse=True)
            self.save_news_data(updated_news, output_file)
            
            print(f"\n爬取完成！新增{len(all_new_news)}条新闻，总计{len(updated_news)}条新闻")
            
            # 统计内容长度
            content_lengths = [len(news.get('content', '')) for news in all_new_news]
            avg_length = sum(content_lengths) / len(content_lengths) if content_lengths else 0
            max_length = max(content_lengths) if content_lengths else 0
            min_length = min(content_lengths) if content_lengths else 0
            
            print(f"内容长度统计:")
            print(f"  平均长度: {avg_length:.0f} 字符")
            print(f"  最大长度: {max_length} 字符")
            print(f"  最小长度: {min_length} 字符")
            
            # 输出各栏目统计
            print("\n各栏目新闻统计:")
            section_stats = {}
            for news in all_new_news:
                # 根据URL判断栏目
                url = news.get('link', '')
                if '/hyzx/' in url:
                    section = "海洋资讯"
                elif '/hccb/' in url:
                    section = "海城传播"
                elif '/hyzk/' in url:
                    section = "海洋智库"
                elif '/hygx/' in url:
                    section = "海洋高校"
                else:
                    section = "首页"
                section_stats[section] = section_stats.get(section, 0) + 1
            
            for section, count in section_stats.items():
                print(f"  {section}: {count}条")
        else:
            print("\n没有发现新的新闻")

def main():
    spider = OceanNewsSpider()
    
    # 配置参数
    OUTPUT_FILE = "ocean_news.json"  # 输出文件名
    
    # 开始爬取，确保内容完整
    spider.crawl_news_complete_content(output_file=OUTPUT_FILE)

if __name__ == "__main__":
    main()