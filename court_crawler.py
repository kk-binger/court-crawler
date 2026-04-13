#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
中国裁判文书网爬虫脚本
功能：搜索关键词，爬取搜索结果及二级页面内容，保存为MD格式

使用方法：
    python court_crawler.py [关键词] [最大页数]
示例：
    python court_crawler.py 法答网 3
"""

import os
import re
import sys
import time
import json
import hashlib
import logging
from urllib.parse import quote, urljoin
from pathlib import Path

try:
    import requests
    from bs4 import BeautifulSoup
except ImportError:
    print("请先安装依赖：pip install requests beautifulsoup4")
    sys.exit(1)

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

# ============== 配置区域 ==============
BASE_URL = "https://www.court.gov.cn"
SEARCH_URL = f"{BASE_URL}/search.html"
OUTPUT_DIR = Path("E:/claude/法答网脚本/输出")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}

REQUEST_DELAY = 2  # 请求间隔（秒）


def get_html(url: str, retries: int = 3) -> str:
    """获取网页HTML内容"""
    for attempt in range(retries):
        try:
            response = requests.get(url, headers=HEADERS, timeout=30)
            response.raise_for_status()
            response.encoding = response.apparent_encoding or 'utf-8'
            return response.text
        except Exception as e:
            logger.warning(f"获取 {url} 失败 (尝试 {attempt + 1}/{retries}): {e}")
            time.sleep(3)
    logger.error(f"获取 {url} 最终失败")
    return ""


def extract_search_results(html: str) -> list:
    """从搜索结果页面提取文章列表"""
    soup = BeautifulSoup(html, 'html.parser')
    results = []

    # 搜索结果在 div.search_list ul li 中
    items = soup.select('div.search_list ul li')
    for item in items:
        link = item.select_one('a[title]')
        if not link:
            continue

        title = link.get('title', '') or link.get_text(strip=True)
        href = link.get('href', '')

        if not href or not title:
            continue

        # 获取摘要
        span = item.select_one('span')
        summary = span.get_text(strip=True) if span else ""

        # 获取日期
        date_elem = item.select_one('i.date')
        date = date_elem.get_text(strip=True) if date_elem else ""

        # 构建完整URL
        if href.startswith('/'):
            full_url = BASE_URL + href
        elif href.startswith('http'):
            full_url = href
        else:
            continue

        results.append({
            'title': title[:200],
            'url': full_url,
            'summary': summary[:500],
            'date': date
        })

    return results


def extract_content(html: str, url: str) -> dict:
    """从详情页面提取内容"""
    soup = BeautifulSoup(html, 'html.parser')

    # 获取标题
    title_elem = soup.select_one('div.detail div.title')
    title = title_elem.get_text(strip=True) if title_elem else ""

    if not title:
        title = soup.title.string if soup.title else "无标题"

    # 获取发布时间和来源
    date = ""
    source = ""
    message_items = soup.select('div.detail_mes ul.message li')
    for i, li in enumerate(message_items):
        text = li.get_text(strip=True)
        if '来源' in text:
            source = text.replace('来源：', '')
        elif '发布时间' in text:
            date = text.replace('发布时间：', '')

    # 获取正文内容 - 使用div.txt直接获取
    content_elem = soup.select_one('div.detail div.txt')
    if content_elem:
        # 获取内部所有文本，保留换行
        content = content_elem.get_text(separator='\n', strip=True)
    else:
        content = ""

    # 获取责任编辑
    editor = ""
    editor_elem = soup.select_one('div.txt_etr span')
    if editor_elem:
        editor = editor_elem.get_text(strip=True).replace('责任编辑：', '')

    return {
        'title': title[:200],
        'content': content[:50000],
        'date': date,
        'source': source,
        'editor': editor,
        'url': url
    }


def sanitize_filename(name: str) -> str:
    """清理文件名中的非法字符"""
    illegal_chars = r'[<>:"/\\|?*]'
    name = re.sub(illegal_chars, '_', name)
    name = name.replace(' ', '_')
    return name[:80] if len(name) > 80 else name


def save_as_md(data: dict, folder: Path) -> Path:
    """保存为MD格式"""
    # 生成文件名
    title_hash = hashlib.md5(data['url'].encode()).hexdigest()[:8]
    filename = f"{sanitize_filename(data['title'])}_{title_hash}.md"
    file_path = folder / filename

    # 构建MD内容
    md_content = f"""---
title: {data['title']}
date: {data.get('date', 'N/A')}
source: {data.get('source', 'N/A')}
editor: {data.get('editor', 'N/A')}
url: {data['url']}
---

# {data['title']}

{data['content']}

---
来源: {data.get('url', 'N/A')}
"""

    file_path.write_text(md_content, 'utf-8')
    return file_path


def crawl_keyword(keyword: str, max_pages: int = 3) -> list:
    """爬取关键词搜索结果"""
    logger.info(f"开始爬取关键词: {keyword}")

    # 创建输出目录
    folder = OUTPUT_DIR / sanitize_filename(keyword)
    folder.mkdir(parents=True, exist_ok=True)

    saved_files = []
    total_results = 0

    # 爬取多页
    for page in range(1, max_pages + 1):
        logger.info(f"正在处理第 {page}/{max_pages} 页...")

        # 构建搜索URL
        if page == 1:
            search_url = f"{SEARCH_URL}?content={quote(keyword)}"
        else:
            search_url = f"{SEARCH_URL}?content={quote(keyword)}&page={page}"

        html = get_html(search_url)
        if not html:
            logger.warning(f"第 {page} 页获取失败")
            continue

        # 提取搜索结果
        results = extract_search_results(html)
        logger.info(f"第 {page} 页找到 {len(results)} 个结果")

        if not results:
            logger.info("没有更多结果，停止爬取")
            break

        total_results += len(results)

        # 爬取每个结果的详情页
        for i, result in enumerate(results):
            logger.info(f"  爬取 {i+1}/{len(results)}: {result['title'][:30]}...")

            detail_html = get_html(result['url'])
            if not detail_html:
                continue

            # 提取内容
            content_data = extract_content(detail_html, result['url'])

            # 保存
            file_path = save_as_md(content_data, folder)
            saved_files.append(file_path)
            logger.info(f"    ��保存: {file_path.name}")

            time.sleep(REQUEST_DELAY)

    logger.info(f"爬取完成！共找到 {total_results} 个结果，保存 {len(saved_files)} 个文件")
    return saved_files


def main():
    """主函数"""
    if len(sys.argv) < 2:
        keyword = "法答网"
    else:
        keyword = sys.argv[1]

    max_pages = int(sys.argv[2]) if len(sys.argv) > 2 else 3

    print(f"""
╔═══════════════════════════════════════╗
║      中国裁判文书网爬虫脚本              ║
╠═══════════════════════════════════════╣
║  关键词: {keyword:<25}║
║  最大页数: {max_pages:<23}║
║  输出目录: {str(OUTPUT_DIR):<25}║
╚═══════════════════════════════════════╝
    """)

    try:
        files = crawl_keyword(keyword, max_pages)
        print(f"\n成功保存 {len(files)} 个文件到: {OUTPUT_DIR}")
    except Exception as e:
        logger.error(f"爬取失败: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()