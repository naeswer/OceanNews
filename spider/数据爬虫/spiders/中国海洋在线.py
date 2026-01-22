import requests
from bs4 import BeautifulSoup
import pandas as pd
import time
import random
from urllib.parse import urljoin, urlparse, urlencode, parse_qs
import re
from datetime import datetime, timedelta
import logging
import sys
import io
import json
import os

# 设置标准输出编码为UTF-8
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8')

# 设置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler("crawler.log", encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

class OceanNewsCrawler:
    def __init__(self):
        self.session = requests.Session()
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8',
            'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
            'Connection': 'keep-alive',
        }
        self.session.headers.update(self.headers)
        self.news_data = []
        self.failed_urls = []
        self.crawled_links = set()  # 用于去重
        
    def get_page_content(self, url, max_retries=3):
        """获取页面内容，增加重试机制"""
        for attempt in range(max_retries):
            try:
                logger.info(f"请求URL: {url} (尝试 {attempt+1}/{max_retries})")
                response = self.session.get(url, timeout=15)
                response.raise_for_status()  # 检查HTTP错误
                
                # 检测可能的反爬措施
                if response.status_code == 403:
                    logger.warning("遇到403禁止访问错误，可能需要更换User-Agent或IP")
                    return None
                if response.status_code == 404:
                    logger.warning("页面不存在(404)")
                    return None
                
                # 尝试多种编码方式
                encodings = ['utf-8', 'gbk', 'gb2312', 'iso-8859-1']
                for encoding in encodings:
                    try:
                        response.encoding = encoding
                        html = response.text
                        if "charset" in html.lower() or len(html) > 100:
                            logger.debug(f"使用编码: {encoding}")
                            return html
                    except:
                        continue
                
                # 如果所有编码都失败，使用原始内容
                return response.text
                
            except requests.exceptions.RequestException as e:
                logger.error(f"请求异常 (尝试 {attempt+1}): {str(e)}")
                if attempt < max_retries - 1:
                    sleep_time = random.uniform(2, 5)
                    logger.info(f"等待 {sleep_time:.2f} 秒后重试...")
                    time.sleep(sleep_time)
                else:
                    self.failed_urls.append(url)
                    return None
        
        return None
    
    def find_pagination_links(self, html, base_url):
        """查找分页链接"""
        soup = BeautifulSoup(html, 'html.parser')
        pagination_links = []
        
        # 尝试多种分页选择器
        pagination_selectors = [
            '.pagination a',
            '.page-nav a',
            '.pager a',
            '.pages a',
            'a[href*="page"]',
            'a[href*="p="]',
            'a[href*="pagenum"]',
        ]
        
        for selector in pagination_selectors:
            elements = soup.select(selector)
            for element in elements:
                href = element.get('href')
                text = element.get_text().strip()
                
                if href and not href.startswith('javascript:'):
                    # 处理相对URL
                    if not href.startswith('http'):
                        href = urljoin(base_url, href)
                    
                    # 检查是否是新页面链接
                    if href not in pagination_links and base_url in href:
                        pagination_links.append(href)
        
        # 如果没有找到分页链接，尝试构造分页URL
        if not pagination_links:
            logger.info("未找到分页链接，尝试构造分页URL")
            # 尝试常见的分页模式
            for page in range(1, 10):  # 尝试2-5页
                pagination_links.append(f"{base_url}page/{page}/")
                pagination_links.append(f"{base_url}?page={page}")
                pagination_links.append(f"{base_url}&page={page}")
                pagination_links.append(f"{base_url}?p={page}")
        
        # 去重并排序
        pagination_links = list(set(pagination_links))
        pagination_links.sort()
        
        logger.info(f"找到 {len(pagination_links)} 个分页链接")
        return pagination_links
    
    def parse_news_list(self, html, category, base_url):
        """解析海洋在线网站的新闻列表页"""
        soup = BeautifulSoup(html, 'html.parser')
        news_items = []
        
        # 根据截图，新闻列表应该在 #content 容器中
        content_div = soup.find('div', id='content')
        if not content_div:
            logger.warning("未找到 #content 容器")
            return []
        
        # 在内容区域查找新闻链接
        # 尝试多种可能的选择器
        selectors = [
            'article a', 
            '.entry-title a',
            'h2 a',
            'h3 a',
            '.post-title a',
            '.news-title a',
            'a[href*="article"]',
        ]
        
        for selector in selectors:
            elements = content_div.select(selector)
            if elements:
                logger.info(f"使用选择器 '{selector}' 找到 {len(elements)} 个元素")
                
                for element in elements:
                    try:
                        title = element.get_text().strip()
                        link = element.get('href')
                        
                        if not link or not title:
                            continue
                            
                        # 处理相对URL
                        if link and not link.startswith('http'):
                            link = urljoin(base_url, link)
                            
                        # 去重检查
                        if link in self.crawled_links:
                            continue
                            
                        # 提取日期信息 - 尝试在附近查找
                        date_str = ""
                        parent = element.parent
                        for _ in range(10):  # 向上查找3层父元素
                            if not parent:
                                break
                                
                            # 查找日期类元素
                            date_elem = parent.find(['span', 'time'], class_=lambda x: x and ('date' in x or 'time' in x))
                            if date_elem:
                                date_str = date_elem.get_text().strip()
                                break
                                
                            parent = parent.parent
                        
                        # 尝试解析日期和时间
                        publish_time = self.parse_datetime(date_str)
                        
                        # 创建符合News结构体的数据
                        news_item = {
                            'Title': title,
                            'Time': publish_time,
                            'Resource': '中国海洋在线',
                            'Content': "",  # 将在详情页获取
                            'Link': link
                        }
                        
                        news_items.append(news_item)
                        self.crawled_links.add(link)  # 添加到已爬取集合
                        
                        logger.debug(f"找到新闻: {title}")
                        
                    except Exception as e:
                        logger.error(f"解析新闻项异常: {str(e)}")
                        continue
                
                if news_items:
                    break
        
        # 如果上面的方法没找到，尝试更通用的方法
        if not news_items:
            logger.info("尝试通用方法查找新闻链接")
            all_links = content_div.find_all('a', href=True)
            for link in all_links:
                try:
                    href = link.get('href')
                    title = link.get_text().strip()
                    
                    # 过滤条件：链接包含文章路径且标题长度适中
                    if ('/article/' in href or '.html' in href) and 10 < len(title) < 100:
                        # 处理相对URL
                        if href and not href.startswith('http'):
                            href = urljoin(base_url, href)
                            
                        # 去重检查
                        if href in self.crawled_links:
                            continue
                            
                        # 尝试找到日期
                        date_str = ""
                        parent = link.parent
                        for _ in range(10):
                            if not parent:
                                break
                            date_elems = parent.find_all(['span', 'time'], 
                                                       class_=lambda x: x and ('date' in x or 'time' in x))
                            if date_elems:
                                date_str = date_elems[0].get_text().strip()
                                break
                            parent = parent.parent
                            
                        publish_time = self.parse_datetime(date_str)
                        
                        # 创建符合News结构体的数据
                        news_item = {
                            'Title': title,
                            'Time': publish_time,
                            'Resource': '中国海洋在线',
                            'Content': "",  # 将在详情页获取
                            'Link': href
                        }
                        
                        news_items.append(news_item)
                        self.crawled_links.add(href)  # 添加到已爬取集合
                        
                except Exception as e:
                    logger.error(f"处理链接异常: {str(e)}")
                    continue
        
        logger.info(f"从列表页解析出 {len(news_items)} 条新闻")
        return news_items
    
    def parse_datetime(self, date_str):
        """解析日期时间字符串，格式化为 'YYYY-MM-DD HH:MM:SS'"""
        if not date_str:
            return datetime.now().strftime('%Y-%m-%d 00:00:00')
        
        # 尝试提取日期和时间
        date_patterns = [
            r'(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})',
            r'(\d{4}-\d{2}-\d{2} \d{2}:\d{2})',
            r'(\d{4}-\d{2}-\d{2})',
            r'(\d{4}/\d{2}/\d{2} \d{2}:\d{2}:\d{2})',
            r'(\d{4}/\d{2}/\d{2} \d{2}:\d{2})',
            r'(\d{4}/\d{2}/\d{2})',
            r'(\d{4}年\d{1,2}月\d{1,2}日 \d{1,2}:\d{2}:\d{2})',
            r'(\d{4}年\d{1,2}月\d{1,2}日 \d{1,2}:\d{2})',
            r'(\d{4}年\d{1,2}月\d{1,2}日)',
        ]
        
        for pattern in date_patterns:
            match = re.search(pattern, date_str)
            if match:
                date_str = match.group(1)
                break
        
        # 统一格式化为YYYY-MM-DD HH:MM:SS
        try:
            # 处理包含时间的日期字符串
            if '年' in date_str and '月' in date_str and '日' in date_str:
                if ':' in date_str:
                    # 包含时间
                    dt = datetime.strptime(date_str, '%Y年%m月%d日 %H:%M:%S')
                else:
                    # 只有日期
                    dt = datetime.strptime(date_str, '%Y年%m月%d日')
            elif re.match(r'\d{4}-\d{1,2}-\d{1,2} \d{1,2}:\d{2}:\d{2}', date_str):
                dt = datetime.strptime(date_str, '%Y-%m-%d %H:%M:%S')
            elif re.match(r'\d{4}-\d{1,2}-\d{1,2} \d{1,2}:\d{2}', date_str):
                dt = datetime.strptime(date_str, '%Y-%m-%d %H:%M')
            elif re.match(r'\d{4}-\d{1,2}-\d{1,2}', date_str):
                dt = datetime.strptime(date_str, '%Y-%m-%d')
            elif re.match(r'\d{4}/\d{1,2}/\d{1,2} \d{1,2}:\d{2}:\d{2}', date_str):
                dt = datetime.strptime(date_str, '%Y/%m/%d %H:%M:%S')
            elif re.match(r'\d{4}/\d{1,2}/\d{1,2} \d{1,2}:\d{2}', date_str):
                dt = datetime.strptime(date_str, '%Y/%m/%d %H:%M')
            elif re.match(r'\d{4}/\d{1,2}/\d{1,2}', date_str):
                dt = datetime.strptime(date_str, '%Y/%m/%d')
            else:
                dt = datetime.now()
            
            return dt.strftime('%Y-%m-%d %H:%M:%S')
        except Exception as e:
            logger.warning(f"日期时间解析失败: {date_str} - {str(e)}")
            return datetime.now().strftime('%Y-%m-%d 00:00:00')
    
    def parse_news_detail(self, html, news_info):
        """解析新闻详情页 - 根据截图调整"""
        soup = BeautifulSoup(html, 'html.parser')
        
        # 提取标题 - 根据截图使用 h1.entry-title
        title_elem = soup.find('h1', class_='entry-title')
        if title_elem:
            news_info['Title'] = title_elem.get_text().strip()
        
        # 提取正文内容 - 根据截图使用 div.entry-content
        content_elem = soup.find('div', class_='entry-content')
        if content_elem:
            # 清理不需要的元素
            for elem in content_elem.find_all(['script', 'style', 'ins', 'ads', 'iframe', 'footer', 'header']):
                elem.decompose()
            
            # 获取所有段落文本
            paragraphs = []
            for p in content_elem.find_all('p'):
                text = p.get_text().strip()
                if text:  # 跳过空段落
                    paragraphs.append(text)
            
            # 合并所有段落为完整内容
            content = '\n\n'.join(paragraphs)
            content = re.sub(r'\s+', ' ', content)  # 合并多余空白字符
            news_info['Content'] = content
        else:
            news_info['Content'] = ""
        
        # 提取发布时间 - 可能在 div.entry-meta 中
        meta_elem = soup.find('div', class_='entry-meta')
        if meta_elem:
            meta_text = meta_elem.get_text()
            # 尝试从元数据中提取日期时间
            datetime_match = re.search(r'\d{4}[-年/]\d{1,2}[-月/]\d{1,2}[日]?[\s\S]*?\d{1,2}:\d{2}(:\d{2})?', meta_text)
            if datetime_match:
                publish_time = self.parse_datetime(datetime_match.group())
                news_info['Time'] = publish_time
        
        return news_info
    
    def crawl_category(self, category_url, category_name, max_pages=5):
        """爬取特定分类的新闻，支持多页爬取"""
        logger.info(f"开始爬取 {category_name} 类新闻: {category_url}")
        
        # 先获取第一页，检测分页模式
        first_page_html = self.get_page_content(category_url)
        if not first_page_html:
            logger.error(f"无法获取分类首页: {category_url}")
            return
        
        # 解析第一页
        news_list = self.parse_news_list(first_page_html, category_name, category_url)
        
        # 处理第一页的新闻
        for news in news_list:
            detail_html = self.get_page_content(news['Link'])
            if detail_html:
                news_detail = self.parse_news_detail(detail_html, news)
                self.news_data.append(news_detail)
                logger.info(f"已获取: {news_detail['Title']}")
            else:
                logger.warning(f"无法获取详情: {news['Link']}")
            
            # 随机延迟，避免请求过于频繁
            time.sleep(random.uniform(1, 3))
        
        # 如果还需要爬取更多页面
        if max_pages > 1:
            # 查找分页链接
            pagination_links = self.find_pagination_links(first_page_html, category_url)
            
            # 爬取分页
            for page_url in pagination_links[:max_pages-1]:  # 限制爬取页面数量
                logger.info(f"爬取分页: {page_url}")
                
                page_html = self.get_page_content(page_url)
                if not page_html:
                    logger.warning(f"无法获取分页内容: {page_url}")
                    continue
                
                # 解析分页新闻
                page_news_list = self.parse_news_list(page_html, category_name, category_url)
                
                # 处理分页新闻
                for news in page_news_list:
                    detail_html = self.get_page_content(news['Link'])
                    if detail_html:
                        news_detail = self.parse_news_detail(detail_html, news)
                        self.news_data.append(news_detail)
                        logger.info(f"已获取: {news_detail['Title']}")
                    else:
                        logger.warning(f"无法获取详情: {news['Link']}")
                    
                    # 随机延迟，避免请求过于频繁
                    time.sleep(random.uniform(1, 3))
                
                # 页面间延迟
                time.sleep(random.uniform(2, 5))
    
    def load_existing_data(self, filename):
        """加载已存在的数据，用于增量爬取"""
        if os.path.exists(filename):
            try:
                with open(filename, 'r', encoding='utf-8') as f:
                    existing_data = json.load(f)
                
                # 提取已爬取的链接
                for item in existing_data:
                    self.crawled_links.add(item['link'])
                
                logger.info(f"已加载 {len(existing_data)} 条现有数据")
                return existing_data
            except Exception as e:
                logger.error(f"加载现有数据失败: {str(e)}")
        
        return []
    
    def save_to_json(self, filename, incremental=False):
        """保存数据到JSON文件，符合News结构体格式"""
        if not self.news_data and not incremental:
            logger.warning("没有数据可保存")
            return None
            
        # 转换为符合Go结构体的格式
        news_list = []
        for news in self.news_data:
            news_list.append({
                'title': news['Title'],
                'time': news['Time'],
                'resource': news['Resource'],
                'content': news['Content'],
                'link': news['Link']
            })
        
        # 如果是增量模式，合并现有数据
        if incremental:
            existing_data = self.load_existing_data(filename)
            # 去重：只保留不在现有数据中的新数据
            existing_links = {item['link'] for item in existing_data}
            new_data = [item for item in news_list if item['link'] not in existing_links]
            # 合并数据
            combined_data = existing_data + new_data
            logger.info(f"增量保存: 现有 {len(existing_data)} 条, 新增 {len(new_data)} 条")
        else:
            combined_data = news_list
        
        with open(filename, 'w', encoding='utf-8') as f:
            json.dump(combined_data, f, ensure_ascii=False, indent=2)
            
        logger.info(f"数据已保存到 {filename} (共 {len(combined_data)} 条)")
        return combined_data
    
    def save_to_csv(self, filename, data_list):
        """保存数据到CSV文件，包含所有新闻数据"""
        if not data_list:
            logger.warning("没有数据可保存")
            return False
            
        # 将数据转换为DataFrame
        df = pd.DataFrame(data_list)
        
        # 重新排列列顺序，使其与JSON结构一致
        df = df[['title', 'time', 'resource', 'content', 'link']]
        
        df.to_csv(filename, index=False, encoding='utf-8-sig')
        logger.info(f"数据已保存到 {filename} (共 {len(data_list)} 条)")
        return True
    
    def save_failed_urls(self, filename):
        """保存失败的URL"""
        if self.failed_urls:
            with open(filename, 'w', encoding='utf-8') as f:
                for url in self.failed_urls:
                    f.write(f"{url}\n")
            logger.info(f"失败的URL已保存到 {filename}")
    
    def run(self, test_mode=True, max_pages=10000, incremental=False):
        """运行爬虫"""
        # 加载现有数据（如果是增量模式）
        if incremental:
            self.load_existing_data("ocean_news.json")
        
        # 测试模式：使用示例URL
        if test_mode:
            test_urls = {
                "海洋新闻": "http://www.oceanol.com/",
            }
            
            for category_name, category_url in test_urls.items():
                try:
                    self.crawl_category(category_url, category_name, max_pages=max_pages)
                except Exception as e:
                    logger.error(f"爬取 {category_name} 时发生错误: {str(e)}")
        
        # 保存结果
        if self.news_data or incremental:
            combined_data = self.save_to_json("ocean_news.json", incremental=incremental)
            if combined_data is not None:
                # 保存CSV文件，包含所有数据
                self.save_to_csv("ocean_news.csv", combined_data)
        else:
            logger.error("没有获取到任何新闻数据")
            
        # 保存失败的URL
        self.save_failed_urls("failed_urls.txt")
        
        return len(self.news_data) > 0

# 示例使用
if __name__ == "__main__":
    crawler = OceanNewsCrawler()
    
    # 配置爬取参数
    max_pages = 10000
    incremental = True  # 是否使用增量模式
    
    success = crawler.run(test_mode=True, max_pages=max_pages, incremental=incremental)
    
    if success:
        print("爬取成功！")
        
        # 读取并显示JSON文件内容
        with open("ocean_news.json", "r", encoding="utf-8") as f:
            news_list = json.load(f)
        
        print(f"共爬取 {len(news_list)} 条新闻")
        
        # 读取并显示CSV文件内容
        df = pd.read_csv("ocean_news.csv")
        print(f"CSV文件中包含 {len(df)} 条新闻")
        
        for i, news in enumerate(news_list[:3]):  # 显示前3条
            print(f"\n--- 新闻 {i+1} ---")
            print(f"标题: {news['title']}")
            print(f"时间: {news['time']}")
            print(f"资源: {news['resource']}")
            print(f"链接: {news['link']}")
            print(f"内容预览: {news['content'][:100]}...")
    else:
        print("爬取失败，请检查日志文件 crawler.log")