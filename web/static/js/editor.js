/* Ops Wiki — Editor 2.0: title bar + block-level WYSIWYG editing.
 *
 * 设计 / Design:
 *   - 文档按空行切成「块」（代码围栏与 $$ 公式内部的空行不切）；
 *     The document is split into blocks on blank lines (blank lines inside
 *     fenced code and $$ math are preserved).
 *   - 每一块单独解析 / 消毒 / 渲染：某一块出错只影响该块，不再影响整页。
 *     Each block is parsed/sanitised/rendered on its own: a broken block only
 *     hurts itself, never the whole page.
 *   - 点击某块 → 该块变成纯文本编辑框；回车或失焦 → 立即渲染回 HTML。
 *     Click a block to edit its raw Markdown; Enter or blur renders it back.
 *   - 保存 / 自动保存 / 锁定 / 分享 / 高亮搜索管线保持不变（Markdown 源写入
 *     隐藏的 textarea，对外接口与旧版一致）。
 *     The save/autosave/lock/share/highlight pipelines are unchanged; the
 *     Markdown source lives in a hidden textarea, so the public API stays the same.
 */

const WikiEditor = (() => {
  let currentNodeId = null;
  let isDirty = false;
  let isOwner = false;
  let currentLocked = false;   // 当前加载文章是否处于锁定状态 / whether the loaded article is locked
  let unlockedViewing = false; // 是否已输入正确密码、临时解锁查看 / temporarily unlocked after a correct password
  let contentBackup = '';
  let saveIndicatorToken = 0;  // 用于取消过期提示的淡出 / invalidates an older fade-out of the save indicator
  let saveIndicatorTimer = null;
  let autoSaveTimer = null;    // 停止修改后自动保存的定时器 / timer that autosaves once editing stops
  let currentTitle = '';       // 当前标题（编辑区顶部） / the current title shown above the editor

  // ─── 阅读位置 / Reading position ───
  const readPositions = new Map();          // nodeId -> 最新本地滚动高度 / latest local scrollTop
  const persistedReadPositions = new Map(); // nodeId -> 已回传/已确认的高度 / last persisted scrollTop
  let readPositionSaveTimer = null;
  let pendingReadPosition = null;           // { nodeId, scrollTop } / queued save
  let scrollRestoreToken = 0;               // 取消过期的异步恢复 / invalidates stale restores
  let restoringScroll = false;              // 恢复期间不记录滚动事件 / ignore programmatic scrolls

  // ─── 块模型 / Block model ───
  const blocks = [];           // 每块的 Markdown 原文 / raw Markdown per block
  let activeIndex = -1;        // 正在编辑的块下标（-1 表示没有） / index of the block being edited
  let activeTextarea = null;   // 正在编辑的 textarea / the active textarea
  let lastEditIndex = 0;       // 最近一次编辑的块，供工具栏回退定位 / last edited block
  let savedSelectionStart = 0; // 光标位置，供工具栏按钮使用 / caret position for toolbar buttons
  let savedSelectionEnd = 0;

  const MARKDOWN_SOURCE = document.getElementById('markdown-editor');
  const BLOCK_STACK = document.getElementById('html-preview');
  const BLOCK_LIST = document.getElementById('block-list');
  const RICH_HOST = document.getElementById('vditor-editor');
  const EDITOR_CONTAINER = document.getElementById('editor-container');
  const TITLE_INPUT = document.getElementById('doc-title-input');
  const PLACEHOLDER = document.getElementById('editor-placeholder');
  const SPLIT_EDITOR = document.getElementById('split-editor');
  const BTN_INSERT_IMAGE = document.getElementById('btn-insert-image');
  const SAVE_STATUS = document.getElementById('save-status');
  const READONLY_BADGE = document.getElementById('readonly-badge');
  const HIGHLIGHT_INPUT = document.getElementById('highlight-input');
  const HL_PREV = document.getElementById('hl-prev');
  const HL_NEXT = document.getElementById('hl-next');
  const HL_COUNT = document.getElementById('hl-count');
  const SHARE_BAR = document.getElementById('share-bar');
  const MD_TOOLBAR = document.getElementById('md-toolbar');
  const LOCK_OVERLAY = document.getElementById('lock-overlay');
  const LOCK_BTN = document.getElementById('btn-lock');
  const UNLOCK_FORM = document.getElementById('unlock-form');
  const UNLOCK_PWD = document.getElementById('unlock-password');
  const UNLOCK_ERROR = document.getElementById('unlock-error');
  const LOCK_DIALOG = document.getElementById('lock-dialog');
  const LOCK_ENABLE_VIEW = document.getElementById('lock-enable-view');
  const LOCK_ENABLED_VIEW = document.getElementById('lock-enabled-view');
  const LOCK_DIALOG_TITLE = document.getElementById('lock-dialog-title');
  const LOCK_PWD = document.getElementById('lock-pwd');
  const LOCK_PWD_CONFIRM = document.getElementById('lock-pwd-confirm');
  const LOCK_PWD_HINT = document.getElementById('lock-pwd-hint');
  const LOCK_NEW_PWD = document.getElementById('lock-new-pwd');
  const LOCK_NEW_PWD_CONFIRM = document.getElementById('lock-new-pwd-confirm');
  const LOCK_NEW_PWD_HINT = document.getElementById('lock-new-pwd-hint');
  const BTN_LOCK_SAVE = document.getElementById('btn-lock-save');
  const BTN_LOCK_UNLOCK = document.getElementById('btn-lock-unlock');
  const BTN_SCROLL_TOP = document.getElementById('btn-scroll-top');
  const TOOLBAR_RIGHT = document.querySelector('#toolbar .toolbar-right');

  // 高亮搜索的匹配导航状态
  // Highlight search: match navigation state
  let hlKeyword = '';
  let hlMatchCount = 0;
  let hlMatchIndex = 0;

  function escapeHtmlEditor(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
  }

  // ─── Markdown → HTML（沿用旧管线：marked + KaTeX 扩展 + DOMPurify）───
  // ─── Markdown → HTML (same pipeline: marked + KaTeX extension + DOMPurify) ───

  // LaTeX 数学公式：注册 marked 扩展，借助 KaTeX 在解析阶段直接渲染。
  // LaTeX math: a marked extension renders formulas with KaTeX during parsing.
  // 该扩展运行在代码块 / 行内代码之后，因此正文中出现的 $ 不会与代码里的 $
  // It runs after code blocks and inline code, so $ in prose never collides with $
  // 冲突；公式内部的下划线、星号等也不会被 marked 当作强调处理。
  function initMathExtension() {
    if (typeof marked === 'undefined' || marked.__mathExtInstalled) return;
    marked.use({
      extensions: [
        {
          name: 'blockMath',
          level: 'block',
          start(src) { return src.indexOf('$$'); },
          tokenizer(src) {
            const m = /^\$\$([\s\S]+?)\$\$/.exec(src);
            if (m) {
              return { type: 'blockMath', raw: m[0], text: m[1].trim() };
            }
          },
          renderer(token) {
            try {
              if (typeof katex !== 'undefined') {
                return katex.renderToString(token.text, { displayMode: true, throwOnError: false });
              }
            } catch (e) { /* 降级为纯文本 / fall back to plain text */ }
            return '<pre class="math-fallback">' + escapeHtmlEditor(token.text) + '</pre>';
          },
        },
        {
          name: 'inlineMath',
          level: 'inline',
          start(src) { const i = src.indexOf('$'); return i < 0 ? undefined : i; },
          tokenizer(src) {
            let m = /^\$\$(?!\s)([\s\S]+?)(?<!\s)\$\$/.exec(src);
            if (m) return { type: 'inlineMath', raw: m[0], text: m[1].trim(), display: true };
            m = /^\$(?!\s)((?:\\.|[^\\$])+?)(?<!\s)\$/.exec(src);
            if (m) return { type: 'inlineMath', raw: m[0], text: m[1].trim(), display: false };
          },
          renderer(token) {
            try {
              if (typeof katex !== 'undefined') {
                return katex.renderToString(token.text, { displayMode: !!token.display, throwOnError: false });
              }
            } catch (e) { /* 降级为纯文本 / fall back to plain text */ }
            return (token.display ? '$$' : '$') + escapeHtmlEditor(token.text) + (token.display ? '$$' : '$');
          },
        },
      ],
    });
    marked.__mathExtInstalled = true;
  }

  initMathExtension();

  function markdownToHtml(md) {
    if (typeof marked !== 'undefined') {
      try {
        const html = marked.parse(md || '');
        // 存储型 XSS 防线：用户 Markdown 渲染结果必须经过 DOMPurify 消毒后再进预览。
        // 使用默认配置：拦截 script/iframe/事件属性，同时保留 KaTeX 所需的 style 与 MathML。
        // Stored-XSS guard: sanitize rendered user Markdown with DOMPurify (default profile
        // keeps KaTeX styles/MathML while stripping scripts, iframes and event handlers).
        if (typeof DOMPurify !== 'undefined') {
          return DOMPurify.sanitize(html);
        }
        // DOMPurify 缺失时 fail closed：不再回退原始 HTML
        // Fail closed when DOMPurify is missing: never return raw HTML
        const safe = document.createElement('div');
        safe.textContent = html;
        return '<pre class="md-fallback">' + safe.innerHTML + '</pre>';
      } catch (e) {
        return '<p>' + escapeHtmlEditor(I18n.t('editor.renderFailed')) + '</p>';
      }
    }
    return escapeHtmlEditor(md || '').replace(/\n/g, '<br>');
  }

  // 单块渲染：任何异常都被限制在这一块内，并附带原始 Markdown 便于修复
  // Render one block: any failure stays inside this block and shows the raw source
  function renderBlockHtml(md) {
    try {
      return markdownToHtml(md);
    } catch (_) {
      return '<div class="block-error"><p>' + escapeHtmlEditor(I18n.t('editor.blockError')) +
        '</p><pre>' + escapeHtmlEditor(md) + '</pre></div>';
    }
  }

  // ─── Mermaid 图表渲染（逐块后处理，坏图只影响所在块）───
  // ─── Mermaid rendering, post-processed per block; a broken diagram stays local ───
  let mermaidReady = false;
  let mermaidTimer = null;

  function sanitizeMermaidSvg(svg) {
    if (typeof DOMPurify === 'undefined') return '';
    try {
      return DOMPurify.sanitize(svg);
    } catch (_) {
      return '';
    }
  }

  // 源码 -> 渲染结果 的缓存，避免重绘时图表闪回代码块
  // source -> render result cache; keeps re-renders from flashing back to code blocks
  const MERMAID_CACHE = new Map();
  const MERMAID_CACHE_MAX = 160;

  function newMermaidId() {
    return 'mmd-' + Math.random().toString(36).slice(2, 10);
  }

  let mermaidHost = null;

  function getMermaidHost() {
    if (!mermaidHost || !mermaidHost.isConnected) {
      mermaidHost = document.createElement('div');
      mermaidHost.setAttribute('aria-hidden', 'true');
      mermaidHost.style.cssText = 'position:absolute;left:-10000px;top:0;height:1px;overflow:hidden;pointer-events:none;';
      document.body.appendChild(mermaidHost);
    }
    mermaidHost.style.width = Math.max(320, (BLOCK_STACK && BLOCK_STACK.clientWidth) || 800) + 'px';
    return mermaidHost;
  }

  function mermaidNodeFromCache(hit) {
    if (hit.svg === null) {
      const err = document.createElement('pre');
      err.className = 'mermaid-error';
      err.textContent = I18n.t('editor.mermaidFailed') + '\n' + hit.src;
      return err;
    }
    const box = document.createElement('div');
    box.className = 'mermaid-block';
    box.innerHTML = hit.svg.split(hit.id).join(newMermaidId());
    return box;
  }

  function rememberMermaidResult(src, result) {
    if (MERMAID_CACHE.size >= MERMAID_CACHE_MAX) {
      MERMAID_CACHE.delete(MERMAID_CACHE.keys().next().value);
    }
    MERMAID_CACHE.set(src, result);
  }

  // 同步回填缓存中的图表，避免重绘时闪烁
  // Synchronously restore cached diagrams to avoid flashing on re-render
  function restoreMermaidFromCache(root) {
    if (!root) return;
    root.querySelectorAll('pre > code.language-mermaid').forEach((codeEl) => {
      const pre = codeEl.parentElement;
      if (!pre) return;
      const hit = MERMAID_CACHE.get(codeEl.textContent);
      if (hit) pre.replaceWith(mermaidNodeFromCache(hit));
    });
  }

  function scheduleMermaidFor(root) {
    if (typeof mermaid === 'undefined' || !root) return;
    if (mermaidTimer) clearTimeout(mermaidTimer);
    // 轻微防抖，避免连续输入时反复重绘大图 / Slight debounce so fast typing does not re-render large diagrams
    mermaidTimer = setTimeout(() => renderMermaidNow(root), 180);
  }

  // 串行渲染：共用同一个离屏容器，同一时刻只有一张图在渲染
  // Sequential rendering through one off-screen host: one diagram at a time
  async function renderMermaidNow(root) {
    if (typeof mermaid === 'undefined' || !root || !root.isConnected) return;
    const blocksToRender = Array.from(root.querySelectorAll('pre > code.language-mermaid'));
    if (!blocksToRender.length) return;
    if (!mermaidReady) {
      try {
        mermaid.initialize({
          startOnLoad: false,
          securityLevel: 'antiscript',
          theme: 'base',
          fontFamily: 'inherit',
          // 使用 SVG 文本标签（而不是 foreignObject 里的 HTML）：DOMPurify 会
          // 清掉 foreignObject 内容，节点文字会整块消失；文本标签能通过消毒。
          // 顶层 htmlLabels 是当前版本的生效开关，flowchart 层同时设置以兼容。
          // Use SVG text labels instead of HTML inside foreignObject: DOMPurify
          // strips foreignObject content (node labels vanish); text labels pass
          // sanitisation. The top-level key is the effective switch in this
          // version; the flowchart-level one is kept for compatibility.
          htmlLabels: false,
          flowchart: { htmlLabels: false },
        });
      } catch (e) { /* 忽略初始化错误 / ignore initialisation errors */ }
      mermaidReady = true;
    }
    const host = getMermaidHost();
    for (const codeEl of blocksToRender) {
      const pre = codeEl.parentElement;
      if (!pre || !pre.isConnected) continue;
      const src = codeEl.textContent;
      const id = newMermaidId();
      host.replaceChildren();
      try {
        const { svg } = await mermaid.render(id, src, host);
        const safeSvg = sanitizeMermaidSvg(svg);
        if (!safeSvg) throw new Error('mermaid sanitize failed');
        rememberMermaidResult(src, { id, svg: safeSvg });
        const box = document.createElement('div');
        box.className = 'mermaid-block';
        box.innerHTML = safeSvg;
        if (pre.parentNode) pre.replaceWith(box);
      } catch (_) {
        rememberMermaidResult(src, { id: null, svg: null, src });
        const err = document.createElement('pre');
        err.className = 'mermaid-error';
        err.textContent = I18n.t('editor.mermaidFailed') + '\n' + src;
        if (pre.parentNode) pre.replaceWith(err);
      }
    }
  }

  // ─── 块切分 / Block splitting ───

  // 按空行切块；代码围栏（``` / ~~~）与独立 $$ 行内部不切
  // Split on blank lines, never inside fenced code or a standalone $$ math block
  function splitIntoBlocks(md) {
    const text = String(md || '').replace(/\r\n?/g, '\n');
    if (!text.trim()) return [''];
    const out = [];
    let cur = [];
    let fence = '';      // 当前代码围栏标记 / current fence marker
    let inMathBlock = false;
    for (const line of text.split('\n')) {
      const fenceMatch = /^\s{0,3}(`{3,}|~{3,})/.exec(line);
      if (fenceMatch) {
        const ch = fenceMatch[1][0];
        if (!fence) fence = ch;
        else if (fence === ch) fence = '';
      }
      if (!fence && /^\s*\$\$\s*$/.test(line)) inMathBlock = !inMathBlock;
      const blank = !line.trim();
      if (!fence && !inMathBlock && blank) {
        if (cur.length) { out.push(cur.join('\n')); cur = []; }
        continue;
      }
      cur.push(line);
    }
    if (cur.length) out.push(cur.join('\n'));
    return out.length ? out : [''];
  }

  // 序列化回整篇 Markdown（含正在编辑的块；空块不写入）
  // Serialise the whole document (including the active block; empty blocks dropped)
  function serializedContent() {
    const list = blocks.slice();
    if (activeIndex >= 0 && activeTextarea) list[activeIndex] = activeTextarea.value;
    return list.filter((b) => String(b || '').trim() !== '').join('\n\n');
  }

  function syncSource() {
    MARKDOWN_SOURCE.value = serializedContent();
  }

  function blockElement(index) {
    return BLOCK_LIST.querySelector('.doc-block[data-index="' + index + '"]');
  }

  function reindexBlocks() {
    const els = BLOCK_LIST.querySelectorAll('.doc-block');
    els.forEach((el, i) => { el.dataset.index = String(i); });
  }

  function renderAllBlocks() {
    BLOCK_LIST.innerHTML = '';
    blocks.forEach((md, i) => {
      const el = document.createElement('div');
      el.className = 'doc-block';
      el.dataset.index = String(i);
      paintBlock(el, md);
      BLOCK_LIST.appendChild(el);
    });
    syncSource();
    scheduleMermaidFor(BLOCK_LIST);
  }

  function markDirty() {
    if (!currentNodeId) return;
    isDirty = true;
    scheduleAutoSave();
  }

  // ─── 块内编辑 / Editing a block ───

  function autosizeTextarea(ta) {
    ta.style.height = 'auto';
    ta.style.height = Math.max(24, ta.scrollHeight) + 'px';
  }

  function setCaret(ta, pos) {
    const p = Math.max(0, Math.min(ta.value.length, pos));
    ta.setSelectionRange(p, p);
    savedSelectionStart = savedSelectionEnd = p;
  }

  // 结束当前编辑并渲染回 HTML；返回是否提交了改动
  // Finish editing and render back to HTML; returns whether anything changed
  function commitActive() {
    if (activeIndex < 0 || !activeTextarea) return false;
    const index = activeIndex;
    const ta = activeTextarea;
    const md = ta.value.replace(/[ \t]+$/gm, '').replace(/\s+$/, '');
    const el = blockElement(index);
    activeIndex = -1;
    activeTextarea = null;
    if (!el) { syncSource(); return false; }
    const prev = blocks[index];
    let changed = md !== prev;
    if (!md && blocks.length > 1) {
      blocks.splice(index, 1);
      el.remove();
      reindexBlocks();
      changed = true;
    } else {
      blocks[index] = md;
      el.classList.remove('is-editing');
      paintBlock(el, md);
      scheduleMermaidFor(el);
    }
    syncSource();
    if (changed) markDirty();
    return changed;
  }

  function canEdit() {
    return !!(currentNodeId && isOwner);
  }

  function beginEdit(index, caret) {
    if (!canEdit()) return;
    if (activeIndex === index) return;
    // 先记住目标元素：提交其它块时可能删除空块并改变下标
    // Remember the target element first: committing another block may delete an
    // empty block and shift every index
    const targetEl = blockElement(index);
    commitActive();
    const el = (targetEl && targetEl.isConnected)
      ? targetEl
      : blockElement(Math.min(Math.max(0, index), Math.max(0, blocks.length - 1)));
    if (!el) return;

    activeIndex = Number(el.dataset.index);
    lastEditIndex = activeIndex;
    el.classList.add('is-editing');
    el.innerHTML = '';

    const ta = document.createElement('textarea');
    ta.className = 'block-source';
    ta.spellcheck = false;
    ta.value = blocks[activeIndex] || '';
    el.appendChild(ta);
    activeTextarea = ta;
    autosizeTextarea(ta);
    bindBlockTextarea(ta);
    ta.focus();
    const pos = caret === 'end'
      ? ta.value.length
      : (typeof caret === 'number' ? caret : 0);
    setCaret(ta, pos);
    // 让编辑中的块保持在可视区域内
    // Keep the block being edited inside the viewport
    ta.scrollIntoView({ block: 'nearest' });
  }

  function bindBlockTextarea(ta) {
    ta.addEventListener('input', () => {
      autosizeTextarea(ta);
      if (currentNodeId) {
        syncSource();
        markDirty();
      }
    });

    ta.addEventListener('keydown', (e) => {
      if (e.isComposing || e.keyCode === 229) return;

      // Esc：结束编辑并立即渲染（避免误触把刚写的内容丢掉）
      // Esc finishes editing and renders right away; typed text is never lost
      if (e.key === 'Escape') {
        e.preventDefault();
        commitActive();
        return;
      }

      // 行首退格：与上一块合并（等于删除上一行与这一行之间的换行）
      // Backspace at the start of a block: merge with the previous block,
      // equivalent to deleting the line break between the two lines
      if (e.key === 'Backspace' && ta.selectionStart === 0 && ta.selectionEnd === 0) {
        if (mergeWithPrevious()) e.preventDefault();
        return;
      }
      // 行尾 Delete：把下一块并进来
      // Delete at the end of a block pulls the next block in
      if (e.key === 'Delete'
        && ta.selectionStart === ta.value.length
        && ta.selectionEnd === ta.value.length) {
        if (mergeWithNext()) e.preventDefault();
        return;
      }

      if (e.key === 'Tab') {
        e.preventDefault();
        const start = ta.selectionStart;
        ta.value = ta.value.slice(0, start) + '  ' + ta.value.slice(ta.selectionEnd);
        setCaret(ta, start + 2);
        autosizeTextarea(ta);
        return;
      }

      if ((e.ctrlKey || e.metaKey) && (e.key === 'b' || e.key === 'B')) {
        e.preventDefault();
        applyMarkdownFormat('bold');
        return;
      }
      if ((e.ctrlKey || e.metaKey) && (e.key === 'i' || e.key === 'I')) {
        e.preventDefault();
        applyMarkdownFormat('italic');
        return;
      }

      // 回车：就在当前编辑框里换行（不重建 textarea）；列表/任务自动续写
      // Enter inserts a newline in place (no textarea rebuild); list markers
      // continue automatically
      if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        handleSmartEnter(ta);
        return;
      }

      // Shift+回车：普通软换行（不续写标记、不空行），用于块内多行
      // Shift+Enter inserts a plain line break without continuing markers
    });

    ta.addEventListener('keyup', () => {
      savedSelectionStart = ta.selectionStart;
      savedSelectionEnd = ta.selectionEnd;
    });
    ta.addEventListener('mouseup', () => {
      savedSelectionStart = ta.selectionStart;
      savedSelectionEnd = ta.selectionEnd;
    });
    ta.addEventListener('select', () => {
      savedSelectionStart = ta.selectionStart;
      savedSelectionEnd = ta.selectionEnd;
    });
    ta.addEventListener('blur', () => { commitActive(); });

    // 粘贴：图片→上传插入；Markdown 文本→就地渲染成块；Ctrl/Cmd+Shift+V 保持源码
    // Paste: images upload; Markdown text is rendered into blocks at once;
    // Ctrl/Cmd+Shift+V keeps the raw text instead
    ta.addEventListener('paste', async (e) => {
      if (!canEdit()) return;
      const data = e.clipboardData || window.clipboardData;
      if (!data) return;
      const imgs = [];
      if (data.items) {
        for (const it of data.items) {
          if (it.type && it.type.startsWith('image/')) {
            const f = it.getAsFile();
            if (f) imgs.push(f);
          }
        }
      }
      if (imgs.length) {
        e.preventDefault();
        savedSelectionStart = ta.selectionStart;
        savedSelectionEnd = ta.selectionEnd;
        await uploadAndInsertImages(imgs, ta);
        return;
      }
      if (e.shiftKey) return; // 纯文本粘贴模式，交给浏览器 / plain paste stays raw
      const text = data.getData ? data.getData('text/plain') : '';
      if (!text || !text.trim()) return;
      e.preventDefault();
      insertPastedMarkdown(text, ta);
    });
    ta.addEventListener('dragover', (e) => {
      if (canEdit()) e.preventDefault();
    });
    ta.addEventListener('drop', async (e) => {
      if (!canEdit()) return;
      const dt = e.dataTransfer;
      if (!dt) return;
      const imgs = [...dt.files].filter((f) => f.type && f.type.startsWith('image/'));
      if (imgs.length) {
        e.preventDefault();
        savedSelectionStart = ta.selectionStart;
        savedSelectionEnd = ta.selectionEnd;
        await uploadAndInsertImages(imgs, ta);
      }
    });
  }

  // 粘贴 Markdown：在光标处切分当前块，粘贴内容按块渲染，末尾留一个可继续输入的光标
  // Paste Markdown: split at the caret, render the pasted content as blocks,
  // and leave a caret-ready empty block afterwards
  function insertPastedMarkdown(text, ta) {
    const raw = String(text || '').replace(/\r\n?/g, '\n');
    if (!raw.trim()) return false;
    const pasted = splitIntoBlocks(raw).map((b) => b.replace(/\s+$/, ''));
    while (pasted.length && !pasted[0].trim()) pasted.shift();
    while (pasted.length && !pasted[pasted.length - 1].trim()) pasted.pop();
    if (!pasted.length) return false;

    const editing = (ta && activeIndex >= 0) ? { index: activeIndex, ta } : null;
    let left = '';
    let right = '';
    if (editing) {
      const caret = editing.ta.selectionStart;
      const end = editing.ta.selectionEnd;
      left = editing.ta.value.slice(0, caret).replace(/[ \t]+$/gm, '').replace(/\s+$/, '');
      right = editing.ta.value.slice(end).replace(/^\s+/, '');
    }

    const head = editing ? blocks.slice(0, editing.index) : blocks.slice();
    while (head.length && !String(head[head.length - 1] || '').trim()) head.pop();
    const result = head.slice();
    if (left) result.push(left);
    result.push(...pasted);
    const caretIndex = result.length;
    result.push(right || '');

    activeIndex = -1;
    activeTextarea = null;
    blocks.length = 0;
    result.forEach((b) => blocks.push(String(b)));
    const keepScroll = BLOCK_STACK.scrollTop;
    renderAllBlocks();
    BLOCK_STACK.scrollTop = keepScroll;
    markDirty();
    beginEdit(caretIndex, 'start');
    return true;
  }

  // ─── 智能回车 / Smart Enter ───

  // 在光标处插入文本，并把光标落到插入内容之后
  // Insert text at the caret and place the caret right after it
  function replaceSelection(text) {
    const ta = activeTextarea;
    if (!ta) return;
    const start = ta.selectionStart;
    const end = ta.selectionEnd;
    ta.value = ta.value.slice(0, start) + text + ta.value.slice(end);
    const pos = start + text.length;
    ta.selectionStart = ta.selectionEnd = pos;
    autosizeTextarea(ta);
    syncSource();
    markDirty();
  }

  // 光标是否位于围栏代码块内部（``` / ~~~）/ Whether the caret sits inside a fenced code block
  function inFencedCode(text, pos) {
    let fence = '';
    String(text).slice(0, pos).split('\n').forEach((line) => {
      const m = /^\s{0,3}(`{3,}|~{3,})/.exec(line);
      if (!m) return;
      const ch = m[1][0];
      if (!fence) fence = ch;
      else if (fence === ch) fence = '';
    });
    return !!fence;
  }

  // 回车 = 在同一个编辑框里换行，不重建 textarea：
  //   - 代码围栏内：普通换行
  //   - 列表 / 任务清单：自动续写标记（有序列表数字递增），空项回车退出列表
  //   - 引用：续写 “> ”
  //   - 普通段落：空一行（等于新段落）
  // Enter inserts a newline in place (no textarea rebuild): inside fenced code
  // it is a plain newline; list, task and quote lines continue their marker
  // (ordered numbers increment); an empty list item exits the list; plain text
  // gets a blank line, i.e. a new paragraph.
  function handleSmartEnter(ta) {
    if (!ta) return;
    if (!ta.value) return;                     // 空块回车不产生空行
    if (ta.selectionStart !== ta.selectionEnd) {
      replaceSelection('\n');
      return;
    }
    if (inFencedCode(ta.value, ta.selectionStart)) {
      replaceSelection('\n');
      return;
    }

    const pos = ta.selectionStart;
    const lineStart = ta.value.lastIndexOf('\n', pos - 1) + 1;
    const nextBreak = ta.value.indexOf('\n', pos);
    const lineEnd = nextBreak === -1 ? ta.value.length : nextBreak;
    const line = ta.value.slice(lineStart, lineEnd);

    const listMatch = /^(\s*)([-*+]|\d+\.)\s+(\[[ xX]\]\s+)?(.*)$/.exec(line);
    if (listMatch) {
      const indent = listMatch[1];
      const marker = listMatch[2];
      const isTask = !!listMatch[3];
      const content = listMatch[4] || '';
      if (!content.trim()) {
        // 空的列表项：删掉标记本身、留一个空行，等于退出列表
        // An empty item: drop the marker and keep a blank line (exits the list)
        ta.value = ta.value.slice(0, lineStart) + ta.value.slice(lineEnd);
        ta.selectionStart = ta.selectionEnd = lineStart;
        autosizeTextarea(ta);
        syncSource();
        markDirty();
        return;
      }
      const nextMarker = /^\d+\.$/.test(marker)
        ? `${parseInt(marker, 10) + 1}.` : marker;
      replaceSelection('\n' + indent + nextMarker + ' ' + (isTask ? '[ ] ' : ''));
      return;
    }

    if (/^\s*>/.test(line) && line.replace(/^\s*>\s?/, '').trim()) {
      replaceSelection('\n> ');
      return;
    }

    replaceSelection('\n\n');
  }

  // ─── 行合并 / Merging adjacent blocks ───

  // 代码围栏与表格不做行合并（并进去会把结构写坏）
  // Fenced code and tables are never merged (joining would corrupt the structure)
  function mergeableBlock(md) {
    const text = String(md || '');
    if (!text.trim()) return true;
    if (/^\s{0,3}(`{3,}|~{3,})/m.test(text)) return false;
    if (/^\s*\|/.test(text) && /\|\s*:?-{3,}/.test(text)) return false;
    return true;
  }

  // 行首 Backspace：把当前块并到上一块末尾，光标停在接缝处
  // Backspace at the start: merge the block into the previous one, caret at the seam
  function mergeWithPrevious() {
    if (activeIndex <= 0 || !activeTextarea) return false;
    const index = activeIndex;
    const prevIndex = index - 1;
    const prevMd = String(blocks[prevIndex] || '');
    if (!mergeableBlock(prevMd)) return false;
    const ta = activeTextarea;
    const merged = prevMd ? (prevMd + '\n' + ta.value) : ta.value;
    const prevEl = blockElement(prevIndex);
    if (prevEl) prevEl.remove();
    blocks[prevIndex] = merged;
    blocks.splice(index, 1);
    reindexBlocks();
    ta.value = merged;
    activeIndex = prevIndex;
    lastEditIndex = prevIndex;
    setCaret(ta, prevMd ? prevMd.length : 0);
    autosizeTextarea(ta);
    syncSource();
    markDirty();
    return true;
  }

  // 行尾 Delete：把下一块并进当前块（仍在编辑，不新建 textarea）
  // Delete at the end: pull the next block into the current one, keep editing
  function mergeWithNext() {
    if (activeIndex < 0 || !activeTextarea) return false;
    const nextIndex = activeIndex + 1;
    if (nextIndex >= blocks.length) return false;
    const nextMd = String(blocks[nextIndex] || '');
    if (!mergeableBlock(nextMd)) return false;
    const ta = activeTextarea;
    const pos = ta.value.length;
    const nextEl = blockElement(nextIndex);
    if (nextEl) nextEl.remove();
    blocks[activeIndex] = nextMd ? (ta.value + '\n' + nextMd) : ta.value;
    blocks.splice(nextIndex, 1);
    reindexBlocks();
    ta.value = blocks[activeIndex];
    setCaret(ta, pos);
    autosizeTextarea(ta);
    syncSource();
    markDirty();
    return true;
  }

  // ─── 表格单元格就地编辑 / In-place table cell editing ───

  // 单元格内容按行内 Markdown 解析（加粗、公式等），不显示整表源码
  // Cell content is parsed as inline Markdown, never showing the raw table
  function inlineMdToHtml(text) {
    const raw = String(text || '');
    if (!raw.trim()) return '';
    try {
      if (typeof marked !== 'undefined' && marked.parseInline) {
        const html = marked.parseInline(raw);
        if (typeof DOMPurify !== 'undefined') {
          return DOMPurify.sanitize(html, { ADD_TAGS: ['mark'] });
        }
        return escapeHtmlEditor(raw);
      }
    } catch (_) { /* 降级为纯文本 / fall back to plain text */ }
    return escapeHtmlEditor(raw);
  }

  // 找到块内表格在 Markdown 源码中的行区间
  // Locate the table's line range inside the block's Markdown source
  function tableRange(md) {
    const lines = String(md || '').split('\n');
    const start = lines.findIndex((l) => /^\s*\|/.test(l));
    if (start < 0) return null;
    let end = start;
    while (end < lines.length && lines[end].indexOf('|') >= 0) end++;
    if (end - start < 2) return null;
    return { lines, start, end };
  }

  function splitCells(line) {
    let s = String(line || '').trim();
    if (s.startsWith('|')) s = s.slice(1);
    if (s.endsWith('|')) s = s.slice(0, -1);
    return s.split(/(?<!\\)\|/).map((c) => c.trim());
  }

  function nextEditableCell(cell) {
    const table = cell.closest('table');
    if (!table) return null;
    const all = [...table.querySelectorAll('th, td')];
    const i = all.indexOf(cell);
    return (i >= 0 && i + 1 < all.length) ? all[i + 1] : null;
  }

  function attachTableEditing(el) {
    const table = el.querySelector('table');
    if (!table) return;
    table.querySelectorAll('th, td').forEach((cell) => {
      cell.addEventListener('click', (e) => {
        if (!canEdit()) return;
        // 阻止冒泡：否则会触发整块源码编辑（密密麻麻那种）
        // Stop propagation so the whole-block source editor does not open
        e.preventDefault();
        e.stopPropagation();
        startCellEdit(cell);
      });
    });
  }

  function startCellEdit(cell) {
    if (cell.querySelector('input.cell-input')) return;
    const blockEl = cell.closest('.doc-block');
    if (!blockEl) return;
    const index = Number(blockEl.dataset.index);
    const range = tableRange(blocks[index] || '');
    if (!range) return;
    const row = cell.parentElement.rowIndex;   // 0 = 表头行 / header row
    const col = cell.cellIndex;
    const lineIdx = row === 0 ? range.start : range.start + 1 + row;
    if (lineIdx >= range.end) return;
    const cells = splitCells(range.lines[lineIdx]);
    const original = cells[col] != null ? cells[col] : '';
    const originalHtml = cell.innerHTML;

    cell.classList.add('is-editing-cell');
    cell.innerHTML = '';
    const input = document.createElement('input');
    input.type = 'text';
    input.className = 'cell-input';
    input.value = original;
    cell.appendChild(input);
    input.focus();
    input.select();

    let done = false;
    const finish = (commit) => {
      if (done) return;
      done = true;
      cell.classList.remove('is-editing-cell');
      if (!commit) {
        cell.innerHTML = originalHtml;
        return;
      }
      const value = input.value.replace(/\|/g, '\\|').trim();
      const cur = tableRange(blocks[index] || '');
      const curLine = cur ? (row === 0 ? cur.start : cur.start + 1 + row) : -1;
      if (!cur || curLine >= cur.end) {
        cell.innerHTML = originalHtml;
        return;
      }
      const cs = splitCells(cur.lines[curLine]);
      while (cs.length <= col) cs.push('');
      cs[col] = value;
      cur.lines[curLine] = '| ' + cs.join(' | ') + ' |';
      blocks[index] = cur.lines.join('\n');
      syncSource();
      markDirty();
      cell.innerHTML = inlineMdToHtml(value);
    };

    input.addEventListener('keydown', (ev) => {
      if (ev.key === 'Enter') {
        ev.preventDefault();
        finish(true);
      } else if (ev.key === 'Escape') {
        ev.preventDefault();
        finish(false);
      } else if (ev.key === 'Tab') {
        ev.preventDefault();
        finish(true);
        const next = nextEditableCell(cell);
        if (next) startCellEdit(next);
      }
    });
    input.addEventListener('blur', () => finish(true));
  }

  // 渲染一块：HTML + Mermaid 缓存回填 + 表格单元格编辑挂载（唯一入口）
  // Paint one block: HTML + cached diagrams + table-cell editing (single entry point)
  function paintBlock(el, md, html) {
    el.innerHTML = (html != null) ? html : renderBlockHtml(md);
    restoreMermaidFromCache(el);
    attachTableEditing(el);
  }

  // 点击渲染块进入编辑（所有者）；非所有者时链接可正常点击
  // Clicking a rendered block starts editing (owner); links still work for others
  function onBlockClick(e) {
    const block = e.target.closest('.doc-block');
    if (!block) return;
    if (!canEdit()) return;
    const link = e.target.closest('a');
    if (link) e.preventDefault();
    const idx = Number(block.dataset.index);
    if (idx === activeIndex) return;
    beginEdit(idx, 'end');
  }

  // 点击文档空白处：若末尾块为空，直接进入编辑（白纸上点哪都能写）
  // Clicking empty space in the page: edit the trailing empty block if any
  function onStackClick(e) {
    if (!canEdit() || activeIndex >= 0) return;
    if (e.target.closest('.doc-block')) return;
    const last = blocks.length - 1;
    if (last >= 0 && !String(blocks[last] || '').trim()) {
      beginEdit(last, 'end');
      return;
    }
    // 点文档下方空白 → 末尾追加一个空块并进入编辑（继续写）
    // Clicking the empty area below appends a fresh block and starts editing
    blocks.push('');
    const el = document.createElement('div');
    el.className = 'doc-block';
    el.dataset.index = String(blocks.length - 1);
    BLOCK_LIST.appendChild(el);
    markDirty();
    beginEdit(blocks.length - 1, 'end');
  }

  // 不在编辑状态时直接粘贴：把剪贴板里的 Markdown 渲染成块追加到文末
  // Paste while not editing: render the clipboard Markdown into blocks at the end
  function onStackPaste(e) {
    if (!canEdit()) return;
    if (e.target.closest('textarea')) return;  // 编辑框内的粘贴由自身处理 / paste inside the editor is handled by the textarea itself
    const data = e.clipboardData || window.clipboardData;
    const text = data && data.getData ? data.getData('text/plain') : '';
    if (!text || !text.trim()) return;
    e.preventDefault();
    insertPastedMarkdown(text, null);
  }

  // ─── 标题 / Title ───

  async function commitTitle() {
    if (!currentNodeId) return;
    if (!isOwner) { TITLE_INPUT.value = currentTitle; return; }
    const next = (TITLE_INPUT.value || '').trim();
    if (!next) {
      showToast(I18n.t('admin.titleRequired'), 'error');
      TITLE_INPUT.value = currentTitle;
      return;
    }
    if (next === currentTitle) return;
    try {
      const res = await fetch(`/api/nodes/${currentNodeId}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ title: next }),
      });
      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        showToast(data.error || I18n.t('tree.renameFailed'), 'error');
        TITLE_INPUT.value = currentTitle;
        return;
      }
      currentTitle = next;
      showSaveIndicator(I18n.t('editor.saved'));
      if (typeof Tree !== 'undefined' && Tree.loadTree) Tree.loadTree();
    } catch (err) {
      showToast(I18n.t('tree.renameFailed'), 'error');
      TITLE_INPUT.value = currentTitle;
    }
  }

  function initTitleInput() {
    if (!TITLE_INPUT) return;
    TITLE_INPUT.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') {
        e.preventDefault();
        TITLE_INPUT.blur();
      } else if (e.key === 'Escape') {
        TITLE_INPUT.value = currentTitle;
        TITLE_INPUT.blur();
      }
    });
    TITLE_INPUT.addEventListener('blur', commitTitle);
  }

  // ─── Markdown 工具栏 / Markdown toolbar ───

  // 没有正在编辑的块时，先激活最近编辑的块（或第一块）
  // With no active block, activate the last edited one (or the first)
  function ensureEditingTarget() {
    if (activeTextarea) return activeTextarea;
    if (!canEdit()) return null;
    const idx = (lastEditIndex >= 0 && lastEditIndex < blocks.length) ? lastEditIndex : 0;
    beginEdit(idx, 'end');
    return activeTextarea;
  }

  function initMarkdownToolbar() {
    if (!MD_TOOLBAR) return;
    MD_TOOLBAR.addEventListener('mousedown', (e) => {
      const btn = e.target.closest('.md-btn');
      if (btn && !btn.disabled) e.preventDefault();
    });
    MD_TOOLBAR.addEventListener('click', (e) => {
      const btn = e.target.closest('.md-btn');
      if (!btn || btn.disabled) return;
      const action = btn.getAttribute('data-md');
      if (action === 'image') {
        triggerImageUpload();
        return;
      }
      applyMarkdownFormat(action);
    });
  }

  function applyMarkdownFormat(action) {
    if (!canEdit()) return;
    const ta = ensureEditingTarget();
    if (!ta) return;

    let start = savedSelectionStart;
    let end = savedSelectionEnd;
    if (typeof start !== 'number' || typeof end !== 'number') {
      start = ta.selectionStart;
      end = ta.selectionEnd;
    }

    // 行级格式无选区时作用于光标所在整行
    // Line formats target the caret's line when nothing is selected
    const lineFormats = ['quote', 'ul', 'ol', 'task', 'h1', 'h2', 'h3', 'hr'];
    if (lineFormats.includes(action) && start === end) {
      const lineEnd = ta.value.indexOf('\n', start);
      end = lineEnd === -1 ? ta.value.length : lineEnd;
    }

    ta.focus();
    ta.setSelectionRange(start, end);

    const val = ta.value;
    let newText = val;
    let selStart = start;
    let selEnd = end;

    const linePrefixFormats = {
      quote: '> ',
      ul: '- ',
      ol: '1. ',
      task: '- [ ] ',
    };

    if (action === 'bold') {
      const wrapped = wrapSelection(val, start, end, '**', '**', I18n.t('md.phBold'));
      newText = wrapped.text; selStart = wrapped.start; selEnd = wrapped.end;
    } else if (action === 'italic') {
      const wrapped = wrapSelection(val, start, end, '*', '*', I18n.t('md.phItalic'));
      newText = wrapped.text; selStart = wrapped.start; selEnd = wrapped.end;
    } else if (action === 'underline') {
      const wrapped = wrapSelection(val, start, end, '<u>', '</u>', I18n.t('md.phUnderline'));
      newText = wrapped.text; selStart = wrapped.start; selEnd = wrapped.end;
    } else if (action === 'strike') {
      const wrapped = wrapSelection(val, start, end, '~~', '~~', I18n.t('md.phStrike'));
      newText = wrapped.text; selStart = wrapped.start; selEnd = wrapped.end;
    } else if (action === 'code') {
      const wrapped = wrapSelection(val, start, end, '`', '`', I18n.t('md.phCode'));
      newText = wrapped.text; selStart = wrapped.start; selEnd = wrapped.end;
    } else if (action === 'link') {
      const wrapped = wrapSelection(val, start, end, '[', '](https://)', I18n.t('md.phLink'));
      newText = wrapped.text; selStart = wrapped.start; selEnd = wrapped.end;
    } else if (action === 'h1' || action === 'h2' || action === 'h3') {
      const level = action === 'h1' ? 1 : action === 'h2' ? 2 : 3;
      const res = prefixLines(val, start, end, '#'.repeat(level) + ' ');
      newText = res.text; selStart = res.start; selEnd = res.end;
    } else if (action === 'quote') {
      const res = prefixLines(val, start, end, linePrefixFormats.quote);
      newText = res.text; selStart = res.start; selEnd = res.end;
    } else if (action === 'ul') {
      const res = prefixLines(val, start, end, linePrefixFormats.ul);
      newText = res.text; selStart = res.start; selEnd = res.end;
    } else if (action === 'ol') {
      const res = prefixLines(val, start, end, linePrefixFormats.ol);
      newText = res.text; selStart = res.start; selEnd = res.end;
    } else if (action === 'task') {
      const res = prefixLines(val, start, end, linePrefixFormats.task);
      newText = res.text; selStart = res.start; selEnd = res.end;
    } else if (action === 'codeblock') {
      const wrapped = wrapSelection(val, start, end, '\n```\n', '\n```\n', I18n.t('md.phCodeblock'));
      newText = wrapped.text; selStart = wrapped.start; selEnd = wrapped.end;
    } else if (action === 'hr') {
      const insertPos = end;
      const before = val.slice(0, insertPos);
      const after = val.slice(insertPos);
      const needsNlBefore = before && !before.endsWith('\n') ? '\n' : '';
      let afterTrim = after;
      while (afterTrim.startsWith('\n')) afterTrim = afterTrim.slice(1);
      const hr = `${needsNlBefore}\n---\n\n`;
      newText = before + hr + afterTrim;
      selStart = selEnd = insertPos + hr.length;
    }

    ta.value = newText;
    ta.setSelectionRange(selStart, selEnd);
    savedSelectionStart = selStart;
    savedSelectionEnd = selEnd;
    autosizeTextarea(ta);
    syncSource();
    markDirty();
  }

  function wrapSelection(val, start, end, before, after, placeholder) {
    const selected = val.slice(start, end);
    const inner = selected || placeholder;
    const newText = val.slice(0, start) + before + inner + after + val.slice(end);
    const newStart = start + before.length;
    const newEnd = newStart + inner.length;
    return { text: newText, start: newStart, end: newEnd };
  }

  function prefixLines(val, start, end, prefix) {
    const absLineStart = val.lastIndexOf('\n', start - 1) + 1;
    let absLineEnd = val.indexOf('\n', end);
    if (absLineEnd === -1) absLineEnd = val.length;
    const before = val.slice(0, absLineStart);
    const block = val.slice(absLineStart, absLineEnd);
    const after = val.slice(absLineEnd);
    const lines = block.split('\n');
    const prefixed = lines.map((l) => prefix + l).join('\n');
    const newText = before + prefixed + after;
    const newStart = absLineStart;
    const newEnd = absLineStart + prefixed.length;
    return { text: newText, start: newStart, end: newEnd };
  }

  // ─── 图片上传 / Image upload ───

  function triggerImageUpload() {
    if (!canEdit()) return;
    const ta = ensureEditingTarget();
    if (!ta) return;
    const input = document.createElement('input');
    input.type = 'file';
    input.accept = 'image/*';
    input.multiple = true;
    input.onchange = async () => {
      if (input.files && input.files.length) {
        await uploadAndInsertImages(input.files, ta);
      }
    };
    input.click();
  }

  async function uploadAndInsertImages(files, ta) {
    let inserted = '';
    let failed = 0;
    for (const file of files) {
      const formData = new FormData();
      formData.append('file', file);
      try {
        const res = await fetch('/api/images/upload', { method: 'POST', body: formData });
        if (!res.ok) { failed++; continue; }
        const data = await res.json();
        inserted += `\n![${file.name || 'image'}](${data.url})\n`;
      } catch (err) {
        failed++;
      }
    }
    if (inserted && ta) {
      const pos = Math.min(savedSelectionStart, savedSelectionEnd);
      const before = ta.value.slice(0, pos);
      const after = ta.value.slice(pos);
      ta.value = before + inserted + after;
      const newPos = pos + inserted.length;
      ta.focus();
      setCaret(ta, newPos);
      autosizeTextarea(ta);
      syncSource();
      markDirty();
    }
    if (failed > 0) {
      showToast(I18n.t('editor.imageUploadPartial', { failed }), 'error');
    } else if (inserted) {
      showToast(I18n.t('editor.imageInserted'), 'success');
    }
  }

  // ─── 高亮搜索（逐块渲染，不再整页替换）───
  // ─── Highlight search, rendered per block instead of replacing the page ───

  function highlightKeyword(keyword, resetIndex = true, scroll = true) {
    hlKeyword = keyword;
    // 先提交正在编辑的块，避免把高亮结果写回编辑框
    // Commit the block being edited so highlight marks never enter the textarea
    commitActive();
    let count = 0;
    let regex = null;
    if (keyword) {
      const escaped = keyword.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
      regex = new RegExp(`(${escaped})`, 'gi');
    }
    blocks.forEach((md, i) => {
      const el = blockElement(i);
      if (!el) return;
      const base = renderBlockHtml(md);
      let html = base;
      if (regex) {
        const found = base.match(regex);
        if (found) count += found.length;
        html = base.replace(regex, '<mark>$1</mark>');
      }
      paintBlock(el, md, html);
    });
    scheduleMermaidFor(BLOCK_LIST);
    hlMatchCount = count;
    if (resetIndex) hlMatchIndex = 0;
    if (hlMatchIndex >= hlMatchCount) hlMatchIndex = 0;
    updateHlNav();
    if (scroll && count) scrollToCurrentMatch();
  }

  function scrollToCurrentMatch() {
    const marks = BLOCK_STACK.querySelectorAll('mark');
    if (!marks.length) return;
    marks.forEach((m) => m.classList.remove('mark-current'));
    const cur = marks[hlMatchIndex];
    if (cur) {
      cur.classList.add('mark-current');
      cur.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
  }

  function navigateHlMatch(dir) {
    if (!hlMatchCount) return;
    hlMatchIndex = (hlMatchIndex + dir + hlMatchCount) % hlMatchCount;
    scrollToCurrentMatch();
    updateHlNav();
  }

  function updateHlNav() {
    const show = !!hlKeyword;
    if (HL_PREV) {
      HL_PREV.style.display = show ? '' : 'none';
      HL_PREV.disabled = hlMatchCount === 0;
    }
    if (HL_NEXT) {
      HL_NEXT.style.display = show ? '' : 'none';
      HL_NEXT.disabled = hlMatchCount === 0;
    }
    if (HL_COUNT) {
      HL_COUNT.style.display = show ? '' : 'none';
      HL_COUNT.textContent = hlMatchCount > 0 ? `${hlMatchIndex + 1} / ${hlMatchCount}` : '0 / 0';
    }
  }

  // ─── 阅读位置 / Reading position ───
  // 每篇文章独立记录滚动高度：切换文章前保存当前文章，加载完成后恢复目标文章；
  // 首次打开或没有记录时回到顶部。
  // Reading position is stored per user + article: flush the old article on
  // switch, restore the target one after render, and start at the top when none.
  function getActiveScroller() {
    if (richMode) {
      return RICH_HOST ? RICH_HOST.querySelector('.vditor-ir > pre.vditor-reset') : null;
    }
    return BLOCK_STACK;
  }

  function canTrackScroll() {
    return !!(currentNodeId && !(currentLocked && !unlockedViewing));
  }

  function captureCurrentScrollPosition(nodeId) {
    if (!nodeId || nodeId !== currentNodeId) return null;
    const scroller = getActiveScroller();
    if (!canTrackScroll() || !scroller || scroller.clientHeight === 0) {
      return readPositions.has(nodeId) ? readPositions.get(nodeId) : null;
    }
    const top = Math.max(0, Math.round(scroller.scrollTop || 0));
    readPositions.set(nodeId, top);
    return top;
  }

  function flushReadPosition(options = {}) {
    if (readPositionSaveTimer) {
      clearTimeout(readPositionSaveTimer);
      readPositionSaveTimer = null;
    }
    let target = null;
    if (options.nodeId != null) {
      target = {
        nodeId: options.nodeId,
        scrollTop: options.scrollTop != null
          ? options.scrollTop
          : (readPositions.get(options.nodeId) || 0),
      };
      pendingReadPosition = null;
    } else {
      target = pendingReadPosition;
      pendingReadPosition = null;
    }
    if (!target || !target.nodeId) return;
    const top = Math.max(0, Math.round(Number(target.scrollTop) || 0));
    if (persistedReadPositions.get(target.nodeId) === top) return;
    // 先乐观记录，避免同一位置重复写入；失败时回滚以便下次重试
    // Optimistically remember the value to avoid duplicate writes; roll back on failure
    persistedReadPositions.set(target.nodeId, top);
    fetch(`/api/nodes/${target.nodeId}/read-position`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ scroll_top: top }),
      keepalive: true,
    }).catch(() => {
      if (persistedReadPositions.get(target.nodeId) === top) {
        persistedReadPositions.delete(target.nodeId);
      }
    });
  }

  function flushCurrentReadPosition() {
    const nodeId = currentNodeId;
    if (!nodeId) return;
    const top = captureCurrentScrollPosition(nodeId);
    if (top != null) flushReadPosition({ nodeId, scrollTop: top });
  }

  function scheduleReadPositionSave(nodeId, top) {
    if (!nodeId) return;
    pendingReadPosition = { nodeId, scrollTop: Math.max(0, Math.round(top)) };
    if (readPositionSaveTimer) clearTimeout(readPositionSaveTimer);
    readPositionSaveTimer = setTimeout(() => {
      readPositionSaveTimer = null;
      flushReadPosition();
    }, 700);
  }

  function cancelScrollRestore() {
    if (!restoringScroll) return;
    scrollRestoreToken++;
    restoringScroll = false;
  }

  function scheduleScrollRestore(nodeId, position) {
    if (!nodeId || nodeId !== currentNodeId || !canTrackScroll()) return;
    const desired = Math.max(0, Math.round(Number(position) || 0));
    const token = ++scrollRestoreToken;
    restoringScroll = true;
    // 仅当容器还没出现、内容高度还不够（图片/图表尚未渲染）或落点未命中时才重试
    // Retry only when the scroller is missing, content is still too short for
    // the saved offset, or the target offset could not be reached yet
    const retryDelays = [70, 180, 420, 850];
    let attempt = 0;
    const finish = () => {
      if (token !== scrollRestoreToken) return;
      restoringScroll = false;
      updateScrollTopBtn();
    };
    const apply = () => {
      if (token !== scrollRestoreToken || nodeId !== currentNodeId) return;
      const scroller = getActiveScroller();
      let satisfied = false;
      if (scroller && scroller.clientHeight > 0) {
        const max = Math.max(0, scroller.scrollHeight - scroller.clientHeight);
        const next = Math.min(desired, max);
        if (Math.abs((scroller.scrollTop || 0) - next) > 1) {
          scroller.scrollTop = next;
        }
        const actual = Math.max(0, Math.round(scroller.scrollTop || 0));
        readPositions.set(nodeId, actual);
        satisfied = Math.abs(actual - desired) <= 1;
      }
      if (satisfied) {
        finish();
        return;
      }
      if (attempt < retryDelays.length) {
        const delay = retryDelays[attempt++];
        setTimeout(() => {
          if (token !== scrollRestoreToken || nodeId !== currentNodeId) return;
          requestAnimationFrame(apply);
        }, delay);
      } else {
        finish();
      }
    };
    requestAnimationFrame(apply);
  }

  function onEditorScroll(e) {
    const scroller = getActiveScroller();
    if (e && e.currentTarget && e.currentTarget !== scroller) return;
    updateScrollTopBtn();
    if (restoringScroll || !currentNodeId || !canTrackScroll()) return;
    if (!scroller || scroller.clientHeight === 0) return;
    const top = Math.max(0, Math.round(scroller.scrollTop || 0));
    readPositions.set(currentNodeId, top);
    scheduleReadPositionSave(currentNodeId, top);
  }

  function bindRichScrollListener() {
    if (!RICH_HOST) return;
    const scroller = RICH_HOST.querySelector('.vditor-ir > pre.vditor-reset');
    if (!scroller || scroller.dataset.readPositionBound === '1') return;
    scroller.dataset.readPositionBound = '1';
    scroller.addEventListener('scroll', onEditorScroll, { passive: true });
  }

  // ─── 回到顶部 / Back to top ───
  // 仅在滚动超过阈值后显示「回到顶部」按钮
  // Show the back-to-top button only after scrolling past a threshold
  function updateScrollTopBtn() {
    if (!BTN_SCROLL_TOP) return;
    const scroller = getActiveScroller();
    const top = scroller ? scroller.scrollTop : 0;
    BTN_SCROLL_TOP.classList.toggle('is-visible', top > 120);
  }

  function scrollEditorToTop() {
    const scroller = getActiveScroller();
    if (scroller) scroller.scrollTo({ top: 0, behavior: 'smooth' });
    updateScrollTopBtn();
  }

  // ─── 文档加载 / Loading a document ───

  // ─── 富文本编辑面（Vditor IR）/ Rich-text editing surface ───

  let vditor = null;
  let vditorLang = '';
  let vditorReady = false;
  let pendingMarkdown = null;
  let richMode = false;
  let richTailObserver = null;
  let vditorControlsHost = null;

  // 把 AI 工具条 / 锁定 / 保存提示移入 Vditor 工具栏右侧，收起外层工具栏行
  // Dock AI toolbar, lock button and save indicator into the Vditor toolbar
  function dockRichControls() {
    if (!RICH_HOST) return;
    const toolbar = RICH_HOST.querySelector('.vditor-toolbar');
    if (!toolbar) return;
    if (!vditorControlsHost || !vditorControlsHost.isConnected) {
      vditorControlsHost = document.createElement('div');
      vditorControlsHost.className = 'vditor-rich-controls';
      toolbar.appendChild(vditorControlsHost);
    }
    [document.getElementById('ai-toolbar'), LOCK_BTN, SAVE_STATUS].forEach((el) => {
      if (el) vditorControlsHost.appendChild(el);
    });
  }

  function undockRichControls() {
    [document.getElementById('ai-toolbar'), LOCK_BTN, SAVE_STATUS].forEach((el) => {
      if (el && TOOLBAR_RIGHT) TOOLBAR_RIGHT.appendChild(el);
    });
    if (vditorControlsHost && vditorControlsHost.parentNode) {
      vditorControlsHost.parentNode.removeChild(vditorControlsHost);
    }
    vditorControlsHost = null;
  }

  // 编辑区末尾预留一屏可视高度的空白（Word 式滚动空间）：通过 CSS 变量驱动
  // 滚动容器末尾的 ::after 块，不写入 Markdown，保存时不会出现多余空行。
  // Reserve one visible-height of blank space at the end of the rich editor via
  // a CSS variable on the scroller's ::after block; it is never written to the
  // Markdown source.
  function syncRichEditorTailHeight() {
    if (!RICH_HOST) return;
    const scroller = RICH_HOST.querySelector('.vditor-ir > pre.vditor-reset');
    if (!scroller) return;
    const height = scroller.clientHeight;
    if (height > 0) {
      // 末尾留白只留半屏，让最后一段最多上移到可视区域中间，而不是顶到最上方
      // Keep half a viewport of tail space so the last block can rise to the middle, not the very top
      scroller.style.setProperty('--editor-tail-height', Math.round(height * 0.5) + 'px');
    }
  }

  function watchRichEditorTailHeight() {
    if (RICH_HOST && !richTailObserver && typeof ResizeObserver !== 'undefined') {
      richTailObserver = new ResizeObserver(() => syncRichEditorTailHeight());
      richTailObserver.observe(RICH_HOST);
    }
    syncRichEditorTailHeight();
  }

  // 富文本模式开关：同时标记编辑区容器，供外部工具栏隐藏用
  // Toggle rich mode and mark the editor container so the outer toolbar can hide
  function setRichMode(on) {
    richMode = !!on;
    SPLIT_EDITOR.classList.toggle('rich-mode', !!on);
    if (EDITOR_CONTAINER) EDITOR_CONTAINER.classList.toggle('rich-mode', !!on);
    // 工具栏在编辑器容器之外，用 body 级标记控制隐藏
    // The toolbar lives outside the editor container, so mark the body
    document.body.classList.toggle('rich-mode', !!on);
  }
  let suppressVditorInput = false;
  let sourceSyncTimer = null;

  // 动态加载 Vditor 样式，避免登录页也被 44KB 编辑器 CSS 影响
  // Load the Vditor stylesheet lazily so the login page stays lean
  function ensureVditorAssets() {
    if (document.getElementById('vditor-css')) return;
    const link = document.createElement('link');
    link.id = 'vditor-css';
    link.rel = 'stylesheet';
    link.href = '/static/vendor/vditor/dist/index.css';
    document.head.appendChild(link);
  }

  // 图片上传交给 Vditor 的 upload 钩子，仍然走本站 /api/images/upload
  // Images are uploaded through our own endpoint via Vditor's upload hook.
  // 注意：Vditor 不会处理 handler 的返回值（只把返回的字符串当错误提示），
  // 所以上传成功后必须由 handler 自己把图片插入编辑器。
  // Note: Vditor ignores the handler's return value (a returned string is only
  // shown as an error tip), so the handler must insert the images itself.
  async function vditorUploadHandler(files) {
    const docId = currentNodeId;
    const editorRef = vditor;
    const uploaded = [];
    let failed = 0;
    for (const file of files) {
      const formData = new FormData();
      formData.append('file', file);
      try {
        const res = await fetch('/api/images/upload', { method: 'POST', body: formData });
        if (!res.ok) { failed++; continue; }
        const data = await res.json();
        if (!data || !data.url) { failed++; continue; }
        // alt 文本里不能出现 Markdown 方括号或换行，避免破坏图片语法
        // Alt text cannot contain Markdown brackets or line breaks
        const alt = String(file.name || 'image').replace(/[\[\]\r\n]/g, ' ');
        uploaded.push(`![${alt}](${data.url})`);
      } catch (_) {
        failed++;
      }
    }
    // 上传期间可能已切换文档：只把结果插回仍处于同一文档的编辑器
    // The user may switch documents mid-upload; only insert if still on the same one
    let inserted = false;
    if (uploaded.length && docId && currentNodeId === docId && vditor === editorRef && vditorReady) {
      vditor.insertMD(uploaded.join('\n') + '\n');
      markDirty();
      scheduleSourceSync();
      inserted = true;
    }
    if (failed > 0) {
      showToast(I18n.t('editor.imageUploadPartial', { failed }), 'error');
    } else if (inserted) {
      showToast(I18n.t('editor.imageInserted'), 'success');
    }
  }

  function currentVditorLang() {
    return I18n.getLang() === 'zh' ? 'zh_CN' : 'en_US';
  }

  // 输入后 600ms 把富文本同步回隐藏的 Markdown 源（保存读的是源）
  // Sync the rich text back to the hidden Markdown source shortly after typing
  function scheduleSourceSync() {
    clearTimeout(sourceSyncTimer);
    sourceSyncTimer = setTimeout(() => {
      if (vditor) MARKDOWN_SOURCE.value = vditor.getValue();
    }, 600);
  }

  let vditorLoader = null;

  // 懒加载 Vditor 主库：只有所有者进入编辑时才拉取，登录页/只读视图不加载
  // Lazy-load the Vditor bundle: only when the owner opens the editor
  function loadVditorLib() {
    if (typeof Vditor !== 'undefined') return Promise.resolve();
    if (vditorLoader) return vditorLoader;
    ensureVditorAssets();
    vditorLoader = new Promise((resolve, reject) => {
      const script = document.createElement('script');
      script.src = '/static/vendor/vditor/dist/index.min.js';
      script.onload = () => resolve();
      script.onerror = () => reject(new Error('vditor load failed'));
      document.head.appendChild(script);
    });
    return vditorLoader;
  }

  let richLoadToken = 0;

  // 挂载富文本编辑面（库异步加载，用 token 防止切换文档时串内容）
  // Mount the rich editor; a token prevents a stale document from winning the race
  function mountRichEditor(markdown) {
    const token = ++richLoadToken;
    loadVditorLib().then(() => {
      if (token !== richLoadToken || !isOwner) return;
      ensureVditor();
      setRichMarkdown(markdown || '');
    }).catch(() => {
      restoringScroll = false;
      showToast(I18n.t('editor.richLoadFailed'), 'error');
    });
  }

  function ensureVditor() {
    if (vditor) return vditor;
    if (typeof Vditor === 'undefined') return null;
    ensureVditorAssets();
    vditorLang = currentVditorLang();
    suppressVditorInput = true;
    vditor = new Vditor('vditor-editor', {
      cdn: '/static/vendor/vditor',
      mode: 'ir',
      lang: vditorLang,
      height: '100%',
      cache: { enable: false },
      placeholder: '',
      toolbar: [
        'undo', 'redo', '|',
        'headings', 'bold', 'italic', 'strike', '|',
        'list', 'ordered-list', 'check', '|',
        'quote', 'line', 'code', 'inline-code', '|',
        'table', 'link', 'upload',
      ],
      counter: { enable: false },
      preview: {
        // 编辑面用 Vditor 自带白名单消毒；只读视图仍走 marked + DOMPurify
        // The editor uses Vditor's own whitelist sanitiser; the read-only view
        // still renders through marked + DOMPurify
        markdown: { sanitize: true },
        math: { engine: 'KaTeX' },
        theme: { current: 'light' },
      },
      upload: { accept: 'image/*', handler: vditorUploadHandler },
      input: () => {
        if (suppressVditorInput) return;
        if (!currentNodeId) return;
        isDirty = true;
        scheduleAutoSave();
        scheduleSourceSync();
      },
      // Vditor 初始化是异步的：初始化完成后再灌入待渲染的 Markdown
      // Vditor initialises asynchronously; flush the pending Markdown afterwards
      after: () => {
        vditorReady = true;
        dockRichControls();
        if (pendingMarkdown !== null) {
          const md = pendingMarkdown;
          pendingMarkdown = null;
          setRichMarkdown(md);
        }
        bindRichScrollListener();
        watchRichEditorTailHeight();
        requestAnimationFrame(syncRichEditorTailHeight);
      },
    });
    return vditor;
  }

  function destroyVditor() {
    undockRichControls();
    if (!vditor) return;
    try { vditor.destroy(); } catch (_) {}
    vditor = null;
    vditorReady = false;
    pendingMarkdown = null;
    RICH_HOST.innerHTML = '';
  }

  function setRichMarkdown(markdown) {
    if (!vditor) {
      pendingMarkdown = markdown || '';
      return;
    }
    if (!vditorReady) {
      // 编辑器还没初始化完：先记住内容，等 after 回调再灌入
      // Not initialised yet: remember the content and flush it in the after hook
      pendingMarkdown = markdown || '';
      MARKDOWN_SOURCE.value = markdown || '';
      return;
    }
    suppressVditorInput = true;
    vditor.setValue(markdown || '', true);
    MARKDOWN_SOURCE.value = markdown || '';
    setTimeout(() => { suppressVditorInput = false; }, 300);
    dockRichControls();
    requestAnimationFrame(syncRichEditorTailHeight);
    bindRichScrollListener();
    scheduleScrollRestore(currentNodeId, readPositions.get(currentNodeId) || 0);
  }

  // 语言切换后重建编辑器（Vditor 的界面文案在初始化时确定）
  // Rebuild the editor after a language switch (Vditor fixes its copy at init)
  function rebuildVditorForLang() {
    if (!vditor || vditorLang === currentVditorLang()) return;
    const currentTop = captureCurrentScrollPosition(currentNodeId);
    if (currentTop != null) readPositions.set(currentNodeId, currentTop);
    const md = vditor.getValue();
    destroyVditor();
    ensureVditor();
    setRichMarkdown(md);
  }

  function showPlaceholder() {
    flushCurrentReadPosition();
    scrollRestoreToken++;
    restoringScroll = false;
    if (readPositionSaveTimer) {
      clearTimeout(readPositionSaveTimer);
      readPositionSaveTimer = null;
    }
    pendingReadPosition = null;
    currentNodeId = null;
    isDirty = false;
    isOwner = false;
    currentTitle = '';
    blocks.length = 0;
    activeIndex = -1;
    activeTextarea = null;
    BLOCK_LIST.innerHTML = '';
    MARKDOWN_SOURCE.value = '';
    destroyVditor();
    setRichMode(false);
    RICH_HOST.style.display = 'none';
    if (TITLE_INPUT) { TITLE_INPUT.value = ''; TITLE_INPUT.disabled = true; }
    SPLIT_EDITOR.style.display = 'none';
    PLACEHOLDER.style.display = 'flex';
    LOCK_OVERLAY.style.display = 'none';
    SHARE_BAR.style.display = 'none';
    SHARE_BAR.innerHTML = '';
    setMdToolbarEnabled(false);
    READONLY_BADGE.style.display = 'none';
    if (LOCK_BTN) LOCK_BTN.style.display = 'none';
    HIGHLIGHT_INPUT.value = '';
    hlKeyword = '';
    hlMatchCount = 0;
    hlMatchIndex = 0;
    updateHlNav();
    resetSaveIndicator();
    clearAutoSaveTimer();
    updateScrollTopBtn();
    notifyAiStateChange();
  }

  // 统一启用/禁用 Markdown 工具栏（含插入图片按钮）
  // Enable or disable the Markdown toolbar as a whole, image button included
  function setMdToolbarEnabled(enabled) {
    if (MD_TOOLBAR) {
      MD_TOOLBAR.querySelectorAll('.md-btn').forEach((b) => { b.disabled = !enabled; });
    }
    if (BTN_INSERT_IMAGE) {
      BTN_INSERT_IMAGE.disabled = !enabled;
    }
  }

  function loadContent(nodeId, markdown, grantees, ownerFlag, lockedFlag, unlockedFlag, title, readPosition) {
    // 切换前保存上一篇文章的阅读位置
    // Flush the previous article's reading position before switching
    flushCurrentReadPosition();

    let targetReadPosition;
    if (readPositions.has(nodeId)) {
      targetReadPosition = readPositions.get(nodeId);
    } else {
      targetReadPosition = (typeof readPosition === 'number' && Number.isFinite(readPosition))
        ? Math.max(0, Math.round(readPosition)) : 0;
      readPositions.set(nodeId, targetReadPosition);
    }
    if (!persistedReadPositions.has(nodeId)) {
      const serverPos = (typeof readPosition === 'number' && Number.isFinite(readPosition))
        ? Math.max(0, Math.round(readPosition)) : targetReadPosition;
      // 0 不预先视为“已保存”：首次打开后即使没滚动，切换/离开时也落一条记录
      // Treat 0 as unsaved so opening an article with no scroll still records a row on switch/leave
      if (serverPos > 0) persistedReadPositions.set(nodeId, serverPos);
    }

    currentNodeId = nodeId;
    scrollRestoreToken++;
    restoringScroll = true;
    isDirty = false;
    isOwner = !!ownerFlag;
    currentLocked = !!lockedFlag;
    unlockedViewing = !!unlockedFlag;
    currentTitle = title || '';
    contentBackup = markdown || '';
    activeIndex = -1;
    activeTextarea = null;
    resetSaveIndicator();
    clearAutoSaveTimer();

    if (TITLE_INPUT) {
      TITLE_INPUT.value = currentTitle;
      TITLE_INPUT.disabled = !isOwner;
    }

    // 锁定文章：显示密码解锁遮罩，不展示内容
    // Locked: show the password overlay instead of content
    if (lockedFlag && !unlockedFlag) {
      PLACEHOLDER.style.display = 'none';
      SPLIT_EDITOR.style.display = 'none';
      LOCK_OVERLAY.style.display = 'flex';
      UNLOCK_ERROR.textContent = '';
      UNLOCK_PWD.value = '';
      HIGHLIGHT_INPUT.value = '';
      hlKeyword = '';
      hlMatchCount = 0;
      hlMatchIndex = 0;
      updateHlNav();
      blocks.length = 0;
      BLOCK_LIST.innerHTML = '';
      MARKDOWN_SOURCE.value = '';
      destroyVditor();
      setRichMode(false);
      RICH_HOST.style.display = 'none';
      setMdToolbarEnabled(false);
      if (BTN_INSERT_IMAGE) BTN_INSERT_IMAGE.style.display = 'none';
      READONLY_BADGE.style.display = 'none';
      SHARE_BAR.style.display = 'none';
      SHARE_BAR.innerHTML = '';
      if (LOCK_BTN) {
        LOCK_BTN.style.display = (isOwner && unlockedViewing) ? '' : 'none';
        updateLockButton(true, unlockedViewing);
      }
      scrollRestoreToken++;
      restoringScroll = false;
      updateScrollTopBtn();
      notifyAiStateChange();
      return;
    }

    PLACEHOLDER.style.display = 'none';
    LOCK_OVERLAY.style.display = 'none';
    SPLIT_EDITOR.style.display = 'flex';

    // 所有者：富文本编辑（Vditor IR）；非所有者：分块只读渲染（保留故障隔离）
    // Owner: rich-text editing (Vditor IR). Non-owner: block-by-block read-only
    // rendering, which keeps per-block failure isolation.
    if (isOwner) {
      setRichMode(true);
      BLOCK_STACK.style.display = 'none';
      RICH_HOST.style.display = '';
      mountRichEditor(markdown || '');
      setMdToolbarEnabled(true);
      READONLY_BADGE.style.display = 'none';
      BLOCK_LIST.classList.remove('is-readonly');
      HIGHLIGHT_INPUT.value = '';
      hlKeyword = '';
      hlMatchCount = 0;
      hlMatchIndex = 0;
      updateHlNav();
    } else {
      setRichMode(false);
      RICH_HOST.style.display = 'none';
      destroyVditor();
      BLOCK_STACK.style.display = '';

      const parsed = splitIntoBlocks(markdown || '');
      blocks.length = 0;
      parsed.forEach((md) => blocks.push(md));
      renderAllBlocks();

      setMdToolbarEnabled(false);
      BTN_INSERT_IMAGE.style.display = '';
      READONLY_BADGE.style.display = 'inline-flex';
      SHARE_BAR.style.display = 'none';
      SHARE_BAR.innerHTML = '';
      BLOCK_LIST.classList.add('is-readonly');
      if (hlKeyword) highlightKeyword(hlKeyword, false, false);
      scheduleScrollRestore(nodeId, targetReadPosition);
    }

    if (LOCK_BTN) {
      LOCK_BTN.style.display = isOwner ? '' : 'none';
      updateLockButton(!!lockedFlag, unlockedViewing);
    }

    if (isOwner) renderShareBar(grantees || []);
    updateScrollTopBtn();
    notifyAiStateChange();
  }

  function renderShareBar(grantees) {
    if (!grantees || grantees.length === 0) {
      SHARE_BAR.style.display = 'none';
      SHARE_BAR.innerHTML = '';
      return;
    }
    SHARE_BAR.style.display = 'flex';
    let html = '<span class="share-bar-label">' + I18n.t('editor.shareTo') + '</span>';
    for (const g of grantees) {
      html += `<span class="share-bar-chip">${escapeHtmlEditor(g.nickname)}</span>`;
    }
    SHARE_BAR.innerHTML = html;
  }

  function getContent() {
    // 富文本模式下以 Vditor 的 Markdown 为准；只读模式沿用块模型
    // In rich mode Vditor is the source of truth; read-only mode uses the block model
    if (richMode && vditor) {
      const value = vditor.getValue();
      MARKDOWN_SOURCE.value = value;
      return value;
    }
    return serializedContent();
  }

  // ─── AI 辅助编辑接口（供 ai.js 使用）/ AI editing hooks for ai.js ───

  function notifyAiStateChange() {
    if (typeof AI !== 'undefined' && AI && typeof AI.onEditorStateChange === 'function') {
      try { AI.onEditorStateChange(); } catch (_) {}
    }
  }

  function getAiState() {
    return {
      nodeId: currentNodeId,
      isOwner: !!isOwner,
      locked: !!(currentLocked && !unlockedViewing),
      title: currentTitle,
    };
  }

  // 将 Markdown 渲染为经过消毒的 HTML（失败时返回转义文本）
  // Render Markdown into sanitised HTML (falls back to escaped text on failure)
  function renderMarkdownHtml(md) {
    return renderBlockHtml(md);
  }

  // 只读渲染单个 AI 分屏块（marked + KaTeX + DOMPurify + Mermaid）
  // Render one read-only AI split block through the existing safe pipeline
  function renderReadonlyBlock(el, md) {
    if (!el) return;
    el.innerHTML = renderBlockHtml(md);
    scheduleMermaidFor(el);
  }

  function setContentInternal(md, options = {}) {
    const clean = String(md == null ? '' : md);
    MARKDOWN_SOURCE.value = clean;
    contentBackup = clean;
    if (richMode && vditor) {
      if (vditorReady) {
        suppressVditorInput = true;
        vditor.setValue(clean, true);
        setTimeout(() => { suppressVditorInput = false; }, 300);
        requestAnimationFrame(syncRichEditorTailHeight);
        bindRichScrollListener();
      } else {
        pendingMarkdown = clean;
      }
    } else {
      const parsed = splitIntoBlocks(clean);
      blocks.length = 0;
      parsed.forEach((b) => blocks.push(b));
      renderAllBlocks();
    }
    if (!options.skipSave) isDirty = true;
  }

  // 把 AI 修订应用到指定原文块并自动保存
  // Apply one AI-revised block to the original document and auto-save
  async function applyAiBlock(index, newText) {
    if (!canEdit() || (currentLocked && !unlockedViewing)) return false;
    commitActive();
    const parts = splitIntoBlocks(getContent());
    if (!Number.isInteger(index) || index < 0 || index >= parts.length) return false;
    parts[index] = String(newText == null ? '' : newText);
    const next = parts.filter((b) => String(b || '').trim() !== '').join('\n\n');
    setContentInternal(next);
    return await performSave(false);
  }

  // 把全文校验的证据清单追加到文末并自动保存
  // Append the verification evidence list to the end and auto-save
  async function appendAiEvidence(markdown) {
    if (!canEdit() || (currentLocked && !unlockedViewing)) return false;
    const addition = String(markdown == null ? '' : markdown).trim();
    if (!addition) return false;
    commitActive();
    const current = getContent().replace(/\s+$/, '');
    setContentInternal(current ? current + '\n\n' + addition : addition);
    return await performSave(false);
  }

  // 选中文本通过 DOM Range 替换后同步 Vditor 内容并保存
  // Sync and save after a DOM Range selection replacement inside Vditor
  async function notifyExternalAiEdit() {
    if (!currentNodeId || !isOwner) return false;
    if (richMode && vditor) {
      MARKDOWN_SOURCE.value = vditor.getValue();
    }
    isDirty = true;
    scheduleSourceSync();
    return await performSave(false);
  }

  // 选区替换失败时回退：在 Markdown 源中替换首个匹配文本并保存
  // Fallback when DOM replacement fails: replace the first match in Markdown and save
  async function replaceSelectionFallback(selectedText, newText) {
    if (!canEdit() || (currentLocked && !unlockedViewing)) return false;
    const original = String(selectedText == null ? '' : selectedText);
    if (!original) return false;
    commitActive();
    const md = getContent();
    const pos = md.indexOf(original);
    if (pos < 0) return false;
    const next = md.slice(0, pos) + String(newText == null ? '' : newText)
      + md.slice(pos + original.length);
    setContentInternal(next);
    return await performSave(false);
  }

  // ─── Password Lock（沿用旧逻辑，仅替换编辑器引用）───
  // ─── Password lock (same behaviour as before, new editor references) ───

  function updateLockButton(locked, unlockedViewingFlag) {
    if (!LOCK_BTN) return;
    const openIcon = LOCK_BTN.querySelector('.lock-open');
    const closedIcon = LOCK_BTN.querySelector('.lock-closed');
    if (openIcon) openIcon.style.display = locked ? 'none' : '';
    if (closedIcon) closedIcon.style.display = locked ? '' : 'none';
    if (!locked) {
      LOCK_BTN.title = I18n.t('editor.lockClickSet');
    } else if (unlockedViewingFlag) {
      LOCK_BTN.title = I18n.t('editor.lockTempUnlocked');
    } else {
      LOCK_BTN.title = I18n.t('editor.lockClickManage');
    }
  }

  async function handleUnlockSubmit(e) {
    if (e) e.preventDefault();
    if (!currentNodeId) return;
    const pwd = (UNLOCK_PWD.value || '');
    if (!pwd) {
      UNLOCK_ERROR.textContent = I18n.t('editor.enterPassword');
      return;
    }
    try {
      const res = await fetch(`/api/nodes/${currentNodeId}/unlock`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ password: pwd }),
      });
      if (res.ok) {
        const data = await res.json();
        currentLocked = true;
        loadContent(currentNodeId, data.content || '', data.grantees || [], data.is_owner, true, true, currentTitle);
        updateLockButton(true, true);
        if (typeof Tree !== 'undefined' && Tree.loadTree) Tree.loadTree();
      } else {
        const d = await res.json().catch(() => ({}));
        UNLOCK_ERROR.textContent = d.error || I18n.t('editor.wrongPassword');
      }
    } catch (err) {
      UNLOCK_ERROR.textContent = I18n.t('editor.networkError', { msg: err.message });
    }
  }

  function openLockDialog() {
    if (!LOCK_DIALOG || !currentNodeId) return;
    if (LOCK_PWD) LOCK_PWD.value = '';
    if (LOCK_PWD_CONFIRM) LOCK_PWD_CONFIRM.value = '';
    if (LOCK_NEW_PWD) LOCK_NEW_PWD.value = '';
    if (LOCK_NEW_PWD_CONFIRM) LOCK_NEW_PWD_CONFIRM.value = '';
    UNLOCK_ERROR.textContent = '';
    if (LOCK_PWD_HINT) LOCK_PWD_HINT.textContent = I18n.t('editor.pwdEncryptHint');

    if (currentLocked && unlockedViewing) {
      if (LOCK_ENABLE_VIEW) LOCK_ENABLE_VIEW.style.display = 'none';
      if (LOCK_ENABLED_VIEW) LOCK_ENABLED_VIEW.style.display = '';
      if (LOCK_DIALOG_TITLE) LOCK_DIALOG_TITLE.textContent = I18n.t('editor.lockManageTitle');
    } else if (currentLocked && !unlockedViewing) {
      LOCK_DIALOG.style.display = 'none';
      return;
    } else {
      if (LOCK_ENABLED_VIEW) LOCK_ENABLED_VIEW.style.display = 'none';
      if (LOCK_ENABLE_VIEW) LOCK_ENABLE_VIEW.style.display = '';
      if (LOCK_DIALOG_TITLE) LOCK_DIALOG_TITLE.textContent = I18n.t('editor.lockSetTitle');
    }
    LOCK_DIALOG.style.display = 'flex';
  }

  async function handleLockSave() {
    if (!currentNodeId || !isOwner) return;
    const pwd = (LOCK_PWD.value || '').trim();
    const confirm = (LOCK_PWD_CONFIRM.value || '').trim();
    const newPwd = (LOCK_NEW_PWD.value || '').trim();
    const newConfirm = (LOCK_NEW_PWD_CONFIRM.value || '').trim();

    if (!currentLocked) {
      if (!pwd) {
        showToast(I18n.t('editor.setPassword'), 'error');
        return;
      }
      if (pwd !== confirm) {
        showToast(I18n.t('editor.passwordMismatch'), 'error');
        return;
      }
      const payload = { is_locked: true, lock_password: pwd };
      try {
        const res = await fetch(`/api/nodes/${currentNodeId}`, {
          method: 'PUT',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify(payload),
        });
        if (!res.ok) {
          const d = await res.json().catch(() => ({}));
          showToast(d.error || I18n.t('editor.operationFailed'), 'error');
          return;
        }
        const data = await res.json();
        currentLocked = !!data.locked;
        LOCK_DIALOG.style.display = 'none';
        updateLockButton(currentLocked, false);
        showToast(I18n.t('editor.lockEnabled'), 'success');
        loadContent(currentNodeId, '', [], isOwner, true, false, currentTitle);
      } catch (err) {
        showToast(I18n.t('editor.operationFailedMsg', { msg: err.message }), 'error');
      }
      return;
    }

    if (newPwd && newPwd !== newConfirm) {
      showToast(I18n.t('editor.newPasswordMismatch'), 'error');
      return;
    }
    const payload = { is_locked: true };
    if (newPwd) payload.lock_password = newPwd;
    try {
      const res = await fetch(`/api/nodes/${currentNodeId}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        const d = await res.json().catch(() => ({}));
        showToast(d.error || I18n.t('editor.operationFailed'), 'error');
        return;
      }
      LOCK_DIALOG.style.display = 'none';
      showToast(newPwd ? I18n.t('editor.passwordUpdated') : I18n.t('editor.passwordUnchanged'), 'success');
    } catch (err) {
      showToast(I18n.t('editor.operationFailedMsg', { msg: err.message }), 'error');
    }
  }

  async function handleUnlockSave() {
    if (!currentNodeId || !isOwner) return;
    try {
      const res = await fetch(`/api/nodes/${currentNodeId}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ is_locked: false }),
      });
      if (!res.ok) {
        const d = await res.json().catch(() => ({}));
        showToast(d.error || I18n.t('editor.operationFailed'), 'error');
        return;
      }
      const data = await res.json();
      currentLocked = false;
      LOCK_DIALOG.style.display = 'none';
      updateLockButton(false, false);
      showToast(I18n.t('editor.lockRemoved'), 'success');
      loadContent(currentNodeId, data.content || '', [], isOwner, false, false, currentTitle);
      if (typeof Tree !== 'undefined' && Tree.loadTree) Tree.loadTree();
    } catch (err) {
      showToast(I18n.t('editor.operationFailedMsg', { msg: err.message }), 'error');
    }
  }

  function initLockUI() {
    if (UNLOCK_FORM) UNLOCK_FORM.addEventListener('submit', handleUnlockSubmit);
    if (LOCK_BTN) LOCK_BTN.addEventListener('click', openLockDialog);
    if (BTN_LOCK_SAVE) BTN_LOCK_SAVE.addEventListener('click', handleLockSave);
    const lockSaveNewBtn = document.getElementById('btn-lock-save-new');
    if (lockSaveNewBtn) lockSaveNewBtn.addEventListener('click', handleLockSave);
    if (BTN_LOCK_UNLOCK) BTN_LOCK_UNLOCK.addEventListener('click', handleUnlockSave);
    if (LOCK_DIALOG) {
      LOCK_DIALOG.addEventListener('click', (e) => {
        if (e.target === LOCK_DIALOG) LOCK_DIALOG.style.display = 'none';
      });
    }
  }

  // ─── 保存指示 / 自动保存 / 手动保存 ───
  // ─── Save indicator / autosave / manual save ───

  function showSaveIndicator(message) {
    const token = ++saveIndicatorToken;
    SAVE_STATUS.innerHTML =
      '<svg class="save-check" viewBox="0 0 24 24" fill="none" stroke="currentColor" ' +
      'stroke-width="3" stroke-linecap="round" stroke-linejoin="round">' +
      '<polyline points="20 6 9 17 4 12"></polyline></svg>' +
      '<span class="save-status-text">' + message + '</span>';
    void SAVE_STATUS.offsetWidth; // 强制 reflow，确保过渡动画触发 / force a reflow so the transition actually runs
    SAVE_STATUS.classList.add('show');
    if (saveIndicatorTimer) clearTimeout(saveIndicatorTimer);
    saveIndicatorTimer = setTimeout(() => {
      if (token !== saveIndicatorToken) return;
      SAVE_STATUS.classList.remove('show');
      setTimeout(() => {
        if (token === saveIndicatorToken) SAVE_STATUS.innerHTML = '';
      }, 320);
    }, 5000);
  }

  function resetSaveIndicator() {
    saveIndicatorToken++;
    if (saveIndicatorTimer) { clearTimeout(saveIndicatorTimer); saveIndicatorTimer = null; }
    SAVE_STATUS.classList.remove('show');
    SAVE_STATUS.innerHTML = '';
  }

  // 停止修改 1 分钟后触发后台自动保存；编辑过程中每次输入都会重置计时
  // Autosave one minute after typing stops; every keystroke resets it
  function scheduleAutoSave() {
    if (autoSaveTimer) clearTimeout(autoSaveTimer);
    autoSaveTimer = setTimeout(() => {
      autoSaveTimer = null;
      performSave(true);
    }, 60 * 1000);
  }

  function clearAutoSaveTimer() {
    if (autoSaveTimer) { clearTimeout(autoSaveTimer); autoSaveTimer = null; }
  }

  async function performSave(isAuto) {
    const nodeId = currentNodeId;
    if (!nodeId || !isOwner) return false;
    // 提交正在编辑的块，保证保存的是最新内容
    // Commit the block being edited so the saved content is current
    commitActive();
    const content = getContent();
    if (!content.trim()) return false;      // 空白内容不保存 / nothing to save for empty content
    if (isAuto && !isDirty) return false;    // 自动保存：无改动则跳过 / autosave: skip when nothing changed
    try {
      const res = await fetch(`/api/nodes/${nodeId}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ content }),
      });
      if (res.status === 403) {
        if (!isAuto) showToast(I18n.t('editor.noPermissionEdit'), 'error');
        return false;
      }
      if (res.ok) {
        isDirty = false;
        contentBackup = content;
        showSaveIndicator(isAuto ? I18n.t('editor.autosaved') : I18n.t('editor.saved'));
        return true;
      }
      if (!isAuto) {
        const data = await res.json().catch(() => ({}));
        showToast(data.error || I18n.t('editor.saveFailed'), 'error');
      }
      return false;
    } catch (e) {
      if (!isAuto) showToast(I18n.t('editor.saveFailedMsg', { msg: e.message }), 'error');
      return false;
    }
  }

  function isUnsaved() {
    return isDirty;
  }

  function getCurrentNodeId() {
    return currentNodeId;
  }

  // ─── 事件绑定与初始化 / Wiring and initialisation ───

  function init() {
    BLOCK_LIST.addEventListener('click', onBlockClick);
    BLOCK_STACK.addEventListener('click', onStackClick);
    BLOCK_STACK.addEventListener('paste', onStackPaste);
    initTitleInput();
    BLOCK_STACK.addEventListener('scroll', onEditorScroll, { passive: true });
    bindRichScrollListener();
    // 用户一操作就取消挂起的滚动恢复，避免和手动滚动抢滚动条
    // Cancel a pending restore as soon as the user starts scrolling manually
    ['wheel', 'touchstart', 'pointerdown', 'keydown'].forEach((evt) => {
      EDITOR_CONTAINER.addEventListener(evt, cancelScrollRestore, { passive: true });
    });
    if (BTN_SCROLL_TOP) BTN_SCROLL_TOP.addEventListener('click', scrollEditorToTop);
    initMarkdownToolbar();
    initLockUI();
    window.addEventListener('resize', syncRichEditorTailHeight);
    window.addEventListener('pagehide', flushCurrentReadPosition);
    document.addEventListener('visibilitychange', () => {
      if (document.visibilityState === 'hidden') flushCurrentReadPosition();
    });
    watchRichEditorTailHeight();
  }

  let hlTimer = null;
  HIGHLIGHT_INPUT.addEventListener('input', () => {
    clearTimeout(hlTimer);
    hlTimer = setTimeout(() => {
      highlightKeyword(HIGHLIGHT_INPUT.value.trim());
    }, 300);
  });

  HIGHLIGHT_INPUT.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') {
      e.preventDefault();
      navigateHlMatch(e.shiftKey ? -1 : 1);
    } else if (e.key === 'Escape') {
      HIGHLIGHT_INPUT.value = '';
      highlightKeyword('');
      HIGHLIGHT_INPUT.blur();
    }
  });

  if (HL_PREV) HL_PREV.addEventListener('click', () => navigateHlMatch(-1));
  if (HL_NEXT) HL_NEXT.addEventListener('click', () => navigateHlMatch(1));

  updateHlNav();

  init();

  I18n.onChange(() => {
    updateLockButton(currentLocked, unlockedViewing);
    rebuildVditorForLang();
  });

  return {
    showPlaceholder,
    loadContent,
    saveCurrentNode: performSave,
    isUnsaved,
    getCurrentNodeId,
    getContent,
    splitBlocks: splitIntoBlocks,
    getAiState,
    renderMarkdownHtml,
    renderReadonlyBlock,
    applyAiBlock,
    appendAiEvidence,
    notifyExternalAiEdit,
    replaceSelectionFallback,
  };
})();

function showToast(message, type) {
  const toast = document.getElementById('toast');
  toast.textContent = message;
  toast.className = 'toast ' + (type || 'success');
  toast.style.display = 'block';
  setTimeout(() => { toast.style.display = 'none'; }, 3000);
}
