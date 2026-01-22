import requests
from bs4 import BeautifulSoup
import json
import os
from datetime import datetime
import time
from urllib.parse import urljoin
import re

class NewsSpider:
    def __init__(self, base_url="http://www.nsoas.org.cn"):
        self.base_url = base_url
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
        })
        self.existing_links = set()
        self.news_data = []
        
    def load_existing_data(self, filename="ocean_news.json"):
        """加载已存在的新闻数据"""
        if os.path.exists(filename):
            try:
                with open(filename, 'r', encoding='utf-8') as f:
                    self.news_data = json.load(f)
                self.existing_links = {news['link'] for news in self.news_data}
                print(f"已加载 {len(self.news_data)} 条现有新闻数据")
            except Exception as e:
                print(f"加载现有数据失败: {e}")
                self.news_data = []
                self.existing_links = set()
    
    def save_data(self, filename="ocean_news.json"):
        """保存新闻数据到JSON文件"""
        with open(filename, 'w', encoding='utf-8') as f:
            json.dump(self.news_data, f, ensure_ascii=False, indent=2)
        print(f"数据已保存到 {filename}，共 {len(self.news_data)} 条记录")
    
    def parse_date(self, date_str):
        """将日期字符串转换为标准格式"""
        try:
            # 原始格式: 2025-09-30
            date_obj = datetime.strptime(date_str, '%Y-%m-%d')
            return date_obj.strftime('%Y-%m-%d 00:00:00')
        except:
            return date_str + ' 00:00:00'
    
    def get_page_count(self, url):
        """获取总页数"""
        try:
            response = self.session.get(url)
            response.encoding = 'utf-8'
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # 查找分页信息，例如: "第1页/共19页"
            page_info = soup.find('a', class_='pagesNum')
            if page_info:
                text = page_info.get_text().strip()
                match = re.search(r'共(\d+)页', text)
                if match:
                    return int(match.group(1))
            
            # 如果没有找到分页信息，尝试查找所有分页链接
            page_links = soup.find_all('a', href=re.compile(r'node_\d+_\d+\.html'))
            if page_links:
                max_page = 1
                for link in page_links:
                    href = link.get('href', '')
                    match = re.search(r'node_\d+_(\d+)\.html', href)
                    if match:
                        page_num = int(match.group(1))
                        max_page = max(max_page, page_num)
                return max_page
            
            return 1
        except Exception as e:
            print(f"获取页数失败 {url}: {e}")
            return 1
    
    def parse_news_list(self, html_content, base_page_url):
        """解析新闻列表页面"""
        soup = BeautifulSoup(html_content, 'html.parser')
        news_list = []
        
        # 查找新闻列表
        news_items = soup.find_all('li')
        for item in news_items:
            try:
                link_tag = item.find('a')
                if not link_tag:
                    continue
                    
                title = link_tag.get_text().strip()
                href = link_tag.get('href', '')
                
                # 构建完整链接
                if href.startswith('/'):
                    full_link = urljoin(self.base_url, href)
                else:
                    full_link = urljoin(base_page_url, href)
                
                # 查找日期
                date_span = item.find('span', class_='textRight')
                if date_span:
                    date_str = date_span.get_text().strip()
                else:
                    # 如果没有找到日期span，尝试从文本中提取
                    text_parts = item.get_text().strip().split()
                    if len(text_parts) >= 2:
                        date_str = text_parts[-1]
                    else:
                        date_str = datetime.now().strftime('%Y-%m-%d')
                
                # 如果链接已经存在，跳过
                if full_link in self.existing_links:
                    continue
                
                news_list.append({
                    'title': title,
                    'time': self.parse_date(date_str),
                    'resource': '国家卫星海洋应用中心',
                    'content': '',  # 稍后获取详细内容
                    'link': full_link
                })
                
            except Exception as e:
                print(f"解析新闻项失败: {e}")
                continue
        
        return news_list
    
    def get_news_content(self, news_url):
        """获取新闻详细内容"""
        try:
            response = self.session.get(news_url)
            response.encoding = 'utf-8'
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # 查找新闻内容区域
            content_div = soup.find('div', class_='realContext')
            if not content_div:
                content_div = soup.find('div', class_='xwbb')
            
            if content_div:
                # 移除不需要的标签
                for script in content_div.find_all('script'):
                    script.decompose()
                for style in content_div.find_all('style'):
                    style.decompose()
                
                content = content_div.get_text().strip()
                # 清理多余的空格和换行
                content = re.sub(r'\s+', ' ', content)
                return content
            else:
                return "内容获取失败"
                
        except Exception as e:
            print(f"获取新闻内容失败 {news_url}: {e}")
            return "内容获取失败"
    
    def crawl_page(self, page_url):
        """爬取单个页面"""
        try:
            print(f"正在爬取: {page_url}")
            response = self.session.get(page_url)
            response.encoding = 'utf-8'
            
            news_list = self.parse_news_list(response.text, page_url)
            print(f"从 {page_url} 找到 {len(news_list)} 条新新闻")
            
            # 获取每条新闻的详细内容
            for news in news_list:
                print(f"获取内容: {news['title']}")
                news['content'] = self.get_news_content(news['link'])
                time.sleep(1)  # 添加延迟，避免请求过快
            
            return news_list
            
        except Exception as e:
            print(f"爬取页面失败 {page_url}: {e}")
            return []
    
    def crawl_section(self, section_url):
        """爬取整个栏目（包括所有分页）"""
        all_news = []
        
        # 获取总页数
        total_pages = self.get_page_count(section_url)
        print(f"栏目 {section_url} 共有 {total_pages} 页")
        
        # 爬取每一页
        for page in range(1, total_pages + 1):
            if page == 1:
                page_url = section_url
            else:
                # 构建分页URL，例如: node_24_2.html
                base_name = section_url.replace('.html', '')
                page_url = f"{base_name}_{page}.html"
            
            page_news = self.crawl_page(page_url)
            all_news.extend(page_news)
            
            # 添加延迟
            time.sleep(2)
        
        return all_news
    
    def run(self, sections, output_file="ocean_news.json"):
        """运行爬虫"""
        # 加载现有数据
        self.load_existing_data(output_file)
        
        total_new_news = 0
        
        for section_url in sections:
            print(f"\n开始爬取栏目: {section_url}")
            section_news = self.crawl_section(section_url)
            
            # 添加到总数据中
            for news in section_news:
                if news['link'] not in self.existing_links:
                    self.news_data.append(news)
                    self.existing_links.add(news['link'])
                    total_new_news += 1
            
            print(f"栏目 {section_url} 爬取完成，新增 {len(section_news)} 条新闻")
        
        # 保存数据
        if total_new_news > 0:
            self.save_data(output_file)
            print(f"\n爬取完成！新增 {total_new_news} 条新闻，总计 {len(self.news_data)} 条新闻")
        else:
            print("\n没有发现新的新闻")

def main():
    # 要爬取的栏目URL列表
    sections = [
        "http://www.nsoas.org.cn/news/node_24.html",  # 新闻播报
        "http://www.nsoas.org.cn/news/node_61.html",  # 学术研究
        "http://www.nsoas.org.cn/news/node_62.html",  # 需要确认这个栏目的实际内容
        "http://www.nsoas.org.cn/news/node_64.html"   # 需要确认这个栏目的实际内容
    ]
    
    spider = NewsSpider()
    spider.run(sections)

if __name__ == "__main__":
    main()