import requests
from bs4 import BeautifulSoup
import json
import csv
import os
import re
from datetime import datetime
import time
import random
from urllib.parse import urljoin, urlparse
import logging

# 设置日志
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class ImprovedMNRNewsCrawler:
    def __init__(self):
        self.base_url = "http://www.mnr.gov.cn"
        self.session = requests.Session()
        # 更真实的浏览器头信息
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7',
            'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
            'Accept-Encoding': 'gzip, deflate',
            'Connection': 'keep-alive',
            'Referer': 'http://www.mnr.gov.cn/',
            'Upgrade-Insecure-Requests': '1',
        })
        self.delay_range = (1, 3)  # 随机延迟范围
        self.visited_urls = set()  # 记录已访问的URL
    
    def random_delay(self):
        """随机延迟，避免请求过快"""
        time.sleep(random.uniform(*self.delay_range))
    
    def get_page_content(self, url, max_retries=3):
        """获取页面内容，包含重试机制"""
        for attempt in range(max_retries):
            try:
                logger.info(f"尝试获取页面: {url} (尝试 {attempt + 1}/{max_retries})")
                response = self.session.get(url, timeout=15)
                response.encoding = 'utf-8'  # 强制使用UTF-8编码
                
                if response.status_code == 200:
                    logger.info(f"成功获取页面: {url}")
                    return response.text
                else:
                    logger.warning(f"HTTP状态码异常: {response.status_code}")
                    
            except requests.exceptions.RequestException as e:
                logger.warning(f"请求异常: {e}")
            
            if attempt < max_retries - 1:
                wait_time = 2 ** attempt  # 指数退避
                logger.info(f"等待 {wait_time} 秒后重试...")
                time.sleep(wait_time)
        
        logger.error(f"无法获取页面: {url}")
        return None
    
    def find_news_links(self, html_content, page_url):
        """在页面中查找新闻链接"""
        if not html_content:
            return []
        
        soup = BeautifulSoup(html_content, 'html.parser')
        news_links = []
        
        # 多种可能的选择器组合
        link_selectors = [
            # 常见的选择器模式
            'a[href*="html"]',
            'li a',
            '.list a',
            '.news-list a',
            '.content-list a',
            '.news-item a',
            '.title a',
            'h3 a',
            'h4 a',
            '.news-title a',
            '.news-con a',
            'ul li a'
        ]
        
        # 尝试各种选择器
        for selector in link_selectors:
            try:
                links = soup.select(selector)
                for link in links:
                    href = link.get('href', '').strip()
                    if not href or 'javascript' in href or 'void' in href:
                        continue
                    
                    # 构建完整URL
                    full_url = self.build_full_url(href, page_url)
                    
                    # 过滤符合条件的新闻链接
                    if self.is_news_link(full_url) and full_url not in self.visited_urls:
                        title = link.get_text().strip()
                        if title and len(title) > 5:  # 标题长度筛选
                            news_links.append((full_url, title))
                            logger.debug(f"找到新闻链接: {title} -> {full_url}")
                
                # 如果找到链接，跳出循环
                if news_links:
                    break
                    
            except Exception as e:
                logger.warning(f"选择器 {selector} 执行失败: {e}")
                continue
        
        # 去重
        unique_links = list(set(news_links))
        logger.info(f"共找到 {len(unique_links)} 个新闻链接")
        return [link[0] for link in unique_links]
    
    def build_full_url(self, href, base_url):
        """构建完整的URL"""
        if href.startswith('http'):
            return href
        elif href.startswith('//'):
            return 'http:' + href
        elif href.startswith('/'):
            return self.base_url + href
        else:
            # 相对路径
            base_dir = base_url.rsplit('/', 1)[0] + '/'
            return urljoin(base_dir, href)
    
    def is_news_link(self, url):
        """判断是否为新闻链接"""
        # 排除一些非新闻页面
        exclude_patterns = [
            'index.html', 'default', 'main', 'home', 
            'about', 'contact', 'policy', 'law'
        ]
        
        include_patterns = ['html', 'news', 'content', 'article']
        
        url_lower = url.lower()
        
        # 必须包含的条件
        has_include = any(pattern in url_lower for pattern in include_patterns)
        
        # 不能包含的条件
        has_exclude = any(pattern in url_lower for pattern in exclude_patterns)
        
        return has_include and not has_exclude and len(url) > 20
    
    def parse_news_page(self, url):
        """解析新闻详情页"""
        logger.info(f"开始解析新闻页面: {url}")
        
        html_content = self.get_page_content(url)
        if not html_content:
            return None
        
        soup = BeautifulSoup(html_content, 'html.parser')
        
        # 提取标题
        title = self.extract_title(soup)
        if not title:
            logger.warning(f"无法提取标题: {url}")
            return None
        
        # 提取时间
        publish_time = self.extract_time(soup, url)
        
        # 提取内容
        content = self.extract_content(soup)
        if not content or len(content.strip()) < 50:
            logger.warning(f"内容过短或无法提取: {url}")
            return None
        
        # 构建新闻对象
        news_item = {
            "title": title,
            "time": publish_time,
            "resource": "中国自然资源部",
            "content": content,
            "link": url
        }
        
        # 标记为已访问
        self.visited_urls.add(url)
        
        logger.info(f"成功解析新闻: {title}")
        return news_item
    
    def extract_title(self, soup):
        """提取新闻标题"""
        title_selectors = [
            'h1',
            '.title',
            '.news-title',
            '.content-title',
            '.article-title',
            'head title',
            '.headline',
            '.tit'
        ]
        
        for selector in title_selectors:
            element = soup.select_one(selector)
            if element:
                title = element.get_text().strip()
                if title and len(title) > 5:
                    return title
        
        return None
    
    def extract_time(self, soup, url):
        """提取发布时间"""
        time_selectors = [
            '.time',
            '.publish-time',
            '.date',
            '.datetime',
            '.pub-time',
            '.source-time',
            'span[class*="time"]',
            'div[class*="time"]',
            'p[class*="time"]'
        ]
        
        # 首先尝试从页面提取
        for selector in time_selectors:
            element = soup.select_one(selector)
            if element:
                time_text = element.get_text().strip()
                formatted_time = self.format_time(time_text)
                if formatted_time:
                    return formatted_time
        
        # 如果页面中没有找到，尝试从URL中提取
        url_time = self.extract_time_from_url(url)
        if url_time:
            return url_time
        
        # 最后使用当前时间
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    def format_time(self, time_str):
        """格式化时间字符串"""
        if not time_str:
            return None
        
        # 多种时间格式匹配
        patterns = [
            r'(\d{4})年(\d{1,2})月(\d{1,2})日\s*(\d{1,2}):(\d{1,2})',
            r'(\d{4})年(\d{1,2})月(\d{1,2})日',
            r'(\d{4})-(\d{1,2})-(\d{1,2})\s*(\d{1,2}):(\d{1,2})',
            r'(\d{4})-(\d{1,2})-(\d{1,2})',
            r'(\d{4})/(\d{1,2})/(\d{1,2})\s*(\d{1,2}):(\d{1,2})',
            r'(\d{4})/(\d{1,2})/(\d{1,2})',
        ]
        
        for pattern in patterns:
            match = re.search(pattern, time_str)
            if match:
                groups = match.groups()
                year = groups[0]
                month = groups[1].zfill(2)
                day = groups[2].zfill(2)
                
                if len(groups) >= 5:
                    hour = groups[3].zfill(2)
                    minute = groups[4].zfill(2)
                else:
                    hour, minute = "00", "00"
                
                return f"{year}-{month}-{day} {hour}:{minute}:00"
        
        return None
    
    def extract_time_from_url(self, url):
        """从URL中尝试提取时间"""
        # 常见的URL时间模式：/2024/0123/ 或 20240123.html 等
        patterns = [
            r'/(\d{4})(\d{2})(\d{2})/',
            r'(\d{4})/(\d{2})(\d{2})/',
            r'(\d{4})-(\d{2})-(\d{2})',
            r'_(\d{4})(\d{2})(\d{2})',
        ]
        
        for pattern in patterns:
            match = re.search(pattern, url)
            if match:
                groups = match.groups()
                if len(groups) == 3:
                    year, month, day = groups
                    return f"{year}-{month}-{day} 00:00:00"
        
        return None
    
    def extract_content(self, soup):
        """提取新闻内容"""
        content_selectors = [
            '.content',
            '.news-content',
            '.article-content',
            '.TRS_Editor',
            '.content-con',
            '.news-con',
            '.article-con',
            '.main-con',
            '.text-con'
        ]
        
        for selector in content_selectors:
            element = soup.select_one(selector)
            if element:
                # 移除不需要的元素
                for tag in element(['script', 'style', 'iframe', 'nav', 'header', 'footer']):
                    tag.decompose()
                
                # 获取文本内容
                content = element.get_text()
                content = re.sub(r'\s+', ' ', content)  # 合并空白字符
                content = content.strip()
                
                if content and len(content) > 50:
                    return content
        
        # 如果特定选择器失败，尝试获取body的主要内容
        body = soup.find('body')
        if body:
            # 移除脚本和样式
            for tag in body(['script', 'style']):
                tag.decompose()
            
            content = body.get_text()
            content = re.sub(r'\s+', ' ', content).strip()
            
            if len(content) > 100:
                return content[:1000]  # 限制长度
        
        return None
    
    def load_existing_data(self, json_file):
        """加载已存在的数据"""
        if os.path.exists(json_file):
            try:
                with open(json_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    existing_links = set(item['link'] for item in data)
                    logger.info(f"加载已有数据: {len(existing_links)} 条记录")
                    return data, existing_links
            except Exception as e:
                logger.warning(f"加载现有数据失败: {e}")
        
        return [], set()
    
    def save_data(self, news_items, json_file, csv_file):
        """保存数据到文件"""
        # 加载现有数据
        existing_data, existing_links = self.load_existing_data(json_file)
        
        # 过滤掉已存在的新闻
        new_items = [item for item in news_items if item['link'] not in existing_links]
        
        if not new_items:
            logger.info("没有新的新闻数据需要保存")
            return 0
        
        # 合并数据
        all_data = existing_data + new_items
        
        # 保存JSON
        try:
            with open(json_file, 'w', encoding='utf-8') as f:
                json.dump(all_data, f, ensure_ascii=False, indent=2)
            logger.info(f"JSON文件已保存: {json_file}, 总数: {len(all_data)}")
        except Exception as e:
            logger.error(f"保存JSON文件失败: {e}")
        
        # 保存CSV
        try:
            file_exists = os.path.exists(csv_file)
            with open(csv_file, 'a' if file_exists else 'w', encoding='utf-8', newline='') as f:
                writer = csv.writer(f)
                if not file_exists:
                    writer.writerow(['title', 'time', 'resource', 'content', 'link'])
                
                for item in new_items:
                    writer.writerow([item['title'], item['time'], item['resource'], item['content'], item['link']])
            logger.info(f"CSV文件已更新: {csv_file}")
        except Exception as e:
            logger.error(f"保存CSV文件失败: {e}")
        
        return len(new_items)
    
    def crawl_site(self, start_urls, max_pages=10, max_empty_pages=3):
        """主爬取函数 - 修复死循环问题"""
        all_news = []
        
        for start_url in start_urls:
            logger.info(f"开始爬取站点: {start_url}")
            
            empty_page_count = 0  # 连续空页面计数
            page = 1
            
            while page <= max_pages and empty_page_count < max_empty_pages:
                if page == 1:
                    page_url = start_url
                else:
                    # 尝试不同的分页模式
                    page_url = self.build_pagination_url(start_url, page)
                
                # 检查是否已经访问过该页面
                if page_url in self.visited_urls:
                    logger.info(f"页面已访问过，跳过: {page_url}")
                    page += 1
                    continue
                
                logger.info(f"处理第 {page} 页: {page_url}")
                
                html_content = self.get_page_content(page_url)
                if not html_content:
                    logger.warning(f"无法获取页面内容: {page_url}")
                    empty_page_count += 1
                    page += 1
                    continue
                
                # 标记页面为已访问
                self.visited_urls.add(page_url)
                
                # 查找新闻链接
                news_links = self.find_news_links(html_content, page_url)
                if not news_links:
                    logger.warning(f"在第 {page} 页没有找到新闻链接")
                    empty_page_count += 1
                    
                    # 尝试直接在当前页面提取新闻内容（可能是单页应用）
                    news_item = self.parse_news_page(page_url)
                    if news_item:
                        all_news.append(news_item)
                        empty_page_count = 0  # 重置空页面计数
                    else:
                        empty_page_count += 1
                else:
                    # 重置空页面计数
                    empty_page_count = 0
                    
                    # 解析每个新闻页面
                    for i, link in enumerate(news_links):
                        logger.info(f"解析新闻 {i+1}/{len(news_links)}: {link}")
                        
                        news_item = self.parse_news_page(link)
                        if news_item:
                            all_news.append(news_item)
                        
                        self.random_delay()  # 随机延迟
                
                page += 1
                self.random_delay()  # 页面间延迟
            
            if empty_page_count >= max_empty_pages:
                logger.info(f"连续 {max_empty_pages} 页没有找到内容，停止爬取该站点")
        
        return all_news
    
    def build_pagination_url(self, base_url, page_num):
        """构建分页URL"""
        if page_num == 1:
            return base_url
        
        # 多种分页模式尝试
        if 'index.html' in base_url:
            return base_url.replace('index.html', f'index_{page_num}.html')
        elif base_url.endswith('/'):
            return f"{base_url}index_{page_num}.html"
        elif '.html' in base_url:
            return base_url.replace('.html', f'_{page_num}.html')
        else:
            return f"{base_url}?page={page_num}"
    
    def debug_page_structure(self, url):
        """调试页面结构"""
        html_content = self.get_page_content(url)
        if not html_content:
            return
        
        soup = BeautifulSoup(html_content, 'html.parser')
        
        print("=" * 50)
        print(f"页面结构分析: {url}")
        print("=" * 50)
        
        # 显示所有链接
        print("所有链接:")
        for i, link in enumerate(soup.find_all('a', href=True)[:20]):  # 只显示前20个
            href = link.get('href')
            text = link.get_text().strip()[:100]  # 限制文本长度
            print(f"{i+1}. {text} -> {href}")
        
        print("\n页面标题:", soup.title.string if soup.title else "无标题")
        
        # 显示可能的新闻区域
        news_containers = soup.select('.news-list, .list, .content-list, ul, ol')
        print(f"\n找到 {len(news_containers)} 个可能的新闻容器")

def main():
    crawler = ImprovedMNRNewsCrawler()
    
    # 自然资源部的新闻栏目
    start_urls = [
        "http://www.mnr.gov.cn/dt/ywbb/",  # 部门动态
        "http://www.mnr.gov.cn/dt/hy/",    # 海洋相关
        "http://www.mnr.gov.cn/dt/kc/",    # 矿产相关
        "http://www.mnr.gov.cn/zfxxgk/",   # 政府信息公开
    ]
    
    # 先调试一个页面看看结构
    debug_url = "http://www.mnr.gov.cn/dt/ywbb/"
    logger.info("开始调试页面结构...")
    crawler.debug_page_structure(debug_url)
    
    # 执行爬取
    logger.info("开始正式爬取...")
    news_items = crawler.crawl_site(start_urls, max_pages=10000, max_empty_pages=3)
    
    if news_items:
        logger.info(f"成功爬取 {len(news_items)} 条新闻")
        
        # 保存数据
        saved_count = crawler.save_data(news_items, 'ocean_news.json', 'mnr_news.csv')
        logger.info(f"成功保存 {saved_count} 条新新闻")
        
        # 显示部分结果
        for i, item in enumerate(news_items[:3]):  # 显示前3条
            print(f"\n示例新闻 {i+1}:")
            print(f"标题: {item['title']}")
            print(f"时间: {item['time']}")
            print(f"资源: {item['resource']}")
            print(f"内容预览: {item['content'][:100]}...")
            print(f"链接: {item['link']}")
    else:
        logger.warning("没有爬取到任何新闻数据")
        
        # 尝试直接爬取一些已知的新闻页面
        logger.info("尝试直接爬取已知新闻页面...")
        sample_news_urls = [
            "http://www.mnr.gov.cn/dt/ywbb/202401/t20240115_2834520.html",
            "http://www.mnr.gov.cn/dt/hy/202312/t20231228_2834000.html",
        ]
        
        direct_news = []
        for url in sample_news_urls:
            item = crawler.parse_news_page(url)
            if item:
                direct_news.append(item)
        
        if direct_news:
            crawler.save_data(direct_news, 'ocean_news.json', 'ocean_news.csv')
            logger.info(f"通过直接访问保存了 {len(direct_news)} 条新闻")

if __name__ == "__main__":
    main()