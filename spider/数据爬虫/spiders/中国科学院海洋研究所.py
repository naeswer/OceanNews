import requests
from bs4 import BeautifulSoup
import json
import time
import os
from datetime import datetime
import re
import chardet
from typing import List, Dict, Any
from urllib.parse import urljoin, urlparse

class News:
    def __init__(self, title: str, time: str, resource: str, content: str, link: str):
        self.title = title
        self.time = time
        self.resource = resource
        self.content = content
        self.link = link
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "title": self.title,
            "time": self.time,
            "resource": self.resource,
            "content": self.content,
            "link": self.link
        }

class QDIOOceanNewsSpider:
    def __init__(self):
        self.base_url = "https://qdio.cas.cn"
        self.session = requests.Session()
        self.session.headers.update({
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        })
        self.existing_links = set()
        self.output_file = "ocean_news.json"  # 单一输出文件
        
    def load_existing_data(self):
        """加载已存在的新闻数据"""
        if os.path.exists(self.output_file):
            try:
                with open(self.output_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    for item in data:
                        self.existing_links.add(item['link'])
                    print(f"已加载 {len(data)} 条现有新闻数据")
                    return data
            except Exception as e:
                print(f"加载现有数据失败: {e}")
        return []
    
    def fix_encoding(self, response):
        """修复编码问题"""
        encoding = chardet.detect(response.content)['encoding']
        if encoding and encoding.lower() != 'utf-8':
            response.encoding = encoding
        else:
            response.encoding = 'utf-8'
        return response
    
    def parse_date(self, date_str: str) -> str:
        """解析日期字符串"""
        try:
            date_str = re.sub(r'\s+', '', date_str)
            
            patterns = [
                r'(\d{4}-\d{1,2}-\d{1,2})',
                r'(\d{4}/\d{1,2}/\d{1,2})',
                r'(\d{4}年\d{1,2}月\d{1,2}日)',
                r'(\d{4}\.\d{1,2}\.\d{1,2})',
            ]
            
            for pattern in patterns:
                match = re.search(pattern, date_str)
                if match:
                    date_part = match.group(1)
                    date_part = date_part.replace('年', '-').replace('月', '-').replace('日', '').replace('/', '-').replace('.', '-')
                    
                    parts = date_part.split('-')
                    if len(parts) == 3:
                        year = parts[0]
                        month = parts[1].zfill(2)
                        day = parts[2].zfill(2)
                        return f"{year}-{month}-{day} 00:00:00"
            
            return datetime.now().strftime('%Y-%m-%d 00:00:00')
        except:
            return datetime.now().strftime('%Y-%m-%d 00:00:00')
    
    def get_all_pages_for_category(self, base_url):
        """获取分类的所有分页URL"""
        all_pages = [base_url]
        max_pages = 100  # 设置一个最大页数限制，防止无限循环
        
        try:
            # 首先获取第一页
            response = self.session.get(base_url, timeout=15)
            response = self.fix_encoding(response)
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # 查找分页信息
            page_links = soup.find_all('a', href=True)
            
            # 查找可能的尾页或最大页码
            max_page_num = 1
            for link in page_links:
                href = link.get('href', '')
                text = link.get_text().strip()
                
                # 查找数字页码
                if text.isdigit():
                    page_num = int(text)
                    if page_num > max_page_num:
                        max_page_num = page_num
                
                # 查找尾页
                if '尾页' in text or 'last' in text.lower():
                    # 尝试从尾页URL提取页码
                    if 'index_' in href:
                        match = re.search(r'index_(\d+)\.html', href)
                        if match:
                            max_page_num = int(match.group(1)) + 1
            
            print(f"检测到最大页码: {max_page_num}")
            
            # 生成所有分页URL
            for i in range(1, min(max_page_num + 1, max_pages)):
                if i == 1:
                    # 第一页就是base_url
                    continue
                else:
                    page_url = f"{base_url}index_{i-1}.html"
                    all_pages.append(page_url)
            
            # 也检查其他可能的分页格式
            for i in range(2, min(10, max_pages)):  # 检查前10页的其他格式
                alt_page_url = f"{base_url}{i}.html"
                # 检查页面是否存在
                try:
                    head_response = self.session.head(alt_page_url, timeout=5)
                    if head_response.status_code == 200 and alt_page_url not in all_pages:
                        all_pages.append(alt_page_url)
                        print(f"发现其他格式分页: {alt_page_url}")
                except:
                    pass
            
            print(f"分类 {base_url} 共有 {len(all_pages)} 个分页")
            return all_pages
            
        except Exception as e:
            print(f"获取分页失败 {base_url}: {e}")
            return [base_url]
    
    def get_new_news_links(self) -> List[Dict[str, Any]]:
        """只获取新的新闻链接"""
        new_news_links = []
        
        # 新闻分类页面
        news_pages = [
            "https://qdio.cas.cn/2019Ver/News/kyjz/",
            "https://qdio.cas.cn/2019Ver/News/zhdt/", 
            "https://qdio.cas.cn/2019Ver/News/djgz/",
            "https://qdio.cas.cn/2019Ver/News/media/",
            "https://qdio.cas.cn/2019Ver/Science/kpwz/",
            "https://qdio.cas.cn/2019Ver/Science/kpdt/",
        ]
        
        for page_url in news_pages:
            try:
                # 获取所有分页
                all_pages = self.get_all_pages_for_category(page_url)
                total_new_links_in_category = 0
                
                for page in all_pages:
                    print(f"正在检查: {page}")
                    response = self.session.get(page, timeout=15)
                    response = self.fix_encoding(response)
                    
                    if response.status_code != 200:
                        print(f"请求失败，状态码: {response.status_code}")
                        continue
                    
                    soup = BeautifulSoup(response.text, 'html.parser')
                    
                    # 查找所有链接
                    all_links = soup.find_all('a', href=True)
                    
                    page_new_links = 0
                    for link in all_links:
                        href = link.get('href', '')
                        if href and '.html' in href:
                            # 构建完整URL
                            if href.startswith('http'):
                                full_url = href
                            else:
                                full_url = urljoin(page, href)
                            
                            # 只处理站内链接且未爬取过的
                            if ('qdio.cas.cn' in full_url and 
                                full_url not in self.existing_links and
                                'index_' not in full_url):
                                
                                # 获取链接文本
                                link_text = link.get_text().strip()
                                
                                # 进一步筛选新闻链接
                                if (len(link_text) > 5 and
                                    '下一页' not in link_text and
                                    '上一页' not in link_text and
                                    '首页' not in link_text):
                                    
                                    new_news_links.append({
                                        "url": full_url,
                                        "link_text": link_text,
                                        "source_page": page
                                    })
                                    page_new_links += 1
                                    total_new_links_in_category += 1
                    
                    print(f"该页面找到 {page_new_links} 个新链接")
                    time.sleep(1)  # 页面间延迟
                
                print(f"分类 {page_url} 总共找到 {total_new_links_in_category} 个新链接")
                time.sleep(2)  # 分类间延迟
                
            except Exception as e:
                print(f"访问页面 {page_url} 失败: {e}")
                continue
        
        return new_news_links
    
    def extract_clean_content(self, soup: BeautifulSoup) -> str:
        """提取并清理新闻内容"""
        # 方法1: 查找TRS编辑器
        trs_editor = soup.select_one('.TRS_Editor')
        if trs_editor:
            content = self.clean_trs_content(trs_editor)
            if content and len(content) > 200:
                return content
        
        # 方法2: 查找常见的内容区域
        content_selectors = [
            '.content',
            '.article-content',
            '.news-content',
            '.main-content',
            '.text',
            '[id*="content"]',
            '[class*="content"]'
        ]
        
        for selector in content_selectors:
            elements = soup.select(selector)
            for elem in elements:
                content = self.clean_general_content(elem)
                if content and len(content) > 200:
                    return content
        
        # 方法3: 智能提取
        content = self.smart_content_extraction(soup)
        return content if content and len(content) > 200 else ""
    
    def clean_trs_content(self, element) -> str:
        """清理TRS编辑器内容"""
        # 创建副本
        elem_copy = BeautifulSoup(str(element), 'html.parser')
        
        # 移除不需要的元素
        for tag in elem_copy(['script', 'style', 'nav', 'footer', 'header', 'aside']):
            tag.decompose()
        
        # 获取文本
        text = elem_copy.get_text().strip()
        
        # 清理TRS特有的格式
        patterns_to_remove = [
            r'来源：.*?\|',
            r'【大中小】',
            r'【打印】',
            r'【关闭】',
            r'&nbsp;',
            r'发布时间.*?\d{4}.*?\d{1,2}.*?\d{1,2}',
            r'点击次数：\d+',
            r'附件下载：.*',
            r'论文信息：.*',
            r'相关论文：.*',
            r'论文链接：.*',
        ]
        
        for pattern in patterns_to_remove:
            text = re.sub(pattern, '', text)
        
        # 分割成段落
        paragraphs = [p.strip() for p in text.split('\n') if p.strip()]
        
        # 过滤有效段落
        valid_paragraphs = []
        for para in paragraphs:
            if (len(para) > 20 and 
                not para.startswith('首页') and
                not para.startswith('上一篇：') and
                not para.startswith('下一篇：') and
                re.search(r'[\u4e00-\u9fff]', para)):
                valid_paragraphs.append(para)
        
        # 合并有效段落
        if valid_paragraphs:
            content = '\n'.join(valid_paragraphs)
            # 进一步清理
            content = re.sub(r'\s+', ' ', content).strip()
            return content[:3000]  # 限制长度
        
        return ""
    
    def clean_general_content(self, element) -> str:
        """清理一般内容"""
        # 创建副本
        elem_copy = BeautifulSoup(str(element), 'html.parser')
        
        # 移除不需要的元素
        for tag in elem_copy(['script', 'style', 'nav', 'footer', 'header', 'aside', 'a']):
            tag.decompose()
        
        # 获取文本
        text = elem_copy.get_text().strip()
        
        # 清理常见无用文本
        patterns_to_remove = [
            r'首页.*?>',
            r'来源：.*',
            r'发布时间.*',
            r'作者：.*',
            r'点击：\d+',
            r'附件下载.*',
            r'论文信息.*',
            r'相关链接.*',
            r'下一篇.*',
            r'上一篇.*',
        ]
        
        for pattern in patterns_to_remove:
            text = re.sub(pattern, '', text)
        
        # 分割成段落并过滤
        paragraphs = [p.strip() for p in text.split('\n') if p.strip()]
        valid_paragraphs = []
        
        for para in paragraphs:
            if (len(para) > 30 and 
                re.search(r'[\u4e00-\u9fff]', para) and
                not any(keyword in para for keyword in ['首页', '网站地图', '联系我们', '版权所有']) and
                not re.match(r'^[\d\s\-|]+$', para)):
                valid_paragraphs.append(para)
        
        # 合并有效段落
        if valid_paragraphs:
            content = '\n'.join(valid_paragraphs)
            content = re.sub(r'\s+', ' ', content).strip()
            return content[:3000]
        
        return ""
    
    def smart_content_extraction(self, soup: BeautifulSoup) -> str:
        """智能内容提取"""
        # 获取所有文本
        all_text = soup.get_text()
        lines = [line.strip() for line in all_text.split('\n') if line.strip()]
        
        # 找到内容开始位置（通常是标题之后）
        content_start = 0
        for i, line in enumerate(lines):
            if (len(line) > 50 and 
                re.search(r'[\u4e00-\u9fff]', line) and
                not any(keyword in line for keyword in ['首页', '导航', '菜单'])):
                content_start = i
                break
        
        # 提取内容行
        content_lines = []
        for i in range(content_start, min(content_start + 30, len(lines))):
            line = lines[i]
            if (len(line) > 20 and
                re.search(r'[\u4e00-\u9fff]', line) and
                not any(keyword in line for keyword in ['首页', '网站地图', '联系我们', '版权所有', '地址:', '电话:', '邮箱:']) and
                not re.match(r'^[\d\s\-|]+$', line)):
                content_lines.append(line)
        
        if content_lines:
            content = ' '.join(content_lines)
            content = re.sub(r'\s+', ' ', content).strip()
            return content[:3000]
        
        return ""
    
    def extract_title(self, soup: BeautifulSoup, link_text: str) -> str:
        """提取标题"""
        # 方法1: 查找h1标签
        h1_tags = soup.find_all('h1')
        for h1 in h1_tags:
            h1_text = h1.get_text().strip()
            if h1_text and len(h1_text) > 5 and "海洋研究所" not in h1_text:
                return h1_text
        
        # 方法2: 使用链接文本
        if link_text and len(link_text) > 5:
            return link_text
        
        # 方法3: 查找页面标题
        page_title = soup.find('title')
        if page_title:
            title_text = page_title.get_text().strip()
            if "海洋研究所" not in title_text:
                return title_text
        
        return "未知标题"
    
    def extract_publish_time(self, soup: BeautifulSoup, url: str) -> str:
        """提取发布时间"""
        # 方法1: 查找包含日期的元素
        date_pattern = re.compile(r'\d{4}[-年]\d{1,2}[-月]\d{1,2}')
        date_elements = soup.find_all(string=date_pattern)
        for elem in date_elements:
            date_text = elem.strip()
            parsed_date = self.parse_date(date_text)
            if parsed_date and "202" in parsed_date:
                return parsed_date
        
        # 方法2: 从URL提取时间
        date_match = re.search(r'/(\d{4})(\d{2})/.*?(\d{8})', url)
        if date_match:
            year = date_match.group(1)
            month = date_match.group(2)
            day = date_match.group(3)[-2:]
            return f"{year}-{month}-{day} 00:00:00"
        
        return datetime.now().strftime('%Y-%m-%d 00:00:00')
    
    def is_quality_content(self, content: str) -> bool:
        """判断内容质量"""
        if not content or len(content) < 100:
            return False
        
        # 检查是否包含大量无用文本
        useless_patterns = [
            r'首页.*单位概况.*机构设置.*科研成果.*人才队伍.*研究生教育.*党群文化.*科学传播.*信息公开',
            r'ARP.*邮箱.*办公平台.*English.*中国科学院',
        ]
        
        for pattern in useless_patterns:
            if re.search(pattern, content):
                return False
        
        # 检查是否包含有用的内容特征
        useful_keywords = ['研究', '发现', '进展', '成果', '发表', '揭示', '表明', '显示', '证实']
        useful_count = sum(1 for keyword in useful_keywords if keyword in content)
        
        return useful_count >= 2
    
    def get_news_detail(self, url_info: Dict[str, Any]) -> News:
        """获取新闻详情"""
        url = url_info["url"]
        link_text = url_info["link_text"]
        
        try:
            print(f"正在获取新闻详情: {url}")
            response = self.session.get(url, timeout=15)
            response = self.fix_encoding(response)
            soup = BeautifulSoup(response.text, 'html.parser')
            
            # 提取标题
            title = self.extract_title(soup, link_text)
            
            # 提取时间
            publish_time = self.extract_publish_time(soup, url)
            
            # 提取内容
            content = self.extract_clean_content(soup)
            
            # 检查内容质量
            if not self.is_quality_content(content):
                print(f"内容质量差，跳过: {url}")
                return None
            
            return News(
                title=title,
                time=publish_time,
                resource="中国科学院海洋研究所",
                content=content,
                link=url
            )
            
        except Exception as e:
            print(f"获取新闻详情错误 {url}: {e}")
            return None
    
    def crawl_new_news_only(self) -> List[Dict[str, Any]]:
        """只爬取新的新闻并保存到单一文件"""
        print("开始增量爬取海洋新闻...")
        
        # 加载现有数据
        existing_data = self.load_existing_data()
        print(f"已有 {len(existing_data)} 条新闻数据")
        
        # 获取新的新闻链接
        new_news_links = self.get_new_news_links()
        print(f"\n总共找到 {len(new_news_links)} 个新新闻链接")
        
        if not new_news_links:
            print("没有找到新的新闻链接")
            return existing_data
        
        # 爬取新闻详情
        new_news = []
        skipped_count = 0
        
        for i, url_info in enumerate(new_news_links):
            print(f"\n[{i+1}/{len(new_news_links)}] 爬取新新闻: {url_info['url']}")
            news = self.get_news_detail(url_info)
            
            if news is None:
                skipped_count += 1
                continue
                
            new_news.append(news.to_dict())
            
            print(f"标题: {news.title}")
            print(f"时间: {news.time}")
            print(f"内容长度: {len(news.content)}")
            
            time.sleep(1)
        
        # 合并数据
        all_news = existing_data + new_news
        
        # 保存到单一文件
        try:
            with open(self.output_file, 'w', encoding='utf-8') as f:
                json.dump(all_news, f, ensure_ascii=False, indent=2)
            print(f"\n保存成功！文件: {self.output_file}")
            print(f"总新闻数: {len(all_news)}，新增: {len(new_news)}，跳过低质量内容: {skipped_count}")
                
        except Exception as e:
            print(f"保存文件失败: {e}")
        
        return all_news

def main():
    """主函数"""
    spider = QDIOOceanNewsSpider()
    
    try:
        # 只爬取新新闻
        news_data = spider.crawl_new_news_only()
        
        # 显示统计信息
        if news_data:
            print(f"\n爬取统计:")
            print(f"总新闻数: {len(news_data)}")
            
            # 统计有内容和无内容的新闻
            with_content = [n for n in news_data if n['content'] and len(n['content']) > 100]
            without_content = [n for n in news_data if not n['content'] or len(n['content']) <= 100]
            
            print(f"有内容的新闻: {len(with_content)} 条")
            print(f"无内容的新闻: {len(without_content)} 条")
            
            if len(with_content) > 0:
                print(f"\n最新5条有内容的新闻:")
                for i, news in enumerate(with_content[-5:]):
                    print(f"  {i+1}. {news['title']} - {news['time']}")
        else:
            print("没有爬取到任何新闻数据")
            
    except Exception as e:
        print(f"爬虫运行错误: {e}")

if __name__ == "__main__":
    main()