import subprocess
import json
import time
import os
import re
from datetime import datetime
from urllib.parse import urljoin, urlparse
from bs4 import BeautifulSoup

class FixedEworldshipSpider:
    def __init__(self, json_file="ocean_news.json"):
        self.json_file = json_file
        
        # 加载已爬取的数据
        self.existing_links = set()
        self.load_existing_data()
    
    def load_existing_data(self):
        """加载已存在的新闻数据"""
        if os.path.exists(self.json_file):
            try:
                with open(self.json_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    for item in data:
                        self.existing_links.add(item['link'])
                print(f"已加载 {len(self.existing_links)} 条现有新闻链接")
            except Exception as e:
                print(f"加载现有数据失败: {e}")
    
    def save_data(self, news_list):
        """保存新闻数据到JSON文件"""
        existing_data = []
        if os.path.exists(self.json_file):
            try:
                with open(self.json_file, 'r', encoding='utf-8') as f:
                    existing_data = json.load(f)
            except:
                existing_data = []
        
        all_links = {item['link'] for item in existing_data}
        new_items = []
        
        for news in news_list:
            if news['link'] not in all_links:
                existing_data.append(news)
                all_links.add(news['link'])
                new_items.append(news)
        
        with open(self.json_file, 'w', encoding='utf-8') as f:
            json.dump(existing_data, f, ensure_ascii=False, indent=2)
        
        print(f"新增 {len(new_items)} 条新闻，总计 {len(existing_data)} 条新闻")
        return new_items
    
    def get_page_content_curl(self, url):
        """使用curl命令获取页面内容，修复编码问题"""
        try:
            # 构建curl命令，指定输出为二进制
            cmd = [
                'curl', 
                '-L',  # 跟随重定向
                '-s',  # 静默模式
                '--max-time', '60',  # 超时时间
                '--connect-timeout', '30',  # 添加连接超时
                '--retry', '3',  # 重试次数
                '--retry-delay', '2',  # 重试延迟2秒
                '--user-agent', 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
                url
            ]
            
            # 执行curl命令，捕获二进制输出
            result = subprocess.run(cmd, capture_output=True, timeout=75)
            
            if result.returncode == 0:
                # 尝试多种编码方式
                encodings = ['utf-8', 'gbk', 'gb2312', 'iso-8859-1']
                for encoding in encodings:
                    try:
                        content = result.stdout.decode(encoding)
                        return content
                    except UnicodeDecodeError:
                        continue
                
                # 如果所有编码都失败，使用errors='replace'
                return result.stdout.decode('utf-8', errors='replace')
            else:
                print(f"curl命令失败，返回码: {result.returncode}")
                return None
                
        except subprocess.TimeoutExpired:
            print(f"curl命令超时: {url}")
            return None
        except Exception as e:
            print(f"curl命令异常: {e}")
            return None
    
    def get_page_content(self, url):
        """获取页面内容"""
        print(f"尝试获取: {url}")
        
        # 使用curl
        content = self.get_page_content_curl(url)
        if content and len(content) > 100:  # 确保有足够的内容
            return content
        
        print(f"获取失败: {url}")
        return None
    
    def get_news_detail(self, url):
        """获取新闻详情页的完整内容"""
        try:
            html_content = self.get_page_content(url)
            if not html_content:
                print(f"详情页 {url} 请求失败")
                return "", ""
            
            # 更严格的RSS页面检测
            if self.is_rss_page(html_content):
                print(f"检测到RSS页面: {url}")
                return "", ""
            
            soup = BeautifulSoup(html_content, 'html.parser')
            
            # 检查页面是否包含新闻内容
            if not self.is_news_page(soup):
                print(f"页面不是新闻页面: {url}")
                return "", ""
            
            # 查找新闻正文
            content = self.extract_news_content(soup)
            
            # 查找时间信息
            time_str = self.extract_news_time(soup)
            
            if content and len(content) > 50:
                return content, time_str
            else:
                print(f"无法找到新闻正文内容: {url}")
                return "", ""
                
        except Exception as e:
            print(f"获取新闻详情失败 {url}: {e}")
            return "", ""
    
    def extract_news_time(self, soup):
        """从新闻详情页提取时间"""
        try:
            # 查找时间信息
            time_elem = soup.find('span', class_='ss01')
            if time_elem:
                time_str = time_elem.get_text(strip=True)
                # 标准化时间格式
                return self.normalize_time(time_str)
            return ""
        except Exception as e:
            print(f"提取时间失败: {e}")
            return ""
    
    def is_rss_page(self, html_content):
        """更严格的RSS页面检测"""
        # 检查明显的RSS特征
        rss_indicators = [
            re.search(r'<rss\s', html_content, re.IGNORECASE),
            re.search(r'<feed\s', html_content, re.IGNORECASE),
            re.search(r'<rdf:RDF', html_content, re.IGNORECASE),
            re.search(r'application/rss\+xml', html_content, re.IGNORECASE),
            re.search(r'application/atom\+xml', html_content, re.IGNORECASE),
        ]
        
        # 如果包含多个RSS特征，则认为是RSS页面
        rss_count = sum(1 for indicator in rss_indicators if indicator)
        return rss_count >= 2
    
    def is_news_page(self, soup):
        """检查页面是否是新闻页面"""
        # 检查是否有常见的新闻页面元素
        news_indicators = [
            soup.find('div', class_=re.compile(r'content|article|news|detail|main')),
            soup.find('div', id=re.compile(r'content|article|news|detail|main')),
            soup.find('article'),
            soup.find('div', class_='text'),
            soup.find('div', class_='body'),
        ]
        
        # 检查页面标题是否包含新闻相关词汇
        title = soup.find('title')
        if title:
            title_text = title.get_text().lower()
            news_keywords = ['新闻', '资讯', '报道', '消息', 'news']
            if any(keyword in title_text for keyword in news_keywords):
                return True
        
        return any(news_indicators)
    
    def extract_news_content(self, soup):
        """提取新闻正文内容 - 改进版，针对国际船舶网的特定结构"""
        # 更精确地定位新闻正文区域
        # 方法1：先找到nArticle，再找里面的content
        narticle_div = soup.find('div', id='nArticle')
        content_div = None
        
        if narticle_div:
            content_div = narticle_div.find('div', class_='content')
        
        # 方法2：如果上面没找到，尝试其他路径
        if not content_div:
            # 查找main区域内的content
            main_div = soup.find('div', class_='main')
            if main_div:
                # 在main区域内查找content
                content_div = main_div.find('div', class_='content')
        
        # 方法3：直接查找所有content div，然后选择包含段落最多的那个
        if not content_div:
            all_content_divs = soup.find_all('div', class_='content')
            
            # 选择包含段落最多的content div
            max_paragraphs = 0
            for div in all_content_divs:
                paragraphs = div.find_all('p')
                if len(paragraphs) > max_paragraphs:
                    max_paragraphs = len(paragraphs)
                    content_div = div
        
        if content_div:
            # 创建一个副本，避免修改原始soup
            content_div_copy = content_div.__copy__()
            
            # 移除不需要的元素 - 精确的清理
            unwanted_selectors = [
                'script', 'style', 'nav', 'header', 'footer', 'aside', 
                'iframe', 'form', 'button', 'input', 'select', 'textarea',
                '.share', '.bds_twx', '.bdsharebuttonbox',  # 分享按钮
                '.content_label_list',  # 标签列表
                '#pages',  # 分页
                '.keywords_top',  # 关键词
                '.blank20',  # 空白
                '.shop_guide',  # 购物指南
                '#tabbox',  # 标签盒
                '.footer',  # 页脚
                '.header-new',  # 头部
                '.nav-category',  # 导航
                '.searcher',  # 搜索
                '.body-top',  # 顶部
                '.login',  # 登录
                '#announ',  # 公告
                '.rss',  # RSS链接
                '.pinglun',  # 评论
                '#comment_iframe',  # 评论iframe
                '.bk3', '.bk10',  # 空白
                '.crumbs',  # 面包屑
                '#artical_sth',  # 文章信息
                '.header-ad',  # 头部广告
                '.col-auto',  # 侧边栏
                '.tupian',  # 图片
                '.FocusPic',  # 焦点图
                '.tabmenu',  # 标签菜单
                '.contentR250',  # 右侧内容
                '.list-item',  # 相关新闻列表
                '.swiper-container',  # 轮播图
            ]
            
            for selector in unwanted_selectors:
                for element in content_div_copy.select(selector):
                    element.decompose()
            
            # 移除所有属性为空的span和div
            for element in content_div_copy.find_all(['span', 'div']):
                if not element.get_text(strip=True) and not element.find_all():
                    element.decompose()
            
            # 提取所有段落文本
            paragraphs = []
            for p in content_div_copy.find_all('p'):
                text = p.get_text(strip=True)
                if text and len(text) > 5:  # 只保留有内容的段落
                    paragraphs.append(text)
            
            # 如果没有找到段落，尝试直接提取文本
            if not paragraphs:
                text = content_div_copy.get_text(separator='\n', strip=True)
                # 分割成段落
                paragraphs = [p.strip() for p in text.split('\n') if p.strip() and len(p.strip()) > 10]
            
            # 过滤掉太短的段落和无关内容
            filtered_paragraphs = []
            for p in paragraphs:
                # 跳过明显不是正文的内容
                if any(keyword in p for keyword in ['rss', 'RSS', '分享', '扫一扫', '二维码', '编辑：', '来源：', '标签：', '我有话要说']):
                    continue
                if len(p) > 20:  # 只保留足够长的段落
                    filtered_paragraphs.append(p)
            
            content = '\n\n'.join(filtered_paragraphs)
            
            if content:
                return content
            else:
                return ""
        else:
            return ""
    
    def parse_type1_page(self, url):
        """解析第一种页面结构（listview页面）- 持续翻页直到遇到错误"""
        news_list = []
        
        try:
            page = 1
            max_pages = 100  # 设置一个较大的最大页数作为安全限制
            consecutive_empty_pages = 0  # 连续空页计数器
            
            while page <= max_pages and consecutive_empty_pages < 3:  # 连续3页为空则停止
                if page == 1:
                    page_url = url
                else:
                    # 固定翻页格式：&page=页码
                    page_url = f"{url}&page={page}"
                
                print(f"正在爬取: {page_url}")
                
                html_content = self.get_page_content(page_url)
                if not html_content:
                    print(f"页面 {page_url} 请求失败，停止翻页")
                    break
                
                soup = BeautifulSoup(html_content, 'html.parser')
                
                # 检查是否是列表页面
                news_items = soup.find_all('div', class_='list-item')
                if not news_items:
                    print(f"第 {page} 页没有找到新闻内容")
                    consecutive_empty_pages += 1
                    if consecutive_empty_pages >= 3:
                        print("连续3页没有找到新闻内容，停止翻页")
                        break
                    page += 1
                    time.sleep(1)
                    continue
                
                # 重置连续空页计数器
                consecutive_empty_pages = 0
                
                # 解析新闻项
                page_news_count = 0
                for item in news_items:
                    try:
                        news = self.parse_type1_news_item(item)
                        if news and news['link'] not in self.existing_links:
                            print(f"获取新闻详情: {news['title']}")
                            full_content, detail_time = self.get_news_detail(news['link'])
                            if full_content:
                                # 使用详情页的时间，如果没有则使用列表页的时间
                                if detail_time:
                                    news['time'] = detail_time
                                news['content'] = full_content
                                news_list.append(news)
                                page_news_count += 1
                            time.sleep(1)  # 详情页请求间隔
                    except Exception as e:
                        print(f"解析新闻项失败: {e}")
                        continue
                
                print(f"第 {page} 页解析到 {len(news_items)} 个新闻项，新增 {page_news_count} 条新闻")
                
                # 检查是否有下一页 - 使用固定的翻页格式
                # 对于第一类结构，我们使用固定的翻页格式，直到遇到错误或没有内容
                page += 1
                time.sleep(1)  # 防止请求过快
                
        except Exception as e:
            print(f"解析页面 {url} 失败: {e}")
        
        return news_list
    
    def parse_type1_news_item(self, item):
        """解析第一种页面结构的新闻项"""
        news = {}
        
        title_tag = item.find('h2').find('a') if item.find('h2') else item.find('a')
        if title_tag and title_tag.get('href'):
            # 1. 标题
            news['title'] = title_tag.get_text(strip=True)
            
            # 2. 时间
            time_tag = item.find('span', class_='time')
            if time_tag:
                time_str = time_tag.get_text(strip=True)
                news['time'] = self.normalize_time(time_str)
            else:
                news['time'] = ""
            
            # 3. 来源
            news['resource'] = "国际船舶网"
            
            # 4. 内容（初始为空，后面从详情页获取）
            news['content'] = ""
            
            # 5. 链接
            href = title_tag['href']
            if href.startswith('http'):
                news['link'] = href
            else:
                news['link'] = urljoin('https://www.eworldship.com', href)
        else:
            return None
        
        return news
    
    def parse_type2_page(self, url):
        """解析第二种页面结构（频道页面）- 不需要翻页"""
        news_list = []
        
        try:
            print(f"正在爬取第二种结构页面: {url}")
            html_content = self.get_page_content(url)
            if not html_content:
                print(f"页面 {url} 请求失败")
                return news_list
            
            soup = BeautifulSoup(html_content, 'html.parser')
            
            # 解析频道头条
            headlines = self.parse_headlines(soup)
            for news in headlines:
                if news and news['link'] not in self.existing_links:
                    print(f"获取新闻详情: {news['title']}")
                    full_content, detail_time = self.get_news_detail(news['link'])
                    if full_content:
                        # 使用详情页的时间
                        if detail_time:
                            news['time'] = detail_time
                        news['content'] = full_content
                        news_list.append(news)
                    time.sleep(1)  # 详情页请求间隔
            
            # 解析热点排行
            hot_news = self.parse_hot_news(soup)
            for news in hot_news:
                if news and news['link'] not in self.existing_links:
                    print(f"获取新闻详情: {news['title']}")
                    full_content, detail_time = self.get_news_detail(news['link'])
                    if full_content:
                        # 使用详情页的时间
                        if detail_time:
                            news['time'] = detail_time
                        news['content'] = full_content
                        news_list.append(news)
                    time.sleep(1)  # 详情页请求间隔
            
            # 解析频道最新
            latest_news = self.parse_latest_news(soup)
            for news in latest_news:
                if news and news['link'] not in self.existing_links:
                    print(f"获取新闻详情: {news['title']}")
                    full_content, detail_time = self.get_news_detail(news['link'])
                    if full_content:
                        # 使用详情页的时间
                        if detail_time:
                            news['time'] = detail_time
                        news['content'] = full_content
                        news_list.append(news)
                    time.sleep(1)  # 详情页请求间隔
            
            print(f"从第二种结构页面解析到: {len(news_list)} 条新闻")
            
        except Exception as e:
            print(f"解析第二种结构页面 {url} 失败: {e}")
        
        return news_list
    
    def parse_headlines(self, soup):
        """解析频道头条"""
        headlines = []
        try:
            # 查找频道头条区域
            headline_section = soup.find('div', id='layout-news')
            if headline_section:
                news_items = headline_section.find_all('li', class_='hx')
                for item in news_items:
                    news = self.parse_type2_news_item(item)
                    if news:
                        headlines.append(news)
        except Exception as e:
            print(f"解析频道头条失败: {e}")
        return headlines
    
    def parse_hot_news(self, soup):
        """解析热点排行"""
        hot_news = []
        try:
            # 查找热点排行区域
            hot_section = soup.find('div', id='layout-v')
            if hot_section:
                news_items = hot_section.find_all('li')
                for item in news_items:
                    news = self.parse_type2_news_item(item)
                    if news:
                        hot_news.append(news)
        except Exception as e:
            print(f"解析热点排行失败: {e}")
        return hot_news
    
    def parse_latest_news(self, soup):
        """解析频道最新"""
        latest_news = []
        try:
            # 查找频道最新区域
            latest_section = soup.find('div', id='layout-recommend')
            if latest_section:
                news_items = latest_section.find_all('li')
                for item in news_items:
                    news = self.parse_type2_news_item(item)
                    if news:
                        latest_news.append(news)
        except Exception as e:
            print(f"解析频道最新失败: {e}")
        return latest_news
    
    def parse_type2_news_item(self, item):
        """解析第二种页面结构的新闻项"""
        news = {}
        
        # 提取标题和链接
        link_tag = item.find('a')
        if link_tag and link_tag.get('href'):
            # 1. 标题
            news['title'] = link_tag.get_text(strip=True)
            
            # 2. 时间（第二种结构通常没有直接显示时间，设为空）
            news['time'] = ""
            
            # 3. 来源
            news['resource'] = "国际船舶网"
            
            # 4. 内容（初始为空，后面从详情页获取）
            news['content'] = ""
            
            # 5. 链接
            href = link_tag['href']
            if href.startswith('http'):
                news['link'] = href
            else:
                news['link'] = urljoin('https://www.eworldship.com', href)
        else:
            return None
        
        return news
    
    def normalize_time(self, time_str):
        """标准化时间格式为: YYYY-MM-DD HH:MM:SS"""
        try:
            # 处理各种时间格式
            if '年' in time_str and '月' in time_str and '日' in time_str:
                # 处理中文日期格式：2025年10月16日 20:57:24
                time_str = re.sub(r'(\d{4})年(\d{1,2})月(\d{1,2})日', r'\1-\2-\3', time_str)
            
            # 提取日期时间部分
            time_patterns = [
                r'(\d{4}-\d{1,2}-\d{1,2}\s+\d{1,2}:\d{1,2}:\d{1,2})',
                r'(\d{4}-\d{1,2}-\d{1,2})',
            ]
            
            for pattern in time_patterns:
                match = re.search(pattern, time_str)
                if match:
                    time_str = match.group(1)
                    break
            
            # 确保格式正确
            if re.match(r'\d{4}-\d{1,2}-\d{1,2}\s+\d{1,2}:\d{1,2}:\d{1,2}', time_str):
                # 已经是目标格式
                pass
            elif re.match(r'\d{4}-\d{1,2}-\d{1,2}', time_str):
                # 只有日期，没有时间，添加默认时间
                time_str += " 00:00:00"
            else:
                # 无法识别的格式，返回空字符串
                return ""
            
            # 统一格式为 YYYY-MM-DD HH:MM:SS
            dt = datetime.strptime(time_str, '%Y-%m-%d %H:%M:%S')
            return dt.strftime('%Y-%m-%d %H:%M:%S')
        except:
            # 如果解析失败，返回空字符串
            return ""
    
    def test_connection(self):
        """测试连接"""
        test_urls = [
            "https://www.eworldship.com/app/news/listview?id=818",
            "https://www.eworldship.com/shipdesign"
        ]
        
        for url in test_urls:
            print(f"测试连接: {url}")
            html_content = self.get_page_content(url)
            if html_content:
                print(f"连接成功! 页面大小: {len(html_content)} 字节")
                soup = BeautifulSoup(html_content, 'html.parser')
                title = soup.find('title')
                if title:
                    print(f"页面标题: {title.get_text()}")
                return True
            else:
                print("连接失败!")
        
        return False
    
    def crawl_urls(self, urls):
        """爬取所有URL"""
        all_news = []
        
        # 先测试连接
        if not self.test_connection():
            print("连接测试失败，无法继续爬取")
            return all_news
        
        # 爬取所有URL
        for i, url in enumerate(urls):
            print(f"\n开始爬取 ({i+1}/{len(urls)}): {url}")
            
            if 'listview?id=' in url:
                news = self.parse_type1_page(url)
            else:
                news = self.parse_type2_page(url)
            
            all_news.extend(news)
            print(f"从 {url} 获取到 {len(news)} 条新新闻")
            
            time.sleep(2)  # 请求间隔
        
        new_items = self.save_data(all_news)
        return new_items

def main():
    # 要爬取的URL列表
    urls = [
        # 第一种结构（listview页面）
        "https://www.eworldship.com/app/news/listview?id=818",
        "https://www.eworldship.com/app/news/listview?id=819",
        "https://www.eworldship.com/app/news/listview?id=787",
        "https://www.eworldship.com/app/news/listview?id=781",
        "https://www.eworldship.com/app/news/listview?id=780",
        "https://www.eworldship.com/app/news/listview?id=788",
        "https://www.eworldship.com/app/news/listview?id=786",
        "https://www.eworldship.com/app/news/listview?id=789",
        "https://www.eworldship.com/app/news/listview?id=847",
        "https://www.eworldship.com/app/news/listview?id=802",
        "https://www.eworldship.com/app/news/listview?id=800",
        "https://www.eworldship.com/app/news/listview?id=804",
        "https://www.eworldship.com/app/news/listview?id=807",
        "https://www.eworldship.com/app/news/listview?id=808",
        "https://www.eworldship.com/app/news/listview?id=809",
        "https://www.eworldship.com/app/news/listview?id=2516",
        "https://www.eworldship.com/app/news/listview?id=2517",
        "https://www.eworldship.com/app/news/listview?id=810",
        "https://www.eworldship.com/app/news/listview?id=797",
        "https://www.eworldship.com/app/news/listview?id=796",
        "https://www.eworldship.com/app/news/listview?id=798",
        "https://www.eworldship.com/app/news/listview?id=820",
        "https://www.eworldship.com/app/news/listview?id=813",
        "https://www.eworldship.com/app/news/listview?id=815",
        "https://www.eworldship.com/app/news/listview?id=794",
        "https://www.eworldship.com/app/news/listview?id=2541",
        
        # 第二种结构（频道页面）
        "https://www.eworldship.com/shipdesign",
        "https://www.eworldship.com/shipbuilding",
        "https://www.eworldship.com/shiprepair",
        "https://www.eworldship.com/shipequipment",
        "https://www.eworldship.com/shipping",
        "https://www.eworldship.com/chartering",
        "https://www.eworldship.com/shipbreaking",
        "https://www.eworldship.com/shipsurvey",
        "https://www.eworldship.com/finance",
        "https://www.eworldship.com/yanjiu",
    ]
    
    spider = FixedEworldshipSpider("ocean_news.json")
    
    print("开始爬取国际船舶网新闻...")
    new_news = spider.crawl_urls(urls)
    
    print(f"\n爬取完成！新增 {len(new_news)} 条新闻")
    print(f"数据已保存到: {spider.json_file}")
    
    # 显示新增的新闻标题
    for i, news in enumerate(new_news, 1):
        print(f"{i}. {news['title'][:50]}... (时间: {news['time']})")

if __name__ == "__main__":
    main()