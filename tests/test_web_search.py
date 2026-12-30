"""联网搜索解析回归（固定 HTML 样本，不发起真实网络请求）。"""
from __future__ import annotations

from ops_wiki.services.web_search import parse_bing_html

SAMPLE_HTML = '''
<html><body>
<ol id="b_results">
  <li class="b_algo"><h2><a href="https://example.com/a">Title <strong>A</strong></a></h2>
    <div class="b_caption"><p>Snippet A &amp; more text</p></div></li>
  <li class="b_algo"><h2><a href="ftp://bad.example/file">Bad scheme</a></h2>
    <p>should be skipped</p></li>
  <li class="b_algo"><h2><a href="https://example.com/a">Duplicate A</a></h2>
    <p>duplicate</p></li>
  <li class="b_algo"><h2><a href="https://example.com/b">Title B</a></h2>
    <p>Snippet B</p></li>
  <li class="b_algo"><h2><a href="https://example.com/c">Title C</a></h2>
    <p>Snippet C</p></li>
</ol>
</body></html>
'''


def test_parse_bing_results_filters_dedupes_and_limits():
    results = parse_bing_html(SAMPLE_HTML, limit=2)
    assert len(results) == 2
    assert results[0] == {
        'title': 'Title A',
        'url': 'https://example.com/a',
        'snippet': 'Snippet A & more text',
    }
    assert results[1]['title'] == 'Title B'
    assert results[1]['url'] == 'https://example.com/b'


def test_parse_bing_results_empty_html():
    assert parse_bing_html('', limit=3) == []
    assert parse_bing_html('<html></html>', limit=3) == []
