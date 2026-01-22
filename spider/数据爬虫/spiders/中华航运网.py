import requests
from bs4 import BeautifulSoup
import json
import re
from datetime import datetime
import time
import os
import logging

# 配置日志
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class ChineseShippingCrawler:
    def __init__(self):
        self.base_url = "https://www.chineseshipping.com.cn"
        self.output_file = "ocean_news.json"
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8',
            'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
        })
        
    def load_existing_data(self):
        """加载已存在的数据"""
        if os.path.exists(self.output_file):
            try:
                with open(self.output_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except Exception as e:
                logger.warning(f"读取现有数据失败: {e}")
        return []
    
    def save_data(self, data):
        """保存数据到JSON文件"""
        try:
            with open(self.output_file, 'w', encoding='utf-8') as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            logger.info(f"成功保存 {len(data)} 条数据到 {self.output_file}")
        except Exception as e:
            logger.error(f"保存数据失败: {e}")
    
    def parse_time(self, time_str):
        """解析时间格式"""
        if not time_str:
            return datetime.now().strftime('%Y-%m-%d %H:%M:%S')
            
        try:
            time_str = time_str.strip()
            
            # 处理中文日期格式
            time_str = time_str.replace('年', '-').replace('月', '-').replace('日', '')
            time_str = re.sub(r'[^\d\-:\s]', '', time_str)
            
            # 提取日期时间
            patterns = [
                r'(\d{4}-\d{1,2}-\d{1,2}\s+\d{1,2}:\d{1,2}:\d{1,2})',
                r'(\d{4}-\d{1,2}-\d{1,2}\s+\d{1,2}:\d{1,2})',
                r'(\d{4}-\d{1,2}-\d{1,2})',
            ]
            
            for pattern in patterns:
                match = re.search(pattern, time_str)
                if match:
                    time_str = match.group(1)
                    break
            
            # 解析时间
            if ':' in time_str:
                if time_str.count(':') == 2:
                    dt = datetime.strptime(time_str, '%Y-%m-%d %H:%M:%S')
                else:
                    dt = datetime.strptime(time_str, '%Y-%m-%d %H:%M')
                    return dt.strftime('%Y-%m-%d %H:%M:00')
            else:
                dt = datetime.strptime(time_str, '%Y-%m-%d')
                return dt.strftime('%Y-%m-%d 00:00:00')
                
            return dt.strftime('%Y-%m-%d %H:%M:%S')
            
        except Exception as e:
            logger.warning(f"时间解析失败: {time_str}, 使用当前时间")
            return datetime.now().strftime('%Y-%m-%d %H:%M:%S')
    
    def get_full_url(self, url):
        """将相对URL转换为完整URL"""
        if url.startswith('http'):
            return url
        elif url.startswith('/'):
            return self.base_url + url
        else:
            return self.base_url + '/' + url
    
    def analyze_website_structure(self):
        """详细分析网站结构"""
        logger.info("正在详细分析网站结构...")
        
        try:
            response = self.session.get(self.base_url, timeout=10)
            response.encoding = 'utf-8'
            
            if response.status_code != 200:
                logger.error(f"网站访问失败: {response.status_code}")
                return []
            
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # 1. 查找所有链接并分类
            all_links = soup.find_all('a', href=True)
            logger.info(f"首页共有 {len(all_links)} 个链接")
            
            # 2. 查找可能的新闻区域
            news_areas = []
            
            # 查找包含"新闻"、"资讯"等关键词的区域
            news_keywords = ['新闻', '资讯', '动态', '报道', '要闻']
            for keyword in news_keywords:
                elements = soup.find_all(text=re.compile(keyword))
                for elem in elements:
                    parent = elem.parent
                    if parent.name == 'a':
                        news_areas.append(parent)
                    else:
                        # 查找父元素中的链接
                        links = parent.find_all('a', href=True)
                        news_areas.extend(links)
            
            # 去重
            news_areas = list(set(news_areas))
            logger.info(f"找到 {len(news_areas)} 个可能的新闻区域")
            
            # 3. 提取这些区域的链接
            news_links = []
            for area in news_areas:
                href = area.get('href')
                text = area.get_text().strip()
                
                if href and not any(exclude in href for exclude in ['javascript:', '#', 'mailto:']):
                    full_url = self.get_full_url(href)
                    news_links.append((full_url, text))
            
            # 4. 查找常见的新闻列表结构
            list_selectors = [
                '.news-list', '.article-list', '.list-news', 
                '.news-item', '.article-item', '.list-item'
            ]
            
            for selector in list_selectors:
                lists = soup.select(selector)
                for list_elem in lists:
                    links = list_elem.find_all('a', href=True)
                    for link in links:
                        href = link.get('href')
                        text = link.get_text().strip()
                        if href and len(text) > 10:
                            full_url = self.get_full_url(href)
                            news_links.append((full_url, text))
            
            # 去重
            unique_links = list(set(news_links))
            logger.info(f"总共找到 {len(unique_links)} 个可能的新闻链接")
            
            # 输出前10个链接作为示例
            for i, (url, text) in enumerate(unique_links[:10]):
                logger.info(f"示例链接 {i+1}: {text[:30]}... -> {url}")
            
            return unique_links
            
        except Exception as e:
            logger.error(f"分析网站结构失败: {e}")
            return []
    
    def test_news_pages(self, potential_links):
        """测试可能的新闻页面"""
        logger.info("正在测试可能的新闻页面...")
        
        real_news = []
        
        for url, title in potential_links[:10000]:  # 只测试前20个，避免过多请求
            try:
                logger.info(f"测试页面: {url}")
                response = self.session.get(url, timeout=10)
                response.encoding = 'utf-8'
                
                if response.status_code != 200:
                    continue
                
                soup = BeautifulSoup(response.text, 'html.parser')
                
                # 检查页面是否有新闻特征
                if self.is_news_page(soup, url):
                    news_item = self.extract_news_content(soup, url, title)
                    if news_item:
                        real_news.append(news_item)
                        logger.info(f"找到新闻: {news_item['title'][:50]}...")
                
                time.sleep(1)  # 请求间隔
                
            except Exception as e:
                logger.error(f"测试页面失败 {url}: {e}")
        
        return real_news
    
    def is_news_page(self, soup, url):
        """判断页面是否是新闻页面"""
        # 1. 检查标题
        title = soup.find('title')
        if title and any(keyword in title.get_text() for keyword in ['新闻', '资讯', '报道']):
            return True
        
        # 2. 检查是否有发布时间
        time_elements = soup.find_all(text=re.compile(r'\d{4}[-年]\d{1,2}[-月]\d{1,2}'))
        if time_elements:
            return True
        
        # 3. 检查是否有新闻内容特征
        content_indicators = ['本报讯', '电', '报道', '记者', '通讯员', '据悉']
        page_text = soup.get_text()
        if any(indicator in page_text for indicator in content_indicators):
            return True
        
        # 4. 检查URL模式
        if any(pattern in url for pattern in ['/news/', '/article/', '/content/']):
            return True
        
        return False
    
    def extract_news_content(self, soup, url, expected_title=None):
        """提取新闻内容"""
        try:
            # 提取标题
            title = ""
            title_selectors = ['h1', '.title', '.news-title', '.article-title']
            for selector in title_selectors:
                title_elem = soup.select_one(selector)
                if title_elem:
                    title = title_elem.get_text().strip()
                    if title:
                        break
            
            if not title and expected_title:
                title = expected_title
            
            if not title:
                title_elem = soup.find('title')
                if title_elem:
                    title = title_elem.get_text().strip()
            
            # 提取时间
            news_time = ""
            time_patterns = [
                r'\d{4}[-年]\d{1,2}[-月]\d{1,2}[日]?\s*\d{1,2}[:：]\d{1,2}',
                r'\d{4}[-年]\d{1,2}[-月]\d{1,2}'
            ]
            
            page_text = soup.get_text()
            for pattern in time_patterns:
                match = re.search(pattern, page_text)
                if match:
                    news_time = self.parse_time(match.group())
                    break
            
            # 提取内容
            content = ""
            content_selectors = [
                '.content', '.article-content', '.news-content', 
                '.text-content', '.main-content', 'article'
            ]
            
            for selector in content_selectors:
                content_elem = soup.select_one(selector)
                if content_elem:
                    # 清理不需要的元素
                    for elem in content_elem(['script', 'style', 'iframe', 'nav', 'footer', 'header']):
                        elem.decompose()
                    
                    content = content_elem.get_text().strip()
                    if content:
                        break
            
            # 如果没找到特定选择器，尝试获取主要文本内容
            if not content:
                # 尝试获取body的主要内容
                body = soup.find('body')
                if body:
                    # 移除导航、页脚等
                    for elem in body(['nav', 'footer', 'header', 'aside', 'script', 'style']):
                        elem.decompose()
                    
                    # 获取段落文本
                    paragraphs = body.find_all('p')
                    if paragraphs:
                        content = '\n'.join([p.get_text().strip() for p in paragraphs if len(p.get_text().strip()) > 20])
                    else:
                        content = body.get_text().strip()
            
            # 清理内容
            if content:
                content = re.sub(r'\s+', ' ', content)
                # 移除开头和结尾的无关文本
                content = re.sub(r'^(首页|网站首页|新闻中心)\s*', '', content)
            
            # 验证是否是真正的新闻
            if not title or not content or len(content) < 100:
                return None
            
            return {
                "title": title,
                "time": news_time,
                "resource": "中华航运网",
                "content": content[:2000],  # 限制长度
                "link": url
            }
            
        except Exception as e:
            logger.error(f"提取新闻内容失败 {url}: {e}")
            return None
    
    def crawl_alternative_sources(self):
        """如果主站没有新闻，尝试其他航运新闻源"""
        alternative_sources = [
            {
                "name": "中国水运报",
                "url": "http://www.zgsyb.com/",
                "base_url": "http://www.zgsyb.com"
            },
            {
                "name": "航运界", 
                "url": "http://www.ship.sh/",
                "base_url": "http://www.ship.sh"
            },
            {
                "name": "国际船舶网",
                "url": "https://www.eworldship.com/",
                "base_url": "https://www.eworldship.com"
            }
        ]
        
        all_news = []
        
        for source in alternative_sources:
            try:
                logger.info(f"尝试替代新闻源: {source['name']}")
                response = self.session.get(source['url'], timeout=10)
                response.encoding = 'utf-8'
                
                if response.status_code != 200:
                    continue
                
                soup = BeautifulSoup(response.text, 'html.parser')
                
                # 查找新闻链接
                links = soup.find_all('a', href=True)
                news_links = []
                
                for link in links:
                    href = link.get('href')
                    text = link.get_text().strip()
                    
                    if (len(text) > 15 and len(text) < 100 and
                        not any(exclude in text for exclude in ['首页', '关于', '联系我们'])):
                        
                        full_url = href if href.startswith('http') else source['base_url'] + href
                        news_links.append((full_url, text))
                
                # 测试前几个链接
                for url, title in news_links[:10000]:
                    try:
                        news_response = self.session.get(url, timeout=10)
                        news_response.encoding = 'utf-8'
                        
                        if news_response.status_code == 200:
                            news_soup = BeautifulSoup(news_response.text, 'html.parser')
                            news_item = self.extract_news_content(news_soup, url, title)
                            if news_item:
                                all_news.append(news_item)
                                logger.info(f"从 {source['name']} 找到新闻: {news_item['title'][:50]}...")
                        
                        time.sleep(1)
                        
                    except Exception as e:
                        logger.error(f"获取新闻详情失败 {url}: {e}")
                
            except Exception as e:
                logger.error(f"访问替代源失败 {source['name']}: {e}")
        
        return all_news
    
    def crawl(self):
        """执行爬虫"""
        logger.info("开始爬取航运新闻...")
        
        # 加载现有数据
        existing_data = self.load_existing_data()
        existing_links = {item["link"] for item in existing_data}
        logger.info(f"现有数据量: {len(existing_data)}")
        
        all_news = existing_data.copy()
        new_count = 0
        
        try:
            # 策略1: 分析网站结构并测试可能的新闻页面
            logger.info("策略1: 分析中国水运网结构...")
            potential_links = self.analyze_website_structure()
            
            if potential_links:
                logger.info("策略2: 测试可能的新闻页面...")
                new_news = self.test_news_pages(potential_links)
                
                for news in new_news:
                    if news["link"] not in existing_links:
                        all_news.append(news)
                        new_count += 1
            
            # 如果主站没有找到新闻，尝试替代源
            if new_count == 0:
                logger.info("主站未找到新闻，尝试替代新闻源...")
                alternative_news = self.crawl_alternative_sources()
                
                for news in alternative_news:
                    if news["link"] not in existing_links:
                        all_news.append(news)
                        new_count += 1
            
            # 按时间排序
            all_news.sort(key=lambda x: x.get('time', ''), reverse=True)
            
            # 保存数据
            self.save_data(all_news)
            logger.info(f"爬取完成! 新增 {new_count} 条新闻，总计 {len(all_news)} 条")
            
            # 诊断信息
            if new_count == 0:
                logger.warning("未能找到新的新闻内容")
                logger.warning("可能的原因:")
                logger.warning("1. 网站结构与我们预期不同")
                logger.warning("2. 新闻内容可能通过JavaScript动态加载")
                logger.warning("3. 网站可能需要登录或特定权限")
                logger.warning("4. 网站可能没有独立的新闻详情页")
                
        except Exception as e:
            logger.error(f"爬取过程发生错误: {e}")
            self.save_data(all_news)

def main():
    """主函数"""
    crawler = ChineseShippingCrawler()
    crawler.crawl()

if __name__ == "__main__":
    main()