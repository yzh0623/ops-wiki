'''
WSGI 入口，供 gunicorn 或 flask run 使用。
WSGI entry point for gunicorn or flask run.

日志写 stdout/stderr，由 run.sh 统一重定向和轮转；默认只监听 127.0.0.1。
Logs go to stdout/stderr and are redirected/rotated by run.sh; the default bind
address is loopback only.
'''
import logging
import os

from src.ops_wiki.core.app import create_app

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s %(levelname)s [%(name)s] %(message)s',
)

app = create_app()

if __name__ == '__main__':
    host = os.environ.get('OPS_WIKI_HOST', '127.0.0.1')
    port = int(os.environ.get('OPS_WIKI_PORT', '5100'))
    app.run(host=host, port=port, threaded=True)
