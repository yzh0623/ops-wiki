"""基础安全基线：健康检查、安全头、CSP、同源校验、本地字体。"""
from __future__ import annotations

from pathlib import Path

from conftest import login

ROOT = Path(__file__).resolve().parents[1]


def test_health_and_security_headers(client):
    res = client.get('/api/health')
    assert res.status_code == 200
    assert res.get_json() == {'status': 'ok'}
    assert res.headers['X-Content-Type-Options'] == 'nosniff'
    assert res.headers['X-Frame-Options'] == 'DENY'
    assert res.headers['Referrer-Policy'] == 'no-referrer'
    assert 'noindex' in res.headers['X-Robots-Tag']
    assert res.headers['Cache-Control'] == 'no-store'


def test_csp_has_no_external_font_hosts_and_keeps_vditor_hashes(client):
    csp = client.get('/api/health').headers['Content-Security-Policy']
    assert 'fonts.googleapis.com' not in csp
    assert 'fonts.gstatic.com' not in csp
    assert "font-src 'self';" in csp
    assert "style-src 'self' 'unsafe-inline';" in csp
    assert "connect-src 'self';" in csp
    # Vditor 三个哈希白名单必须保留，不允许 unsafe-inline / unsafe-eval 脚本
    assert 'sha256-kLMTdbP3pLQRHzI4AYMXim60x6usVWoGAc2ydjKVFcc=' in csp
    assert 'sha256-P3x3+5ZZ+a0Jm6wMRWn9tUY96AbOthF7BWTsryY1SA4=' in csp
    assert 'sha256-QjQzPOH1fvSc/65ML5nIC/Jn2kC6DHQNkaNDFeSQMhQ=' in csp
    assert "'unsafe-eval'" not in csp
    assert "script-src 'self' 'unsafe-inline'" not in csp


def test_robots_disallows_indexing(client):
    res = client.get('/robots.txt')
    assert res.status_code == 200
    assert b'Disallow: /' in res.data


def test_same_origin_blocks_cross_site_write(make_user, client):
    make_user('origin@example.com')
    assert login(client, 'origin@example.com').status_code == 200

    bad = client.post(
        '/api/nodes',
        json={'title': 'cross-site', 'type': 'document'},
        headers={'Origin': 'https://evil.example'},
    )
    assert bad.status_code == 403

    good = client.post(
        '/api/nodes',
        json={'title': 'same-origin', 'type': 'document'},
        headers={'Origin': 'http://localhost'},
    )
    assert good.status_code == 201


def test_local_source_han_font_assets():
    index = (ROOT / 'web' / 'templates' / 'index.html').read_text(encoding='utf-8')
    css = (ROOT / 'web' / 'static' / 'css' / 'style.css').read_text(encoding='utf-8')

    assert 'fonts.googleapis.com' not in index
    assert 'fonts.gstatic.com' not in index
    assert 'fonts.googleapis.com' not in css
    assert 'fonts.gstatic.com' not in css
    assert '@font-face' in css
    assert 'NotoSerifSC-Regular.woff2' in css
    assert 'NotoSerifSC-Bold.woff2' in css
    assert 'Source Han Serif SC' in css
    assert 'Noto Serif SC' in css
    assert 'Plus Jakarta Sans' not in css
    assert 'Fraunces' not in css

    font_dir = ROOT / 'web' / 'static' / 'vendor' / 'fonts' / 'source-han-serif'
    for name in ('NotoSerifSC-Regular.woff2', 'NotoSerifSC-Bold.woff2'):
        path = font_dir / name
        assert path.is_file()
        assert path.stat().st_size > 1_000_000
        assert path.read_bytes()[:4] == b'wOF2'
    assert (font_dir / 'OFL.txt').is_file()
