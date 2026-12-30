'''
联网搜索工具：通过 Bing 公开搜索结果页抓取网页资料（无需额外 API Key）。
Web search helper: fetch web results from Bing's public HTML search page
(no extra API key required).

安全约束 / Safety constraints:
    - 仅访问固定 Bing 域名，校验解析到公网地址；
    - 超时、响应大小上限、只返回标题 / URL / 摘要；
    - 不记录 / 不拼接敏感信息到日志。
'''
from __future__ import annotations

import ipaddress
import re
import socket
from html import unescape
from urllib.parse import quote_plus, urlparse

import requests

SEARCH_ENDPOINT = 'https://cn.bing.com/search'
HTTP_TIMEOUT = (5, 15)
MAX_RESPONSE_BYTES = 1_500_000
MAX_QUERY_LENGTH = 200
MAX_TITLE_LENGTH = 200
MAX_SNIPPET_LENGTH = 400

_HEADERS = {
    'User-Agent': (
        'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 '
        '(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36'
    ),
    'Accept': 'text/html,application/xhtml+xml;q=0.9,*/*;q=0.8',
    'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
}

_RESULT_BLOCK_RE = re.compile(
    r'<li[^>]+class="[^"]*\bb_algo\b[^"]*"[^>]*>(.*?)</li>', re.S | re.I
)
_LINK_RE = re.compile(
    r'<h2[^>]*>\s*<a[^>]+href="([^"]+)"[^>]*>(.*?)</a>', re.S | re.I
)
_SNIPPET_RE = re.compile(r'<p[^>]*>(.*?)</p>', re.S | re.I)
_TAG_RE = re.compile(r'<[^>]+>')


class SearchError(Exception):
    '''联网搜索失败（消息为中文，交给 i18n 翻译）。'''

    def __init__(self, message: str, status_code: int = 502):
        super().__init__(message)
        self.status_code = status_code


def _host_is_public(hostname: str) -> bool:
    '''解析域名并确认全部为公网地址（SSRF 防护）。'''
    if not hostname:
        return False
    try:
        infos = socket.getaddrinfo(hostname, None)
    except socket.gaierror:
        return False
    for info in infos:
        try:
            ip = ipaddress.ip_address(info[4][0])
        except ValueError:
            return False
        if (ip.is_private or ip.is_loopback or ip.is_link_local
                or ip.is_reserved or ip.is_multicast or ip.is_unspecified):
            return False
    return True


def _clean_text(raw: str, limit: int) -> str:
    text = unescape(_TAG_RE.sub(' ', raw or ''))
    text = re.sub(r'\s+', ' ', text).strip()
    if len(text) > limit:
        text = text[:limit].rstrip()
    return text


def _valid_result_url(url: str) -> bool:
    try:
        parsed = urlparse(url)
    except Exception:
        return False
    if parsed.scheme not in ('http', 'https'):
        return False
    return bool(parsed.netloc)


def parse_bing_html(html: str, limit: int = 3) -> list[dict]:
    '''从 Bing 搜索结果页 HTML 提取标题 / URL / 摘要。
    Extract titles, URLs and snippets from a Bing results page.'''
    results: list[dict] = []
    seen: set[str] = set()
    for block in _RESULT_BLOCK_RE.findall(html or ''):
        link = _LINK_RE.search(block)
        if not link:
            continue
        raw_url = unescape(link.group(1)).strip()
        if not _valid_result_url(raw_url):
            continue
        url = raw_url
        if url in seen:
            continue
        title = _clean_text(link.group(2), MAX_TITLE_LENGTH)
        if not title:
            continue
        snippet_match = _SNIPPET_RE.search(block)
        snippet = _clean_text(snippet_match.group(1), MAX_SNIPPET_LENGTH) if snippet_match else ''
        seen.add(url)
        results.append({'title': title, 'url': url, 'snippet': snippet})
        if len(results) >= max(1, int(limit)):
            break
    return results


def search_web(query: str, limit: int = 3) -> list[dict]:
    '''搜索网页并返回 [{title, url, snippet}]；失败抛出 SearchError。'''
    q = (query or '').strip()
    if not q:
        return []
    if len(q) > MAX_QUERY_LENGTH:
        q = q[:MAX_QUERY_LENGTH]

    parsed = urlparse(SEARCH_ENDPOINT)
    if not _host_is_public(parsed.hostname or ''):
        raise SearchError('联网搜索失败，请稍后重试')

    url = f'{SEARCH_ENDPOINT}?q={quote_plus(q)}'
    try:
        resp = requests.get(
            url,
            headers=_HEADERS,
            timeout=HTTP_TIMEOUT,
            stream=True,
            allow_redirects=True,
        )
    except requests.RequestException:
        raise SearchError('联网搜索失败，请稍后重试')

    try:
        if resp.status_code != 200:
            raise SearchError('联网搜索失败，请稍后重试')
        chunks: list[bytes] = []
        size = 0
        for chunk in resp.iter_content(chunk_size=16384):
            if not chunk:
                continue
            size += len(chunk)
            if size > MAX_RESPONSE_BYTES:
                break
            chunks.append(chunk)
        html = b''.join(chunks).decode('utf-8', errors='replace')
    except requests.RequestException:
        raise SearchError('联网搜索失败，请稍后重试')
    finally:
        resp.close()

    return parse_bing_html(html, limit=limit)
