import requests
from bs4 import BeautifulSoup
import time
import re
from urllib.parse import urljoin, urlparse
import json
from datetime import datetime
import logging
import sqlite3
import random
import os

class FixedMSACrawler:
    def __init__(self, db_path="msa_news.db", export_file="ocean_news.json"):
        self.base_url = "https://www.msa.gov.cn/"
        self.db_path = db_path
        self.export_file = export_file
        self.session = requests.Session()
        
        # 设置User-Agent
        self.user_agents = [
            'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36',
            'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        ]
        
        self.session.headers.update({
            'User-Agent': random.choice(self.user_agents),
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
            'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
            'Connection': 'keep-alive',
            'Referer': self.base_url,
        })
        
        # 扩展海洋相关关键词
        self.marine_keywords = [
            '海洋', '海事', '航运', '船舶', '港口', '海上', '海运', '船员', '航道',
            '渔政', '救助', '打捞', '海洋局', '海事局', '航运公司', '船舶检验',
            '海上安全', '海洋经济', '海洋环境', '海洋保护', '海上运输', '港口管理',
            '海事管理', '水上交通', '海域', '海岛', '海洋执法', '海洋监测', '海警',
            '航海', '海运业', '船舶登记', '海上搜救', '海洋资源', '海岸线', '海湾',
            '海事法规', '船舶安全', '港口建设', '航道工程', '海洋气象', '海洋科研'
        ]
        
        # 初始化数据库（修复表结构）
        self.init_database()
        
        # 设置日志
        logging.basicConfig(
            level=logging.INFO,
            format='%(asctime)s - %(levelname)s - %(message)s'
        )
        self.logger = logging.getLogger(__name__)
    
    def init_database(self):
        """初始化数据库 - 修复表结构"""
        with sqlite3.connect(self.db_path) as conn:
            # 创建符合Go结构体的表（只有4个字段）
            conn.execute('''
                CREATE TABLE IF NOT EXISTS news (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    title TEXT NOT NULL,
                    time TEXT NOT NULL,
                    content TEXT NOT NULL,
                    link TEXT UNIQUE NOT NULL,
                    crawl_time TEXT NOT NULL  -- 仅用于内部管理，不输出到JSON
                )
            ''')
            conn.execute('CREATE INDEX IF NOT EXISTS idx_link ON news(link)')
            conn.execute('CREATE INDEX IF NOT EXISTS idx_time ON news(time)')
            conn.commit()
    
    def random_delay(self):
        """随机延迟"""
        delay = random.uniform(1, 2)
        time.sleep(delay)
    
    def change_user_agent(self):
        """更换User-Agent"""
        self.session.headers['User-Agent'] = random.choice(self.user_agents)
    
    def get_page(self, url, max_retries=3):
        """获取页面内容"""
        for attempt in range(max_retries):
            try:
                self.change_user_agent()
                response = self.session.get(url, timeout=10)
                response.encoding = 'utf-8'
                
                if response.status_code == 200:
                    return response
                else:
                    self.logger.warning(f"请求失败: {url}, 状态码: {response.status_code}")
            except Exception as e:
                self.logger.error(f"请求异常 {url} (尝试 {attempt+1}/{max_retries}): {e}")
            
            if attempt < max_retries - 1:
                time.sleep(2)
        
        return None
    
    def normalize_time(self, time_str):
        """标准化时间格式为 2025-09-19 10:00:00"""
        if not time_str:
            return datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        
        patterns = [
            r'(\d{4})[-/年](\d{1,2})[-/月](\d{1,2})日?[\sT]?(\d{1,2})?:?(\d{1,2})?:?(\d{1,2})?',
            r'(\d{4})\.(\d{1,2})\.(\d{1,2})[\sT]?(\d{1,2})?:?(\d{1,2})?:?(\d{1,2})?',
        ]
        
        for pattern in patterns:
            match = re.search(pattern, time_str)
            if match:
                groups = match.groups()
                year = groups[0]
                month = groups[1].zfill(2)
                day = groups[2].zfill(2)
                hour = groups[3] if groups[3] else '00'
                minute = groups[4] if groups[4] else '00'
                second = groups[5] if groups[5] else '00'
                
                return f"{year}-{month}-{day} {hour.zfill(2)}:{minute.zfill(2)}:{second.zfill(2)}"
        
        return datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    
    def discover_listing_pages(self):
        """发现更多列表页面"""
        listing_pages = [
            # 主要新闻分类
            "https://www.msa.gov.cn/html/xxgk/hsyw/",  # 海事要闻
            "https://www.msa.gov.cn/html/xxgk/tzgg/",  # 通知公告
            "https://www.msa.gov.cn/html/xxgk/hsfg/",  # 海事法规
            "https://www.msa.gov.cn/html/xxgk/cbjy/",  # 船舶检验
            "https://www.msa.gov.cn/html/xxgk/cbjsfg/", # 船舶技术法规
            "https://www.msa.gov.cn/html/xxgk/rsxx/",   # 人事信息
            "https://www.msa.gov.cn/html/xxgk/tjsj/",   # 统计数据
            "https://www.msa.gov.cn/html/xxgk/cwgh/",   # 财务规划
            "https://www.msa.gov.cn/html/xxgk/zbxx/",   # 招标信息
            
            # API接口页面
            "https://www.msa.gov.cn/page/channelArticles.do?channelId=A1C5D4CC-DB15-493C-B2FC-A14C490D6331",  # 海事要闻
            "https://www.msa.gov.cn/page/channelArticles.do?channelId=0308A180-57AB-4E0E-9236-20FBED32B5EF",  # 通知公告
            "https://www.msa.gov.cn/page/channelArticles.do?channelId=ECC41F3D-A642-47D9-8FAA-C727398489E6",  # 海事法规
            
            # 更多页面
            "https://www.msa.gov.cn/html/HDJL/zxft/",   # 在线访谈
            "https://www.msa.gov.cn/page/articleList_htgz.jsp",  # 海图改正通告
        ]
        
        # 尝试发现更多页面
        additional_pages = self.find_additional_pages()
        listing_pages.extend(additional_pages)
        
        return list(set(listing_pages))  # 去重
    
    def find_additional_pages(self):
        """发现更多页面"""
        additional_pages = []
        
        # 尝试发现更多分类页面
        test_paths = [
            "/html/xxgk/", "/html/hsyw/", "/html/tzgg/", "/html/hsfg/",
            "/page/article.do", "/page/channelArticles.do",
            "/page/search.do", "/page/outter/"
        ]
        
        for path in test_paths:
            test_url = urljoin(self.base_url, path)
            response = self.get_page(test_url)
            if response and response.status_code == 200:
                additional_pages.append(test_url)
        
        return additional_pages
    
    def extract_links_from_page(self, url):
        """从页面提取新闻链接"""
        try:
            response = self.get_page(url)
            if not response:
                return []
            
            soup = BeautifulSoup(response.text, 'html.parser')
            links = []
            
            # 多种链接选择器
            selectors = [
                'a[href*=".html"]',
                'a[href*="/html/"]',
                '.news-list a',
                '.article-list a',
                '.list-content a',
                '.common_list a',
                '.text_list_wrap a',
                '.xxgk_list_ul a',
                'h3 a', 'h4 a',
                '.title a',
                'li a'
            ]
            
            for selector in selectors:
                elements = soup.select(selector)
                for elem in elements:
                    href = elem.get('href')
                    title = elem.get_text().strip()
                    
                    if href and title and len(title) > 5:
                        full_url = urljoin(url, href)
                        
                        # 过滤非新闻链接
                        if any(x in full_url.lower() for x in ['.pdf', '.doc', '.xls', '.zip', '.rar']):
                            continue
                        
                        if any(x in full_url for x in ['.html', '/html/', 'articleId=', 'channelId=']):
                            links.append({
                                'title': title,
                                'url': full_url
                            })
            
            # 去重
            seen_urls = set()
            unique_links = []
            for link in links:
                if link['url'] not in seen_urls:
                    seen_urls.add(link['url'])
                    unique_links.append(link)
            
            self.logger.info(f"从 {url} 提取到 {len(unique_links)} 个链接")
            return unique_links
            
        except Exception as e:
            self.logger.error(f"提取链接失败 {url}: {e}")
            return []
    
    def extract_pagination_links(self, base_url):
        """提取分页链接"""
        pagination_links = []
        
        # 尝试多种分页模式
        pagination_patterns = [
            f"{base_url}?page=",
            f"{base_url}?currentPage=",
            f"{base_url}?pageNo=",
            f"{base_url}?p=",
            f"{base_url}index_"
        ]
        
        # 尝试前5页
        for i in range(1, 6):
            for pattern in pagination_patterns:
                test_url = f"{pattern}{i}.html"
                if not test_url.startswith('http'):
                    test_url = urljoin(self.base_url, test_url)
                
                response = self.get_page(test_url)
                if response and response.status_code == 200:
                    pagination_links.append(test_url)
                    self.logger.info(f"发现分页: {test_url}")
                self.random_delay()
        
        return pagination_links
    
    def extract_news_content(self, url, title):
        """提取新闻内容"""
        try:
            response = self.get_page(url)
            if not response:
                return None
            
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # 提取标题（优先使用页面标题）
            page_title = soup.find('title')
            final_title = page_title.get_text().strip() if page_title and page_title.get_text().strip() else title
            
            # 提取发布时间
            publish_time = None
            time_patterns = [
                r'发布时间[:：]\s*(\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?[\sT]?\d{1,2}:\d{1,2}:\d{1,2}?)',
                r'时间[:：]\s*(\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?[\sT]?\d{1,2}:\d{1,2}:\d{1,2}?)',
                r'发布日期[:：]\s*(\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?[\sT]?\d{1,2}:\d{1,2}:\d{1,2}?)',
                r'(\d{4}[-/年]\d{1,2}[-/月]\d{1,2}日?[\sT]?\d{1,2}:\d{1,2}:\d{1,2})'
            ]
            
            page_text = response.text
            for pattern in time_patterns:
                match = re.search(pattern, page_text)
                if match:
                    publish_time = self.normalize_time(match.group(1))
                    break
            
            # 提取正文内容
            content = ""
            content_selectors = [
                '.content', '.article-content', '.news-content', 
                '.detail-content', '.main-content', '.text-content',
                '.article', '.news-detail', '.detail', '.content-main',
                'div[class*="content"]', 'div[class*="article"]',
                'div[class*="news"]', 'div[class*="detail"]'
            ]
            
            # 策略1: 按CSS选择器查找
            for selector in content_selectors:
                content_elem = soup.select_one(selector)
                if content_elem:
                    # 清理脚本和样式
                    for tag in content_elem.find_all(['script', 'style', 'iframe']):
                        tag.decompose()
                    
                    content = content_elem.get_text().strip()
                    if content and len(content) > 100:
                        break
            
            # 策略2: 查找包含大量文本的div
            if len(content) < 200:
                divs = soup.find_all('div')
                for div in divs:
                    text = div.get_text().strip()
                    if len(text) > len(content) and len(text) > 200:
                        content = text
            
            # 策略3: 如果还是没找到，使用整个body（去除脚本等）
            if len(content) < 100:
                body = soup.find('body')
                if body:
                    for tag in body.find_all(['script', 'style', 'iframe', 'nav', 'footer', 'header', 'aside']):
                        tag.decompose()
                    content = body.get_text().strip()
            
            # 清理内容
            content = re.sub(r'\s+', ' ', content)
            content = content.strip()
            
            if len(content) < 50:  # 内容太短，可能不是新闻
                return None
            
            # 检查是否与海洋相关
            if not self.is_marine_related(content) and not self.is_marine_related(final_title):
                return None
            
            # 返回符合Go结构体的格式（只有4个字段）
            return {
                'title': final_title,
                'time': publish_time or self.normalize_time(None),
                'resource': "中国海事局",
                'content': content,
                'link': url
            }
            
        except Exception as e:
            self.logger.error(f"提取新闻内容失败 {url}: {e}")
            return None
    
    def is_marine_related(self, text):
        """判断是否与海洋相关"""
        if not text:
            return False
        text_lower = text.lower()
        return any(keyword in text_lower for keyword in self.marine_keywords)
    
    def is_already_crawled(self, url):
        """检查URL是否已爬取"""
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.execute('SELECT 1 FROM news WHERE link = ?', (url,))
            return cursor.fetchone() is not None
    
    def save_to_database(self, news_data):
        """保存到数据库"""
        try:
            with sqlite3.connect(self.db_path) as conn:
                conn.execute('''
                    INSERT OR IGNORE INTO news (title, time, content, link, crawl_time)
                    VALUES (?, ?, ?, ?, ?)
                ''', (
                    news_data['title'],
                    news_data['time'],
                    news_data['content'],
                    news_data['link'],
                    datetime.now().strftime('%Y-%m-%d %H:%M:%S')  # 内部使用，不输出到JSON
                ))
                conn.commit()
                return True
        except Exception as e:
            self.logger.error(f"保存到数据库失败: {e}")
            return False
    
    def load_existing_json(self):
        """加载已有的JSON数据"""
        if not os.path.exists(self.export_file):
            return []
        
        try:
            with open(self.export_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            self.logger.error(f"加载已有JSON失败: {e}")
            return []
    
    def append_to_json(self, new_data):
        """追加数据到JSON文件 - 严格符合Go结构体格式"""
        # 加载已有数据
        existing_data = self.load_existing_json()
        
        # 创建URL集合用于去重
        existing_urls = {item['link'] for item in existing_data}
        
        # 添加新数据（去重）
        added_count = 0
        for item in new_data:
            if item['link'] not in existing_urls:
                # 确保格式严格符合Go结构体（只有4个字段）
                news_item = {
                    'title': item['title'],
                    'time': item['time'],
                    'resource': item['resource'],
                    'content': item['content'],
                    'link': item['link']
                }
                existing_data.append(news_item)
                existing_urls.add(item['link'])
                added_count += 1
        
        # 按时间排序
        existing_data.sort(key=lambda x: x['time'], reverse=True)
        
        # 保存到文件
        try:
            with open(self.export_file, 'w', encoding='utf-8') as f:
                json.dump(existing_data, f, ensure_ascii=False, indent=2)
            self.logger.info(f"成功追加 {added_count} 条数据到 {self.export_file}，现有 {len(existing_data)} 条记录")
            return True
        except Exception as e:
            self.logger.error(f"保存到JSON文件失败: {e}")
            return False
    
    def crawl_comprehensive(self):
        """综合爬取策略"""
        self.logger.info("开始综合爬取中国海事局网站...")
        
        # 1. 发现更多列表页面
        listing_pages = self.discover_listing_pages()
        self.logger.info(f"发现 {len(listing_pages)} 个列表页面")
        
        # 2. 为每个列表页面提取分页
        all_pages = list(listing_pages)  # 复制基础页面
        for page in listing_pages[:100000]:  # 限制数量避免过多
            pagination_links = self.extract_pagination_links(page)
            all_pages.extend(pagination_links)
            self.random_delay()
        
        self.logger.info(f"总共需要爬取 {len(all_pages)} 个页面")
        
        # 3. 从所有页面提取新闻链接
        all_links = []
        for i, page_url in enumerate(all_pages):
            self.logger.info(f"提取链接进度: {i+1}/{len(all_pages)} - {page_url}")
            
            links = self.extract_links_from_page(page_url)
            all_links.extend(links)
            
            if i % 5 == 0:  # 每5个页面休息一下
                self.random_delay()
        
        # 去重
        seen_urls = set()
        unique_links = []
        for link in all_links:
            if link['url'] not in seen_urls:
                seen_urls.add(link['url'])
                unique_links.append(link)
        
        self.logger.info(f"总共收集到 {len(unique_links)} 个唯一新闻链接")
        
        # 4. 爬取新闻内容
        new_news = []
        success_count = 0
        
        for i, link in enumerate(unique_links):
            self.logger.info(f"爬取进度: {i+1}/{len(unique_links)} - {link['title']}")
            
            # 检查是否已存在
            if self.is_already_crawled(link['url']):
                continue
            
            # 提取内容
            news_content = self.extract_news_content(link['url'], link['title'])
            
            if news_content:
                # 保存到数据库
                if self.save_to_database(news_content):
                    success_count += 1
                    new_news.append(news_content)
                    self.logger.info(f"成功保存: {link['title']}")
            
            self.random_delay()
        
        # 5. 追加到JSON文件
        if new_news:
            self.append_to_json(new_news)
        
        # 6. 统计结果
        stats = self.get_statistics()
        self.logger.info(f"爬取完成! 新增 {success_count} 条新闻")
        self.logger.info(f"数据库统计: 总新闻数: {stats['database_news']}")
        self.logger.info(f"JSON文件统计: 总新闻数: {stats['json_file_news']}")
        
        return new_news
    
    def get_statistics(self):
        """获取统计信息 - 修复数据库查询"""
        with sqlite3.connect(self.db_path) as conn:
            total_news = conn.execute('SELECT COUNT(*) FROM news').fetchone()[0]
        
        existing_data = self.load_existing_json()
        
        return {
            'database_news': total_news,
            'json_file_news': len(existing_data),
            'latest_crawl': datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        }

def main():
    # 使用您指定的JSON文件
    crawler = FixedMSACrawler(export_file="ocean_news.json")
    
    # 显示当前统计
    stats = crawler.get_statistics()
    print(f"当前统计:")
    print(f"数据库中的新闻数: {stats['database_news']}")
    print(f"JSON文件中的新闻数: {stats['json_file_news']}")
    
    # 开始爬取
    print("\n开始深度爬取...")
    new_data = crawler.crawl_comprehensive()
    
    # 显示结果
    new_stats = crawler.get_statistics()
    print(f"\n爬取完成!")
    print(f"新增新闻: {len(new_data)} 条")
    print(f"当前JSON文件总新闻数: {new_stats['json_file_news']}")
    
    # 显示数据格式示例
    if new_data:
        print(f"\n数据格式示例 (严格符合Go结构体要求):")
        sample = new_data[0]
        print(json.dumps(sample, ensure_ascii=False, indent=2))

if __name__ == "__main__":
    main()