/* Ops Wiki — AI 供应商设置、全文润色 / 校验分屏、选中文字云朵气泡
 *
 * 交互 / Interactions:
 *   - 账号菜单 → AI 设置：按用户保存 url / apikey / model / max_tokens
 *   - 工具条右侧（富文本模式移入 Vditor 工具栏）图标：全文润色 / 全文校验
 *   - 分屏对比：左右同步滚动、SVG 虚线连接对应段落、逐块应用 / 取消
 *   - 编辑区选中文字右键「AI 润色」：云朵浮动气泡，随滚动跟随选区、随内容增长
 *   - 全文润色 / 校验 / 选中润色均为 SSE 流式输出
 *
 * 安全 / Security:
 *   - AI 返回内容统一经过 WikiEditor.renderMarkdownHtml（marked + DOMPurify fail closed）
 *   - 不在此模块保存 API Key 明文；配置只从后端读取元信息
 */

const AI = (() => {
  const TOOLBAR = document.getElementById('ai-toolbar');
  const BTN_POLISH = document.getElementById('btn-ai-polish');
  const BTN_VERIFY = document.getElementById('btn-ai-verify');
  const SPLIT_EDITOR = document.getElementById('split-editor');
  const SPLIT_VIEW = document.getElementById('ai-split-view');
  const LEFT_BLOCKS = document.getElementById('ai-left-blocks');
  const RIGHT_BLOCKS = document.getElementById('ai-right-blocks');
  const DASH_SVG = document.getElementById('ai-dashes');
  const RIGHT_TITLE = document.getElementById('ai-right-title');
  const BTN_EXIT = document.getElementById('btn-ai-exit');

  const SELECTION_MENU = document.getElementById('ai-selection-menu');
  const SELECTION_POLISH_ITEM = document.getElementById('ai-selection-polish-item');

  const SETTINGS_OVERLAY = document.getElementById('ai-settings-overlay');
  const SETTINGS_URL = document.getElementById('ai-url');
  const SETTINGS_APIKEY = document.getElementById('ai-apikey');
  const SETTINGS_HINT = document.getElementById('ai-apikey-hint');
  const SETTINGS_MODEL = document.getElementById('ai-model');
  const SETTINGS_SAVE = document.getElementById('btn-ai-settings-save');
  const SETTINGS_ERROR = document.getElementById('ai-settings-error');
  const SETTINGS_BTN = document.getElementById('btn-ai-settings');

  let config = emptyConfig();
  let busy = false;
  let requestCounter = 0;
  let splitState = null;
  let selectionCandidate = null;
  let bubbleState = null;
  let bubbleRequestCounter = 0;
  let splitScrollBound = false;
  let dashRaf = 0;
  let ignoredScrollPane = null;
  let ignoreScrollTimer = 0;
  let bubbleRenderRaf = 0;
  let bubbleRepositionRaf = 0;

  function emptyConfig() {
    return {
      configured: false,
      url: '',
      model: '',
      max_tokens: 4096,
      has_apikey: false,
      context_window: 1000000,
    };
  }

  function normalizeConfig(data) {
    const source = data || {};
    return {
      configured: !!(source.configured && source.has_apikey),
      url: source.url || '',
      model: source.model || '',
      max_tokens: source.max_tokens || 4096,
      has_apikey: !!source.has_apikey,
      context_window: source.context_window || 1000000,
    };
  }

  function t(key, params) {
    return I18n.t(key, params);
  }

  function getEditorState() {
    if (typeof WikiEditor === 'undefined' || typeof WikiEditor.getAiState !== 'function') {
      return { nodeId: null, isOwner: false, locked: false };
    }
    return WikiEditor.getAiState() || { nodeId: null, isOwner: false, locked: false };
  }

  function renderSafeHtml(markdown) {
    if (typeof WikiEditor !== 'undefined' && typeof WikiEditor.renderMarkdownHtml === 'function') {
      try {
        return WikiEditor.renderMarkdownHtml(markdown || '');
      } catch (_) { /* fall through to escaped text */ }
    }
    const div = document.createElement('div');
    div.textContent = String(markdown || '');
    return div.innerHTML;
  }

  function renderReadonly(el, markdown) {
    if (typeof WikiEditor !== 'undefined' && typeof WikiEditor.renderReadonlyBlock === 'function') {
      WikiEditor.renderReadonlyBlock(el, markdown || '');
      return;
    }
    el.innerHTML = renderSafeHtml(markdown || '');
  }

  // ─── 配置读取与工具条显示 / Config refresh and toolbar visibility ───

  function updateToolbar() {
    if (!TOOLBAR) return;
    const st = getEditorState();
    const show = !!(config.configured && st.nodeId && st.isOwner && !st.locked
      && !busy && !splitState);
    TOOLBAR.style.display = show ? 'flex' : 'none';
    if (BTN_POLISH) BTN_POLISH.disabled = busy;
    if (BTN_VERIFY) BTN_VERIFY.disabled = busy;
  }

  async function refreshConfig() {
    if (typeof Auth === 'undefined' || !Auth.getUser || !Auth.getUser()) {
      reset();
      return;
    }
    try {
      const res = await fetch('/api/ai/config');
      const data = await res.json().catch(() => ({}));
      config = res.ok ? normalizeConfig(data) : emptyConfig();
    } catch (_) {
      config = emptyConfig();
    }
    updateToolbar();
  }

  function reset() {
    config = emptyConfig();
    closeSplitView();
    closeBubble();
    hideSelectionMenu();
    if (SETTINGS_OVERLAY) SETTINGS_OVERLAY.style.display = 'none';
    updateToolbar();
  }

  function onEditorStateChange() {
    const st = getEditorState();
    if (splitState && splitState.nodeId !== st.nodeId) closeSplitView();
    if (bubbleState && bubbleState.nodeId !== st.nodeId) closeBubble();
    hideSelectionMenu();
    updateToolbar();
  }

  // ─── AI 供应商设置弹窗 / AI provider settings dialog ───

  async function openSettings() {
    if (typeof Auth === 'undefined' || !Auth.getUser || !Auth.getUser()) return;
    if (SETTINGS_ERROR) SETTINGS_ERROR.textContent = '';
    try {
      const res = await fetch('/api/ai/config');
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || t('ai.openSettingsFailed'));
      config = normalizeConfig(data);
      if (SETTINGS_URL) SETTINGS_URL.value = data.url || '';
      if (SETTINGS_MODEL) SETTINGS_MODEL.value = data.model || '';
      if (SETTINGS_APIKEY) {
        SETTINGS_APIKEY.value = '';
        SETTINGS_APIKEY.placeholder = data.has_apikey
          ? t('ai.apiKeyKeep') : t('ai.apiKeyPlaceholder');
      }
      if (SETTINGS_HINT) {
        SETTINGS_HINT.textContent = data.has_apikey
          ? t('ai.apiKeySetHint') : t('ai.apiKeyNoneHint');
      }
      if (SETTINGS_OVERLAY) SETTINGS_OVERLAY.style.display = 'flex';
    } catch (err) {
      showToast((err && err.message) || t('ai.openSettingsFailed'), 'error');
    }
  }

  async function saveSettings() {
    if (SETTINGS_SAVE) SETTINGS_SAVE.disabled = true;
    if (SETTINGS_ERROR) SETTINGS_ERROR.textContent = '';
    const payload = {
      url: SETTINGS_URL ? (SETTINGS_URL.value || '').trim() : '',
      apikey: SETTINGS_APIKEY ? (SETTINGS_APIKEY.value || '').trim() : '',
      model: SETTINGS_MODEL ? (SETTINGS_MODEL.value || '').trim() : '',
    };
    try {
      const res = await fetch('/api/ai/config', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        if (SETTINGS_ERROR) SETTINGS_ERROR.textContent = data.error || t('ai.saveFailed');
        return;
      }
      config = normalizeConfig(data);
      if (SETTINGS_OVERLAY) SETTINGS_OVERLAY.style.display = 'none';
      showToast(data.message || t('ai.saved'), 'success');
      updateToolbar();
    } catch (_) {
      if (SETTINGS_ERROR) SETTINGS_ERROR.textContent = t('ai.saveFailed');
    } finally {
      if (SETTINGS_SAVE) SETTINGS_SAVE.disabled = false;
    }
  }

  // ─── SSE 流式请求 / Server-Sent Events streaming helper ───

  async function streamAiRequest(url, payload, onEvent, options = {}) {
    const res = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...payload, stream: true }),
      signal: options.signal,
    });
    const contentType = (res.headers.get('content-type') || '').toLowerCase();
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      throw new Error(data.error || t('ai.requestFailed'));
    }
    if (!contentType.includes('text/event-stream') || !res.body) {
      const data = await res.json().catch(() => ({}));
      return { json: data };
    }
    const reader = res.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    try {
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        let boundary;
        while ((boundary = buffer.indexOf('\n\n')) >= 0) {
          const frame = buffer.slice(0, boundary);
          buffer = buffer.slice(boundary + 2);
          const dataLines = frame.split('\n')
            .filter((line) => line.startsWith('data:'))
            .map((line) => line.slice(5).trim())
            .filter(Boolean);
          for (const raw of dataLines) {
            let event;
            try { event = JSON.parse(raw); } catch (_) { continue; }
            if (event && event.type === 'error') {
              throw new Error(event.error || t('ai.requestFailed'));
            }
            if (onEvent) onEvent(event);
          }
        }
      }
    } finally {
      try { reader.releaseLock(); } catch (_) { /* ignore */ }
    }
    return { streamed: true };
  }

  // ─── 全文润色 / 全文校验分屏 / Full-article split view ───

  function bindSplitScroll() {
    if (splitScrollBound) return;
    if (LEFT_BLOCKS) LEFT_BLOCKS.addEventListener('scroll', onSplitLeftScroll, { passive: true });
    if (RIGHT_BLOCKS) RIGHT_BLOCKS.addEventListener('scroll', onSplitRightScroll, { passive: true });
    window.addEventListener('resize', scheduleDashes);
    splitScrollBound = true;
  }

  function unbindSplitScroll() {
    if (!splitScrollBound) return;
    if (LEFT_BLOCKS) LEFT_BLOCKS.removeEventListener('scroll', onSplitLeftScroll);
    if (RIGHT_BLOCKS) RIGHT_BLOCKS.removeEventListener('scroll', onSplitRightScroll);
    window.removeEventListener('resize', scheduleDashes);
    splitScrollBound = false;
    ignoredScrollPane = null;
    if (ignoreScrollTimer) {
      clearTimeout(ignoreScrollTimer);
      ignoreScrollTimer = 0;
    }
  }

  function syncScrollBetween(source, target, targetPane) {
    if (!source || !target) return;
    if (ignoredScrollPane === targetPane) return;
    const sourceMax = source.scrollHeight - source.clientHeight;
    const targetMax = target.scrollHeight - target.clientHeight;
    if (sourceMax <= 0 || targetMax <= 0) return;
    ignoredScrollPane = targetPane;
    if (ignoreScrollTimer) clearTimeout(ignoreScrollTimer);
    ignoreScrollTimer = window.setTimeout(() => {
      ignoredScrollPane = null;
      ignoreScrollTimer = 0;
    }, 70);
    target.scrollTop = Math.round((source.scrollTop / sourceMax) * targetMax);
  }

  function onSplitLeftScroll() {
    if (ignoredScrollPane === 'left') {
      scheduleDashes();
      return;
    }
    syncScrollBetween(LEFT_BLOCKS, RIGHT_BLOCKS, 'right');
    scheduleDashes();
  }

  function onSplitRightScroll() {
    if (ignoredScrollPane === 'right') {
      scheduleDashes();
      return;
    }
    syncScrollBetween(RIGHT_BLOCKS, LEFT_BLOCKS, 'left');
    scheduleDashes();
  }

  function scheduleDashes() {
    if (dashRaf) return;
    dashRaf = requestAnimationFrame(() => {
      dashRaf = 0;
      updateDashedLines();
    });
  }

  function updateDashedLines() {
    if (!splitState || !SPLIT_VIEW || !DASH_SVG) return;
    if (SPLIT_VIEW.style.display === 'none') return;
    const viewRect = SPLIT_VIEW.getBoundingClientRect();
    const width = SPLIT_VIEW.clientWidth;
    const height = SPLIT_VIEW.clientHeight;
    if (!width || !height) return;
    DASH_SVG.setAttribute('width', String(width));
    DASH_SVG.setAttribute('height', String(height));
    DASH_SVG.setAttribute('viewBox', `0 0 ${width} ${height}`);
    while (DASH_SVG.firstChild) DASH_SVG.removeChild(DASH_SVG.firstChild);

    splitState.resultBlocks.forEach((block, index) => {
      if (!block || !block.isConnected) return;
      const leftEl = LEFT_BLOCKS
        ? LEFT_BLOCKS.querySelector(`.ai-left-block[data-index="${index}"]`) : null;
      if (!leftEl) return;
      const lr = leftEl.getBoundingClientRect();
      const rr = block.getBoundingClientRect();
      if (lr.bottom < viewRect.top || lr.top > viewRect.bottom) return;
      if (rr.bottom < viewRect.top || rr.top > viewRect.bottom) return;
      const x1 = lr.right - viewRect.left;
      const y1 = lr.top + Math.min(lr.height / 2, 36) - viewRect.top;
      const x2 = rr.left - viewRect.left;
      const y2 = rr.top + Math.min(rr.height / 2, 36) - viewRect.top;
      const bend = Math.max(24, Math.min(80, (x2 - x1) / 2));
      const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
      path.setAttribute('d', `M ${x1} ${y1} C ${x1 + bend} ${y1}, ${x2 - bend} ${y2}, ${x2} ${y2}`);
      DASH_SVG.appendChild(path);
    });
  }

  function appendBlockActions(block, cancelHandler, applyHandler) {
    if (!block || block.querySelector('.ai-block-actions')) return null;
    const actions = document.createElement('div');
    actions.className = 'ai-block-actions';
    const cancelBtn = document.createElement('button');
    cancelBtn.type = 'button';
    cancelBtn.className = 'btn btn-sm ai-cancel-btn';
    cancelBtn.dataset.aiAction = 'cancel';
    cancelBtn.dataset.i18n = 'ai.cancel';
    cancelBtn.textContent = t('ai.cancel');
    const applyBtn = document.createElement('button');
    applyBtn.type = 'button';
    applyBtn.className = 'btn btn-sm btn-primary ai-apply-btn';
    applyBtn.dataset.aiAction = 'apply';
    applyBtn.dataset.i18n = 'ai.apply';
    applyBtn.textContent = t('ai.apply');
    cancelBtn.addEventListener('click', () => cancelHandler(block));
    applyBtn.addEventListener('click', () => applyHandler(block));
    actions.appendChild(cancelBtn);
    actions.appendChild(applyBtn);
    block.appendChild(actions);
    return { cancelBtn, applyBtn };
  }

  function openSplitLoading(nodeId, mode, blocks) {
    closeBubble();
    hideSelectionMenu();
    requestCounter += 1;
    const controller = new AbortController();
    splitState = {
      nodeId,
      mode,
      blocks: blocks.slice(),
      resultBlocks: new Map(),
      itemData: new Map(),
      evidenceEl: null,
      evidenceMarkdown: '',
      requestId: requestCounter,
      applying: false,
      loadingEl: null,
      pendingRender: new Set(),
      renderRaf: 0,
      controller,
    };
    if (SPLIT_EDITOR) SPLIT_EDITOR.classList.add('ai-active');
    if (SPLIT_VIEW) SPLIT_VIEW.style.display = 'grid';
    const titleKey = mode === 'verify' ? 'ai.verifyResult' : 'ai.polishResult';
    if (RIGHT_TITLE) {
      RIGHT_TITLE.setAttribute('data-i18n', titleKey);
      RIGHT_TITLE.textContent = t(titleKey);
    }
    if (LEFT_BLOCKS) LEFT_BLOCKS.innerHTML = '';
    if (RIGHT_BLOCKS) RIGHT_BLOCKS.innerHTML = '';
    if (DASH_SVG) {
      while (DASH_SVG.firstChild) DASH_SVG.removeChild(DASH_SVG.firstChild);
    }

    if (LEFT_BLOCKS) {
      const frag = document.createDocumentFragment();
      blocks.forEach((md, index) => {
        if (!md || !String(md).trim()) return;
        const el = document.createElement('div');
        el.className = 'ai-left-block';
        el.dataset.index = String(index);
        renderReadonly(el, md);
        frag.appendChild(el);
      });
      LEFT_BLOCKS.appendChild(frag);
    }
    if (RIGHT_BLOCKS) {
      const loading = document.createElement('div');
      loading.className = 'ai-loading';
      loading.textContent = t('ai.generating');
      RIGHT_BLOCKS.appendChild(loading);
      splitState.loadingEl = loading;
    }
    bindSplitScroll();
    scheduleDashes();
  }

  function closeSplitView() {
    if (splitState && splitState.controller) {
      try { splitState.controller.abort(); } catch (_) { /* ignore */ }
    }
    requestCounter += 1;
    splitState = null;
    if (SPLIT_EDITOR) SPLIT_EDITOR.classList.remove('ai-active');
    if (SPLIT_VIEW) SPLIT_VIEW.style.display = 'none';
    if (LEFT_BLOCKS) LEFT_BLOCKS.innerHTML = '';
    if (RIGHT_BLOCKS) RIGHT_BLOCKS.innerHTML = '';
    if (DASH_SVG) {
      while (DASH_SVG.firstChild) DASH_SVG.removeChild(DASH_SVG.firstChild);
    }
    unbindSplitScroll();
    updateToolbar();
  }

  function ensureResultBlock(index, original) {
    if (!splitState || !RIGHT_BLOCKS) return null;
    const key = String(index);
    if (splitState.resultBlocks.has(key)) return splitState.resultBlocks.get(key);
    if (splitState.loadingEl && splitState.loadingEl.parentNode) {
      splitState.loadingEl.remove();
    }
    splitState.loadingEl = null;
    const block = document.createElement('div');
    block.className = 'ai-result-block is-streaming';
    block.dataset.index = key;
    block.dataset.type = 'paragraph';
    const content = document.createElement('div');
    content.className = 'ai-result-content';
    block.appendChild(content);
    const item = {
      index,
      original: original || '',
      revised: '',
      streaming: true,
    };
    splitState.resultBlocks.set(key, block);
    splitState.itemData.set(index, item);
    let inserted = false;
    for (const child of Array.from(RIGHT_BLOCKS.children)) {
      if (child.dataset && child.dataset.type === 'paragraph'
          && Number(child.dataset.index) > index) {
        RIGHT_BLOCKS.insertBefore(block, child);
        inserted = true;
        break;
      }
    }
    if (!inserted) RIGHT_BLOCKS.appendChild(block);
    scheduleDashes();
    return block;
  }

  function renderEvidenceBlock(markdown) {
    if (!splitState || !RIGHT_BLOCKS || !markdown) return;
    if (splitState.evidenceEl) {
      splitState.evidenceEl.remove();
      splitState.evidenceEl = null;
    }
    const block = document.createElement('div');
    block.className = 'ai-result-block ai-evidence-block';
    block.dataset.type = 'evidence';
    const heading = document.createElement('div');
    heading.className = 'ai-evidence-heading';
    heading.textContent = t('ai.evidenceTitle');
    block.appendChild(heading);
    const content = document.createElement('div');
    content.className = 'ai-result-content';
    renderReadonly(content, markdown);
    block.appendChild(content);
    appendBlockActions(block, cancelResultBlock, applyResultBlock);
    splitState.evidenceEl = block;
    splitState.evidenceMarkdown = markdown;
    if (splitState.loadingEl && splitState.loadingEl.parentNode) {
      splitState.loadingEl.remove();
    }
    splitState.loadingEl = null;
    RIGHT_BLOCKS.appendChild(block);
    scheduleDashes();
  }

  function scheduleStreamRender() {
    if (!splitState || splitState.renderRaf) return;
    splitState.renderRaf = requestAnimationFrame(() => {
      if (!splitState) return;
      splitState.renderRaf = 0;
      const indexes = Array.from(splitState.pendingRender);
      splitState.pendingRender.clear();
      indexes.forEach((index) => {
        const block = splitState.resultBlocks.get(String(index));
        const item = splitState.itemData.get(index);
        if (!block || !item) return;
        const content = block.querySelector('.ai-result-content');
        if (content) renderReadonly(content, item.revised || '');
      });
      scheduleDashes();
    });
  }

  function handleSplitStreamEvent(event) {
    if (!splitState || !event) return;
    switch (event.type) {
      case 'status':
        if (splitState.loadingEl) {
          splitState.loadingEl.textContent = event.stage === 'searching'
            ? t('ai.searching') : t('ai.revising');
        }
        break;
      case 'block_start': {
        const index = Number(event.index);
        if (!Number.isInteger(index)) break;
        ensureResultBlock(index, event.original || '');
        break;
      }
      case 'delta': {
        const index = Number(event.index);
        const item = splitState.itemData.get(index);
        if (!item) break;
        item.revised = (item.revised || '') + (event.text || '');
        splitState.pendingRender.add(index);
        scheduleStreamRender();
        break;
      }
      case 'block_end': {
        const index = Number(event.index);
        const block = ensureResultBlock(index, event.original || '');
        const item = splitState.itemData.get(index);
        if (item) {
          if (typeof event.revised === 'string' && event.revised) {
            item.revised = event.revised;
          }
          item.streaming = false;
        }
        if (block) {
          block.classList.remove('is-streaming');
          const content = block.querySelector('.ai-result-content');
          if (content) renderReadonly(content, (item && item.revised) || '');
          appendBlockActions(block, cancelResultBlock, applyResultBlock);
        }
        splitState.pendingRender.delete(index);
        scheduleDashes();
        break;
      }
      case 'evidence':
        renderEvidenceBlock(event.evidence_markdown || '');
        break;
      case 'done':
        finalizeSplitStreaming();
        break;
      default:
        break;
    }
  }

  function finalizeSplitStreaming() {
    if (!splitState) return;
    if (splitState.loadingEl && splitState.loadingEl.parentNode) {
      splitState.loadingEl.remove();
    }
    splitState.loadingEl = null;
    splitState.resultBlocks.forEach((block, index) => {
      if (!block || !block.isConnected) return;
      block.classList.remove('is-streaming');
      const item = splitState.itemData.get(Number(index));
      if (item) item.streaming = false;
      appendBlockActions(block, cancelResultBlock, applyResultBlock);
    });
    scheduleDashes();
  }

  function renderSplitResults(mode, blocks, data) {
    if (!splitState || !RIGHT_BLOCKS) return;
    const rawItems = Array.isArray(data && data.items) ? data.items.slice() : [];
    rawItems.sort((a, b) => Number(a.index) - Number(b.index));
    RIGHT_BLOCKS.innerHTML = '';
    splitState.resultBlocks.clear();
    splitState.itemData.clear();
    splitState.evidenceEl = null;
    splitState.evidenceMarkdown = '';
    splitState.loadingEl = null;

    const hasEvidence = mode === 'verify' && !!(data && data.evidence_markdown);
    if (!rawItems.length && !hasEvidence) {
      closeSplitView();
      showToast(t('ai.emptyResult'), 'error');
      return;
    }

    rawItems.forEach((item) => {
      const index = Number(item && item.index);
      if (!Number.isInteger(index)) return;
      const block = ensureResultBlock(index, item.original || '');
      const stored = splitState.itemData.get(index);
      if (stored) stored.revised = item.revised || '';
      if (block) {
        block.classList.remove('is-streaming');
        const content = block.querySelector('.ai-result-content');
        if (content) renderReadonly(content, (stored && stored.revised) || '');
        appendBlockActions(block, cancelResultBlock, applyResultBlock);
      }
    });

    if (hasEvidence) renderEvidenceBlock(data.evidence_markdown || '');
    scheduleDashes();
  }

  function cancelResultBlock(block) {
    if (!splitState || !block) return;
    const type = block.dataset.type;
    const index = block.dataset.index;
    block.remove();
    if (type === 'evidence') {
      splitState.evidenceEl = null;
    } else {
      splitState.resultBlocks.delete(String(index));
      splitState.itemData.delete(Number(index));
    }
    scheduleDashes();
    if (splitState.resultBlocks.size === 0 && !splitState.evidenceEl) closeSplitView();
  }

  async function applyResultBlock(block) {
    if (!splitState || !block || splitState.applying) return;
    splitState.applying = true;
    const type = block.dataset.type;
    const index = Number(block.dataset.index);
    const currentState = splitState;
    try {
      let ok = false;
      if (type === 'evidence') {
        ok = await WikiEditor.appendAiEvidence(currentState.evidenceMarkdown);
      } else {
        const item = currentState.itemData.get(index);
        ok = await WikiEditor.applyAiBlock(index, item ? item.revised : '');
      }
      if (!ok) throw new Error(t('ai.applyFailed'));

      if (type === 'paragraph' && LEFT_BLOCKS) {
        const leftEl = LEFT_BLOCKS.querySelector(`.ai-left-block[data-index="${index}"]`);
        const item = currentState.itemData.get(index);
        if (leftEl && item) renderReadonly(leftEl, item.revised || '');
      }
      block.remove();
      if (type === 'evidence') {
        currentState.evidenceEl = null;
      } else {
        currentState.resultBlocks.delete(String(index));
        currentState.itemData.delete(index);
      }
      scheduleDashes();
      showToast(t('ai.applied'), 'success');
      if (currentState.resultBlocks.size === 0 && !currentState.evidenceEl) closeSplitView();
    } catch (err) {
      showToast((err && err.message) || t('ai.applyFailed'), 'error');
    } finally {
      if (splitState) splitState.applying = false;
    }
  }

  async function runFullAction(mode) {
    if (!config.configured) {
      showToast(t('ai.notConfigured'), 'error');
      return;
    }
    if (busy || splitState) return;
    const st = getEditorState();
    if (!st.nodeId || !st.isOwner || st.locked) return;
    const content = (typeof WikiEditor !== 'undefined' && typeof WikiEditor.getContent === 'function')
      ? (WikiEditor.getContent() || '') : '';
    const blocks = (typeof WikiEditor !== 'undefined' && typeof WikiEditor.splitBlocks === 'function')
      ? WikiEditor.splitBlocks(content) : [content];
    if (!blocks.some((b) => String(b || '').trim())) {
      showToast(t('ai.noContent'), 'error');
      return;
    }

    busy = true;
    updateToolbar();
    openSplitLoading(st.nodeId, mode, blocks);
    const reqId = splitState.requestId;
    const controller = splitState.controller;
    try {
      const result = await streamAiRequest(
        `/api/ai/${mode}`,
        { node_id: st.nodeId, blocks },
        (event) => {
          if (!splitState || splitState.requestId !== reqId) return;
          handleSplitStreamEvent(event);
        },
        { signal: controller.signal },
      );
      if (!splitState || splitState.requestId !== reqId) return;
      if (result && result.json) {
        renderSplitResults(mode, blocks, result.json);
      } else {
        finalizeSplitStreaming();
      }
    } catch (err) {
      if (splitState && splitState.requestId === reqId) {
        closeSplitView();
        if (!err || err.name !== 'AbortError') {
          showToast((err && err.message) || t('ai.requestFailed'), 'error');
        }
      }
    } finally {
      busy = false;
      updateToolbar();
    }
  }

  // ─── 选中文字 AI 润色 / Selected-text AI polish ───

  function showSelectionMenu(x, y) {
    if (!SELECTION_MENU) return;
    SELECTION_MENU.style.display = 'block';
    const rect = SELECTION_MENU.getBoundingClientRect();
    const left = Math.max(8, Math.min(x, window.innerWidth - rect.width - 8));
    const top = Math.max(8, Math.min(y, window.innerHeight - rect.height - 8));
    SELECTION_MENU.style.left = left + 'px';
    SELECTION_MENU.style.top = top + 'px';
  }

  function hideSelectionMenu() {
    if (SELECTION_MENU) SELECTION_MENU.style.display = 'none';
    selectionCandidate = null;
  }

  function onEditorContextMenu(e) {
    if (!config.configured || busy || splitState) return;
    const host = document.getElementById('vditor-editor');
    if (!host || !host.contains(e.target)) return;
    const st = getEditorState();
    if (!st.nodeId || !st.isOwner || st.locked) return;
    const sel = window.getSelection();
    if (!sel || sel.isCollapsed || !sel.rangeCount) return;
    const text = sel.toString();
    if (!text || !text.trim()) return;
    const range = sel.getRangeAt(0);
    if (!host.contains(range.commonAncestorContainer)) return;
    e.preventDefault();
    e.stopPropagation();
    selectionCandidate = {
      nodeId: st.nodeId,
      text: text,
      range: range.cloneRange(),
      lineHeight: selectionLineHeight(range),
      x: e.clientX,
      y: e.clientY,
    };
    showSelectionMenu(e.clientX, e.clientY);
  }

  function anchorRectFor(range, fallbackRect) {
    if (range) {
      try {
        const rects = typeof range.getClientRects === 'function'
          ? Array.from(range.getClientRects()).filter((r) => r.width || r.height)
          : [];
        if (rects.length) {
          const left = Math.min(...rects.map((r) => r.left));
          const right = Math.max(...rects.map((r) => r.right));
          const top = Math.min(...rects.map((r) => r.top));
          const bottom = Math.max(...rects.map((r) => r.bottom));
          return { left, right, top, bottom, width: right - left, height: bottom - top };
        }
        const rect = range.getBoundingClientRect();
        if (rect && (rect.width || rect.height || rect.top || rect.bottom)) return rect;
      } catch (_) { /* fall back */ }
    }
    return fallbackRect || { left: 0, top: 0, right: 0, bottom: 0, width: 0, height: 0 };
  }

  function selectionLineHeight(range) {
    try {
      let node = range && range.startContainer;
      const el = node && node.nodeType === 1 ? node : (node && node.parentElement);
      if (el) {
        const style = window.getComputedStyle(el);
        const lh = parseFloat(style.lineHeight);
        if (lh && Number.isFinite(lh)) return lh;
        const fs = parseFloat(style.fontSize);
        if (fs && Number.isFinite(fs)) return fs * 1.75;
      }
    } catch (_) { /* fall back */ }
    return 26;
  }

  function bubbleBounds() {
    const margin = 10;
    const topbar = document.getElementById('topbar');
    const topbarBottom = topbar ? topbar.getBoundingClientRect().bottom : 0;
    let top = Math.max(margin, topbarBottom + 8);
    const vtoolbar = document.querySelector('.rich-editor .vditor-toolbar');
    if (vtoolbar) {
      const r = vtoolbar.getBoundingClientRect();
      if (r.height > 0 && r.bottom > 0) top = Math.max(top, r.bottom + 8);
    }
    const outerToolbar = document.getElementById('toolbar');
    if (outerToolbar && outerToolbar.offsetParent !== null) {
      const r = outerToolbar.getBoundingClientRect();
      if (r.height > 0) top = Math.max(top, r.bottom + 8);
    }
    const container = document.getElementById('editor-container');
    let left = margin;
    let right = window.innerWidth - margin;
    if (container) {
      const cr = container.getBoundingClientRect();
      left = Math.max(left, cr.left + 8);
      right = Math.min(right, cr.right - 8);
    }
    return { top, bottom: window.innerHeight - margin, left, right };
  }

  function renderBubble() {
    if (!bubbleState || !bubbleState.el) return;
    const el = bubbleState.el;
    el.innerHTML = '';
    const content = document.createElement('div');
    content.className = 'ai-bubble-content';
    if (bubbleState.error) {
      content.classList.add('ai-bubble-error');
      content.textContent = bubbleState.error;
    } else if (!bubbleState.text) {
      content.classList.add('ai-bubble-loading');
      content.textContent = t('ai.loadingSelection');
    } else {
      content.innerHTML = renderSafeHtml(bubbleState.text);
    }
    el.appendChild(content);

    const actions = document.createElement('div');
    actions.className = 'ai-bubble-actions';
    const cancelBtn = document.createElement('button');
    cancelBtn.type = 'button';
    cancelBtn.className = 'btn btn-sm ai-cancel-btn';
    cancelBtn.dataset.i18n = 'ai.cancel';
    cancelBtn.textContent = t('ai.cancel');
    cancelBtn.addEventListener('click', closeBubble);
    actions.appendChild(cancelBtn);
    if (!bubbleState.loading && !bubbleState.error && bubbleState.text) {
      const applyBtn = document.createElement('button');
      applyBtn.type = 'button';
      applyBtn.className = 'btn btn-sm btn-primary ai-apply-btn';
      applyBtn.dataset.i18n = 'ai.apply';
      applyBtn.textContent = t('ai.apply');
      applyBtn.addEventListener('click', applyBubble);
      actions.appendChild(applyBtn);
    }
    el.appendChild(actions);
  }

  function updateBubbleConnector(rect, el) {
    if (!bubbleState || !bubbleState.connector) return;
    const svg = bubbleState.connector;
    const svgNS = 'http://www.w3.org/2000/svg';
    while (svg.firstChild) svg.removeChild(svg.firstChild);
    if (!el || el.style.display === 'none') {
      svg.style.display = 'none';
      return;
    }
    svg.style.display = 'block';
    const width = window.innerWidth;
    const height = window.innerHeight;
    svg.setAttribute('width', String(width));
    svg.setAttribute('height', String(height));
    svg.setAttribute('viewBox', `0 0 ${width} ${height}`);

    const rectW = Math.max(1, rect.width || 0);
    const rectH = Math.max(1, rect.height || 0);
    const outline = document.createElementNS(svgNS, 'rect');
    outline.setAttribute('class', 'ai-selection-outline');
    outline.setAttribute('x', String(rect.left - 2));
    outline.setAttribute('y', String(rect.top - 2));
    outline.setAttribute('width', String(rectW + 4));
    outline.setAttribute('height', String(rectH + 4));
    outline.setAttribute('rx', '3');
    svg.appendChild(outline);

    const br = el.getBoundingClientRect();
    const bubbleAbove = br.bottom <= rect.top;
    const targetX = Math.max(rect.left + 6, Math.min(rect.left + rectW / 2, rect.left + rectW - 6));
    const startX = Math.max(br.left + 14, Math.min(targetX, br.right - 14));
    const startY = bubbleAbove ? br.bottom : br.top;
    const arrowTipY = bubbleAbove ? rect.top - 4 : rect.top + rectH + 4;
    const arrowBaseY = bubbleAbove ? arrowTipY - 8 : arrowTipY + 8;

    const line = document.createElementNS(svgNS, 'line');
    line.setAttribute('x1', String(startX));
    line.setAttribute('y1', String(startY));
    line.setAttribute('x2', String(targetX));
    line.setAttribute('y2', String(arrowBaseY));
    svg.appendChild(line);

    const arrow = document.createElementNS(svgNS, 'polygon');
    const points = bubbleAbove
      ? `${targetX},${arrowTipY} ${targetX - 5},${arrowTipY - 8} ${targetX + 5},${arrowTipY - 8}`
      : `${targetX},${arrowTipY} ${targetX - 5},${arrowTipY + 8} ${targetX + 5},${arrowTipY + 8}`;
    arrow.setAttribute('points', points);
    svg.appendChild(arrow);
  }

  function repositionBubble() {
    if (!bubbleState || !bubbleState.el) return;
    const el = bubbleState.el;
    const rect = anchorRectFor(bubbleState.range, bubbleState.fallbackRect);
    const bounds = bubbleBounds();
    if (rect.bottom <= bounds.top || rect.top >= bounds.bottom) {
      el.style.display = 'none';
      updateBubbleConnector(rect, null);
      return;
    }
    el.style.display = 'block';
    const bw = el.offsetWidth || 340;
    const bh = el.offsetHeight || 140;
    let left = rect.left + (rect.width || 0) / 2 - bw / 2;
    left = Math.max(bounds.left, Math.min(left, bounds.right - bw));

    // 气泡默认放在选区上方约两行高度处；上方空间不足时才回退到下方
    // Place the bubble about two text lines above the selection; fall back below only if there is no room above
    const lineHeight = bubbleState.lineHeight || 26;
    const gap = Math.max(32, Math.round(lineHeight * 2));
    const desiredAbove = rect.top - bh - gap;
    let top;
    if (desiredAbove >= bounds.top) {
      top = desiredAbove;
    } else {
      const below = rect.bottom + gap;
      if (below + bh <= bounds.bottom) top = below;
      else top = Math.max(bounds.top, bounds.bottom - bh);
    }
    el.style.left = left + 'px';
    el.style.top = top + 'px';
    updateBubbleConnector(rect, el);
  }

  function scheduleBubbleReposition() {
    if (bubbleRepositionRaf) return;
    bubbleRepositionRaf = requestAnimationFrame(() => {
      bubbleRepositionRaf = 0;
      repositionBubble();
    });
  }

  function scheduleBubbleRender() {
    if (bubbleRenderRaf) return;
    bubbleRenderRaf = requestAnimationFrame(() => {
      bubbleRenderRaf = 0;
      renderBubble();
      scheduleBubbleReposition();
    });
  }

  function onBubbleScroll() {
    scheduleBubbleReposition();
  }

  function createBubble(candidate, loading) {
    const el = document.createElement('div');
    el.className = 'ai-selection-bubble';
    el.setAttribute('role', 'dialog');
    document.body.appendChild(el);
    const connector = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    connector.setAttribute('class', 'ai-bubble-connector');
    connector.setAttribute('aria-hidden', 'true');
    document.body.appendChild(connector);
    bubbleState = {
      nodeId: candidate.nodeId,
      range: candidate.range,
      lineHeight: candidate.lineHeight || 26,
      fallbackRect: {
        left: candidate.x || 0,
        right: candidate.x || 0,
        top: candidate.y || 0,
        bottom: candidate.y || 0,
        width: 0,
        height: 0,
      },
      originalText: candidate.text,
      text: '',
      loading: !!loading,
      error: '',
      token: 0,
      el: el,
      connector: connector,
      controller: new AbortController(),
    };
    renderBubble();
    repositionBubble();
    document.addEventListener('scroll', onBubbleScroll, true);
    window.addEventListener('resize', scheduleBubbleReposition);
  }

  function closeBubble() {
    bubbleRequestCounter += 1;
    if (!bubbleState) return;
    const state = bubbleState;
    bubbleState = null;
    try { state.controller.abort(); } catch (_) { /* ignore */ }
    try { state.el.remove(); } catch (_) { /* ignore */ }
    try { if (state.connector) state.connector.remove(); } catch (_) { /* ignore */ }
    document.removeEventListener('scroll', onBubbleScroll, true);
    window.removeEventListener('resize', scheduleBubbleReposition);
  }

  async function startSelectionPolish(candidate) {
    if (!config.configured) {
      showToast(t('ai.notConfigured'), 'error');
      return;
    }
    if (busy || splitState) return;
    const st = getEditorState();
    if (!st.nodeId || !st.isOwner || st.locked || st.nodeId !== candidate.nodeId) return;
    closeBubble();
    bubbleRequestCounter += 1;
    const token = bubbleRequestCounter;
    createBubble(candidate, true);
    if (bubbleState) bubbleState.token = token;
    const controller = bubbleState.controller;
    try {
      const result = await streamAiRequest(
        '/api/ai/polish-selection',
        { node_id: candidate.nodeId, text: candidate.text },
        (event) => {
          if (!bubbleState || bubbleState.token !== token) return;
          if (event.type === 'delta') {
            bubbleState.text += event.text || '';
            if (!bubbleState.loading && bubbleState.error) bubbleState.error = '';
            scheduleBubbleRender();
          }
        },
        { signal: controller.signal },
      );
      if (!bubbleState || bubbleState.token !== token) return;
      if (result && result.json) {
        if (!result.json.text) throw new Error(t('ai.selectionPolishFailed'));
        bubbleState.text = String(result.json.text);
      }
      if (!bubbleState.text) throw new Error(t('ai.selectionPolishFailed'));
      bubbleState.loading = false;
      renderBubble();
      scheduleBubbleReposition();
    } catch (err) {
      if (!bubbleState || bubbleState.token !== token) return;
      if (err && err.name === 'AbortError') return;
      bubbleState.loading = false;
      if (!bubbleState.text) {
        bubbleState.error = (err && err.message) || t('ai.selectionPolishFailed');
      }
      renderBubble();
      scheduleBubbleReposition();
    }
  }

  async function applyBubble() {
    if (!bubbleState || bubbleState.loading || bubbleState.error) return;
    const state = bubbleState;
    const newText = state.text;
    const st = getEditorState();
    if (!st.nodeId || st.nodeId !== state.nodeId) {
      closeBubble();
      return;
    }
    let replaced = false;
    if (state.range) {
      try {
        const sel = window.getSelection();
        sel.removeAllRanges();
        sel.addRange(state.range);
        replaced = document.execCommand('insertText', false, newText);
      } catch (_) {
        replaced = false;
      }
    }
    try {
      if (replaced) {
        const contentAfter = (typeof WikiEditor.getContent === 'function')
          ? (WikiEditor.getContent() || '') : '';
        const looksApplied = contentAfter.indexOf(newText) >= 0
          || contentAfter.indexOf(state.originalText) < 0;
        if (looksApplied) {
          const saved = await WikiEditor.notifyExternalAiEdit();
          if (saved === false) throw new Error(t('ai.applyFailed'));
        } else {
          const ok = await WikiEditor.replaceSelectionFallback(state.originalText, newText);
          if (!ok) throw new Error(t('ai.applyFailed'));
        }
      } else {
        const ok = await WikiEditor.replaceSelectionFallback(state.originalText, newText);
        if (!ok) throw new Error(t('ai.applyFailed'));
      }
      showToast(t('ai.selectionApplied'), 'success');
      closeBubble();
    } catch (err) {
      showToast((err && err.message) || t('ai.applyFailed'), 'error');
    }
  }

  function handleSelectionPolishClick(e) {
    if (e) {
      e.preventDefault();
      e.stopPropagation();
    }
    const candidate = selectionCandidate;
    hideSelectionMenu();
    if (!candidate) return;
    startSelectionPolish(candidate);
  }

  function onDocumentClick(e) {
    if (!SELECTION_MENU) return;
    if (!e.target.closest('#ai-selection-menu')) {
      SELECTION_MENU.style.display = 'none';
      selectionCandidate = null;
    }
  }

  function onDocumentKeyDown(e) {
    if (e.key === 'Escape') {
      if (SELECTION_MENU && SELECTION_MENU.style.display !== 'none') hideSelectionMenu();
      if (bubbleState) closeBubble();
    }
  }

  function onLanguageChange() {
    if (splitState && SPLIT_VIEW) {
      const titleKey = splitState.mode === 'verify' ? 'ai.verifyResult' : 'ai.polishResult';
      if (RIGHT_TITLE) {
        RIGHT_TITLE.setAttribute('data-i18n', titleKey);
        RIGHT_TITLE.textContent = t(titleKey);
      }
      I18n.apply(SPLIT_VIEW);
    }
    if (bubbleState) {
      renderBubble();
      scheduleBubbleReposition();
    }
    if (SETTINGS_OVERLAY) I18n.apply(SETTINGS_OVERLAY);
  }

  function init() {
    if (SETTINGS_BTN) SETTINGS_BTN.addEventListener('click', openSettings);
    if (SETTINGS_SAVE) SETTINGS_SAVE.addEventListener('click', saveSettings);
    if (BTN_POLISH) BTN_POLISH.addEventListener('click', () => runFullAction('polish'));
    if (BTN_VERIFY) BTN_VERIFY.addEventListener('click', () => runFullAction('verify'));
    if (BTN_EXIT) BTN_EXIT.addEventListener('click', closeSplitView);
    if (SELECTION_POLISH_ITEM) {
      SELECTION_POLISH_ITEM.addEventListener('click', handleSelectionPolishClick);
    }
    document.addEventListener('contextmenu', onEditorContextMenu);
    document.addEventListener('click', onDocumentClick);
    document.addEventListener('keydown', onDocumentKeyDown);
    I18n.onChange(onLanguageChange);
    updateToolbar();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }

  return {
    refreshConfig,
    reset,
    onEditorStateChange,
    openSettings,
  };
})();
