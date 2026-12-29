/* Ops Wiki — 外链图片本地化：顶栏按钮、后台任务进度轮询。
 *
 * 交互 / Interaction:
 *   点击「修复图片」→ 先保存当前编辑中的文章 → 启动后台任务 → 轮询进度 →
 *   完成后刷新当前文章（若它被改写）。任务在服务端继续执行，刷新页面也会接着显示进度。
 *   Click "Fix images" → save the open article first → start the server-side job →
 *   poll progress → reload the open article when it changed. The job keeps running
 *   after a page reload; the progress indicator resumes on load.
 */
const ImageFix = (() => {
  const BTN = document.getElementById('btn-fix-images');
  const POLL_MS = 1500;
  let pollTimer = null;
  let busy = false;

  function t(key, params) {
    return I18n.t(key, params || {});
  }

  // 任务运行中进度文案会临时接管按钮；结束后恢复 data-i18n 让语言切换继续生效
  // While running the progress text owns the button; afterwards data-i18n returns
  function setButton(job) {
    if (!BTN) return;
    if (job && job.running) {
      BTN.disabled = true;
      BTN.removeAttribute('data-i18n');
      BTN.textContent = t('images.running', {
        done: job.processed || 0,
        total: job.total || '…',
      });
    } else {
      BTN.disabled = false;
      BTN.setAttribute('data-i18n', 'nav.fixImages');
      BTN.textContent = t('nav.fixImages');
    }
  }

  async function fetchStatus() {
    const res = await fetch('/api/images/localize-external/status');
    if (!res.ok) return null;
    const data = await res.json();
    return data.job || null;
  }

  function schedule() {
    if (pollTimer !== null) return;
    pollTimer = setTimeout(poll, POLL_MS);
  }

  async function poll() {
    pollTimer = null;
    let job = null;
    try {
      job = await fetchStatus();
    } catch (_) {
      // 网络抖动不终止轮询；任务仍在服务端跑
      // A transient network error must not stop polling
      schedule();
      return;
    }

    if (job && job.running) {
      busy = true;
      setButton(job);
      schedule();
      return;
    }

    setButton(null);
    if (job) await onFinished(job);
    busy = false;
  }

  async function onFinished(job) {
    if (job.error) {
      showToast(job.error, 'error');
    } else {
      showToast(t('images.done', {
        updated: job.updated || 0,
        saved: job.images_saved || 0,
        failed: job.images_failed || 0,
      }), job.images_failed ? 'error' : 'success');
    }

    const activeId = typeof Tree !== 'undefined' && Tree.getActiveId ? Tree.getActiveId() : null;
    const changed = (job.updated_ids || []).includes(activeId);
    if (!activeId || !changed) return;

    if (typeof WikiEditor !== 'undefined' && WikiEditor.isUnsaved && WikiEditor.isUnsaved()) {
      // 用户在这次任务期间改过正文：不覆盖未保存内容，提示手动刷新
      // The user edited during the run: never overwrite the unsaved buffer
      showToast(t('images.reloadHint'), 'error');
      return;
    }

    try {
      const res = await fetch(`/api/nodes/${activeId}`);
      if (!res.ok) return;
      const node = await res.json();
      if (typeof WikiEditor !== 'undefined' && WikiEditor.loadContent) {
        WikiEditor.loadContent(
          activeId,
          node.content || '',
          node.grantees || [],
          node.is_owner,
          node.locked,
          node.unlocked,
          node.title,
          node.read_position,
        );
      }
    } catch (_) {}
  }

  async function start() {
    if (busy) return;
    if (!confirm(t('images.confirm'))) return;

    busy = true;
    try {
      // 先落盘当前编辑内容，避免任务改写后旧缓存把新内容覆盖回去
      // Flush the open article first so a stale buffer cannot overwrite the rewrite
      if (typeof WikiEditor !== 'undefined' && WikiEditor.isUnsaved && WikiEditor.isUnsaved()) {
        await WikiEditor.saveCurrentNode(false);
      }

      const res = await fetch('/api/images/localize-external', { method: 'POST' });
      const data = await res.json().catch(() => ({}));
      if (res.status === 409) {
        showToast(t('images.alreadyRunning'), 'error');
      } else if (!res.ok) {
        busy = false;
        showToast(data.error || t('images.failed'), 'error');
        return;
      } else {
        showToast(t('images.started'), 'success');
      }

      setButton((data.job) || { running: true, processed: 0, total: 0 });
      schedule();
    } catch (_) {
      busy = false;
      showToast(t('images.failed'), 'error');
    }
  }

  // 页面刷新后如果任务仍在跑，直接恢复进度显示
  // Resume the progress display when the page is reloaded mid-job
  async function resume() {
    try {
      const job = await fetchStatus();
      if (job && job.running) {
        busy = true;
        setButton(job);
        schedule();
      }
    } catch (_) {}
  }

  if (BTN) {
    BTN.addEventListener('click', start);
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', resume);
  } else {
    resume();
  }

  return { start };
})();
