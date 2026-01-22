import requests
import json
import os
import time
import random
from bs4 import BeautifulSoup
from urllib.parse import urljoin
import re
import hashlib

class NmdisSpider:
    def __init__(self, json_file="ocean_news.json", force_refresh=False):
        self.json_file = json_file
        self.force_refresh = force_refresh
        self.session = requests.Session()
        
        # 使用更真实的浏览器User-Agent列表
        self.user_agents = [
            'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/119.0.0.0 Safari/537.36',
            'Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:109.0) Gecko/20100101 Firefox/121.0',
            'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Edge/120.0.0.0'
        ]
        
        self.base_url = "https://www.nmdis.org.cn"
        
        # 加载已存在的数据
        self.existing_data = self.load_existing_data()
        if force_refresh:
            self.existing_links = set()
            self.existing_content_hashes = set()
            print("强制刷新模式：将重新爬取所有新闻")
        else:
            self.existing_links = set(item['link'] for item in self.existing_data)
            # 创建内容哈希集合，用于检测重复内容
            self.existing_content_hashes = set(self.generate_content_hash(item['title'], item['content']) 
                                             for item in self.existing_data if item['content'])
    
    def get_random_user_agent(self):
        """获取随机User-Agent"""
        return random.choice(self.user_agents)
    
    def generate_content_hash(self, title, content):
        """生成内容哈希值，用于检测重复内容"""
        # 使用标题和前100个字符的内容生成哈希
        text = (title + content[:100]).encode('utf-8')
        return hashlib.md5(text).hexdigest()
    
    def load_existing_data(self):
        """加载已存在的JSON数据"""
        if os.path.exists(self.json_file):
            try:
                with open(self.json_file, 'r', encoding='utf-8') as f:
                    return json.load(f)
            except:
                return []
        return []
    
    def save_data(self, new_data):
        """保存数据到JSON文件"""
        if self.force_refresh:
            # 强制刷新模式下，完全替换数据
            all_data = new_data
        else:
            # 正常模式下，追加数据
            all_data = self.existing_data + new_data
            
        with open(self.json_file, 'w', encoding='utf-8') as f:
            json.dump(all_data, f, ensure_ascii=False, indent=2)
        print(f"数据已保存到 {self.json_file}，新增 {len(new_data)} 条记录")
    
    def get_page_content(self, url, retries=3, is_detail_page=False):
        """获取页面内容，带重试机制"""
        for attempt in range(retries):
            try:
                # 每次请求使用随机User-Agent
                headers = {
                    'User-Agent': self.get_random_user_agent(),
                    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
                    'Accept-Language': 'zh-CN,zh;q=0.8,zh-TW;q=0.7,zh-HK;q=0.5,en-US;q=0.3,en;q=0.2',
                    'Accept-Encoding': 'gzip, deflate, br',
                    'Connection': 'keep-alive',
                    'Upgrade-Insecure-Requests': '1',
                    'Referer': self.base_url
                }
                
                print(f"正在请求: {url} (尝试 {attempt + 1}/{retries})")
                
                # 对于详情页使用更长的延迟
                if is_detail_page:
                    wait_time = random.uniform(5, 15)
                else:
                    wait_time = random.uniform(3, 8)
                
                time.sleep(wait_time)
                
                response = self.session.get(url, headers=headers, timeout=20)
                response.encoding = 'utf-8'
                if response.status_code == 200:
                    return response.text
                elif response.status_code == 404:
                    print(f"页面不存在 (404): {url}")
                    return "404"
                elif response.status_code == 403:
                    print(f"访问被拒绝 (403): {url}")
                    return "403"
                else:
                    print(f"请求失败: {url}, 状态码: {response.status_code}")
                    if attempt < retries - 1:
                        time.sleep(random.uniform(5, 10))  # 随机等待后重试
                    continue
            except requests.exceptions.RequestException as e:
                print(f"请求异常: {url}, 错误: {e}")
                if attempt < retries - 1:
                    wait_time = random.uniform(10, 20)  # 更长的随机等待时间
                    print(f"等待 {wait_time:.1f} 秒后重试...")
                    time.sleep(wait_time)
                continue
            except Exception as e:
                print(f"未知异常: {url}, 错误: {e}")
                if attempt < retries - 1:
                    time.sleep(random.uniform(5, 10))
                continue
        
        print(f"所有重试失败: {url}")
        return None
    
    def parse_list_page(self, html, base_url):
        """解析列表页面"""
        if not html or html in ["404", "403"]:
            return []
            
        soup = BeautifulSoup(html, 'html.parser')
        news_list = []
        
        # 打印页面标题，确认我们获取到了正确的页面
        title = soup.find('title')
        if title:
            print(f"页面标题: {title.get_text()}")
        
        # 查找所有新闻链接
        date_links = soup.find_all('a', href=re.compile(r'/c/\d{4}-\d{2}-\d{2}/'))
        print(f"找到 {len(date_links)} 个新闻链接")
        
        for link in date_links:
            try:
                title_text = link.get('title', '').strip() or link.get_text().strip()
                if not title_text or len(title_text) < 5:
                    continue
                    
                # 跳过导航链接
                if any(nav in title_text for nav in ['首页', '中心简介', '海洋新闻', '预报服务', '数据资料', '海洋图书', '海洋档案', '海洋公报', 'English']):
                    continue
                    
                relative_link = link.get('href')
                if not relative_link:
                    continue
                    
                full_link = urljoin(self.base_url, relative_link)
                
                # 如果链接已存在且不是强制刷新模式，跳过
                if not self.force_refresh and full_link in self.existing_links:
                    print(f"跳过已存在的新闻: {title_text}")
                    continue
                
                # 尝试从链接中提取日期
                date_match = re.search(r'/c/(\d{4}-\d{2}-\d{2})/', relative_link)
                time_str = ""
                if date_match:
                    time_str = f"{date_match.group(1)} 00:00:00"
                
                # 固定resource字段为"中国海洋信息网"
                resource = "中国海洋信息网"
                
                # 获取详细内容
                content = self.get_detail_content(full_link)
                
                # 如果获取内容失败，跳过这条新闻
                if not content:
                    print(f"获取内容失败，跳过新闻: {title_text}")
                    continue
                
                # 检查内容是否重复
                content_hash = self.generate_content_hash(title_text, content)
                if not self.force_refresh and content_hash in self.existing_content_hashes:
                    print(f"跳过内容重复的新闻: {title_text}")
                    continue
                
                news_data = {
                    "title": title_text,
                    "time": time_str,
                    "resource": resource,
                    "content": content,
                    "link": full_link
                }
                
                news_list.append(news_data)
                if not self.force_refresh:
                    self.existing_content_hashes.add(content_hash)  # 添加到已存在的内容哈希集合
                print(f"提取新闻: {title_text}")
                
            except Exception as e:
                print(f"解析新闻项时出错: {e}")
                continue
        
        return news_list
    
    def get_detail_content(self, url, retries=2):
        """获取新闻详情页内容，带重试机制"""
        for attempt in range(retries):
            print(f"获取详情内容: {url} (尝试 {attempt + 1}/{retries})")
            html = self.get_page_content(url, is_detail_page=True)
            if not html or html in ["404", "403"]:
                if attempt < retries - 1:
                    time.sleep(random.uniform(5, 10))
                continue
            
            try:
                soup = BeautifulSoup(html, 'html.parser')
                
                # 查找主要内容区域
                content_selectors = [
                    '.bodytext',
                    '.content',
                    '.article-content',
                    '.main'
                ]
                
                content = ""
                for selector in content_selectors:
                    content_div = soup.select_one(selector)
                    if content_div:
                        # 清理不需要的标签
                        for tag in content_div(['script', 'style', 'nav', 'header', 'footer', 'aside']):
                            tag.decompose()
                        
                        # 获取纯文本内容
                        content = content_div.get_text(strip=True)
                        if content:
                            break
                
                if not content:
                    # 如果上述选择器都没找到，尝试查找包含大量文本的区域
                    body = soup.find('body')
                    if body:
                        # 移除导航、页脚等非主要内容
                        for tag in body(['nav', 'header', 'footer', 'script', 'style', 'aside']):
                            tag.decompose()
                        content = body.get_text(strip=True)
                
                if content:
                    print(f"成功提取内容，长度: {len(content)} 字符")
                    return content
                else:
                    print(f"未找到内容区域，尝试 {attempt + 1}/{retries}")
                    if attempt < retries - 1:
                        time.sleep(random.uniform(5, 10))
                    
            except Exception as e:
                print(f"解析详情页内容时出错: {url}, 错误: {e}")
                if attempt < retries - 1:
                    time.sleep(random.uniform(5, 10))
        
        print(f"所有重试失败，无法获取内容: {url}")
        return ""
    
    def get_next_page_url(self, current_html, base_url, current_page):
        """获取下一页的URL - 处理不同格式的分页URL"""
        # 如果提供了HTML，尝试从页面中解析下一页链接
        if current_html and current_html not in ["404", "403"]:
            try:
                soup = BeautifulSoup(current_html, 'html.parser')
                
                # 查找分页区域
                page_div = soup.find('div', class_='page')
                if page_div:
                    # 查找下一页链接
                    next_page_link = page_div.find('a', string=re.compile(r'下一页|下一頁|next', re.IGNORECASE))
                    if next_page_link:
                        next_href = next_page_link.get('href')
                        if next_href:
                            # 处理相对URL
                            if next_href.startswith('/'):
                                return urljoin(self.base_url, next_href)
                            elif next_href.startswith('http'):
                                return next_href
                            else:
                                # 相对路径
                                return urljoin(base_url, next_href)
            except Exception as e:
                print(f"解析下一页链接时出错: {e}")
        
        # 如果没有找到明确的下一页链接，尝试构建下一页URL
        # 检查当前页是否使用了新的URL格式
        if '/front/catalog/' in base_url:
            # 已经是新格式，直接递增页码
            match = re.search(r'/index_(\d+)\.shtml', base_url)
            if match:
                current_page_num = int(match.group(1))
                next_page_num = current_page_num + 1
                return re.sub(r'/index_(\d+)\.shtml', f'/index_{next_page_num}.shtml', base_url)
        
        # 尝试构建旧格式的下一页URL
        if current_page == 1:
            if base_url.endswith('/'):
                return f"{base_url}index_2.shtml"
            else:
                return f"{base_url}/index_2.shtml"
        else:
            # 递增页码
            if base_url.endswith('/'):
                return re.sub(r'index_(\d+)\.shtml', lambda m: f"index_{int(m.group(1))+1}.shtml", base_url)
            else:
                return re.sub(r'index_(\d+)\.shtml', lambda m: f"index_{int(m.group(1))+1}.shtml", base_url)
    
    def crawl_channel(self, channel_url):
        """爬取单个栏目的所有页面 - 处理不同格式的分页URL"""
        print(f"\n开始爬取栏目: {channel_url}")
        all_news = []
        current_url = channel_url
        page_count = 0
        max_empty_pages = 3  # 如果连续3页都是404或请求失败，则停止
        
        while current_url and max_empty_pages > 0:
            page_count += 1
            print(f"爬取第 {page_count} 页: {current_url}")
            
            page_html = self.get_page_content(current_url)
            
            # 如果页面是404、403或请求失败
            if page_html in ["404", "403"] or page_html is None:
                print(f"第 {page_count} 页不存在或请求失败")
                max_empty_pages -= 1
                if max_empty_pages <= 0:
                    print("连续多页不存在，已到达最后一页，停止爬取")
                    break
                
                # 尝试获取下一页URL
                current_url = self.get_next_page_url(page_html, current_url, page_count)
                continue
            
            # 重置连续空页计数
            max_empty_pages = 3
            
            # 解析页面
            page_news = self.parse_list_page(page_html, channel_url)
            if page_news:
                all_news.extend(page_news)
                print(f"第 {page_count} 页爬取到 {len(page_news)} 条新闻")
            else:
                print(f"第 {page_count} 页没有找到新新闻")
            
            # 获取下一页URL
            next_url = self.get_next_page_url(page_html, current_url, page_count)
            if next_url == current_url:
                # 避免无限循环
                print("下一页URL与当前页相同，停止爬取")
                break
                
            current_url = next_url
        
        print(f"栏目 {channel_url} 爬取完成，共爬取 {page_count} 页，新增 {len(all_news)} 条新闻")
        return all_news
    
    def crawl_all_channels(self):
        """爬取所有指定栏目"""
        # 只爬取两个指定栏目
        channels = [
            "https://www.nmdis.org.cn/hyxw/gjhyxw/",  # 国际海洋新闻
            "https://www.nmdis.org.cn/hyxw/gnhyxw/",  # 国内海洋新闻
        ]
        
        all_new_news = []
        
        for channel in channels:
            try:
                channel_news = self.crawl_channel(channel)
                all_new_news.extend(channel_news)
                print(f"栏目 {channel} 爬取完成，新增 {len(channel_news)} 条新闻")
            except Exception as e:
                print(f"爬取栏目 {channel} 时出错: {e}")
            
            # 栏目间更长的延迟
            wait_time = random.uniform(10, 20)
            print(f"等待 {wait_time:.1f} 秒后爬取下一个栏目...")
            time.sleep(wait_time)
        
        return all_new_news
    
    def run(self):
        """运行爬虫"""
        print("开始爬取国家海洋信息中心新闻...")
        print(f"已存在 {len(self.existing_data)} 条记录")
        
        new_news = self.crawl_all_channels()
        
        if new_news:
            self.save_data(new_news)
            print(f"爬取完成！新增 {len(new_news)} 条新闻记录")
        else:
            print("没有发现新的新闻记录")
        
        return new_news

# 使用示例
if __name__ == "__main__":
    # 正常模式 - 只爬取新新闻
    spider = NmdisSpider("ocean_news.json", force_refresh=False)
    spider.run()
    
    # 如果需要强制重新爬取所有新闻，使用以下代码：
    # spider = NmdisSpider("news_data.json", force_refresh=True)
    # spider.run()