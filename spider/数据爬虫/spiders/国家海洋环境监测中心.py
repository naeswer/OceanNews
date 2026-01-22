import requests
import json
import re
from bs4 import BeautifulSoup
import datetime
import os
import time
import logging

# 设置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    handlers=[
        logging.FileHandler('marine_crawler.log', encoding='utf-8'),
        logging.StreamHandler()
    ]
)
logger = logging.getLogger(__name__)

class TargetedMarineCrawler:
    def __init__(self):
        self.session = requests.Session()
        self.setup_session()
        self.output_file = "ocean_news.json"
        
        # 目标栏目URL
        self.target_sections = [
            "https://www.nmemc.org.cn/hjzl/hsycszzb/",  # 环境质量 - 海水养殖水质周报
            "https://www.nmemc.org.cn/ztzl/ssw/",       # 专题专栏 - 实时温
            "https://www.nmemc.org.cn/ztzl/mlhwyxalzjhd/",  # 专题专栏 - 美丽海湾优秀案例征集活动
            "https://www.nmemc.org.cn/ztzl/hsyz/",      # 专题专栏 - 海水养殖
            "https://www.nmemc.org.cn/ztzl/zdhy/",      # 专题专栏 - 重点海域
            "https://www.nmemc.org.cn/szyw/",           # 时政要闻
            "https://www.nmemc.org.cn/hyyw/",           # 海洋要闻
            "https://www.nmemc.org.cn/gzdt/",           # 工作动态
            "https://www.nmemc.org.cn/tzgg/",           # 通知公告
        ]
        
    def setup_session(self):
        """设置会话"""
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8',
            'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
        }
        self.session.headers.update(headers)
        
    def fix_encoding(self, response):
        """修复编码问题"""
        # 尝试检测编码
        try:
            # 检查HTML中的meta标签
            soup = BeautifulSoup(response.content, 'html.parser')
            meta_charset = soup.find('meta', attrs={'charset': True})
            if meta_charset:
                response.encoding = meta_charset['charset']
                return response
                
            meta_content = soup.find('meta', attrs={'http-equiv': re.compile('content-type', re.I)})
            if meta_content and 'charset=' in meta_content.get('content', ''):
                charset = re.search(r'charset=([^;]+)', meta_content['content'])
                if charset:
                    response.encoding = charset.group(1)
                    return response
        except:
            pass
            
        # 如果无法从meta获取，尝试常见编码
        for encoding in ['utf-8', 'gbk', 'gb2312']:
            try:
                response.content.decode(encoding)
                response.encoding = encoding
                break
            except:
                continue
                
        return response
    
    def extract_news_links_from_section(self, section_url):
        """从栏目页面提取新闻链接"""
        try:
            logger.info(f"提取栏目链接: {section_url}")
            response = self.session.get(section_url, timeout=30)
            response = self.fix_encoding(response)
            
            if response.status_code != 200:
                logger.warning(f"栏目页面访问失败: {section_url}, 状态码: {response.status_code}")
                return []
            
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # 多种可能的新闻列表选择器
            news_list_selectors = [
                '.news-list', '.article-list', '.list-content',
                '.list', '.content-list', '.news-item',
                '[class*="list"]', '[class*="news"]'
            ]
            
            news_links = []
            
            # 方法1: 通过列表容器提取
            for selector in news_list_selectors:
                list_containers = soup.select(selector)
                for container in list_containers:
                    links = container.find_all('a', href=True)
                    for link in links:
                        href = link.get('href')
                        if href and not href.startswith(('javascript:', 'mailto:', '#')):
                            full_url = self.build_full_url(href, section_url)
                            if full_url and self.is_likely_news_url(full_url):
                                title = link.get_text(strip=True)
                                if title and len(title) > 5:
                                    news_links.append({
                                        'url': full_url,
                                        'title': title,
                                        'section': section_url
                                    })
            
            # 方法2: 直接提取所有链接并过滤
            if not news_links:
                all_links = soup.find_all('a', href=True)
                for link in all_links:
                    href = link.get('href')
                    if href and not href.startswith(('javascript:', 'mailto:', '#')):
                        full_url = self.build_full_url(href, section_url)
                        if full_url and self.is_likely_news_url(full_url):
                            title = link.get_text(strip=True)
                            if title and len(title) > 5 and len(title) < 200:
                                news_links.append({
                                    'url': full_url,
                                    'title': title,
                                    'section': section_url
                                })
            
            # 去重
            unique_links = []
            seen_urls = set()
            for link in news_links:
                if link['url'] not in seen_urls:
                    unique_links.append(link)
                    seen_urls.add(link['url'])
            
            logger.info(f"从 {section_url} 提取到 {len(unique_links)} 个新闻链接")
            return unique_links
            
        except Exception as e:
            logger.error(f"提取栏目链接失败 {section_url}: {e}")
            return []
    
    def build_full_url(self, href, base_url):
        """构建完整URL"""
        if not href:
            return None
            
        if href.startswith('http'):
            return href
        elif href.startswith('//'):
            return 'https:' + href
        elif href.startswith('/'):
            return 'https://www.nmemc.org.cn' + href
        else:
            # 相对路径
            return base_url.rstrip('/') + '/' + href.lstrip('/')
    
    def is_likely_news_url(self, url):
        """判断是否是新闻URL"""
        # 排除非内容链接
        exclude_patterns = [
            r'\.(pdf|doc|docx|xls|xlsx|ppt|pptx|zip|rar|jpg|png|gif)$',
            r'javascript:', r'mailto:', r'^#$',
        ]
        
        for pattern in exclude_patterns:
            if re.search(pattern, url, re.IGNORECASE):
                return False
        
        # 包含新闻特征的URL
        news_patterns = [
            r'/\d+\.html$', r'/\d+\.shtml$', r'content/', r'article/',
            r'id=', r'newsid=', r'detail', r'view', r'show'
        ]
        
        for pattern in news_patterns:
            if re.search(pattern, url, re.IGNORECASE):
                return True
        
        return True  # 对于这些特定栏目，我们假设所有链接都是新闻链接
    
    def extract_news_content(self, url):
        """提取新闻内容"""
        try:
            logger.info(f"提取新闻内容: {url}")
            response = self.session.get(url, timeout=30)
            response = self.fix_encoding(response)
            
            if response.status_code != 200:
                logger.warning(f"新闻页面访问失败: {url}")
                return None
            
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # 提取标题
            title = self.extract_title(soup)
            
            # 提取时间
            publish_time = self.extract_publish_time(soup)
            
            # 提取内容
            content = self.extract_content(soup)
            
            # 如果标题或内容为空，可能是非新闻页面
            if not title and not content:
                logger.info(f"页面无内容: {url}")
                return None
            
            return {
                "title": title,
                "time": publish_time,
                "content": content[:10000] if content else "",  # 限制长度
                "link": url
            }
            
        except Exception as e:
            logger.error(f"提取新闻内容失败 {url}: {e}")
            return None
    
    def extract_title(self, soup):
        """提取标题"""
        title_selectors = [
            'h1', '.title', '.news-title', '.article-title', 
            '.content-title', '.detail-title', '.xx-title',
            '.tit', '.headline', 'title'
        ]
        
        for selector in title_selectors:
            try:
                element = soup.select_one(selector)
                if element:
                    title = element.get_text(strip=True)
                    if title and 5 < len(title) < 200:
                        return title
            except:
                continue
        return ""
    
    def extract_publish_time(self, soup):
        """提取发布时间"""
        time_selectors = [
            '.time', '.date', '.publish-time', '.news-time',
            '.article-time', '.info', '.datetime', '.sj',
            '.fbtime', '.post-time', '.pubtime', '.time-source'
        ]
        
        # 首先尝试从选择器提取
        for selector in time_selectors:
            try:
                element = soup.select_one(selector)
                if element:
                    time_text = element.get_text(strip=True)
                    if time_text and re.search(r'20[0-9]{2}', time_text):
                        return self.normalize_time(time_text)
            except:
                continue
        
        # 尝试从文本中查找时间模式
        all_text = soup.get_text()
        time_patterns = [
            r'20[0-9]{2}[-/年][01]?[0-9][-/月][0-3]?[0-9][日]?\s+[0-2]?[0-9]:[0-5]?[0-9]:[0-5]?[0-9]',
            r'20[0-9]{2}[-/年][01]?[0-9][-/月][0-3]?[0-9][日]?\s+[0-2]?[0-9]:[0-5]?[0-9]',
            r'20[0-9]{2}[-/年][01]?[0-9][-/月][0-3]?[0-9][日]?',
        ]
        
        for pattern in time_patterns:
            match = re.search(pattern, all_text)
            if match:
                return self.normalize_time(match.group())
        
        return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    def extract_content(self, soup):
        """提取内容"""
        content_selectors = [
            '.content', '.article-content', '.news-content',
            '.main-text', '.detail-content', '.text', '.xx-content',
            '.article', '.news-body', '.detail', '.con',
            '.main-content', '.content-main', '.TRS_Editor'
        ]
        
        for selector in content_selectors:
            try:
                element = soup.select_one(selector)
                if element:
                    # 清理不需要的元素
                    for tag in element(["script", "style", "nav", "header", "footer", "aside", "form"]):
                        tag.decompose()
                    
                    content = element.get_text(strip=True)
                    content = re.sub(r'\s+', ' ', content)
                    
                    if content and len(content) > 100:
                        return content
            except:
                continue
        
        # 如果没找到，尝试获取主要内容区域
        main_selectors = ['main', '#main', '.main', '#content', '.content']
        for selector in main_selectors:
            try:
                element = soup.select_one(selector)
                if element:
                    for tag in element(["script", "style", "nav", "header", "footer", "aside"]):
                        tag.decompose()
                    content = element.get_text(strip=True)
                    content = re.sub(r'\s+', ' ', content)
                    if content and len(content) > 100:
                        return content
            except:
                continue
        
        return ""
    
    def normalize_time(self, time_str):
        """标准化时间格式"""
        if not time_str:
            return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        
        try:
            # 清理时间字符串
            time_str = re.sub(r'[年月日]', '-', time_str.strip())
            time_str = re.sub(r'[时分秒]', ':', time_str)
            time_str = re.sub(r'[^\d\-: ]', '', time_str)
            time_str = re.sub(r' +', ' ', time_str)
            
            # 匹配时间模式
            patterns = [
                r'(\d{4})-(\d{1,2})-(\d{1,2})\s+(\d{1,2}):(\d{1,2}):(\d{1,2})',
                r'(\d{4})-(\d{1,2})-(\d{1,2})\s+(\d{1,2}):(\d{1,2})',
                r'(\d{4})-(\d{1,2})-(\d{1,2})',
                r'(\d{4})/(\d{1,2})/(\d{1,2})\s+(\d{1,2}):(\d{1,2}):(\d{1,2})',
                r'(\d{4})\.(\d{1,2})\.(\d{1,2})\s+(\d{1,2}):(\d{1,2}):(\d{1,2})',
            ]
            
            for pattern in patterns:
                match = re.search(pattern, time_str)
                if match:
                    groups = match.groups()
                    year = groups[0]
                    month = groups[1].zfill(2)
                    day = groups[2].zfill(2)
                    
                    hour = groups[3] if len(groups) > 3 else "00"
                    minute = groups[4] if len(groups) > 4 else "00"
                    second = groups[5] if len(groups) > 5 else "00"
                    
                    hour = hour.zfill(2) if hour else "00"
                    minute = minute.zfill(2) if minute else "00"
                    second = second.zfill(2) if second else "00"
                    
                    return f"{year}-{month}-{day} {hour}:{minute}:{second}"
            
            return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        except Exception as e:
            logger.warning(f"时间格式化失败: {time_str}, 错误: {e}")
            return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    def load_existing_data(self):
        """加载现有数据"""
        if os.path.exists(self.output_file):
            try:
                with open(self.output_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except Exception as e:
                logger.error(f"加载现有数据失败: {e}")
        return []
    
    def save_data(self, data):
        """保存数据"""
        try:
            with open(self.output_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            logger.info(f"成功保存 {len(data)} 条数据到 {self.output_file}")
        except Exception as e:
            logger.error(f"保存数据失败: {e}")
    
    def crawl_target_sections(self):
        """爬取目标栏目"""
        logger.info("开始爬取目标栏目...")
        
        # 加载现有数据
        existing_data = self.load_existing_data()
        existing_urls = {item['link'] for item in existing_data}
        logger.info(f"现有数据: {len(existing_data)} 条")
        
        all_news_links = []
        
        # 1. 从每个栏目提取新闻链接
        for section_url in self.target_sections:
            logger.info(f"处理栏目: {section_url}")
            news_links = self.extract_news_links_from_section(section_url)
            
            # 过滤已存在的链接
            new_links = [link for link in news_links if link['url'] not in existing_urls]
            all_news_links.extend(new_links)
            
            logger.info(f"栏目 {section_url} 新增 {len(new_links)} 个链接")
            time.sleep(1)  # 延迟避免请求过快
        
        logger.info(f"总共找到 {len(all_news_links)} 个新的新闻链接")
        
        # 2. 爬取新闻内容
        new_articles = []
        for i, link_info in enumerate(all_news_links):
            url = link_info['url']
            
            logger.info(f"爬取新闻 ({i+1}/{len(all_news_links)}): {link_info['title']}")
            article = self.extract_news_content(url)
            
            if article:
                new_articles.append(article)
                logger.info(f"✓ 成功提取: {article['title']}")
            else:
                logger.info(f"✗ 提取失败: {url}")
            
            time.sleep(1)  # 延迟避免请求过快
        
        # 3. 保存结果
        if new_articles:
            all_data = existing_data + new_articles
            self.save_data(all_data)
            logger.info(f"爬取完成! 新增 {len(new_articles)} 条新闻")
            
            # 显示新增新闻的标题
            for article in new_articles:
                logger.info(f"  新增: {article['title']}")
        else:
            logger.info("未找到新的新闻内容")

def main():
    crawler = TargetedMarineCrawler()
    crawler.crawl_target_sections()

if __name__ == "__main__":
    main()