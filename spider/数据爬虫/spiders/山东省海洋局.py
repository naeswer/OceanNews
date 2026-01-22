import requests
import json
import os
import time
from urllib.parse import urljoin, urlparse
from bs4 import BeautifulSoup
import re
from datetime import datetime
from typing import List, Dict, Set

class ShandongOceanNewsSpider:
    def __init__(self, data_file="ocean_news.json", crawled_links_file="crawled_links.txt"):
        self.data_file = data_file
        self.crawled_links_file = crawled_links_file
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
        })
        
        # 加载已爬取的链接
        self.crawled_links = self.load_crawled_links()
        
    def load_crawled_links(self) -> Set[str]:
        """加载已爬取的链接"""
        if os.path.exists(self.crawled_links_file):
            with open(self.crawled_links_file, 'r', encoding='utf-8') as f:
                return set(line.strip() for line in f if line.strip())
        return set()
    
    def save_crawled_link(self, link: str):
        """保存已爬取的链接"""
        self.crawled_links.add(link)
        with open(self.crawled_links_file, 'a', encoding='utf-8') as f:
            f.write(link + '\n')
    
    def load_existing_data(self) -> List[Dict]:
        """加载已存在的数据"""
        if os.path.exists(self.data_file):
            try:
                with open(self.data_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except:
                return []
        return []
    
    def save_data(self, data: List[Dict]):
        """保存数据到JSON文件"""
        with open(self.data_file, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    
    def parse_list_page(self, url: str) -> List[Dict]:
        """解析列表页，获取新闻链接和信息"""
        news_list = []
        try:
            print(f"正在解析列表页: {url}")
            response = self.session.get(url)
            response.encoding = 'utf-8'
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # 查找新闻列表
            list_div = soup.find('div', class_='tList')
            if not list_div:
                print("未找到新闻列表")
                return news_list
            
            # 查找所有新闻条目
            news_items = list_div.find_all('li', class_='clearfix')
            print(f"找到 {len(news_items)} 个新闻条目")
            
            for item in news_items:
                try:
                    # 提取标题和链接
                    title_tag = item.find('a', class_='tListTitleNormal')
                    if not title_tag:
                        continue
                    
                    title = title_tag.get_text().strip()
                    relative_link = title_tag.get('href')
                    
                    # 处理相对链接
                    if relative_link.startswith('./'):
                        relative_link = relative_link[2:]
                    
                    full_link = urljoin(url, relative_link)
                    
                    # 提取时间
                    time_tag = item.find('span', class_='tListTime')
                    publish_time = time_tag.get_text().strip() if time_tag else ''
                    
                    # 将时间格式转换为 2025-09-19 10:00:00 格式
                    if publish_time:
                        try:
                            # 如果只有日期，添加默认时间
                            if len(publish_time) == 10:  # YYYY-MM-DD
                                publish_time += " 00:00:00"
                            else:
                                # 尝试解析其他格式的时间
                                publish_time = datetime.strptime(publish_time, '%Y-%m-%d').strftime('%Y-%m-%d 00:00:00')
                        except:
                            publish_time += " 00:00:00"
                    
                    news_list.append({
                        'title': title,
                        'link': full_link,
                        'time': publish_time,
                        'list_page_url': url
                    })
                    
                except Exception as e:
                    print(f"解析新闻条目失败: {e}")
                    continue
                    
        except Exception as e:
            print(f"解析列表页失败 {url}: {e}")
        
        return news_list
    
    def parse_detail_page(self, news_info: Dict) -> Dict:
        """解析详情页，获取完整内容"""
        try:
            print(f"正在解析详情页: {news_info['link']}")
            response = self.session.get(news_info['link'])
            response.encoding = 'utf-8'
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # 尝试多种可能的内容选择器
            content = ""
            
            # 方法1: 尝试常见的正文内容选择器
            content_selectors = [
                'div.tContent',
                'div.tBgWhite',
                'div.content',
                'div.article-content',
                'div.main-content',
                'div.article-body',
                'div.entry-content',
                'div.post-content',
                'div.text-content',
                'div#content',
                'div.article',
                'div.art_content',
                'div.articleText',
                'div.zw-content'
            ]
            
            for selector in content_selectors:
                content_div = soup.select_one(selector)
                if content_div:
                    # 复制div用于处理，不影响原始对象
                    content_div_copy = content_div.__copy__()
                    
                    # 移除不需要的元素
                    for element in content_div_copy.find_all(['script', 'style', 'div.tPaging', 'div.tRoute']):
                        element.decompose()
                    
                    # 获取文本内容
                    text_content = content_div_copy.get_text().strip()
                    if text_content and len(text_content) > 50:  # 确保内容不是空的且有一定长度
                        content = re.sub(r'\s+', ' ', text_content)
                        print(f"使用选择器 '{selector}' 找到内容，长度: {len(content)}")
                        break
            
            # 方法2: 如果上述选择器都没找到内容，尝试查找包含大量文本的区域
            if not content:
                # 查找所有段落
                paragraphs = soup.find_all('p')
                if paragraphs:
                    # 过滤掉导航、页脚等短段落
                    long_paragraphs = [p.get_text().strip() for p in paragraphs 
                                      if len(p.get_text().strip()) > 20]
                    if long_paragraphs:
                        content = ' '.join(long_paragraphs)
                        content = re.sub(r'\s+', ' ', content)
                        print(f"从段落中提取内容，长度: {len(content)}")
            
            # 方法3: 如果仍然没有内容，尝试提取整个页面的主要文本
            if not content:
                # 移除不需要的元素
                for element in soup.find_all(['script', 'style', 'nav', 'header', 'footer']):
                    element.decompose()
                
                # 获取页面文本
                page_text = soup.get_text()
                # 清理文本
                lines = [line.strip() for line in page_text.split('\n') if line.strip()]
                content = ' '.join(lines)
                content = re.sub(r'\s+', ' ', content)
                print(f"从页面文本提取内容，长度: {len(content)}")
            
            # 直接设置为山东省海洋局，不再从页面提取
            resource = "山东省海洋局"
            
            # 如果还是没找到内容，记录详情页URL以便调试
            if not content:
                print(f"警告: 无法提取内容，详情页: {news_info['link']}")
                # 保存页面HTML用于调试
                debug_dir = "debug_pages"
                if not os.path.exists(debug_dir):
                    os.makedirs(debug_dir)
                filename = os.path.join(debug_dir, f"page_{hash(news_info['link'])}.html")
                with open(filename, 'w', encoding='utf-8') as f:
                    f.write(response.text)
                print(f"已保存页面HTML到 {filename} 用于调试")
            
            return {
                'title': news_info['title'],
                'time': news_info['time'],
                'resource': resource,
                'content': content,
                'link': news_info['link']
            }
            
        except Exception as e:
            print(f"解析详情页失败 {news_info['link']}: {e}")
            return {
                'title': news_info['title'],
                'time': news_info['time'],
                'resource': '山东省海洋局',
                'content': '',
                'link': news_info['link']
            }
    
    def crawl_channel_direct(self, base_url: str) -> List[Dict]:
        """直接尝试访问可能的翻页URL"""
        all_news = []
        
        # 规范化基础URL
        if not base_url.endswith('/'):
            base_url += '/'
        
        # 尝试访问多个页面，直到找不到内容
        page = 1
        while True:
            if page == 1:
                page_url = base_url + 'index.html'
            else:
                page_url = base_url + f'index_{page-1}.html'
            
            print(f"尝试访问第 {page} 页: {page_url}")
            
            try:
                response = self.session.get(page_url)
                response.encoding = 'utf-8'
                
                # 检查页面是否有效
                if response.status_code != 200:
                    print(f"页面 {page_url} 返回状态码 {response.status_code}，停止翻页")
                    break
                    
                soup = BeautifulSoup(response.text, 'html.parser')
                
                # 检查是否有新闻列表
                list_div = soup.find('div', class_='tList')
                if not list_div:
                    print(f"页面 {page_url} 没有找到新闻列表，停止翻页")
                    break
                    
                # 解析新闻列表
                news_list = self.parse_list_page(page_url)
                if not news_list:
                    print(f"页面 {page_url} 没有解析到新闻，停止翻页")
                    break
                    
                new_news_count = 0
                for news_info in news_list:
                    if news_info['link'] in self.crawled_links:
                        continue
                    
                    print(f"爬取新闻: {news_info['title']}")
                    news_detail = self.parse_detail_page(news_info)
                    all_news.append(news_detail)
                    self.save_crawled_link(news_info['link'])
                    new_news_count += 1
                    time.sleep(1)
                
                print(f"第 {page} 页新增 {new_news_count} 条新闻")
                
                # 最多尝试50页，避免无限循环
                if page >= 50:
                    print("已达到最大页数限制(50页)，停止翻页")
                    break
                    
                page += 1
                time.sleep(2)
                
            except Exception as e:
                print(f"访问页面 {page_url} 失败: {e}")
                break
        
        return all_news
    
    def crawl_all(self):
        """爬取所有栏目"""
        channels = [
            "http://hyj.shandong.gov.cn/xwzx/sjdt/",
            "http://hyj.shandong.gov.cn/xwzx/xtdt/", 
            "http://hyj.shandong.gov.cn/xwzx/mtjj/",
            "http://hyj.shandong.gov.cn/xwzx/ttxw/"
        ]
        
        all_news_data = self.load_existing_data()
        existing_links = {news['link'] for news in all_news_data}
        
        total_new_news = 0
        
        for channel_url in channels:
            print(f"\n开始爬取栏目: {channel_url}")
            channel_news = self.crawl_channel_direct(channel_url)
            
            # 过滤掉已存在的数据
            new_news = [news for news in channel_news if news['link'] not in existing_links]
            all_news_data.extend(new_news)
            total_new_news += len(new_news)
            
            print(f"栏目 {channel_url} 新增 {len(new_news)} 条新闻")
            
            # 保存进度，防止中途中断丢失数据
            self.save_data(all_news_data)
        
        print(f"\n爬取完成！总共新增 {total_new_news} 条新闻")
        print(f"数据已保存到 {self.data_file}")

def main():
    spider = ShandongOceanNewsSpider()
    spider.crawl_all()

if __name__ == "__main__":
    main()