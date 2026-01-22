import requests
from bs4 import BeautifulSoup
import json
import time
import os
from datetime import datetime
import re
import random
from typing import List, Dict, Optional
from urllib.parse import urljoin, urlparse

class AdvancedOceanNewsSpider:
    def __init__(self, debug_mode=True):
        self.base_url = "http://ocean.china.com.cn/"
        self.headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
            'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
            'Accept-Encoding': 'gzip, deflate',
            'Connection': 'keep-alive',
            'Upgrade-Insecure-Requests': '1',
        }
        self.session = requests.Session()
        self.session.headers.update(self.headers)
        self.debug_mode = debug_mode
        self.visited_urls = set()
        
    def debug_print(self, message):
        """调试输出"""
        if self.debug_mode:
            print(f"[DEBUG] {message}")
    
    def get_page_content(self, url: str) -> Optional[BeautifulSoup]:
        """获取页面内容"""
        if url in self.visited_urls:
            return None
            
        try:
            print(f"正在访问: {url}")
            response = self.session.get(url, timeout=15)
            response.encoding = 'utf-8'
            if response.status_code == 200:
                self.visited_urls.add(url)
                return BeautifulSoup(response.text, 'html.parser')
            else:
                print(f"请求失败，状态码: {response.status_code}")
                return None
        except Exception as e:
            print(f"获取页面失败 {url}: {e}")
            return None
    
    def discover_all_channels(self) -> List[str]:
        """发现所有新闻频道"""
        print("正在发现所有新闻频道...")
        
        # 基于实际网站结构，这些是主要的新闻频道
        channels = [
            "http://ocean.china.com.cn/node_7243768.htm",  # 海洋新闻
            "http://ocean.china.com.cn/node_7243769.htm",  # 海洋经济
            "http://ocean.china.com.cn/node_7243770.htm",  # 海洋科技
            "http://ocean.china.com.cn/node_7243771.htm",  # 海洋文化
            "http://ocean.china.com.cn/node_7243772.htm",  # 海洋生态
            "http://ocean.china.com.cn/node_7243773.htm",  # 海洋旅游
            "http://ocean.china.com.cn/node_7243774.htm",  # 海洋军事
            "http://ocean.china.com.cn/node_7199854.htm",  # 海警
        ]
        
        # 从首页发现更多频道
        soup = self.get_page_content(self.base_url)
        if soup:
            # 查找iframe中的频道
            iframes = soup.find_all('iframe')
            for iframe in iframes:
                src = iframe.get('src')
                if src and 'node_' in src:
                    full_url = self.make_full_url(src)
                    if full_url not in channels:
                        channels.append(full_url)
                        print(f"从iframe发现频道: {full_url}")
            
            # 查找导航链接
            nav_links = soup.find_all('a', href=True)
            for link in nav_links:
                href = link.get('href')
                text = link.get_text(strip=True)
                if href and ('海洋' in text or '新闻' in text or '海' in text):
                    full_url = self.make_full_url(href)
                    if full_url not in channels and 'node_' in full_url:
                        channels.append(full_url)
                        print(f"从导航发现频道: {text} -> {full_url}")
        
        return channels
    
    def discover_hidden_channels(self) -> List[str]:
        """发现隐藏的频道（通过分析URL模式）"""
        print("正在发现隐藏频道...")
        
        hidden_channels = []
        
        # 尝试常见的节点模式
        node_patterns = [
            "node_72437{}.htm",  # 主要频道模式
            "node_71998{}.htm",  # 海警频道模式
            "node_72001{}.htm",  # 其他频道模式
        ]
        
        # 尝试不同的节点编号
        for pattern in node_patterns:
            for i in range(50, 100):  # 尝试50-99的节点编号
                node_url = self.base_url + pattern.format(i)
                # 快速检查URL是否存在
                try:
                    response = self.session.head(node_url, timeout=5)
                    if response.status_code == 200:
                        hidden_channels.append(node_url)
                        print(f"发现隐藏频道: {node_url}")
                except:
                    pass
        
        return hidden_channels
    
    def discover_archive_pages(self) -> List[str]:
        """发现存档页面（按年份分类的新闻）"""
        print("正在发现存档页面...")
        
        archive_pages = []
        
        # 尝试常见的存档URL模式
        archive_patterns = [
            "{}year/",  # 年份存档
            "{}archive/",  # 存档页面
            "{}list/",  # 列表页面
        ]
        
        # 尝试不同的年份
        for year in range(2010, 2026):  # 2010-2025年
            for pattern in archive_patterns:
                archive_url = self.base_url + pattern.format(year)
                # 快速检查URL是否存在
                try:
                    response = self.session.head(archive_url, timeout=5)
                    if response.status_code == 200:
                        archive_pages.append(archive_url)
                        print(f"发现存档页面: {archive_url}")
                except:
                    pass
        
        return archive_pages
    
    def extract_news_links_from_list_page(self, soup: BeautifulSoup) -> List[str]:
        """从列表页提取新闻链接"""
        news_links = []
        
        # 方法1: 直接从ul li a结构中提取
        uls = soup.find_all('ul')
        for ul in uls:
            lis = ul.find_all('li')
            for li in lis:
                link = li.find('a', href=True)
                if link:
                    href = link.get('href')
                    text = link.get_text(strip=True)
                    if href and text and len(text) > 5:
                        full_url = self.make_full_url(href)
                        if self.is_news_article_url(full_url):
                            news_links.append(full_url)
        
        # 方法2: 查找所有包含日期的链接
        date_pattern = re.compile(r'\d{2}-\d{2}')
        all_links = soup.find_all('a', href=True)
        for link in all_links:
            href = link.get('href')
            text = link.get_text(strip=True)
            if href and text:
                # 检查是否包含日期格式（MM-DD）
                if date_pattern.search(text) or ('content_' in href and len(text) > 10):
                    full_url = self.make_full_url(href)
                    if self.is_news_article_url(full_url) and full_url not in news_links:
                        news_links.append(full_url)
        
        # 方法3: 查找所有可能的新闻链接
        news_patterns = [
            r'.*content_.*\.htm.*',
            r'.*\d{4}-\d{2}/\d{2}/content_.*',
            r'.*article.*',
            r'.*news.*',
        ]
        
        for link in all_links:
            href = link.get('href')
            if href:
                full_url = self.make_full_url(href)
                for pattern in news_patterns:
                    if re.match(pattern, full_url, re.IGNORECASE):
                        if self.is_news_article_url(full_url) and full_url not in news_links:
                            news_links.append(full_url)
                            break
        
        return news_links
    
    def extract_pagination_links(self, soup: BeautifulSoup, base_url: str) -> List[str]:
        """提取分页链接"""
        pagination_links = []
        
        # 分页选择器
        pagination_selectors = [
            '.page a',
            '.pagination a',
            '.pages a',
            '.next',
            '.page-next',
            'a[href*="page"]',
            'a[href*="index"]',
            'a[href*="node"]'
        ]
        
        for selector in pagination_selectors:
            try:
                links = soup.select(selector)
                for link in links:
                    href = link.get('href')
                    if href:
                        full_url = self.make_full_url(href)
                        if full_url != base_url and full_url not in pagination_links:
                            pagination_links.append(full_url)
            except Exception as e:
                self.debug_print(f"分页选择器 {selector} 失败: {e}")
        
        return pagination_links
    
    def generate_pagination_urls(self, base_url: str, max_pages: int = 10000) -> List[str]:
        """生成分页URL（即使页面没有分页链接）"""
        pagination_urls = []
        
        # 尝试不同的分页模式
        pagination_patterns = [
            "{}?page={}",
            "{}&page={}",
            "{}index_{}.html",
            "{}list_{}.html",
            "{}node_{}.htm",
        ]
        
        for pattern in pagination_patterns:
            for page in range(2, max_pages + 1):  # 从第2页开始
                page_url = pattern.format(base_url, page)
                # 检查URL是否存在
                try:
                    response = self.session.head(page_url, timeout=5)
                    if response.status_code == 200:
                        pagination_urls.append(page_url)
                        print(f"发现分页: {page_url}")
                except:
                    pass
        
        return pagination_urls
    
    def get_all_news_links(self) -> List[str]:
        """获取所有新闻链接（使用多种策略）"""
        print("开始获取所有新闻链接...")
        
        all_news_links = []
        
        # 策略1: 从已知频道获取
        channels = self.discover_all_channels()
        print(f"发现 {len(channels)} 个新闻频道")
        
        # 策略2: 发现隐藏频道
        hidden_channels = self.discover_hidden_channels()
        print(f"发现 {len(hidden_channels)} 个隐藏频道")
        channels.extend(hidden_channels)
        
        # 策略3: 发现存档页面
        archive_pages = self.discover_archive_pages()
        print(f"发现 {len(archive_pages)} 个存档页面")
        channels.extend(archive_pages)
        
        # 从每个频道获取新闻链接
        for i, channel in enumerate(channels):
            print(f"\n处理频道 {i+1}/{len(channels)}: {channel}")
            soup = self.get_page_content(channel)
            if soup:
                # 获取当前页面的新闻链接
                page_links = self.extract_news_links_from_list_page(soup)
                all_news_links.extend(page_links)
                print(f"从频道找到 {len(page_links)} 个新闻链接")
                
                # 获取分页链接
                pagination_links = self.extract_pagination_links(soup, channel)
                for page_link in pagination_links:
                    page_soup = self.get_page_content(page_link)
                    if page_soup:
                        more_links = self.extract_news_links_from_list_page(page_soup)
                        all_news_links.extend(more_links)
                        print(f"从分页 {page_link} 找到 {len(more_links)} 个新闻链接")
                    time.sleep(1)
            
            # 策略4: 生成分页URL（即使页面没有分页链接）
            generated_pages = self.generate_pagination_urls(channel, max_pages=5)
            for page_url in generated_pages:
                page_soup = self.get_page_content(page_url)
                if page_soup:
                    more_links = self.extract_news_links_from_list_page(page_soup)
                    all_news_links.extend(more_links)
                    print(f"从生成分页 {page_url} 找到 {len(more_links)} 个新闻链接")
                time.sleep(1)
            
            time.sleep(1)  # 频道间延时
        
        # 策略5: 从已有的新闻页面中提取相关链接
        print("\n从新闻页面提取相关链接...")
        existing_links = all_news_links.copy()
        for link in existing_links[:100]:  # 只检查前50个新闻页面
            soup = self.get_page_content(link)
            if soup:
                related_links = self.extract_related_links(soup)
                all_news_links.extend(related_links)
                print(f"从新闻页面 {link} 找到 {len(related_links)} 个相关链接")
            time.sleep(1)
        
        # 去重
        unique_links = list(set(all_news_links))
        print(f"\n总共找到 {len(unique_links)} 个唯一新闻链接")
        
        return unique_links
    
    def extract_related_links(self, soup: BeautifulSoup) -> List[str]:
        """从新闻页面提取相关链接"""
        related_links = []
        
        # 查找相关新闻、推荐新闻等
        related_selectors = [
            '.related-news a',
            '.recommend-news a',
            '.similar-news a',
            '.more-news a',
            '.news-list a',
            '.article-list a',
        ]
        
        for selector in related_selectors:
            try:
                links = soup.select(selector)
                for link in links:
                    href = link.get('href')
                    if href:
                        full_url = self.make_full_url(href)
                        if self.is_news_article_url(full_url):
                            related_links.append(full_url)
            except Exception as e:
                self.debug_print(f"相关链接选择器 {selector} 失败: {e}")
        
        return related_links
    
    def is_news_article_url(self, url: str) -> bool:
        """判断是否为新闻文章URL"""
        if not url or self.base_url not in url:
            return False
        
        # 排除非文章链接
        exclude_patterns = [
            'javascript:', '#', 'mailto:', 'tel:', 
            '.jpg', '.png', '.gif', '.css', '.js',
            'index.', 'home.', 'login', 'register',
            'node_',  # 排除频道页面
        ]
        
        for pattern in exclude_patterns:
            if pattern in url.lower():
                return False
        
        # 应该是具体的文章页面
        article_patterns = [
            r'.*content_.*\.htm.*',
            r'.*article.*',
            r'.*news.*',
            r'.*\d{4}-\d{2}/\d{2}/content_.*',  # 日期格式的新闻URL
        ]
        
        for pattern in article_patterns:
            if re.match(pattern, url, re.IGNORECASE):
                return True
                
        return False
    
    def make_full_url(self, href: str) -> str:
        """将相对URL转换为绝对URL"""
        if not href:
            return ""
        
        if href.startswith('http'):
            return href
        elif href.startswith('//'):
            return 'http:' + href
        elif href.startswith('/'):
            return self.base_url.rstrip('/') + href
        else:
            return self.base_url.rstrip('/') + '/' + href.lstrip('/')
    
    def parse_news_detail(self, url: str) -> Optional[Dict]:
        """解析新闻详情页"""
        print(f"开始解析: {url}")
        
        soup = self.get_page_content(url)
        if not soup:
            print(f"无法获取页面内容: {url}")
            return None
        
        # 提取标题
        title = self.extract_title(soup)
        if not title:
            print(f"未找到标题: {url}")
            return None
        
        # 提取时间
        publish_time = self.extract_and_format_time(soup, url)
        
        # 提取内容
        content = self.extract_content(soup)
        if not content:
            print(f"未找到内容: {url}")
            return None
        
        news_item = {
            "title": title.strip(),
            "time": publish_time,
            "resource": "中国海洋",
            "content": content.strip(),
            "link": url
        }
        print(f"成功解析新闻: {title}")
        return news_item
    
    def extract_title(self, soup: BeautifulSoup) -> str:
        """提取新闻标题"""
        title_selectors = [
            'h1',
            'h1.title',
            'h1.article-title',
            'h1.news-title',
            '.article-title',
            '.news-title',
            '.title',
            '.content-title',
            '.text-title',
            'title'
        ]
        
        for selector in title_selectors:
            try:
                title_elem = soup.select_one(selector)
                if title_elem:
                    title_text = title_elem.get_text().strip()
                    if title_text and len(title_text) > 5:
                        return title_text
            except Exception as e:
                self.debug_print(f"标题选择器 {selector} 失败: {e}")
        
        # 如果没有找到，尝试从meta标签获取
        try:
            meta_title = soup.find('meta', attrs={'property': 'og:title'})
            if meta_title and meta_title.get('content'):
                return meta_title['content']
        except Exception as e:
            self.debug_print(f"meta标题提取失败: {e}")
        
        return ""
    
    def extract_and_format_time(self, soup: BeautifulSoup, url: str) -> str:
        """提取并格式化时间"""
        # 首先尝试从URL中提取时间（中国海洋网站的URL包含日期）
        time_from_url = self.extract_time_from_url(url)
        if time_from_url:
            return time_from_url
        
        # 然后检查meta标签
        try:
            meta_time = soup.find('meta', attrs={'property': 'article:published_time'})
            if meta_time and meta_time.get('content'):
                time_str = meta_time['content']
                return self.format_time(time_str)
        except Exception as e:
            self.debug_print(f"提取meta published_time失败: {e}")
        
        # 然后检查其他选择器
        time_selectors = [
            '.publish-time',
            '.time',
            '.date',
            '.article-time',
            '.news-time',
            '.pub-time',
            '.post-time',
            '.p-time',
            '.source-time'
        ]
        
        for selector in time_selectors:
            try:
                time_elem = soup.select_one(selector)
                if time_elem:
                    time_text = time_elem.get_text().strip()
                    formatted_time = self.format_time(time_text)
                    if formatted_time != datetime.now().strftime("%Y-%m-%d %H:%M:%S"):
                        return formatted_time
            except Exception as e:
                self.debug_print(f"时间选择器 {selector} 失败: {e}")
        
        # 如果没有找到时间，使用当前时间
        return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    def extract_time_from_url(self, url: str) -> str:
        """从URL中提取时间（中国海洋网站的URL格式）"""
        # 匹配类似：http://ocean.china.com.cn/2025-02/18/content_117718629.htm
        pattern = r'/(\d{4}-\d{2})/(\d{2})/'
        match = re.search(pattern, url)
        if match:
            year_month = match.group(1)  # 2025-02
            day = match.group(2)         # 18
            return f"{year_month}-{day} 00:00:00"
        return ""
    
    def format_time(self, time_str: str) -> str:
        """格式化时间字符串"""
        try:
            if not time_str:
                return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            
            # 移除多余的空格和换行
            time_str = re.sub(r'\s+', ' ', time_str.strip())
            
            # 匹配常见的时间格式
            patterns = [
                r'(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2})',
                r'(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2})',
                r'(\d{4}/\d{2}/\d{2}\s+\d{2}:\d{2}:\d{2})',
                r'(\d{4}年\d{2}月\d{2}日\s*\d{2}:\d{2})',
                r'(\d{4}-\d{2}-\d{2})',
                r'(\d{4}\.\d{2}\.\d{2})'
            ]
            
            for pattern in patterns:
                match = re.search(pattern, time_str)
                if match:
                    time_str = match.group(1)
                    break
            
            # 统一格式化
            time_str = time_str.replace('年', '-').replace('月', '-').replace('日', '')
            time_str = time_str.replace('/', '-').replace('.', '-')
            
            # 解析时间
            for fmt in ['%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M', '%Y-%m-%d']:
                try:
                    dt = datetime.strptime(time_str, fmt)
                    return dt.strftime("%Y-%m-%d %H:%M:%S")
                except ValueError:
                    continue
            
            return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            
        except Exception as e:
            self.debug_print(f"时间格式化异常: {e}")
            return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    def extract_content(self, soup: BeautifulSoup) -> str:
        """提取新闻内容"""
        content_selectors = [
            '.article-content',
            '.news-content',
            '.content',
            '.article-text',
            '.news-text',
            '.content-text',
            '.article-body',
            '.news-body',
            '.detail-content',
            '.main-content',
            '.text'
        ]
        
        for selector in content_selectors:
            try:
                content_elem = soup.select_one(selector)
                if content_elem:
                    content = self.clean_content(content_elem)
                    if content and len(content) > 100:  # 确保内容足够长
                        return content
            except Exception as e:
                self.debug_print(f"内容选择器 {selector} 失败: {e}")
        
        # 备用方法：查找包含大量文本的div
        return self.extract_content_fallback(soup)
    
    def extract_content_fallback(self, soup: BeautifulSoup) -> str:
        """备用方法提取内容"""
        # 查找包含大量段落文本的容器
        divs = soup.find_all('div')
        best_div = None
        max_text_length = 0
        
        for div in divs:
            # 计算div中的文本长度
            text = div.get_text().strip()
            if len(text) > max_text_length:
                max_text_length = len(text)
                best_div = div
        
        if best_div and max_text_length > 200:
            return self.clean_content(best_div)
        
        return ""
    
    def clean_content(self, element) -> str:
        """清理内容元素"""
        # 创建元素的副本以避免修改原始对象
        element_copy = BeautifulSoup(str(element), 'html.parser')
        
        # 移除脚本和样式
        for script in element_copy(["script", "style", "nav", "header", "footer", "aside", "form"]):
            script.decompose()
        
        # 获取文本内容
        text = element_copy.get_text()
        
        # 清理文本
        lines = [line.strip() for line in text.split('\n') if line.strip() and len(line.strip()) > 10]
        clean_text = '\n'.join(lines)
        
        return clean_text
    
    def load_existing_data(self, filename: str) -> List[Dict]:
        """加载已有的数据"""
        if os.path.exists(filename):
            try:
                with open(filename, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    if isinstance(data, list):
                        print(f"从 {filename} 加载了 {len(data)} 条现有新闻")
                        return data
                    else:
                        print("警告: 数据文件格式不正确，将创建新文件")
            except Exception as e:
                print(f"加载现有数据失败: {e}")
        else:
            print(f"数据文件 {filename} 不存在，将创建新文件")
        return []
    
    def save_data(self, data: List[Dict], filename: str):
        """保存数据到JSON文件"""
        try:
            # 确保目录存在
            os.makedirs(os.path.dirname(filename) if os.path.dirname(filename) else '.', exist_ok=True)
            
            with open(filename, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            print(f"成功保存 {len(data)} 条新闻到 {filename}")
        except Exception as e:
            print(f"保存数据失败: {e}")
    
    def crawl_deep(self, filename: str = "ocean_news.json"):
        """深度爬取新闻"""
        print("开始深度爬取中国海洋网站新闻...")
        
        # 加载已有数据
        existing_data = self.load_existing_data(filename)
        existing_links = {item['link'] for item in existing_data}
        print(f"已存在 {len(existing_data)} 条新闻")
        
        # 获取所有新闻链接（使用多种策略）
        all_news_links = self.get_all_news_links()
        
        if not all_news_links:
            print("没有找到任何新闻链接")
            return
        
        # 过滤已存在的链接
        new_links = [link for link in all_news_links if link not in existing_links]
        print(f"需要爬取 {len(new_links)} 条新新闻")
        
        if not new_links:
            print("没有发现新的新闻链接")
            return
        
        # 爬取新闻详情
        new_news = []
        for i, link in enumerate(new_links):
            print(f"\n正在爬取 ({i+1}/{len(new_links)}): {link}")
            news_item = self.parse_news_detail(link)
            if news_item:
                new_news.append(news_item)
                print(f"✓ 成功: {news_item['title'][:50]}...")
            else:
                print(f"✗ 失败: {link}")
            
            # 延时，避免请求过快
            time.sleep(1)
            
            # 每10条保存一次，防止数据丢失
            if (i + 1) % 10 == 0:
                temp_data = existing_data + new_news
                self.save_data(temp_data, f"temp_{filename}")
                print(f"已保存临时数据，当前进度: {i+1}/{len(new_links)}")
        
        # 合并数据
        all_news = existing_data + new_news
        
        # 保存最终数据
        self.save_data(all_news, filename)
        
        print(f"\n爬取完成！新增 {len(new_news)} 条新闻，总计 {len(all_news)} 条新闻")

def main():
    # 创建爬虫实例
    spider = AdvancedOceanNewsSpider(debug_mode=True)
    
    # 执行深度爬取
    spider.crawl_deep("ocean_news.json")

if __name__ == "__main__":
    main()