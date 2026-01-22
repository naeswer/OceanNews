import requests
import json
import os
from bs4 import BeautifulSoup
import time
from datetime import datetime
from urllib.parse import urljoin
import re

class CNSSSpider:
    def __init__(self):
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
        })
        self.base_url = "https://www.cnss.com.cn"
        self.output_file = "ocean_news.json"
        self.existing_links = set()
        self.current_session_links = set()  # 本次会话中已处理的链接
        
    def load_existing_data(self):
        """加载已存在的新闻链接"""
        if os.path.exists(self.output_file):
            with open(self.output_file, 'r', encoding='utf-8') as f:
                try:
                    data = json.load(f)
                    for item in data:
                        self.existing_links.add(item['link'])
                    print(f"从文件加载了 {len(self.existing_links)} 条已存在的新闻链接")
                except Exception as e:
                    print(f"加载现有数据错误: {e}")
    
    def is_link_processed(self, link):
        """检查链接是否已被处理"""
        return link in self.existing_links or link in self.current_session_links
    
    def mark_link_processed(self, link):
        """标记链接为已处理"""
        self.current_session_links.add(link)
    
    def save_data(self, news_list):
        """保存数据到JSON文件"""
        if os.path.exists(self.output_file):
            with open(self.output_file, 'r', encoding='utf-8') as f:
                try:
                    existing_data = json.load(f)
                except:
                    existing_data = []
        else:
            existing_data = []
        
        # 合并数据，去重
        existing_links = {item['link'] for item in existing_data}
        new_data = [item for item in news_list if item['link'] not in existing_links]
        
        if new_data:
            existing_data.extend(new_data)
            with open(self.output_file, 'w', encoding='utf-8') as f:
                json.dump(existing_data, f, ensure_ascii=False, indent=2)
            print(f"新增 {len(new_data)} 条新闻数据")
            
            # 更新已存在的链接集合
            for item in new_data:
                self.existing_links.add(item['link'])
        else:
            print("没有新增数据")
    
    def parse_time(self, time_str):
        """解析时间格式"""
        try:
            # 处理格式：2025/10/23
            if '/' in time_str:
                dt = datetime.strptime(time_str.strip(), '%Y/%m/%d')
                return dt.strftime('%Y-%m-%d 00:00:00')
            # 处理其他可能的时间格式
            elif '-' in time_str:
                dt = datetime.strptime(time_str.strip(), '%Y-%m-%d')
                return dt.strftime('%Y-%m-%d 00:00:00')
        except Exception as e:
            print(f"时间解析错误: {time_str}, 错误: {e}")
            return "2025-01-01 00:00:00"  # 默认时间
    
    def extract_content(self, soup):
        """提取新闻正文内容"""
        try:
            # 首先尝试查找文章正文区域
            content_selectors = [
                '.article-content',
                '.content',
                '.news-content',
                '.article-body',
                '.news-detail',
                '.news-text',
                '.text-content',
                'div[class*="content"]',
                'div[class*="article"]',
                'div[class*="news"]'
            ]
            
            content = ""
            for selector in content_selectors:
                content_elem = soup.select_one(selector)
                if content_elem:
                    # 移除不需要的元素（广告、推荐等）
                    for unwanted in content_elem.select('.ad, .recommend, .related, .advertisement, script, style'):
                        unwanted.decompose()
                    
                    # 获取所有段落文本
                    paragraphs = []
                    for p in content_elem.find_all(['p', 'div']):
                        text = p.get_text().strip()
                        # 过滤短文本和可能不是正文的内容
                        if (len(text) > 20 and 
                            not any(keyword in text for keyword in ['推荐阅读', '相关阅读', '广告', '免责声明'])):
                            paragraphs.append(text)
                    
                    if paragraphs:
                        content = '\n'.join(paragraphs)
                        break
            
            # 如果上述方法没找到，尝试基于文本密度的方法
            if not content:
                # 查找所有文本块
                all_texts = []
                for elem in soup.find_all(['p', 'div']):
                    text = elem.get_text().strip()
                    if len(text) > 50:  # 较长的文本块更可能是正文
                        all_texts.append(text)
                
                if all_texts:
                    # 取文本最长的几个块
                    all_texts.sort(key=len, reverse=True)
                    content = '\n'.join(all_texts[:10])  # 取前10个最长的文本块
            
            # 清理内容
            if content:
                # 移除多余的空行和空白
                content = re.sub(r'\n\s*\n', '\n\n', content)
                content = content.strip()
            
            return content if content else "内容获取失败"
            
        except Exception as e:
            print(f"内容提取错误: {e}")
            return "内容获取失败"
    
    def crawl_ajax_news(self, channel_id, count=11):
        """通过AJAX请求获取更多新闻"""
        ajax_url = f"{self.base_url}/api/content/list.jspx"
        all_ajax_news = []
        page_no = 2  # 从第二页开始，第一页已经在HTML中
        empty_page_count = 0  # 连续空页计数
        max_empty_pages = 3   # 连续3页没有新数据则停止
        
        while True:
            try:
                print(f"正在获取AJAX第 {page_no-1} 页...")
                
                data = {
                    'channelIds': channel_id,
                    'first': count * (page_no - 1),
                    'count': count
                }
                
                response = self.session.post(ajax_url, data=data, timeout=10)
                response.encoding = 'utf-8'
                
                news_data = response.json()
                
                if not news_data or len(news_data) == 0:
                    print("没有更多AJAX数据")
                    break
                
                print(f"AJAX获取到 {len(news_data)} 条新闻")
                
                page_new_count = 0
                for item in news_data:
                    try:
                        full_link = urljoin(self.base_url, item.get('url', ''))
                        
                        # 检查链接是否已处理
                        if self.is_link_processed(full_link):
                            continue
                        
                        title = item.get('title', '无标题')
                        
                        # 提取时间
                        release_date = item.get('releaseDate', '2025/01/01')
                        time_str = release_date[:10]  # 取前10个字符，如"2025-10-23"
                        formatted_time = self.parse_time(time_str)
                        
                        # 内容摘要
                        content_summary = item.get('description', '') or item.get('title', '')
                        
                        print(f"正在获取AJAX新闻详情: {title}")
                        # 访问详情页获取完整内容
                        full_content = self.crawl_news_detail(full_link)
                        
                        news_item = {
                            "title": title,
                            "time": formatted_time,
                            "resource": "海事服务网CNSS",
                            "content": full_content if full_content and full_content != "内容获取失败" else content_summary,
                            "link": full_link
                        }
                        
                        all_ajax_news.append(news_item)
                        self.mark_link_processed(full_link)  # 标记为已处理
                        page_new_count += 1
                        print(f"成功获取AJAX新闻: {title}")
                        
                        # 避免请求过快
                        time.sleep(1.5)
                        
                    except Exception as e:
                        print(f"解析AJAX新闻项错误: {e}")
                        continue
                
                print(f"AJAX第 {page_no-1} 页新增 {page_new_count} 条新闻")
                
                # 如果这一页没有新数据
                if page_new_count == 0:
                    empty_page_count += 1
                    print(f"连续 {empty_page_count} 页没有新数据")
                    
                    # 如果连续多页没有新数据，则停止
                    if empty_page_count >= max_empty_pages:
                        print(f"连续 {empty_page_count} 页没有新数据，停止AJAX请求")
                        break
                else:
                    empty_page_count = 0  # 重置计数器
                
                page_no += 1
                time.sleep(2)  # 页面间延迟
                
            except Exception as e:
                print(f"AJAX请求错误: {e}")
                break
        
        return all_ajax_news
    
    def crawl_news_list(self, url):
        """爬取新闻列表页"""
        print(f"开始爬取: {url}")
        try:
            response = self.session.get(url, timeout=10)
            response.encoding = 'utf-8'
            soup = BeautifulSoup(response.text, 'html.parser')
            
            news_list = []
            
            # 根据提供的HTML结构，新闻项在 .news-list-ul > .news-list-li 中
            news_items = soup.select('.news-list-ul .news-list-li')
            
            if not news_items:
                # 尝试其他可能的选择器
                news_items = soup.select('.news-list li, .article-list li, .list-item')
            
            print(f"找到 {len(news_items)} 个初始新闻项")
            
            # 提取频道ID - 从加载更多的按钮中获取
            channel_id = None
            load_more_btn = soup.select_one('.more-btn')
            if load_more_btn and load_more_btn.get('onclick'):
                onclick_attr = load_more_btn['onclick']
                # 匹配 loadMore('65', 11) 这样的格式
                match = re.search(r"loadMore\('(\d+)',\s*(\d+)", onclick_attr)
                if match:
                    channel_id = match.group(1)
                    count = int(match.group(2))
                    print(f"发现频道ID: {channel_id}, 每页数量: {count}")
            
            new_count = 0
            for item in news_items:
                try:
                    link_elem = item.find('a')
                    if not link_elem or not link_elem.get('href'):
                        continue
                    
                    # 构建完整链接
                    relative_link = link_elem['href']
                    if relative_link.startswith('http'):
                        full_link = relative_link
                    else:
                        full_link = urljoin(self.base_url, relative_link)
                    
                    # 检查链接是否已处理
                    if self.is_link_processed(full_link):
                        print(f"跳过已处理链接: {full_link}")
                        continue
                    
                    # 提取标题
                    title_elem = item.select_one('.text-title, .title, h1, h2, h3, h4')
                    if not title_elem:
                        title_elem = link_elem
                    title = title_elem.get_text().strip() if title_elem else "无标题"
                    
                    # 提取时间
                    time_elem = item.select_one('.time, .date, .news-time, .publish-time')
                    time_str = time_elem.get_text().strip() if time_elem else "2025/01/01"
                    formatted_time = self.parse_time(time_str)
                    
                    # 提取内容摘要
                    content_elem = item.select_one('.text, .summary, .description, .content')
                    content_summary = content_elem.get_text().strip() if content_elem else ""
                    
                    print(f"正在获取详情: {title}")
                    # 访问详情页获取完整内容
                    full_content = self.crawl_news_detail(full_link)
                    
                    news_data = {
                        "title": title,
                        "time": formatted_time,
                        "resource": "海事服务网CNSS",
                        "content": full_content if full_content and full_content != "内容获取失败" else content_summary,
                        "link": full_link
                    }
                    
                    news_list.append(news_data)
                    self.mark_link_processed(full_link)  # 标记为已处理
                    new_count += 1
                    print(f"成功获取新闻: {title}")
                    
                    # 避免请求过快
                    time.sleep(1.5)
                    
                except Exception as e:
                    print(f"解析新闻项错误: {e}")
                    continue
            
            print(f"初始列表新增 {new_count} 条新闻")
            
            # 如果有频道ID，获取AJAX加载的更多新闻
            if channel_id:
                print(f"开始获取AJAX加载的更多新闻，频道ID: {channel_id}")
                ajax_news = self.crawl_ajax_news(channel_id)
                news_list.extend(ajax_news)
                print(f"通过AJAX获取到 {len(ajax_news)} 条额外新闻")
            
            return news_list
            
        except Exception as e:
            print(f"爬取列表页错误 {url}: {e}")
            return []
    
    def crawl_news_detail(self, url):
        """爬取新闻详情页内容"""
        try:
            print(f"访问详情页: {url}")
            response = self.session.get(url, timeout=15)
            response.encoding = 'utf-8'
            soup = BeautifulSoup(response.text, 'html.parser')
            
            content = self.extract_content(soup)
            print(f"提取内容长度: {len(content)} 字符")
            return content
            
        except Exception as e:
            print(f"爬取详情页错误 {url}: {e}")
            return ""
    
    def crawl_all_channels(self):
        """爬取所有频道"""
        channels = [
            "https://www.cnss.com.cn/",
            "https://www.cnss.com.cn/html/finance/",  # 航运
            "https://www.cnss.com.cn/html/ship/",     # 船舶
            "https://www.cnss.com.cn/html/port/",     # 港口
            "https://www.cnss.com.cn/html/seafarer/", # 船员
            "https://www.cnss.com.cn/html/fggy/",     # 政策
            "https://www.cnss.com.cn/html/news/",     # 其他
            "https://www.cnss.com.cn/html/editor/",   # 个人专栏
            "https://www.cnss.com.cn/html/hdbd/",     # 活动报道
        ]
        
        all_news = []
        
        # 加载已有数据
        self.load_existing_data()
        print(f"已存在 {len(self.existing_links)} 条新闻链接")
        
        for channel in channels:
            print(f"\n正在爬取频道: {channel}")
            news = self.crawl_news_list(channel)
            all_news.extend(news)
            print(f"频道 {channel} 获取到 {len(news)} 条新闻")
            time.sleep(3)  # 频道间延迟
        
        # 保存数据
        if all_news:
            self.save_data(all_news)
            print(f"\n爬取完成！总共新增 {len(all_news)} 条新闻")
        else:
            print("\n本次爬取没有获取到新数据")
        
        return all_news

def main():
    spider = CNSSSpider()
    news_data = spider.crawl_all_channels()
    
    # 统计信息
    if news_data:
        total_chars = sum(len(item['content']) for item in news_data)
        avg_chars = total_chars // len(news_data)
        print(f"\n统计信息:")
        print(f"平均每篇新闻字数: {avg_chars}")
        print(f"最长新闻: {max(len(item['content']) for item in news_data)} 字符")
        print(f"最短新闻: {min(len(item['content']) for item in news_data)} 字符")

if __name__ == "__main__":
    main()