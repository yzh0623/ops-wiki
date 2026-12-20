'''
外链图片本地化：把 Markdown / Word 里的外部图片下载到本地图片目录，并改写为本地相对路径。
Remote image localisation: download pictures referenced by external URLs into the
local image directory and rewrite the Markdown to use the local copy.

为什么需要 / Why:
    从公众号、语雀等站点导入的文章，正文里的图片是外链。外链会被防盗链、
    过期签名或站点下线破坏，浏览器直接打开时经常一片空白。落盘到本地后
    `/images/...` 由本站统一鉴权托管，导入即稳定。
    Imported articles point at third-party CDNs. Those links break over time
    (hot-link protection, expiring signatures, sites going offline), so the
    pictures are downloaded once and served by this app instead.

约束 / Constraints:
    - 下载失败不阻断导入：保留原始外链，交给用户后续重试
      A failed download never blocks the import; the original URL is kept.
    - 只接受 http/https，且拒绝解析到内网/回环地址的 URL（SSRF 防护）
      Only http/https is fetched, and hosts resolving to private/loopback
      addresses are rejected (basic SSRF protection).
    - 单张图片有大小上限，整篇有时间预算，避免一篇巨型文章拖死请求
      Per-image size cap and a per-document time budget keep one huge article
      from stalling the request forever.
'''
from __future__ import annotations

import ipaddress
import logging
import re
import socket
import time
from dataclasses import dataclass, field
from typing import Callable
from urllib.parse import urljoin, urlsplit, urlunsplit
from concurrent.futures import ThreadPoolExecutor, as_completed

import requests

logger = logging.getLogger(__name__)

# 单张图片上限 20MB：公众号长图通常 < 10MB，超过多半是误链或压缩包
# 20MB per image: long WeChat pictures are usually below 10MB
MAX_IMAGE_BYTES = 20 * 1024 * 1024
# (连接超时, 读取超时) 秒 / (connect, read) timeout in seconds
HTTP_TIMEOUT = (5, 20)
# 并发下载数：CDN 一般能给到 6 路而不被限流
# Parallel downloads; 6 is comfortable for public CDNs
MAX_WORKERS = 6
# 单篇文档的下载时间预算（秒），超时后剩余外链保持原样
# Time budget per document in seconds; the rest stay external afterwards
DEFAULT_TIME_BUDGET = 120
MAX_REDIRECTS = 5
MAX_FAILURES_REPORTED = 50

# 常见浏览器 UA：部分 CDN 对 requests 默认 UA 直接 403
# A browser UA: some CDNs answer 403 to the default requests UA
USER_AGENT = (
    'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) '
    'AppleWebKit/537.36 (KHTML, like Gecko) '
    'Chrome/131.0.0.0 Safari/537.36'
)
BASE_HEADERS = {
    'User-Agent': USER_AGENT,
    'Accept': 'image/avif,image/webp,image/apng,image/svg+xml,image/*,*/*;q=0.8',
    'Accept-Language': 'zh-CN,zh;q=0.9,en;q=0.8',
}

# 与编辑器上传一致的图片格式白名单
# Same allow-list as the editor upload endpoint
ALLOWED_EXTS = {'.png', '.jpg', '.jpeg', '.gif', '.webp', '.bmp', '.svg'}


@dataclass
class LocalizeReport:
    '''单篇文档的外链图片处理结果 / Result of one document's localisation.'''

    images: int = 0          # 识别到的外链图片数 / external image URLs found
    saved: int = 0           # 成功落盘数 / downloaded and stored
    failed: int = 0          # 失败（保留外链）/ kept external
    bytes: int = 0           # 下载字节数 / downloaded bytes
    failures: list[str] = field(default_factory=list)  # 失败原因摘要 / reasons

    def as_dict(self) -> dict:
        return {
            'images': self.images,
            'saved': self.saved,
            'failed': self.failed,
            'bytes': self.bytes,
            'failures': self.failures,
        }


# ─── Markdown 语法匹配 / Markdown syntax patterns ───

# ![alt](url) 与 ![alt](<url> "title")；url 里不允许再出现空白或右括号
# ![alt](url) and ![alt](<url> "title"); URL excludes whitespace and ")"
INLINE_IMG_RE = re.compile(
    r'!\[([^\]]*)\]\(\s*(<[^>]*>|[^)\s]+)(\s+(?:"[^"]*"|\'[^\']*\'|\([^)]*\)))?\s*\)'
)

# <img ... src="url" ...>：只替换 src，保留其余属性
# <img src="...">: replace only the src value, keeping other attributes
HTML_IMG_RE = re.compile(r'(<img\b[^>]*?\bsrc\s*=\s*)(["\'])(.*?)\2', re.IGNORECASE)

# 引用式图片：![alt][id] / ![alt][]（空 id 时用 alt 作为 id）
# Reference-style image uses: ![alt][id], with an empty id falling back to alt
REF_IMG_USE_RE = re.compile(r'!\[([^\]]*)\]\[([^\]]*)\]')

# 引用定义行：[id]: url "title"
# Reference definition line: [id]: url "title"
REF_DEF_RE = re.compile(
    r'^([ \t]{0,3}\[([^\]]+)\]:[ \t]*)(<[^>]*>|\S+)([ \t]+(?:"[^"]*"|\'[^\']*\'|\([^)]*\)))?[ \t]*$',
    re.MULTILINE,
)

# 行内代码，避免把代码示例里的「图片语法」也下载了
# Inline code spans, so image syntax inside code examples is left alone
INLINE_CODE_RE = re.compile(r'(`+)([^\n]*?)\1')
CODE_PLACEHOLDER = '\u0000CODE%d\u0000'


# ─── 工具函数 / Helpers ───

def _clean_url(url: str) -> str:
    '''去掉尖括号、协议相对前缀与片段，返回可直接请求的 URL。
    Strip angle brackets, protocol-relative prefix and fragment; return a fetchable URL.'''
    url = (url or '').strip()
    if url.startswith('<') and url.endswith('>'):
        url = url[1:-1].strip()
    if url.startswith('//'):
        url = 'https:' + url
    # 片段（#imgIndex=…）只对浏览器有意义，下载时去掉
    # Fragments are browser-only; strip them before fetching
    return url.split('#', 1)[0]


def _is_remote(url: str) -> bool:
    return bool(re.match(r'^https?://', url, re.IGNORECASE))


def _url_without_fragment(url: str) -> str:
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, parts.path, parts.query, ''))


def _split_code_fences(text: str) -> list[tuple[bool, str]]:
    '''按围栏代码块切分文本，返回 [(是否代码块, 片段)]。
    Split text by fenced code blocks, returning [(is_code, chunk)].'''
    lines = text.splitlines(keepends=True)
    chunks: list[tuple[bool, str]] = []
    buf: list[str] = []
    in_code = False
    fence_char = ''
    fence_len = 0

    for line in lines:
        stripped = line.lstrip(' \t')
        m = re.match(r'(`{3,}|~{3,})', stripped)
        if not in_code:
            if m and len(line) - len(stripped) <= 3:
                if buf:
                    chunks.append((False, ''.join(buf)))
                    buf = []
                buf.append(line)
                in_code = True
                fence_char = m.group(1)[0]
                fence_len = len(m.group(1))
            else:
                buf.append(line)
            continue

        buf.append(line)
        if m and m.group(1)[0] == fence_char and len(m.group(1)) >= fence_len:
            if stripped[m.end():].strip() == '':
                chunks.append((True, ''.join(buf)))
                buf = []
                in_code = False
                fence_char = ''
                fence_len = 0

    if buf:
        chunks.append((in_code, ''.join(buf)))
    return chunks


def _mask_inline_code(text: str) -> tuple[str, list[str]]:
    '''把行内代码替换成占位符，返回 (掩码文本, 原文片段)。
    Replace inline code spans with placeholders, returning (masked text, snippets).'''
    codes: list[str] = []

    def repl(m: re.Match) -> str:
        codes.append(m.group(0))
        return CODE_PLACEHOLDER % (len(codes) - 1)

    return INLINE_CODE_RE.sub(repl, text), codes


def _unmask_inline_code(text: str, codes: list[str]) -> str:
    for i, code in enumerate(codes):
        text = text.replace(CODE_PLACEHOLDER % i, code)
    return text


# ─── 下载 / Download ───

def _sniff_image_ext(data: bytes) -> str | None:
    '''
    按魔数识别图片格式，识别不了返回 None。
    SVG 是文本格式，靠开头是否含 <svg 判断。返回的扩展名都在白名单内。
    Identify the image format from magic bytes, returning None when unknown.
    SVG is textual and detected by an <svg> tag; every returned extension is allow-listed.
    '''
    if data.startswith(b'\x89PNG\r\n\x1a\n'):
        return '.png'
    if data.startswith(b'\xff\xd8\xff'):
        return '.jpg'
    if data[:6] in (b'GIF87a', b'GIF89a'):
        return '.gif'
    if data[:4] == b'RIFF' and data[8:12] == b'WEBP':
        return '.webp'
    if data[:2] == b'BM':
        return '.bmp'
    head = data[:4096].lstrip()
    if head.startswith(b'<?xml') or head.startswith(b'<svg') or head.startswith(b'<!--'):
        if b'<svg' in data[:8192].lower():
            return '.svg'
    return None


def _host_is_public(hostname: str) -> bool:
    '''解析域名，确认所有地址都是公网地址（SSRF 防护）。
    Resolve the hostname and verify every address is public (SSRF guard).'''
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


def _request_once(url: str, use_env_proxy: bool):
    '''带浏览器 UA 发一次 GET；use_env_proxy 控制是否读取 HTTP(S)_PROXY。'''
    session = requests.Session()
    session.trust_env = use_env_proxy
    try:
        resp = session.get(
            url,
            headers=BASE_HEADERS,
            timeout=HTTP_TIMEOUT,
            stream=True,
            allow_redirects=False,
        )
        return session, resp
    except requests.RequestException:
        session.close()
        raise


def _fetch_image(url: str) -> tuple[bytes | None, str, str]:
    '''
    下载一张图片，返回 (字节, 扩展名, 失败原因)。
    失败时前两项为 None / ''，失败原因用于统计，不含请求头等敏感信息。
    Download one image, returning (bytes, extension, failure reason).
    On failure the first two are None / ''; reasons contain no sensitive headers.
    '''
    current = _clean_url(url)
    if not _is_remote(current):
        return None, '', 'not_http'

    for _ in range(MAX_REDIRECTS + 1):
        parts = urlsplit(current)
        if parts.scheme not in ('http', 'https') or not _host_is_public(parts.hostname or ''):
            return None, '', 'blocked_host'

        # 优先直连：本机配置的全局代理经常失效，直连 CDN 更可靠；
        # 直连失败后再退回环境变量里的代理（跨境外网场景）。
        # Direct first (a stale system proxy is common), then fall back to the
        # HTTP(S)_PROXY environment variables for sites that need them.
        resp = None
        session = None
        last_error = ''
        for use_env_proxy in (False, True):
            try:
                session, resp = _request_once(current, use_env_proxy)
                break
            except requests.RequestException as exc:
                last_error = exc.__class__.__name__

        if resp is None:
            return None, '', f'network:{last_error or "unknown"}'

        try:
            if resp.status_code in (301, 302, 303, 307, 308):
                location = resp.headers.get('Location', '')
                if not location:
                    return None, '', f'http_{resp.status_code}'
                current = urljoin(current, location)
                continue

            if resp.status_code != 200:
                return None, '', f'http_{resp.status_code}'

            length = resp.headers.get('Content-Length')
            if length and length.isdigit() and int(length) > MAX_IMAGE_BYTES:
                return None, '', 'too_large'

            data = bytearray()
            for chunk in resp.iter_content(64 * 1024):
                data.extend(chunk)
                if len(data) > MAX_IMAGE_BYTES:
                    return None, '', 'too_large'

            if not data:
                return None, '', 'empty'

            ext = _sniff_image_ext(bytes(data))
            if ext not in ALLOWED_EXTS:
                return None, '', 'not_image'
            return bytes(data), ext, ''

        except requests.RequestException as exc:
            return None, '', f'network:{exc.__class__.__name__}'
        finally:
            try:
                resp.close()
            except Exception:
                pass
            if session is not None:
                session.close()

    return None, '', 'too_many_redirects'


# ─── Markdown 改写 / Markdown rewriting ───

def _rewrite_text_chunk(
    text: str,
    mapping: dict[str, str],
) -> tuple[str, int, int]:
    '''把文本片段里的外链图片 URL 换成映射表里的本地地址，返回 (新文本, 总数, 替换数)。
    Rewrite remote image URLs to local ones via the mapping, returning (text, total, replaced).'''
    total = 0
    replaced = 0

    def inline_repl(m: re.Match) -> str:
        nonlocal total, replaced
        total += 1
        raw = m.group(2)
        url = _clean_url(raw)
        local = mapping.get(_url_without_fragment(url))
        if not local:
            return m.group(0)
        replaced += 1
        return f'![{m.group(1)}]({local}{m.group(3) or ""})'

    def html_repl(m: re.Match) -> str:
        nonlocal total, replaced
        total += 1
        url = _clean_url(m.group(3))
        local = mapping.get(_url_without_fragment(url))
        if not local:
            return m.group(0)
        replaced += 1
        return f'{m.group(1)}{m.group(2)}{local}{m.group(2)}'

    text = INLINE_IMG_RE.sub(inline_repl, text)
    text = HTML_IMG_RE.sub(html_repl, text)
    return text, total, replaced


def _collect_remote_urls(text: str) -> list[str]:
    urls = []
    for m in INLINE_IMG_RE.finditer(text):
        url = _clean_url(m.group(2))
        if _is_remote(url):
            urls.append(url)
    for m in HTML_IMG_RE.finditer(text):
        url = _clean_url(m.group(3))
        if _is_remote(url):
            urls.append(url)
    return urls


def _download_all(
    urls: list[str],
    time_budget: float,
) -> tuple[dict[str, tuple[bytes, str]], dict[str, str]]:
    '''并发下载去重后的 URL，返回 ({key: (bytes, ext)}, {key: 失败原因})。
    Download de-duplicated URLs concurrently, returning ({key: (bytes, ext)}, failures).'''
    results: dict[str, tuple[bytes, str]] = {}
    failures: dict[str, str] = {}
    if not urls:
        return results, failures

    deadline = time.monotonic() + max(1.0, time_budget)
    with ThreadPoolExecutor(max_workers=min(MAX_WORKERS, len(urls))) as pool:
        future_map = {pool.submit(_fetch_image, url): url for url in urls}
        for future in as_completed(future_map):
            url = future_map[future]
            key = _url_without_fragment(url)
            if time.monotonic() > deadline:
                failures[key] = 'time_budget'
                continue
            try:
                data, ext, reason = future.result()
            except Exception:
                logger.warning('外链图片下载异常 url=%s', url, exc_info=True)
                failures[key] = 'exception'
                continue
            if data is None:
                failures[key] = reason or 'unknown'
            else:
                results[key] = (data, ext)
    return results, failures


def localize_markdown(
    markdown: str,
    save_image: Callable[[bytes, str], tuple[str, str]],
    time_budget: float = DEFAULT_TIME_BUDGET,
) -> tuple[str, LocalizeReport]:
    '''
    把 Markdown 中的外链图片下载到本地，返回 (新 Markdown, 统计)。
    save_image(bytes, ext) 由调用方注入（负责落盘并返回 (文件名, 访问 URL)）。
    单张下载/保存失败只会保留原始外链；意外解析异常由调用方兜底捕获。
    '''
    report = LocalizeReport()
    if not markdown or '![' not in markdown and '<img' not in markdown.lower():
        return markdown, report

    try:
        segments = _split_code_fences(markdown)
    except Exception:
        logger.warning('Markdown 代码块切分失败，跳过图片本地化', exc_info=True)
        return markdown, report

    # 第一遍：掩掉行内代码，收集所有需要下载的外链
    # First pass: mask inline code and collect every remote URL to download
    prepared: list[tuple[bool, str, list[str]]] = []
    ref_ids: set[str] = set()
    all_urls: list[str] = []
    for is_code, chunk in segments:
        if is_code:
            prepared.append((True, chunk, []))
            continue
        masked, codes = _mask_inline_code(chunk)
        for m in REF_IMG_USE_RE.finditer(masked):
            alt, ref = m.group(1).strip(), m.group(2).strip()
            ref_ids.add(ref or alt)
        urls = _collect_remote_urls(masked)
        all_urls.extend(urls)
        prepared.append((False, masked, codes))

    # 引用定义：只处理确实被图片引用的定义，普通链接定义保持不动
    # Only definitions used by images are localised; plain link definitions stay
    ref_urls: list[str] = []
    for m in REF_DEF_RE.finditer(markdown):
        ref_id = m.group(2).strip()
        if ref_id not in ref_ids:
            continue
        url = _clean_url(m.group(3))
        if _is_remote(url):
            ref_urls.append(url)
    all_urls.extend(ref_urls)

    unique = list({_url_without_fragment(u): u for u in all_urls}.values())
    report.images = len(unique)
    logger.info('开始本地化外链图片：%d 个 URL', len(unique))

    downloaded, failures = _download_all(unique, time_budget)

    # 落盘统一放在主线程：save_image 依赖 Flask 的应用上下文
    # Saving happens on the calling thread because save_image needs the app context
    mapping: dict[str, str] = {}
    for key, (data, ext) in downloaded.items():
        try:
            _fname, url = save_image(data, ext)
        except Exception:
            logger.warning('外链图片保存失败 key=%s', key, exc_info=True)
            failures[key] = 'save_failed'
            continue
        mapping[key] = url
        report.saved += 1
        report.bytes += len(data)

    report.failed = len(failures)
    report.failures = [f'{reason}' for reason in list(failures.values())[:MAX_FAILURES_REPORTED]]

    # 第二遍：改写正文；引用定义同样只在非代码片段里替换
    # Second pass: rewrite the body; reference definitions are rewritten in
    # non-code chunks only as well
    def ref_repl(m: re.Match) -> str:
        ref_id = m.group(2).strip()
        if ref_id not in ref_ids:
            return m.group(0)
        url = _clean_url(m.group(3))
        local = mapping.get(_url_without_fragment(url))
        if not local:
            return m.group(0)
        return f'{m.group(1)}{local}{m.group(4) or ""}'

    out: list[str] = []
    for is_code, chunk, codes in prepared:
        if is_code:
            out.append(chunk)
            continue
        new_chunk, _total, _replaced = _rewrite_text_chunk(chunk, mapping)
        new_chunk = REF_DEF_RE.sub(ref_repl, new_chunk)
        out.append(_unmask_inline_code(new_chunk, codes))

    new_markdown = ''.join(out)

    if report.saved or report.failed:
        logger.info('外链图片本地化完成：成功 %d / 失败 %d / 共 %d',
                    report.saved, report.failed, report.images)
    return new_markdown, report


def localize_one(
    url: str,
    save_image: Callable[[bytes, str], tuple[str, str]],
) -> str | None:
    '''下载单个外链图片并落盘，成功返回本地访问 URL，失败返回 None。
    Download and save one remote image; return the local URL or None on failure.'''
    try:
        data, ext, _reason = _fetch_image(url)
        if data is None:
            return None
        _fname, local_url = save_image(data, ext)
        return local_url
    except Exception:
        logger.warning('单张外链图片本地化失败 url=%s', url, exc_info=True)
        return None
