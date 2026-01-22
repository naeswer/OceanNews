import requests
import json
import time
import re
from datetime import datetime
from bs4 import BeautifulSoup
import os
from typing import List, Dict, Any
from urllib.parse import urljoin, urlparse

class OceanNewsSpider:
    def __init__(self, output_file="ocean_news.json"):
        self.output_file = output_file
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
            'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
        })
        self.base_url = "https://csol.qdio.ac.cn"
        
        # 加载已有数据
        self.existing_data = self.load_existing_data()
        
    def load_existing_data(self) -> List[Dict]:
        """加载已存在的新闻数据"""
        if os.path.exists(self.output_file):
            try:
                with open(self.output_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except:
                return []
        return []
    
    def save_data(self, data: List[Dict]):
        """保存数据到JSON文件"""
        with open(self.output_file, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    
    def parse_date(self, date_str: str) -> str:
        """解析日期字符串，转换为标准格式"""
        try:
            if not date_str or date_str.strip() == "":
                return "2024-01-01 00:00:00"
                
            date_str = date_str.strip()
            
            # 匹配 "2024-12-31" 格式
            if re.match(r'\d{4}-\d{1,2}-\d{1,2}', date_str):
                date_obj = datetime.strptime(date_str, '%Y-%m-%d')
                return date_obj.strftime('%Y-%m-%d 00:00:00')
            
            # 匹配 "2024年12月31日" 格式
            elif '年' in date_str and '月' in date_str and '日' in date_str:
                date_str = re.sub(r'[年月]', '-', date_str)
                date_str = date_str.replace('日', '')
                date_obj = datetime.strptime(date_str, '%Y-%m-%d')
                return date_obj.strftime('%Y-%m-%d 00:00:00')
            
            # 匹配 "2024/12/31" 格式
            elif re.match(r'\d{4}/\d{1,2}/\d{1,2}', date_str):
                date_obj = datetime.strptime(date_str, '%Y/%m/%d')
                return date_obj.strftime('%Y-%m-%d 00:00:00')
            
            # 如果没有时间部分，添加默认时间
            return f"{date_str} 00:00:00"
            
        except Exception as e:
            print(f"日期解析错误: {date_str}, 错误: {e}")
            return "2024-01-01 00:00:00"
    
    def get_page_count(self, soup: BeautifulSoup) -> int:
        """获取总页数"""
        try:
            # 查找分页元素
            pagination = soup.select('.pagination, .page, .pages, .pager')
            if pagination:
                page_links = pagination[0].select('a, span')
                page_numbers = []
                for link in page_links:
                    text = link.get_text().strip()
                    if text.isdigit():
                        page_numbers.append(int(text))
                if page_numbers:
                    return max(page_numbers)
            
            # 如果没有找到分页，默认只爬第一页
            return 1
        except:
            return 1
    
    def extract_news_from_page(self, url: str) -> List[Dict]:
        """从单个页面提取新闻列表"""
        news_list = []
        try:
            print(f"正在爬取页面: {url}")
            response = self.session.get(url, timeout=10)
            response.encoding = 'utf-8'
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # 调试：保存页面HTML用于分析
            with open("debug_page.html", "w", encoding="utf-8") as f:
                f.write(str(soup))
            
            # 尝试多种新闻列表选择器
            selectors = [
                'ul li',
                '.list li',
                '.news-list li', 
                '.article-list li',
                '.list-item',
                '.news-item',
                'tr',
                '.content li'
            ]
            
            news_items = []
            for selector in selectors:
                items = soup.select(selector)
                if len(items) > 3:  # 如果找到多个项目
                    print(f"使用选择器 '{selector}' 找到 {len(items)} 个项目")
                    news_items = items
                    break
            
            if not news_items:
                # 如果上述选择器都没找到，尝试查找所有包含链接的元素
                all_links = soup.find_all('a', href=True)
                news_items = [link.parent for link in all_links if 'html' in link['href']]
                print(f"使用链接查找找到 {len(news_items)} 个可能项目")
            
            for item in news_items:
                try:
                    # 查找链接
                    link_tag = item.find('a') if hasattr(item, 'find') else item
                    if not link_tag or not link_tag.get('href'):
                        continue
                    
                    news_link = link_tag['href']
                    if not news_link.startswith('http'):
                        news_link = urljoin(self.base_url, news_link)
                    
                    # 提取标题
                    title = link_tag.get_text().strip()
                    if not title or len(title) < 5:
                        continue
                    
                    # 提取日期 - 在item中查找日期
                    date_str = ""
                    date_patterns = [
                        r'\d{4}-\d{2}-\d{2}',
                        r'\d{4}/\d{2}/\d{2}',
                        r'\d{4}年\d{1,2}月\d{1,2}日'
                    ]
                    
                    item_text = item.get_text() if hasattr(item, 'get_text') else str(item)
                    for pattern in date_patterns:
                        date_match = re.search(pattern, item_text)
                        if date_match:
                            date_str = date_match.group()
                            break
                    
                    # 如果没找到，尝试在相邻元素中找
                    if not date_str and hasattr(item, 'find_next_sibling'):
                        sibling = item.find_next_sibling()
                        if sibling:
                            sibling_text = sibling.get_text()
                            for pattern in date_patterns:
                                date_match = re.search(pattern, sibling_text)
                                if date_match:
                                    date_str = date_match.group()
                                    break
                    
                    # 爬取详情页
                    print(f"爬取详情页: {news_link}")
                    content, resource = self.extract_news_detail(news_link)
                    
                    news_data = {
                        "title": title,
                        "time": self.parse_date(date_str),
                        "resource": resource or "中国海洋湖沼学会",
                        "content": content,
                        "link": news_link
                    }
                    
                    news_list.append(news_data)
                    print(f"✓ 成功提取: {title}")
                    
                    time.sleep(1)  # 请求间隔
                    
                except Exception as e:
                    print(f"处理新闻项时出错: {e}")
                    continue
                    
        except Exception as e:
            print(f"爬取页面时出错 {url}: {e}")
        
        return news_list
    
    def extract_news_detail(self, url: str) -> tuple:
        """提取新闻详情内容"""
        try:
            response = self.session.get(url, timeout=10)
            response.encoding = 'utf-8'
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # 提取内容
            content = ""
            content_selectors = [
                '.content',
                '.article-content',
                '.news-content', 
                '.main-content',
                '.text',
                '.detail',
                '[class*="content"]',
                '[class*="article"]',
                '.wp_articlecontent',
                '.TRS_Editor'
            ]
            
            for selector in content_selectors:
                content_elem = soup.select_one(selector)
                if content_elem:
                    # 清理内容
                    for script in content_elem(["script", "style", "iframe"]):
                        script.decompose()
                    content = content_elem.get_text().strip()
                    content = re.sub(r'\s+', ' ', content)  # 合并多余空格
                    if len(content) > 30:
                        break
            
            # 如果没找到内容，尝试body
            if not content or len(content) < 30:
                body = soup.find('body')
                if body:
                    # 移除导航、页脚等无关内容
                    for elem in body(['nav', 'footer', 'header', 'script', 'style']):
                        elem.decompose()
                    content = body.get_text().strip()
                    content = re.sub(r'\s+', ' ', content)
            
            # 提取来源
            resource = "中国海洋湖沼学会"
            resource_selectors = ['.source', '.origin', '.resource', '.ly']
            for selector in resource_selectors:
                resource_elem = soup.select_one(selector)
                if resource_elem:
                    resource_text = resource_elem.get_text().strip()
                    if resource_text and len(resource_text) < 50:  # 避免获取大段文本
                        resource = resource_text.replace('来源：', '').replace('来源:', '').strip()
                        break
            
            return content, resource
            
        except Exception as e:
            print(f"提取详情页内容时出错 {url}: {e}")
            return "", "中国海洋湖沼学会"
    
    def crawl_category(self, base_url: str, category_name: str) -> List[Dict]:
        """爬取单个分类的所有页面"""
        all_news = []
        page = 1
        max_pages = 50  # 最大页数限制
        
        print(f"\n开始爬取分类: {category_name}")
        
        while page <= max_pages:
            # 构造分页URL
            if '?' in base_url:
                page_url = f"{base_url}&page={page}"
            else:
                page_url = f"{base_url}?page={page}"
            
            print(f"爬取第 {page} 页: {page_url}")
            
            # 获取该页新闻
            page_news = self.extract_news_from_page(page_url)
            
            if not page_news:
                print(f"第 {page} 页没有找到新闻，停止爬取")
                break
            
            all_news.extend(page_news)
            print(f"第 {page} 页找到 {len(page_news)} 条新闻")
            
            # 检查是否还有下一页（通过尝试访问下一页）
            page += 1
            time.sleep(2)  # 页间延迟
        
        print(f"分类 {category_name} 爬取完成，共 {len(all_news)} 条新闻")
        return all_news
    
    def crawl_all_categories(self):
        """爬取所有分类的新闻"""
        categories = {
            "12": "学会新闻",
            "18": "学术动态", 
            "13": "通知公告",
            "14": "科普动态",
            "15": "科技奖励",
            "17": "国际合作",
            "20": "政策法规", 
            "21": "海洋科普"
        }
        
        all_news = self.existing_data.copy()
        existing_links = {news['link'] for news in all_news}
        new_count = 0
        
        for cat_id, cat_name in categories.items():
            category_url = f"https://csol.qdio.ac.cn/portal/list/index.html?id={cat_id}"
            
            try:
                category_news = self.crawl_category(category_url, cat_name)
                
                for news in category_news:
                    if news['link'] not in existing_links:
                        all_news.append(news)
                        existing_links.add(news['link'])
                        new_count += 1
                        print(f"新增: {news['title']}")
                    else:
                        print(f"跳过重复: {news['title']}")
                
                # 分类间延迟
                time.sleep(3)
                
            except Exception as e:
                print(f"爬取分类 {cat_name} 时出错: {e}")
                continue
        
        # 保存数据
        self.save_data(all_news)
        print(f"\n爬取完成! 总共 {len(all_news)} 条新闻，本次新增 {new_count} 条")
        print(f"数据已保存到: {self.output_file}")
        
        return all_news

def main():
    print("开始爬取中国海洋湖沼学会新闻...")
    spider = OceanNewsSpider("ocean_news.json")
    spider.crawl_all_categories()

if __name__ == "__main__":
    main()