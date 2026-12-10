/* Ops Wiki — in-app API documentation.
 *
 * 内容（中英双语、接口清单、参数、示例）全部来自 /static/api-docs.json，
 * 本文件只做取数、Tab 切换与渲染；接口有变动时只需改 JSON。
 * All copy, endpoint lists, parameters and samples come from
 * /static/api-docs.json; this file only loads, switches tabs and renders.
 */

const ApiDocs = (() => {
  const OVERLAY = document.getElementById('api-docs-overlay');
  const TABS = document.getElementById('api-docs-tabs');
  const BODY = document.getElementById('api-docs-body');
  const SOURCE = '/static/api-docs.json';

  let doc = null;
  let loading = null;
  let failed = false;
  let activeId = null;

  const isZh = () => (typeof I18n !== 'undefined' && I18n.getLang() === 'zh');
  const pick = (pair) => (pair ? (isZh() ? pair.zh : pair.en) : '');

  function esc(text) {
    const div = document.createElement('div');
    div.textContent = String(text == null ? '' : text);
    return div.innerHTML;
  }

  // 示例里的占位符：站点地址用真实 origin，Key 用明显的占位值
  // Placeholders: the site origin is real, the key is an obvious dummy
  function fill(text) {
    return String(text == null ? '' : text)
      .split('{{BASE_URL}}').join(window.location.origin)
      .split('{{KEY}}').join('owk_your_key_here');
  }

  function load() {
    loading = fetch(SOURCE, { cache: 'no-cache' })
      .then((res) => {
        if (!res.ok) throw new Error('api docs fetch failed');
        return res.json();
      })
      .then((data) => {
        doc = data;
        failed = false;
        if (!activeId && data.groups && data.groups.length) activeId = data.groups[0].id;
      })
      .catch(() => {
        doc = null;
        failed = true;
        loading = null;   // 允许下次打开时重试 / allow a retry on next open
      });
    return loading;
  }

  async function copyText(text) {
    let ok = false;
    try {
      await navigator.clipboard.writeText(text);
      ok = true;
    } catch (_) {
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.style.position = 'fixed';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      try { ok = document.execCommand('copy'); } catch (_) {}
      document.body.removeChild(ta);
    }
    showToast(ok ? I18n.t('apiDocs.copied') : I18n.t('apiDocs.copyFailed'), ok ? 'success' : 'error');
  }

  function codeBlock(langLabel, text, title) {
    const box = document.createElement('div');
    box.className = 'api-code-block';

    const head = document.createElement('div');
    head.className = 'api-code-head';

    const label = document.createElement('span');
    label.className = 'api-code-lang';
    label.textContent = title || langLabel;
    head.appendChild(label);

    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'api-copy-btn';
    btn.textContent = I18n.t('apiDocs.copy');
    btn.addEventListener('click', () => copyText(text));
    head.appendChild(btn);

    const pre = document.createElement('pre');
    pre.className = 'api-code';
    const code = document.createElement('code');
    code.textContent = text;
    pre.appendChild(code);

    box.appendChild(head);
    box.appendChild(pre);
    return box;
  }

  function paragraph(text, className) {
    const p = document.createElement('p');
    p.className = className || 'api-docs-p';
    p.textContent = text;
    return p;
  }

  function kvList(rows, metaFor) {
    const ul = document.createElement('ul');
    ul.className = 'api-kv';
    rows.forEach((row) => {
      const li = document.createElement('li');

      const name = document.createElement('code');
      name.className = 'api-kv-name';
      name.textContent = row.name;
      li.appendChild(name);

      if (row.required) {
        const req = document.createElement('span');
        req.className = 'api-kv-required';
        req.textContent = '*';
        req.title = 'required';
        li.appendChild(req);
      }

      const meta = document.createElement('span');
      meta.className = 'api-kv-meta';
      meta.textContent = metaFor(row);
      li.appendChild(meta);

      const desc = document.createElement('p');
      desc.className = 'api-kv-desc';
      desc.textContent = pick(row.desc);
      li.appendChild(desc);

      ul.appendChild(li);
    });
    return ul;
  }

  function sectionTitle(key) {
    const h = document.createElement('h4');
    h.className = 'api-docs-subtitle';
    h.textContent = I18n.t(key);
    return h;
  }

  function appendBlock(blocksToRender, block) {
    if (!block || !block.type) return;
    switch (block.type) {
      case 'paragraph':
        blocksToRender.appendChild(paragraph(pick(block.body)));
        break;
      case 'note': {
        const note = document.createElement('div');
        note.className = 'api-docs-note';
        note.textContent = pick(block.body);
        blocksToRender.appendChild(note);
        break;
      }
      case 'code':
        blocksToRender.appendChild(
          codeBlock(block.lang || 'text', fill(block.body), block.title ? pick(block.title) : '')
        );
        break;
      case 'endpoint': {
        const head = document.createElement('div');
        head.className = 'api-endpoint';
        const method = document.createElement('span');
        method.className = 'api-method';
        method.textContent = block.method || 'GET';
        const path = document.createElement('code');
        path.className = 'api-path';
        path.textContent = block.path;
        head.appendChild(method);
        head.appendChild(path);
        blocksToRender.appendChild(head);
        if (block.summary) blocksToRender.appendChild(paragraph(pick(block.summary), 'api-endpoint-summary'));
        break;
      }
      case 'params':
        blocksToRender.appendChild(sectionTitle('apiDocs.params'));
        blocksToRender.appendChild(
          kvList(block.rows || [], (row) => `${row.in || 'query'} · ${row.type || 'string'}`)
        );
        break;
      case 'fields':
        blocksToRender.appendChild(sectionTitle('apiDocs.fields'));
        blocksToRender.appendChild(kvList(block.rows || [], (row) => row.type || ''));
        break;
      case 'errors': {
        blocksToRender.appendChild(
          sectionTitleFromText(block.title ? pick(block.title) : '')
        );
        // 状态码行用 code / meaning 两个字段，不能走 kvList 的 name / desc
        // Status-code rows use code / meaning instead of name / desc
        const ul = document.createElement('ul');
        ul.className = 'api-kv';
        (block.rows || []).forEach((row) => {
          const li = document.createElement('li');
          const code = document.createElement('code');
          code.className = 'api-kv-name';
          code.textContent = row.code;
          li.appendChild(code);
          const desc = document.createElement('p');
          desc.className = 'api-kv-desc';
          desc.textContent = pick(row.meaning);
          li.appendChild(desc);
          ul.appendChild(li);
        });
        blocksToRender.appendChild(ul);
        break;
      }
      case 'samples': {
        blocksToRender.appendChild(sectionTitle('apiDocs.samples'));
        const wrap = document.createElement('div');
        wrap.className = 'api-samples';
        if (block.curl) wrap.appendChild(codeBlock('curl', fill(block.curl), 'curl'));
        if (block.python) wrap.appendChild(codeBlock('python', fill(block.python), 'Python'));
        if (block.java) wrap.appendChild(codeBlock('java', fill(block.java), 'Java'));
        blocksToRender.appendChild(wrap);
        blocksToRender.appendChild(paragraph(I18n.t('apiDocs.keyNote'), 'api-docs-hint'));
        break;
      }
      default:
        break;
    }
  }

  function sectionTitleFromText(text) {
    const h = document.createElement('h4');
    h.className = 'api-docs-subtitle';
    h.textContent = text;
    return h;
  }

  function renderTabs() {
    TABS.innerHTML = '';
    doc.groups.forEach((group) => {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'api-doc-tab' + (group.id === activeId ? ' is-active' : '');
      btn.setAttribute('role', 'tab');
      btn.setAttribute('aria-selected', group.id === activeId ? 'true' : 'false');
      btn.textContent = pick(group.label);
      btn.addEventListener('click', () => {
        activeId = group.id;
        renderTabs();
        renderBody();
      });
      TABS.appendChild(btn);
    });
  }

  function renderBody() {
    const group = (doc.groups || []).find((g) => g.id === activeId) || doc.groups[0];
    BODY.innerHTML = '';
    if (!group) return;
    const frag = document.createDocumentFragment();
    (group.blocks || []).forEach((block) => appendBlock(frag, block));
    BODY.appendChild(frag);
    BODY.scrollTop = 0;
  }

  function renderPlaceholder(message) {
    TABS.innerHTML = '';
    BODY.innerHTML = '';
    BODY.appendChild(paragraph(message, 'api-docs-placeholder'));
  }

  function render() {
    if (!doc) {
      renderPlaceholder(failed ? I18n.t('apiDocs.loadFailed') : I18n.t('apiDocs.loading'));
      return;
    }
    renderTabs();
    renderBody();
  }

  function open() {
    if (!OVERLAY) return;
    OVERLAY.style.display = 'flex';
    if (!doc && !loading) load().then(render);
    render();
  }

  function close() {
    if (OVERLAY) OVERLAY.style.display = 'none';
  }

  function init() {
    const menuBtn = document.getElementById('btn-api-docs');
    if (menuBtn) menuBtn.addEventListener('click', open);
    const profileBtn = document.getElementById('btn-profile-docs');
    if (profileBtn) profileBtn.addEventListener('click', open);

    // Tab 键盘导航：左右方向键切换
    // Keyboard navigation across tabs
    TABS.addEventListener('keydown', (e) => {
      if (!doc) return;
      if (e.key !== 'ArrowRight' && e.key !== 'ArrowLeft') return;
      e.preventDefault();
      const ids = doc.groups.map((g) => g.id);
      const at = Math.max(0, ids.indexOf(activeId));
      const next = (at + (e.key === 'ArrowRight' ? 1 : -1) + ids.length) % ids.length;
      activeId = ids[next];
      renderTabs();
      renderBody();
      const el = TABS.querySelector('.api-doc-tab.is-active');
      if (el) el.focus();
    });

    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape' && OVERLAY && OVERLAY.style.display === 'flex') close();
    });

    if (typeof I18n !== 'undefined') {
      I18n.onChange(() => {
        if (OVERLAY && OVERLAY.style.display === 'flex') render();
      });
    }
  }

  init();

  return { open, close };
})();
