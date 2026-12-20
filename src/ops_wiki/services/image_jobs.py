'''
外链图片批量本地化任务：后台线程逐篇解密 → 下载改写 → 重新加密。
Batch remote-image localisation job: per article, decrypt, rewrite and re-encrypt
in a background thread.

为什么做成后台任务 / Why a background job:
    全库历史文章可能有上千张外链图片，同步请求会跑到浏览器超时。
    这里由后台线程处理、前端轮询进度，请求本身立即返回。
    The whole library can hold thousands of remote images, far beyond one HTTP
    request; a worker thread plus progress polling keeps the UI responsive.

约束 / Constraints:
    - 只在登录态（Session）触发，API Key 的 POST 被只读守卫拦截
      Only Session logins can start it; API keys are stopped by the read-only guard.
    - 只处理当前用户自己拥有、未锁定的文章
      Only articles owned by the caller and not password-locked are processed.
    - 逐个节点提交事务，单篇失败不影响其余文章
      Each node commits on its own, so one failure does not abort the batch.
'''
from __future__ import annotations

import logging
import threading
import time

from ..core.extensions import db
from ..models import Node, User
from .crypto import decrypt_content, encrypt_content
from .index_queue import submit as submit_index
from .remote_images import localize_markdown

logger = logging.getLogger(__name__)

# 任务状态只存在进程内存：run.sh 固定单 worker，前端轮询同一进程
# Job state lives in process memory; run.sh pins a single worker so polling
# always reaches the same process.
_jobs: dict[int, dict] = {}
_jobs_lock = threading.Lock()


def _snapshot(job: dict) -> dict:
    '''返回可 JSON 序列化的任务快照 / Return a JSON-friendly job snapshot.'''
    return {
        'running': job['running'],
        'total': job['total'],
        'processed': job['processed'],
        'updated': job['updated'],
        'images_total': job['images_total'],
        'images_saved': job['images_saved'],
        'images_failed': job['images_failed'],
        'updated_ids': list(job['updated_ids']),
        'current': job['current'],
        'started_at': job['started_at'],
        'finished_at': job['finished_at'],
        'error': job['error'],
    }


def get_status(user_id: int) -> dict | None:
    '''读取某用户当前/最近一次任务状态（无任务返回 None）。
    Read a user's current or most recent job status (None when there is none).'''
    with _jobs_lock:
        job = _jobs.get(user_id)
        return _snapshot(job) if job else None


def start(user_id: int, app, save_image) -> tuple[bool, int, dict]:
    '''
    启动任务。返回 (是否新启动, HTTP 状态码, 状态快照)。
    已有任务运行中时返回 (False, 409, 当前状态)。
    save_image 由路由层注入，避免 services 反向依赖 routes。
    '''
    with _jobs_lock:
        existing = _jobs.get(user_id)
        if existing and existing['running']:
            return False, 409, _snapshot(existing)

        job = {
            'running': True,
            'total': 0,
            'processed': 0,
            'updated': 0,
            'images_total': 0,
            'images_saved': 0,
            'images_failed': 0,
            'updated_ids': [],
            'current': '',
            'started_at': time.time(),
            'finished_at': None,
            'error': None,
        }
        _jobs[user_id] = job

    thread = threading.Thread(
        target=_run,
        args=(user_id, app, save_image, job),
        name=f'image-localize-{user_id}',
        daemon=True,
    )
    thread.start()
    return True, 202, _snapshot(job)


def _run(user_id: int, app, save_image, job: dict) -> None:
    '''后台主流程：遍历当前用户的文章并逐篇本地化外链图片。
    Worker loop: walk the user's articles and localise remote images one by one.'''
    try:
        # 后台线程没有请求上下文，必须显式推入应用上下文
        # A worker thread has no request context, so push one explicitly
        with app.app_context():
            user = db.session.get(User, user_id)
            if not user or not user.rsa_private_key:
                _finish(job, '缺少用户密钥，无法解密文章')
                return

            nodes = (
                Node.query
                .filter(
                    Node.owner_id == user_id,
                    Node.type == 'article',
                    Node.content.isnot(None),
                    Node.content != '',
                )
                .order_by(Node.id)
                .all()
            )
            nodes = [n for n in nodes if not n.is_locked]
            with _jobs_lock:
                job['total'] = len(nodes)

            for node in nodes:
                # 任务可能因服务重启等外部原因被标记结束；保持幂等
                # Keep it idempotent if the state was reset from outside
                with _jobs_lock:
                    if not job['running']:
                        return
                    job['current'] = node.title or f'节点 {node.id}'

                try:
                    _localize_node(node, user, user_id, save_image, job)
                except Exception:
                    logger.exception('文章外链图片转换失败 node=%s', node.id)

                with _jobs_lock:
                    job['processed'] += 1

            db.session.remove()
            _finish(job, None)
            logger.info('外链图片批量转换完成 user=%s total=%s updated=%s saved=%s failed=%s',
                        user_id, job['total'], job['updated'],
                        job['images_saved'], job['images_failed'])
    except Exception:
        logger.exception('外链图片批量转换任务异常 user=%s', user_id)
        _finish(job, '任务执行异常，请查看服务日志')
    finally:
        with _jobs_lock:
            job['running'] = False
            if job['finished_at'] is None:
                job['finished_at'] = time.time()
            job['current'] = ''


def _localize_node(node: Node, user: User, user_id: int, save_image, job: dict) -> None:
    '''处理单篇文章；内容有变化才写回并重建向量。
    Process one article; write back and re-index only when the content changed.'''
    plaintext = node.content
    if node.encrypted_key:
        plaintext = decrypt_content(node.content, node.encrypted_key, user.rsa_private_key)

    new_markdown, report = localize_markdown(plaintext, save_image)
    with _jobs_lock:
        job['images_total'] += report.images
        job['images_saved'] += report.saved
        job['images_failed'] += report.failed

    if new_markdown == plaintext:
        return

    if user.rsa_public_key:
        enc_content, enc_key = encrypt_content(new_markdown, user.rsa_public_key)
        node.content = enc_content
        node.encrypted_key = enc_key
    else:
        node.content = new_markdown
        node.encrypted_key = None

    db.session.commit()
    submit_index(node.id, user_id)

    with _jobs_lock:
        job['updated'] += 1
        job['updated_ids'].append(node.id)


def _finish(job: dict, error: str | None) -> None:
    with _jobs_lock:
        job['running'] = False
        job['finished_at'] = time.time()
        job['error'] = error
