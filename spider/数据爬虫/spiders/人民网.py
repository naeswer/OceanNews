import requests
from bs4 import BeautifulSoup
import json
import datetime
import os
import re
import time
from urllib.parse import urljoin

# 定义新闻数据结构
class News:
    def __init__(self, title, time, content, link):
        self.title = title
        self.time = time
        self.content = content
        self.link = link
    
    def to_dict(self):
        return {
            "title": self.title,
            "time": self.time,
            "resource": "人民网",
            "content": self.content,
            "link": self.link
        }

def fix_encoding(text):
    """修复编码问题"""
    if not text:
        return text
    
    try:
        if isinstance(text, bytes):
            for encoding in ['gbk', 'gb2312', 'utf-8', 'latin-1']:
                try:
                    return text.decode(encoding)
                except:
                    continue
            return text.decode('utf-8', errors='ignore')
        
        if '�' in text:
            for encoding in ['gbk', 'gb2312', 'utf-8']:
                try:
                    return text.encode('latin-1').decode(encoding)
                except:
                    continue
    except:
        pass
    
    return text

def format_time(time_str):
    """将时间格式化为标准格式"""
    if not time_str:
        return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    
    try:
        # 从URL中提取时间
        match = re.search(r'/n1/(\d{4})/(\d{2})(\d{2})/', time_str)
        if match:
            year, month, day = match.groups()
            return f"{year}-{month}-{day} 12:00:00"
        
        return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    except:
        return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")

def load_existing_news(filename):
    """加载已存在的新闻数据"""
    if os.path.exists(filename):
        with open(filename, 'r', encoding='utf-8') as f:
            try:
                return json.load(f)
            except:
                return []
    return []

def save_news(news_list, filename):
    """保存新闻数据到文件"""
    with open(filename, 'w', encoding='utf-8') as f:
        json.dump(news_list, f, ensure_ascii=False, indent=2)

def is_marine_related(text):
    """判断文本是否与海洋相关 - 放宽条件"""
    if not text:
        return False
    
    marine_keywords = ['海洋', '海域', '海水', '海岛', '海岸', '海上', '海洋经济', 
                      '海洋生态', '海洋环境', '海洋保护', '海洋污染', '海洋资源',
                      '渔船', '渔业', '珊瑚', '红树林', '滨海', '深海', '远洋',
                      '渤海', '黄海', '东海', '南海', '太平洋', '珊瑚礁', '海岸线',
                      '海岛', '海浪', '海啸', '台风', '飓风', '海警', '海事', '海运',
                      '港口', '航道', '养殖', '捕捞', '赤潮', '海陵岛', '海潮',
                      '江河', '河流', '湖泊', '水库', '湿地', '水资源', '水质',
                      '环境保护', '生态', '环保', '污染', '治理', '气候', '气象']
    
    # 修复编码后再判断
    text = fix_encoding(text)
    text = text.lower()
    
    return any(keyword in text for keyword in marine_keywords)

def get_page_urls(base_url, max_pages=1000000):
    """获取分页URL"""
    page_urls = [base_url]  # 第一页
    
    # 尝试获取后续分页
    for page in range(2, max_pages + 1):
        if page == 2:
            page_url = urljoin(base_url, "index2.html")
        else:
            page_url = urljoin(base_url, f"index{page}.html")
        page_urls.append(page_url)
    
    return page_urls

def extract_news_links_from_page(url, headers):
    """从单个页面提取新闻链接"""
    try:
        print(f"正在提取页面: {url}")
        response = requests.get(url, headers=headers, timeout=15)
        response.encoding = response.apparent_encoding
        
        soup = BeautifulSoup(response.text, 'html.parser')
        news_links = []
        
        # 1. 提取轮播图新闻
        carousel_links = soup.select('#box1 ul li a')
        for link in carousel_links:
            href = link.get('href')
            title = fix_encoding(link.get_text().strip())
            if href and title:
                full_url = urljoin(url, href)
                news_links.append((full_url, title, "轮播图"))
        
        # 2. 提取环保要闻
        important_news = soup.select('ul.p1_3 li a')
        for link in important_news:
            href = link.get('href')
            title = fix_encoding(link.get_text().strip())
            if href and title:
                full_url = urljoin(url, href)
                news_links.append((full_url, title, "环保要闻"))
        
        # 3. 提取主要新闻区域
        main_news = soup.select('div.hdNews strong a')
        for link in main_news:
            href = link.get('href')
            title = fix_encoding(link.get_text().strip())
            if href and title:
                full_url = urljoin(url, href)
                news_links.append((full_url, title, "主要新闻"))
        
        # 4. 提取所有新闻链接（通过URL模式）
        all_links = soup.find_all('a', href=re.compile(r'/n1/\d{4}/\d{4}/c\d+-\d+\.html'))
        for link in all_links:
            href = link.get('href')
            title = fix_encoding(link.get_text().strip())
            if href and title and len(title) > 5:
                full_url = urljoin(url, href)
                # 避免重复
                if not any(url == full_url for url, _, _ in news_links):
                    news_links.append((full_url, title, "其他新闻"))
        
        # 去重
        unique_links = []
        seen_urls = set()
        for url, title, category in news_links:
            if url not in seen_urls:
                unique_links.append((url, title, category))
                seen_urls.add(url)
        
        print(f"从该页面提取到 {len(unique_links)} 条新闻")
        return unique_links
        
    except Exception as e:
        print(f"提取页面 {url} 时出错: {e}")
        return []

def get_news_detail(url, headers):
    """获取新闻详情内容"""
    try:
        print(f"正在访问: {url}")
        response = requests.get(url, headers=headers, timeout=15)
        
        # 自动检测编码
        response.encoding = response.apparent_encoding
        content_text = fix_encoding(response.text)
        soup = BeautifulSoup(content_text, 'html.parser')
        
        # 提取标题
        title = ""
        title_selectors = ['h1', '.text_title h1', '.article-header h1', 'title']
        for selector in title_selectors:
            title_elem = soup.select_one(selector)
            if title_elem:
                title = fix_encoding(title_elem.get_text().strip())
                if title and title != "人民网":
                    break
        
        # 提取内容
        content = ""
        content_selectors = [
            'div.text_content',
            '#rwb_zw',
            '.article-content',
            '.content',
            'div.pages_content',
            'div#ozoom',
            'div.article-text',
            'div.content_main'
        ]
        
        for selector in content_selectors:
            content_elem = soup.select_one(selector)
            if content_elem:
                # 移除脚本和样式
                for elem in content_elem.select('script, style, .editor, .share, .comment, .ad'):
                    elem.decompose()
                
                content = fix_encoding(content_elem.get_text().strip())
                content = re.sub(r'\s+', ' ', content)
                
                if content and len(content) > 50:
                    break
        
        # 如果还是没找到内容，尝试提取页面中的长文本段落
        if not content or len(content) < 50:
            paragraphs = soup.find_all('p')
            text_blocks = []
            for p in paragraphs:
                text = fix_encoding(p.get_text().strip())
                if len(text) > 30:
                    text_blocks.append(text)
            
            if text_blocks:
                content = ' '.join(text_blocks)
                content = re.sub(r'\s+', ' ', content)
        
        # 提取时间
        time_str = ""
        # 从URL提取
        match = re.search(r'/n1/(\d{4})/(\d{2})(\d{2})/', url)
        if match:
            year, month, day = match.groups()
            time_str = f"{year}年{month}月{day}日"
        
        # 从页面中查找时间
        time_elements = soup.find_all(string=re.compile(r'\d{4}[-年]\d{1,2}[-月]\d{1,2}'))
        for elem in time_elements:
            time_match = re.search(r'\d{4}[-年]\d{1,2}[-月]\d{1,2}', elem)
            if time_match:
                time_str = time_match.group()
                break
        
        return title, time_str, content
        
    except Exception as e:
        print(f"获取新闻详情失败: {e}")
        return "", "", ""

def crawl_multiple_sources():
    """从多个来源爬取新闻"""
    base_urls = [
        "http://env.people.com.cn/",  # 环保频道
        "http://env.people.com.cn/GB/74877/index.html",  # 环保新闻栏目
    ]
    
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
        'Accept-Language': 'zh-CN,zh;q=0.8,en-US;q=0.5,en;q=0.3',
    }
    
    all_news_links = []
    
    for base_url in base_urls:
        print(f"\n正在处理来源: {base_url}")
        
        # 获取分页URL
        page_urls = get_page_urls(base_url, max_pages=3000)  # 爬取3页
        
        for page_url in page_urls:
            try:
                news_links = extract_news_links_from_page(page_url, headers)
                all_news_links.extend(news_links)
                print(f"从 {page_url} 获取到 {len(news_links)} 条新闻")
                time.sleep(1)  # 延时避免请求过快
            except Exception as e:
                print(f"处理页面 {page_url} 时出错: {e}")
                continue
    
    # 去重
    unique_links = []
    seen_urls = set()
    for url, title, category in all_news_links:
        if url not in seen_urls:
            unique_links.append((url, title, category))
            seen_urls.add(url)
    
    print(f"\n=== 总共获取到 {len(unique_links)} 条新闻链接 ===")
    
    # 按分类统计
    categories = {}
    for _, title, category in unique_links:
        categories[category] = categories.get(category, 0) + 1
    
    for category, count in categories.items():
        print(f"{category}: {count} 条")
    
    return unique_links

def crawl_people_marine_news():
    """爬取人民网环保频道的海洋相关新闻"""
    filename = "ocean_news.json"
    
    # 加载已存在的新闻
    existing_news = load_existing_news(filename)
    existing_links = set([news['link'] for news in existing_news])
    
    # 新的新闻列表
    new_news_list = []
    
    headers = {
        'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36',
        'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8',
    }
    
    try:
        # 从多个来源获取新闻链接
        all_news_links = crawl_multiple_sources()
        
        # 爬取新闻详情
        success_count = 0
        total_count = len(all_news_links)
        
        print(f"\n开始爬取 {total_count} 条新闻的详情...")
        
        for i, (url, title, category) in enumerate(all_news_links):
            print(f"\n[{i+1}/{total_count}] {category}: {title}")
            
            # 检查是否已存在
            if url in existing_links:
                print("已存在，跳过")
                continue
            
            detail_title, time_str, content = get_news_detail(url, headers)
            
            # 使用详情页标题或列表页标题
            if not detail_title or detail_title == "人民网":
                detail_title = title
            
            # 检查内容
            if not content:
                print("❌ 内容为空")
                continue
            
            if len(content) < 30:
                print(f"❌ 内容过短: {len(content)} 字符")
                continue
            
            # 放宽判断条件：标题或内容包含环境/海洋关键词
            title_related = is_marine_related(detail_title)
            content_related = is_marine_related(content)
            
            if not title_related and not content_related:
                print("❌ 内容与环境/海洋无关")
                # 显示内容前100字符帮助判断
                print(f"内容预览: {content[:100]}...")
                continue
            
            print(f"✅ 相关: 标题包含={title_related}, 内容包含={content_related}")
            
            formatted_time = format_time(time_str if time_str else url)
            
            # 创建新闻对象
            news = News(
                title=detail_title,
                time=formatted_time,
                content=content[:1500] + "..." if len(content) > 1500 else content,
                link=url
            )
            
            new_news_list.append(news.to_dict())
            success_count += 1
            print("✅ 成功爬取")
            
            # 保存进度（每5条保存一次）
            if success_count % 5 == 0:
                temp_news = new_news_list + existing_news
                save_news(temp_news, f"temp_{filename}")
                print(f"已保存临时进度: {success_count} 条")
            
            time.sleep(1)  # 延时
        
        # 合并数据
        all_news = new_news_list + existing_news
        
        # 保存数据
        save_news(all_news, filename)
        
        print(f"\n=== 爬取完成 ===")
        print(f"成功爬取: {success_count} 条新闻")
        print(f"总计: {len(all_news)} 条新闻")
        print(f"数据已保存到: {filename}")
        
        return all_news
        
    except Exception as e:
        print(f"爬取过程中出错: {e}")
        return existing_news

def main():
    """主函数"""
    print("开始大规模爬取人民网环保频道新闻...")
    print("=" * 70)
    print("将爬取多个页面和栏目的新闻")
    print("=" * 70)
    
    start_time = time.time()
    news_data = crawl_people_marine_news()
    end_time = time.time()
    
    print(f"\n爬取耗时: {end_time - start_time:.2f} 秒")
    
    if news_data:
        print(f"\n成功爬取 {len(news_data)} 条新闻")
        
        # 统计海洋相关新闻
        marine_count = 0
        for news in news_data:
            if is_marine_related(news['title']) or is_marine_related(news['content']):
                marine_count += 1
        
        print(f"其中海洋相关新闻: {marine_count} 条")
        
        print("\n最新10条新闻:")
        print("-" * 70)
        for i, news in enumerate(news_data[:10]):
            print(f"{i+1}. {news['title']}")
            print(f"   时间: {news['time']}")
            print(f"   资源: {news['resource']}")
            print(f"   内容预览: {news['content'][:80]}...")
            print()
    else:
        print("没有爬取到任何新闻数据")

if __name__ == "__main__":
    main()