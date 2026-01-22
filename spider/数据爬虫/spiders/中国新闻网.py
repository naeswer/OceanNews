import requests
import json
import time
import os
import re
from typing import List, Dict, Set
from urllib.parse import urlencode
from bs4 import BeautifulSoup

class ChinaNewsSpider:
    def __init__(self):
        self.base_url = "https://sou.chinanews.com/search.do"
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
            'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7',
            'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
            'Referer': 'https://sou.chinanews.com/',
        })
        
    def extract_news_data(self, html_content: str) -> List[Dict]:
        """从JavaScript变量docArr中提取新闻数据"""
        news_list = []
        
        # 使用正则表达式提取docArr变量
        docarr_pattern = r'var\s+docArr\s*=\s*(\[.*?\]);'
        docarr_match = re.search(docarr_pattern, html_content, re.DOTALL)
        
        if docarr_match:
            try:
                docarr_str = docarr_match.group(1)
                # 修复JSON格式问题
                docarr_str = re.sub(r',\s*]', ']', docarr_str)  # 移除尾随逗号
                docarr_str = re.sub(r"'(?=\s*:)", '"', docarr_str)  # 替换键名周围的单引号
                docarr_str = re.sub(r':\s*\'', ': "', docarr_str)  # 替换值前面的单引号
                docarr_str = re.sub(r'\'\s*,', '",', docarr_str)  # 替换值后面的单引号
                docarr_str = re.sub(r'\'\s*}$', '"}', docarr_str)  # 替换对象结尾的单引号
                
                # 解析JSON数据
                news_data = json.loads(docarr_str)
                print(f"从docArr中提取到 {len(news_data)} 条新闻")
                
                for item in news_data:
                    try:
                        # 处理title字段，可能是字符串或列表
                        title = item.get('title', '')
                        if isinstance(title, list):
                            title = title[0] if title else ''
                        
                        # 清理标题和内容中的HTML标签
                        title = re.sub(r'<.*?>', '', str(title))
                        preview_content = re.sub(r'<.*?>', '', item.get('content_without_tag', ''))
                        
                        # 确保时间格式正确
                        pub_time = item.get('pubtime', '')
                        if not pub_time:
                            pub_time = item.get('createtime', '')
                        
                        # 获取新闻链接
                        link = item.get('url', '')
                        
                        # 获取新闻全文
                        full_content = self.get_full_content(link)
                        
                        news_item = {
                            'title': title,
                            'time': pub_time,
                            'resource': '中国新闻网',
                            'content': full_content if full_content else preview_content,  # 优先使用全文，如果没有则使用预览
                            'link': link
                        }
                        news_list.append(news_item)
                        print(f"  提取新闻: {title[:40]}...")
                    
                    except Exception as e:
                        print(f"处理新闻项时出错: {e}")
                        continue
                
                return news_list
                
            except (json.JSONDecodeError, KeyError) as e:
                print(f"解析docArr错误: {e}")
                if 'docarr_str' in locals():
                    print(f"docArr内容前500字符: {docarr_str[:500]}")
                return []
        else:
            print("未找到docArr变量")
            return []
    
    def get_full_content(self, url: str) -> str:
        """获取新闻全文内容"""
        try:
            print(f"    正在获取全文: {url}")
            response = self.session.get(url, timeout=10)
            response.encoding = 'utf-8'
            
            if response.status_code != 200:
                print(f"    获取全文失败，状态码: {response.status_code}")
                return ""
            
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # 尝试多种选择器来定位正文内容
            content_selectors = [
                'div.left_zw',  # 常见的内容区域
                'div.content',  # 通用内容区域
                'article',      # HTML5文章标签
                'div.article-content',  # 文章内容
                'div.main-content',     # 主要内容
                '.zw',          # 正文类
                '.content-text', # 内容文本
            ]
            
            content = ""
            for selector in content_selectors:
                element = soup.select_one(selector)
                if element:
                    # 提取所有文本内容
                    content = element.get_text(strip=True)
                    if content and len(content) > 100:  # 确保内容足够长
                        print(f"    使用选择器 '{selector}' 找到全文，长度: {len(content)}")
                        break
            
            # 如果以上选择器都没找到，尝试查找包含大量文本的元素
            if not content:
                # 查找所有包含文本的段落
                paragraphs = soup.find_all('p')
                if paragraphs:
                    content = ' '.join([p.get_text(strip=True) for p in paragraphs if p.get_text(strip=True)])
                    print(f"    通过段落提取全文，长度: {len(content)}")
            
            # 清理内容
            if content:
                content = re.sub(r'\s+', ' ', content)  # 合并多余空格
                content = content.strip()
            
            # 礼貌等待，避免请求过快
            time.sleep(1)
            
            return content
            
        except Exception as e:
            print(f"    获取全文内容出错: {e}")
            return ""
    
    def crawl_page(self, keyword: str, page_num: int = 1) -> List[Dict]:
        """爬取指定页码的数据"""
        # 使用POST请求，参数与网站实际使用的一致
        data = {
            'q': keyword,
            'pageNum': str(page_num),
            'searchField': 'all',
            'sortType': 'time',
            'dateType': 'all',
            'startDate': '',
            'endDate': '',
            'channel': 'all',
            'editor': '',
            'shouQiFlag': 'show'
        }
        
        try:
            print(f"正在爬取第 {page_num} 页...")
            
            response = self.session.post(self.base_url, data=data, timeout=15)
            response.encoding = 'utf-8'
            
            print(f"响应状态码: {response.status_code}")
            print(f"响应大小: {len(response.text)} 字符")
            
            if response.status_code != 200:
                print(f"请求失败，状态码: {response.status_code}")
                return []
            
            # 检查是否包含docArr
            if 'docArr' not in response.text:
                print(f"第 {page_num} 页不包含docArr数据")
                return []
            
            news_list = self.extract_news_data(response.text)
            return news_list
            
        except requests.RequestException as e:
            print(f"请求错误: {e}")
            return []
        except Exception as e:
            print(f"解析错误: {e}")
            return []
    
    def load_existing_links(self, filename: str) -> Set[str]:
        """加载已存在的新闻链接"""
        if not os.path.exists(filename):
            return set()
        
        try:
            with open(filename, 'r', encoding='utf-8') as f:
                data = json.load(f)
                return {item['link'] for item in data}
        except Exception as e:
            print(f"加载现有数据错误: {e}")
            return set()
    
    def save_news_data(self, news_list: List[Dict], filename: str, existing_links: Set[str]) -> int:
        """保存新闻数据，返回新增数量"""
        if not news_list:
            return 0
        
        # 过滤已存在的新闻
        new_news = [news for news in news_list if news['link'] not in existing_links]
        
        if not new_news:
            return 0
        
        # 读取现有数据
        all_news = []
        if os.path.exists(filename):
            try:
                with open(filename, 'r', encoding='utf-8') as f:
                    all_news = json.load(f)
            except:
                all_news = []
        
        # 添加新数据
        all_news.extend(new_news)
        
        # 保存数据
        try:
            with open(filename, 'w', encoding='utf-8') as f:
                json.dump(all_news, f, ensure_ascii=False, indent=2)
            return len(new_news)
        except Exception as e:
            print(f"保存数据错误: {e}")
            return 0
    
    def crawl_all_pages(self, keyword: str, output_file: str = "chinanews_data.json", max_pages: int = 10):
        """爬取所有分页数据"""
        existing_links = self.load_existing_links(output_file)
        print(f"已存在 {len(existing_links)} 条新闻记录")
        
        total_new = 0
        page_num = 1
        empty_page_count = 0
        
        while page_num <= max_pages:
            print(f"\n=== 正在处理第 {page_num} 页 ===")
            news_list = self.crawl_page(keyword, page_num)
            
            if not news_list:
                empty_page_count += 1
                print(f"第 {page_num} 页没有数据 (连续空页: {empty_page_count})")
                if empty_page_count >= 3:  # 连续3页没有数据，停止爬取
                    print(f"连续 {empty_page_count} 页没有数据，停止爬取")
                    break
            else:
                empty_page_count = 0
            
            new_count = self.save_news_data(news_list, output_file, existing_links)
            total_new += new_count
            
            # 更新已存在的链接集合
            existing_links.update([news['link'] for news in news_list])
            
            print(f"第 {page_num} 页新增 {new_count} 条新闻，总计新增 {total_new} 条")
            
            page_num += 1
            time.sleep(2)  # 礼貌等待，避免请求过快
            
        print(f"\n=== 爬取完成！ ===")
        print(f"总共新增 {total_new} 条新闻")
        print(f"数据已保存到: {output_file}")
        
        # 显示数据文件信息
        if os.path.exists(output_file):
            with open(output_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
                print(f"数据文件中共有 {len(data)} 条新闻")
                print(f"数据文件位置: {os.path.abspath(output_file)}")
        
        return total_new

if __name__ == "__main__":
    spider = ChinaNewsSpider()
    keyword = "海洋"
    
    # 直接开始爬取，不进行交互
    spider.crawl_all_pages(
        keyword=keyword,
        output_file="ocean_news.json",
        max_pages=1000  # 减少页数，因为获取全文需要更多时间
    )