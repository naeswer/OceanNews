import requests
from bs4 import BeautifulSoup
import json
import os
import time
from datetime import datetime
import re

# 定义新闻数据结构
class News:
    def __init__(self, title, time, resource, content, link):
        self.title = title
        self.time = time
        self.resource = resource
        self.content = content
        self.link = link
    
    def to_dict(self):
        return {
            "title": self.title,
            "time": self.time,
            "resource": self.resource,
            "content": self.content,
            "link": self.link
        }

def get_existing_links(json_file):
    """获取已存在的链接，避免重复爬取"""
    if not os.path.exists(json_file):
        return set()
    
    try:
        with open(json_file, 'r', encoding='utf-8') as f:
            data = json.load(f)
            return {item['link'] for item in data}
    except:
        return set()

def parse_date(date_str):
    """解析日期格式，转换为 2025-09-19 10:00:00 格式"""
    try:
        # 如果只有日期，添加默认时间
        if len(date_str) == 10:  # YYYY-MM-DD
            return f"{date_str} 00:00:00"
        else:
            # 尝试解析其他格式
            date_obj = datetime.strptime(date_str, '%Y-%m-%d')
            return f"{date_str} 00:00:00"
    except:
        return f"{date_str} 00:00:00"

def get_news_content(link):
    """获取新闻详情页内容 - 改进版本"""
    try:
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
        }
        response = requests.get(link, headers=headers, timeout=10)
        response.encoding = 'utf-8'
        soup = BeautifulSoup(response.text, 'html.parser')
        
        # 首先尝试排除页脚、导航等非内容区域
        for element in soup.find_all(['footer', 'nav', 'script', 'style']):
            element.decompose()
        
        # 查找可能的内容区域 - 根据您提供的截图，内容通常在正文区域
        content_selectors = [
            'div.content',
            'div.article-content',
            'div.news-content',
            'div.detail-content',
            'div.news-detail',
            'div.article-body',
            'div.news_body',
            'div.main-content',
            'div.entry-content',
            'div.post-content',
            # 通用选择器，选择包含大量文本的div
            'div:not([class*="footer"]):not([class*="nav"]):not([class*="menu"]):not([class*="header"])'
        ]
        
        content_div = None
        for selector in content_selectors:
            elements = soup.select(selector)
            for elem in elements:
                # 检查元素是否包含大量文本（可能是正文）
                text_length = len(elem.get_text(strip=True))
                # 排除明显不是正文的元素（文本太短或包含特定关键词）
                if text_length > 200 and not any(keyword in elem.get_text() for keyword in ['首页', '导航', '版权', '备案']):
                    content_div = elem
                    break
            if content_div:
                break
        
        # 如果上述方法失败，尝试查找包含p标签最多的div
        if not content_div:
            divs = soup.find_all('div')
            max_paragraphs = 0
            for div in divs:
                # 排除页脚等区域
                if any(keyword in div.get('class', []) for keyword in ['footer', 'nav', 'menu', 'header']):
                    continue
                    
                p_count = len(div.find_all('p'))
                text_length = len(div.get_text(strip=True))
                
                # 选择包含最多段落且文本较长的div
                if p_count > max_paragraphs and text_length > 200:
                    max_paragraphs = p_count
                    content_div = div
        
        # 如果仍然没有找到，尝试查找包含标题和发布时间附近的区域
        if not content_div:
            # 查找标题
            title_elem = soup.find('h1') or soup.find('h2') or soup.find(class_=re.compile('title'))
            if title_elem:
                # 查找标题的父容器或后续兄弟元素
                parent = title_elem.find_parent('div')
                if parent and len(parent.get_text(strip=True)) > 200:
                    content_div = parent
                else:
                    # 查找标题后面的兄弟元素
                    next_siblings = []
                    for sibling in title_elem.find_next_siblings():
                        if sibling.name == 'div' and len(sibling.get_text(strip=True)) > 200:
                            content_div = sibling
                            break
        
        if content_div:
            # 再次清理内容中的脚本、样式和不需要的元素
            for unwanted in content_div.find_all(['script', 'style', 'nav', 'footer', 'header', 'aside']):
                unwanted.decompose()
            
            # 移除特定的类或ID
            for elem in content_div.find_all(class_=re.compile(r'footer|nav|menu|sidebar|comment')):
                elem.decompose()
            
            for elem in content_div.find_all(id=re.compile(r'footer|nav|menu|sidebar|comment')):
                elem.decompose()
            
            content = content_div.get_text(strip=True, separator='\n')
            # 清理多余的空行和空格
            content = re.sub(r'\n\s*\n', '\n', content)
            content = re.sub(r' +', ' ', content)
            
            # 如果内容仍然很短，可能是提取错误
            if len(content) < 100:
                return "内容提取不完整，请手动查看原文"
                
            return content
        else:
            return "无法提取正文内容，请手动查看原文"
            
    except Exception as e:
        print(f"获取新闻内容失败 {link}: {e}")
        return "内容获取失败"

def crawl_typhoon_news():
    """爬取台风新闻"""
    base_url = "https://www.typhoon.org.cn/html/tfxw/"
    json_file = "ocean_news.json"
    
    # 获取已存在的链接
    existing_links = get_existing_links(json_file)
    new_news = []
    
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36'
    }
    
    page = 1
    has_more_pages = True
    
    while has_more_pages:
        try:
            # 构建URL
            if page == 1:
                url = base_url
            else:
                url = base_url + f"{page}.html"
            
            print(f"正在爬取第 {page} 页: {url}")
            
            response = requests.get(url, headers=headers, timeout=10)
            response.encoding = 'utf-8'
            
            if response.status_code != 200:
                print(f"第 {page} 页返回状态码: {response.status_code}，停止爬取")
                break
            
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # 查找新闻列表
            news_container = soup.find('div', class_='news_list')
            
            if not news_container:
                news_container = soup.find('div', class_='news_r')
            
            if news_container:
                news_items = news_container.find_all('li', class_='news-item')
            else:
                news_items = soup.find_all('li', class_='news-item')
            
            if not news_items:
                print("没有找到新闻项，停止爬取")
                break
            
            print(f"在第 {page} 页找到 {len(news_items)} 条新闻")
            
            # 处理每条新闻
            for item in news_items:
                try:
                    # 提取标题和链接
                    title_link = item.find('a', class_='news-title')
                    if not title_link:
                        continue
                    
                    title = title_link.get('title', '').strip()
                    if not title:
                        title = title_link.get_text(strip=True)
                    
                    link = title_link.get('href', '')
                    if link.startswith('/'):
                        link = "https://www.typhoon.org.cn" + link
                    elif not link.startswith('http'):
                        link = "https://www.typhoon.org.cn/" + link
                    
                    # 检查是否已存在
                    if link in existing_links:
                        print(f"新闻已存在，跳过: {title}")
                        continue
                    
                    # 提取时间
                    date_span = item.find('span', class_='news-date')
                    news_time = date_span.get_text(strip=True) if date_span else "未知时间"
                    
                    # 获取新闻详情内容
                    print(f"正在获取新闻内容: {title}")
                    content = get_news_content(link)
                    time.sleep(1)  # 礼貌性延迟
                    
                    # 创建新闻对象
                    news = News(
                        title=title,
                        time=parse_date(news_time),
                        resource="中国台风网",
                        content=content,
                        link=link
                    )
                    
                    new_news.append(news.to_dict())
                    existing_links.add(link)
                    print(f"成功爬取新闻: {title}")
                    
                except Exception as e:
                    print(f"处理新闻项时出错: {e}")
                    continue
            
            # 检查是否有下一页
            pages_div = soup.find('div', id='pages')
            if pages_div:
                next_page = pages_div.find('a', string='下一页')
                if not next_page or 'href' not in next_page.attrs:
                    has_more_pages = False
                else:
                    next_href = next_page['href']
                    if next_href == '#' or not next_href:
                        has_more_pages = False
            else:
                has_more_pages = False
            
            page += 1
            time.sleep(2)
            
        except Exception as e:
            print(f"爬取第 {page} 页时出错: {e}")
            break
    
    # 保存数据
    if new_news:
        existing_data = []
        if os.path.exists(json_file):
            try:
                with open(json_file, 'r', encoding='utf-8') as f:
                    existing_data = json.load(f)
            except:
                existing_data = []
        
        all_data = existing_data + new_news
        
        with open(json_file, 'w', encoding='utf-8') as f:
            json.dump(all_data, f, ensure_ascii=False, indent=2)
        
        print(f"成功保存 {len(new_news)} 条新新闻到 {json_file}")
    else:
        print("没有找到新的新闻")
    
    return len(new_news)

if __name__ == "__main__":
    print("开始爬取台风新闻...")
    new_count = crawl_typhoon_news()
    print(f"爬取完成，新增 {new_count} 条新闻")