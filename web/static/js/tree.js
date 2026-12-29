/* Ops Wiki — 树形侧栏组件（右键菜单、CRUD、搜索、拖拽）/ Tree sidebar component (context menu, CRUD, search, drag-and-drop) */

const Tree = (() => {
  let allNodes = [];       // 扁平列表，用于搜索/计数 / Flat list for search/counting
  let treeData = [];       // 用于渲染的嵌套树 / Nested tree for rendering
  let activeId = null;     // 当前激活（已加载到编辑器）的节点 / Currently active (editor-loaded) node
  let selectedIds = new Set(); // 多选节点 ID（批量操作）/ Multi-selected node IDs (for batch ops)
  let expandedChildIds = {};    // 手风琴状态：parentId -> 唯一展开的子节点 id（null 表示根）/ Accordion state: parentId -> single expanded child id (null = root)
  let rightClickedNodeId = null; // 右键时记录，用于抑制该节点下一次展开 / Set on right-click; suppresses the next expand for that node
  let searchKeyword = '';
  let currentUserId = null;
  let contextNodeId = null; // 被右键点击的节点 ID / Node ID that was right-clicked
  let pendingSelectId = null; // 树重载后需要选中的节点 ID / ID to select after tree reload
  let pendingMultiSelect = null; // 批量移动后需要恢复的 { ids, parentId } / { ids, parentId } to restore after a batch move
  let wasDragging = false;    // 防止拖拽结束后误触点击 / Prevent click after drag

  // ─── 拖拽状态 / Drag-and-Drop State ───
  let dragState = null;       // 拖拽状态快照 / drag state: { nodeIds, nodeIdSet, ghostEl, offsetX, offsetY, sourceEls, dropTargetId }
  let dragTimer = null;
  let dragStartX = 0;
  let dragStartY = 0;
  let dragCurrentX = 0;      // 实时追踪鼠标位置（长按等待期间也会更新） / track the pointer live, including during the long-press wait
  let dragCurrentY = 0;
  let dragExpandTimer = null;     // 悬停展开计时器 / hover-to-expand timer
  let dragExpandTargetId = null;  // 正在计时的折叠节点 / collapsed node being waited on

  const LONG_PRESS_MS = 200;  // 长按触发延迟（ms） / long-press threshold in ms
  // 拖拽悬停在折叠节点上满 3 秒才展开：快速划过不改变树的展开状态
  // A collapsed node expands only after 3s of hovering while dragging
  const DRAG_EXPAND_DELAY_MS = 3000;

  const TREE_CONTAINER = document.getElementById('tree-container');
  const SEARCH_INPUT = document.getElementById('search-tree');
  const SIDEBAR = document.getElementById('sidebar');
  const SIDEBAR_DIVIDER = document.getElementById('sidebar-divider');

  // ─── 侧栏拖拽调整宽度 / Sidebar Drag Resize ───
  let isSidebarDragging = false;

  SIDEBAR_DIVIDER.addEventListener('mousedown', (e) => {
    e.preventDefault();
    isSidebarDragging = true;
    document.body.style.cursor = 'col-resize';
    document.body.style.userSelect = 'none';
    const overlay = document.createElement('div');
    overlay.id = 'sidebar-drag-overlay';
    overlay.style.cssText = 'position:fixed;top:0;left:0;width:100%;height:100%;z-index:9999;cursor:col-resize;';
    document.body.appendChild(overlay);
  });

  document.addEventListener('mousemove', (e) => {
    if (!isSidebarDragging) return;
    const newWidth = Math.max(180, Math.min(600, e.clientX));
    SIDEBAR.style.width = newWidth + 'px';
    SIDEBAR.style.minWidth = newWidth + 'px';
  });

  document.addEventListener('mouseup', () => {
    if (!isSidebarDragging) return;
    isSidebarDragging = false;
    document.body.style.cursor = '';
    document.body.style.userSelect = '';
    const overlay = document.getElementById('sidebar-drag-overlay');
    if (overlay) overlay.remove();
  });

  // ─── API 调用 / API Calls ───

  async function fetchTree() {
    const res = await fetch('/api/nodes?flat=true');
    if (!res.ok) throw new Error('Failed to fetch tree');
    const data = await res.json();
    return data.nodes || [];
  }

  // ─── 构建树 / Tree Building ───

  function buildTree(nodes, parentId) {
    const result = [];
    for (const node of nodes) {
      if (node.parent_id === parentId) {
        const children = buildTree(nodes, node.id);
        result.push({ ...node, children });
      }
    }
    return result;
  }

  // ─── 渲染 / Rendering ───

  function renderTree() {
    if (!treeData || treeData.length === 0) {
      TREE_CONTAINER.innerHTML = '<div class="tree-placeholder"><span data-i18n="sidebar.empty">No documents</span><br><span style="opacity:0.6" data-i18n="editor.rightClickAdd">Right-click here to add</span></div>';
      // 占位文案带 data-i18n，但此处重新写入 DOM 后需要再翻译一次
      // The placeholder carries data-i18n keys; re-apply them after rewriting the DOM
      I18n.apply(TREE_CONTAINER);
      return;
    }

    const data = searchKeyword ? filterTree(treeData, searchKeyword) : treeData;
    if (searchKeyword && data.length === 0) {
      TREE_CONTAINER.innerHTML = '<div class="tree-placeholder">' + I18n.t('sidebar.noMatch') + '</div>';
      return;
    }

    // 手风琴模式（非搜索）：每个父节点只展开一个子节点（根节点选中的子节点即唯一一级展开项）；
    // 搜索时所有匹配结果全部展开（取消手风琴约束）。
    // Accordion mode (search inactive): exactly one child expanded per parent
    // (the root's chosen child = one first-level open). During search, all
    // matching results are shown expanded (accordion constraint lifted).
    if (!searchKeyword && expandedChildIds[null] === undefined && data.length > 0) {
      expandedChildIds[null] = data[0].id;
    }

    // 批量移动后恢复多选状态，并展开目标父节点，保证移动后的节点可见
    // Restore multi-selection after a batch move and expand the target parent
    if (pendingMultiSelect) {
      const pending = pendingMultiSelect;
      pendingMultiSelect = null;
      selectedIds = new Set(pending.ids.filter(id => allNodes.some(n => n.id === id)));
      if (!searchKeyword && pending.parentId != null) {
        const chain = getAncestorIds(pending.parentId);
        if (chain.length) {
          expandedChildIds[null] = chain[0];
          for (let i = 0; i < chain.length - 1; i++) {
            expandedChildIds[chain[i]] = chain[i + 1];
          }
        }
      }
    }

    TREE_CONTAINER.innerHTML = renderNodes(data, 0, null);
    bindTreeEvents();

    // 渲染后处理待选中的节点 / Handle pending select after render
    if (pendingSelectId) {
      const id = pendingSelectId;
      pendingSelectId = null;
      selectNode(id);
    }
  }

  function renderNodes(nodes, depth, parentKey) {
    let html = '<ul class="tree-list">';
    for (const node of nodes) {
      const hasChildren = node.children && node.children.length > 0;
      // 手风琴：只展开父节点选中的子节点（每层只开一个）；搜索时全部展开。
      // Accordion: only the parent's chosen child is expanded (one open per level).
      // During search, everything renders expanded (accordion constraint lifted).
      let expanded = true;
      if (!searchKeyword) {
        expanded = expandedChildIds[parentKey] === node.id;
        // 默认：已展开的节点尚未记录子选择时，展开第一个子节点，让分支可见（每层默认开一个）。
        // Default: when an expanded node has no recorded child selection yet,
        // open its first child so the branch reveals itself (one-per-level default).
        if (expanded && hasChildren && expandedChildIds[node.id] === undefined) {
          expandedChildIds[node.id] = node.children[0].id;
        }
      }
      const isActive = activeId === node.id;
      const isMultiSelected = selectedIds.has(node.id) && activeId !== node.id;
      const isOwned = node.owner_id === currentUserId;
      const ownerIcon = isOwned
        ? '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 2l-2 2m-7.61 7.61a5.5 5.5 0 1 1-7.778 7.778 5.5 5.5 0 0 1 7.777-7.777zm0 0L15.5 7.5m0 0l3 3L22 7l-3-3m-3.5 3.5L19 4"/></svg>'
        : '<svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M17 21v-2a4 4 0 0 0-4-4H5a4 4 0 0 0-4 4v2"/><circle cx="9" cy="7" r="4"/><path d="M23 21v-2a4 4 0 0 0-3-3.87"/><path d="M16 3.13a4 4 0 0 1 0 7.75"/></svg>';

      let cls = 'tree-item';
      if (isActive) cls += ' active';
      if (isMultiSelected) cls += ' multi-selected';

      html += `<li class="${cls}" data-id="${node.id}" data-depth="${depth}" data-owner="${node.owner_id || ''}">`;
      html += `<div class="tree-item-content" data-id="${node.id}" data-owner="${node.owner_id || ''}" style="padding-left:${depth * 16 + 8}px">`;

      // 展开/折叠开关 / Expand/collapse toggle
      if (hasChildren) {
        html += `<span class="tree-toggle ${expanded ? 'expanded' : ''}">&#9654;</span>`;
      } else {
        html += `<span class="tree-toggle empty">&#9654;</span>`;
      }

      // 所有者图标 / Owner icon
      html += `<span class="tree-icon">${ownerIcon}</span>`;

      // 锁定图标（密码锁定的文章）/ Lock icon (password-locked article)
      if (node.is_locked) {
        html += `<span class="tree-icon tree-lock-icon" title="${I18n.t('tree.locked')}"><svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="11" width="18" height="11" rx="2" ry="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/></svg></span>`;
      }

      // API 保护标识（文档保护开启时显示，提示该内容对 API 隐藏）
      // Document-protection badge: this node is hidden from API access
      if (node.api_hidden) {
        html += `<span class="tree-icon tree-api-icon" title="${I18n.t('tree.apiHidden')}"><svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/><polyline points="9 12 11 14 15 10"/></svg></span>`;
      }

      // 标题 / Title
      html += `<span class="tree-label">${escapeHtml(node.title)}</span>`;

      // 后代数量 / Descendant count
      if (hasChildren) {
        const dc = countDescendants(node);
        if (dc > 0) {
          html += `<span class="tree-descendant-count">${dc}</span>`;
        }
      }

      html += `</div>`;

      // 子节点跟随自身展开状态（递归手风琴）/ Children follow this node's own expanded state (recursive accordion).
      if (hasChildren) {
        html += `<ul class="tree-children ${expanded ? 'expanded' : ''}">${renderNodes(node.children, depth + 1, node.id)}</ul>`;
      }

      html += `</li>`;
    }
    html += '</ul>';
    return html;
  }

  function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
  }

  // ─── 拖拽辅助函数 / Drag-and-Drop Helpers ───

  // 获取指定节点的所有后代 ID
  // Collect every descendant id of a node
  function getSubtreeIds(nodeId) {
    const ids = [];
    const children = allNodes.filter(n => n.parent_id === nodeId);
    for (const child of children) {
      ids.push(child.id);
      ids.push(...getSubtreeIds(child.id));
    }
    return ids;
  }

  // 检查 checkId 是否是 parentId 的后代
  // Check whether checkId is a descendant of parentId
  function isDescendantOf(parentId, checkId) {
    const subtree = getSubtreeIds(parentId);
    return subtree.includes(checkId);
  }

  // 判断节点自身或祖先是否开启文档保护（最高保密）
  // Whether the node itself or an ancestor has document protection enabled
  function isInProtectedSubtree(nodeId) {
    let current = allNodes.find(n => n.id === nodeId);
    const seen = new Set();
    while (current && !seen.has(current.id)) {
      if (current.api_hidden) return true;
      seen.add(current.id);
      current = current.parent_id != null
        ? allNodes.find(n => n.id === current.parent_id)
        : null;
    }
    return false;
  }

  // 只保留选择集中的“根”：祖先也被选中时，后代随祖先一起移动
  // Keep only the roots of the selection: descendants follow their selected ancestor
  function topLevelNodeIds(ids) {
    const selected = new Set(ids);
    return ids.filter(id => {
      let parentId = (allNodes.find(n => n.id === id) || {}).parent_id;
      const seen = new Set();
      while (parentId != null && !seen.has(parentId)) {
        if (selected.has(parentId)) return false;
        seen.add(parentId);
        parentId = (allNodes.find(n => n.id === parentId) || {}).parent_id;
      }
      return true;
    });
  }

  // 启动拖拽（支持单节点或多选整组）
  // Start dragging (one node or the whole multi-selection)
  function startDrag(nodeIds, sourceEl, mouseX, mouseY) {
    const ids = topLevelNodeIds([...new Set(nodeIds)])
      .filter(id => allNodes.some(n => n.id === id));
    const nodes = ids.map(id => allNodes.find(n => n.id === id)).filter(Boolean);
    if (nodes.length === 0) return;

    // 共享节点不能移动：整组拖拽直接拒绝，避免只移动一部分
    // Shared nodes cannot be moved; reject the whole group instead of a subset
    if (nodes.some(n => n.owner_id !== currentUserId)) {
      showToast(I18n.t('tree.dragOnlyOwn'), 'error');
      return;
    }

    // 创建 ghost 元素
    // Create the drag ghost element
    const rect = sourceEl.getBoundingClientRect();
    const ghost = document.createElement('div');
    ghost.className = 'tree-drag-ghost';
    if (ids.length > 1) {
      ghost.innerHTML = `<span class="tree-drag-count">${ids.length}</span>`
        + `<span class="tree-label">${escapeHtml(I18n.t('tree.dragMultiple', { count: ids.length }))}</span>`;
    } else {
      ghost.innerHTML = sourceEl.innerHTML;
    }
    ghost.style.width = Math.max(rect.width, 180) + 'px';
    ghost.style.left = rect.left + 'px';
    ghost.style.top = rect.top + 'px';
    document.body.appendChild(ghost);

    // 标记所有被拖拽的源行
    // Mark every dragged source row
    const sourceEls = [];
    const idSet = new Set(ids);
    TREE_CONTAINER.querySelectorAll('.tree-item-content').forEach(row => {
      const id = parseInt(row.dataset.id);
      if (!idSet.has(id)) return;
      const li = row.closest('.tree-item');
      if (li) li.classList.add('dragging');
      sourceEls.push(row);
    });

    // 创建全屏拖拽遮罩
    // Create the full-screen drag overlay
    const overlay = document.createElement('div');
    overlay.id = 'tree-drag-overlay';
    overlay.style.cssText = 'position:fixed;top:0;left:0;width:100%;height:100%;z-index:9998;cursor:grabbing;';
    document.body.appendChild(overlay);

    dragState = {
      nodeIds: ids,
      nodeIdSet: idSet,
      ghostEl: ghost,
      offsetX: mouseX - rect.left,
      offsetY: mouseY - rect.top,
      sourceEls,
      dropTargetId: null,
    };

    document.body.style.cursor = 'grabbing';
    document.body.style.userSelect = 'none';

    // 新一次拖拽从干净的计时状态开始
    // Every drag starts with a clean expand timer
    clearAutoExpand();

    startDragAutoScroll();
  }

  // 更新拖拽位置和目标
  // Update the drag position and the drop target
  function updateDrag(e) {
    if (!dragState) return;

    // 自动滚动循环读的是这两个变量，必须在这里跟着指针更新
    // The auto-scroll loop reads these, so they must track the pointer here too
    dragCurrentX = e.clientX;
    dragCurrentY = e.clientY;

    const { ghostEl, offsetX, offsetY } = dragState;

    // 更新 ghost 位置
    // Move the ghost
    ghostEl.style.left = (e.clientX - offsetX) + 'px';
    ghostEl.style.top = (e.clientY - offsetY) + 'px';

    refreshDropTarget(e.clientX, e.clientY);
  }

  // 重新计算指针下方的放置目标并更新高亮
  // Recompute the drop target under the pointer and refresh the highlight
  function refreshDropTarget(mouseX, mouseY) {
    if (!dragState) return;

    // 查找最近的合法放置目标
    // Find the nearest valid drop target
    const target = findDropTarget(mouseX, mouseY, dragState.nodeIds);
    const targetId = target ? target.id : null;

    // 目标没变就不碰 DOM：自动滚动时这里每帧都会被调用
    // Skip DOM work when the target is unchanged; auto-scroll calls this every frame
    if (targetId === dragState.dropTargetId) return;

    // 清除之前的放置目标高亮
    // Clear the drop-target highlight
    clearDropTargets();
    dragState.dropTargetId = targetId;

    if (targetId === null) {
      // 指针离开所有节点：取消悬停展开计时
      // Pointer left every node: cancel the pending expand
      clearAutoExpand();
      return;
    }

    const targetEl = TREE_CONTAINER.querySelector(`.tree-item[data-id="${targetId}"] > .tree-item-content`);
    if (!targetEl) return;
    targetEl.classList.add('drop-target');

    // 悬停 3 秒后才展开折叠目标，快速划过不会展开
    // Expand a collapsed target only after 3s of hovering
    scheduleAutoExpand(target);
  }

  // 取消悬停展开计时
  // Cancel the pending hover-to-expand timer
  function clearAutoExpand() {
    if (dragExpandTimer !== null) {
      clearTimeout(dragExpandTimer);
      dragExpandTimer = null;
    }
    dragExpandTargetId = null;
  }

  // 为当前放置目标安排一次「悬停 3 秒展开」
  // Schedule a hover-to-expand for the current drop target
  function scheduleAutoExpand(target) {
    if (!target) {
      clearAutoExpand();
      return;
    }

    const targetEl = TREE_CONTAINER.querySelector(`.tree-item[data-id="${target.id}"] > .tree-item-content`);
    if (!targetEl) {
      clearAutoExpand();
      return;
    }

    const li = targetEl.closest('.tree-item');
    const childUl = li ? li.querySelector(':scope > .tree-children') : null;
    // 叶子节点或已经展开的目标不需要计时
    // Leaf nodes and already-expanded targets need no timer
    if (!childUl || childUl.classList.contains('expanded')) {
      clearAutoExpand();
      return;
    }

    // 仍是同一个目标：保留正在走的计时，避免自动滚动每帧把它重置
    // Same target: keep the running timer so auto-scroll cannot reset it
    if (dragExpandTargetId === target.id && dragExpandTimer !== null) return;

    clearAutoExpand();
    dragExpandTargetId = target.id;
    dragExpandTimer = setTimeout(() => {
      dragExpandTimer = null;
      // 计时结束时指针必须仍停在同一个节点上
      // The pointer must still be on the same node when the timer fires
      if (!dragState || dragState.dropTargetId !== target.id) return;
      expandTargetNode(targetEl);
    }, DRAG_EXPAND_DELAY_MS);
  }

  // 执行悬停展开，并同步手风琴状态（拖拽结束重载树后仍保持展开）
  // Expand the node and mirror the accordion state so it survives the tree reload
  function expandTargetNode(targetEl) {
    const li = targetEl.closest('.tree-item');
    const childUl = li ? li.querySelector(':scope > .tree-children') : null;
    if (!childUl || childUl.classList.contains('expanded')) return;

    childUl.classList.add('expanded');
    const toggle = targetEl.querySelector('.tree-toggle');
    if (toggle) toggle.classList.add('expanded');

    if (!searchKeyword && li.parentElement) {
      const parentLi = li.parentElement.closest('.tree-item');
      const parentKey = parentLi ? parseInt(parentLi.dataset.id) : null;
      expandedChildIds[parentKey] = parseInt(li.dataset.id);
    }
  }

  // 查找鼠标位置最近的合法放置目标
  // Find the valid drop target closest to the pointer
  function findDropTarget(mouseX, mouseY, draggedIds) {
    const draggedSet = new Set(draggedIds);
    const items = TREE_CONTAINER.querySelectorAll('.tree-item-content');
    let closest = null;
    let closestDist = Infinity;

    for (const item of items) {
      const id = parseInt(item.dataset.id);
      if (draggedSet.has(id)) continue;
      // 不允许拖入任一被拖节点的子树
      // dropping into any dragged node's subtree is not allowed
      if (draggedIds.some(draggedId => isDescendantOf(draggedId, id))) continue;
      // 折叠子树里的节点还在 DOM 里但没有实际尺寸，绝不能成为放置目标
      // Nodes inside collapsed subtrees stay in the DOM but have no size;
      // they must never become drop targets
      if (!item.getClientRects().length) continue;

      const rect = item.getBoundingClientRect();
      if (rect.height === 0) continue;
      const cy = rect.top + rect.height / 2;
      const dist = Math.abs(mouseY - cy);

      if (dist < closestDist && dist < 50) {
        closestDist = dist;
        closest = { id, el: item };
      }
    }

    return closest;
  }

  // 清除放置目标高亮
  // Clear the drop-target highlight
  function clearDropTargets() {
    TREE_CONTAINER.querySelectorAll('.drop-target').forEach(el => {
      el.classList.remove('drop-target');
    });
  }

  // ─── 拖拽越界自动滚动 / Auto-scroll when dragging past the visible area ───

  const DRAG_SCROLL_EDGE = 56;      // 上下边缘热区高度（px）/ hot-zone height at either edge
  const DRAG_SCROLL_MAX_STEP = 18;  // 每帧最大滚动距离（px）/ max pixels scrolled per frame
  let dragScrollRAF = null;

  // 用 rAF 循环而不是靠 mousemove 驱动：指针停在边缘不动时 mousemove 不再触发，
  // 而「按住不动、等列表自己滚」恰恰是这个功能最主要的用法。
  // A rAF loop rather than mousemove: holding the pointer still at the edge fires no
  // further mousemove, and waiting for the list to scroll is the main use case.
  function dragScrollTick() {
    dragScrollRAF = null;
    if (!dragState) return;

    const rect = TREE_CONTAINER.getBoundingClientRect();

    // 指针横向离开侧栏（例如拖到编辑区）就停止滚动，避免树自己乱跑
    // Stop once the pointer leaves the sidebar horizontally, e.g. over the editor
    if (dragCurrentX < rect.left - 40 || dragCurrentX > rect.right + 40) {
      dragScrollRAF = requestAnimationFrame(dragScrollTick);
      return;
    }

    // 越深入热区滚得越快
    // The deeper into the hot zone, the faster it scrolls
    let delta = 0;
    if (dragCurrentY < rect.top + DRAG_SCROLL_EDGE) {
      const depth = Math.min(1, (rect.top + DRAG_SCROLL_EDGE - dragCurrentY) / DRAG_SCROLL_EDGE);
      delta = -Math.ceil(depth * DRAG_SCROLL_MAX_STEP);
    } else if (dragCurrentY > rect.bottom - DRAG_SCROLL_EDGE) {
      const depth = Math.min(1, (dragCurrentY - (rect.bottom - DRAG_SCROLL_EDGE)) / DRAG_SCROLL_EDGE);
      delta = Math.ceil(depth * DRAG_SCROLL_MAX_STEP);
    }

    if (delta) {
      const before = TREE_CONTAINER.scrollTop;
      TREE_CONTAINER.scrollTop = before + delta;
      // 列表滚动了，指针下方可能已经换成别的节点
      // The list moved, so the node under the pointer may have changed
      if (TREE_CONTAINER.scrollTop !== before) {
        refreshDropTarget(dragCurrentX, dragCurrentY);
      }
    }

    dragScrollRAF = requestAnimationFrame(dragScrollTick);
  }

  function startDragAutoScroll() {
    if (dragScrollRAF === null) dragScrollRAF = requestAnimationFrame(dragScrollTick);
  }

  function stopDragAutoScroll() {
    if (dragScrollRAF !== null) {
      cancelAnimationFrame(dragScrollRAF);
      dragScrollRAF = null;
    }
  }

  // 结束拖拽
  // Finish dragging
  function endDrag() {
    if (!dragState) return;

    stopDragAutoScroll();
    clearAutoExpand();

    const { nodeIds, ghostEl, dropTargetId, sourceEls } = dragState;

    // 清理 ghost
    // Clean up the ghost
    if (ghostEl && ghostEl.parentNode) ghostEl.remove();

    // 清理原始元素样式
    // Restore the source elements' styles
    sourceEls.forEach(sourceEl => {
      const li = sourceEl.closest('.tree-item');
      if (li) li.classList.remove('dragging');
    });

    // 清理放置目标高亮
    // Clear the drop-target highlight
    clearDropTargets();

    // 清理拖拽遮罩
    // Remove the drag overlay
    const overlay = document.getElementById('tree-drag-overlay');
    if (overlay) overlay.remove();

    document.body.style.cursor = '';
    document.body.style.userSelect = '';

    // 如果有合法的放置目标，执行移动
    // Perform the move when a valid drop target exists
    if (dropTargetId !== null) {
      moveNodesToParent(nodeIds, dropTargetId);
    }

    dragState = null;
  }

  // 调用后端批量移动接口（单节点也走同一接口）
  // Ask the backend to move the nodes (single-node drags use the same endpoint)
  async function moveNodesToParent(nodeIds, newParentId) {
    try {
      const res = await fetch('/api/nodes/batch-move', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ node_ids: nodeIds, parent_id: newParentId }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        showToast(data.error || I18n.t('tree.moveFailed'), 'error');
        return;
      }

      // 拖拽后保留多选状态；目标父节点链在 renderTree 里展开
      // Keep the multi-selection after the move; renderTree expands the target chain
      pendingMultiSelect = {
        ids: nodeIds,
        parentId: newParentId,
      };
      await loadTree();
      const key = nodeIds.length > 1 ? 'tree.movedMany' : 'tree.moved';
      showToast(I18n.t(key, { count: nodeIds.length }), 'success');
    } catch (e) {
      showToast(I18n.t('tree.moveNodeFailed'), 'error');
    }
  }

  // ─── 树事件绑定 / Tree Event Binding ───

  function bindTreeEvents() {
    // 切换展开/折叠 / Toggle expand/collapse
    TREE_CONTAINER.querySelectorAll('.tree-toggle:not(.empty)').forEach(el => {
      el.addEventListener('click', (e) => {
        e.stopPropagation();
        const li = el.closest('.tree-item');
        const ul = li.querySelector(':scope > .tree-children');
        if (!ul) return;
        const nodeId = parseInt(li.dataset.id);

        // 右键守卫：右键点击后抑制该节点的下一次展开，右键本身绝不触发展开。
        // Right-click guard: a right-click "arms" suppression for the next
        // expand on this node; never expand in response to a right-click.
        let suppress = false;
        if (rightClickedNodeId !== null) {
          suppress = rightClickedNodeId === nodeId;
          rightClickedNodeId = null;
        }
        if (suppress) return;

        const isExpanded = ul.classList.contains('expanded');
        if (isExpanded) {
          ul.classList.remove('expanded');
          el.classList.remove('expanded');
        } else {
          ul.classList.add('expanded');
          el.classList.add('expanded');
        }

        // 手风琴（非搜索）：展开节点会折叠同父节点下的其它兄弟，每层只保留一个展开的子节点。
        // Accordion (search inactive): expanding any node collapses its siblings
        // under the SAME parent, so only one child stays open at every level.
        if (!searchKeyword) {
          const parentLi = li.parentElement.closest('.tree-item');
          const parentKey = parentLi ? parseInt(parentLi.dataset.id) : null;
          if (!isExpanded) {
            // 该节点已展开 → 折叠其兄弟节点 / This node is now expanded → collapse its siblings.
            expandedChildIds[parentKey] = nodeId;
            li.parentElement.querySelectorAll(':scope > .tree-item').forEach(other => {
              if (other === li) return;
              const ou = other.querySelector(':scope > .tree-children');
              const ot = other.querySelector(':scope > .tree-item-content > .tree-toggle');
              if (ou) ou.classList.remove('expanded');
              if (ot) ot.classList.remove('expanded');
            });
          } else {
            // 该节点已折叠 → 清除其手风琴选中状态 / This node was collapsed → clear its accordion selection.
            if (expandedChildIds[parentKey] === nodeId) delete expandedChildIds[parentKey];
          }
        }
      });
    });

    // 左键点击与拖拽启动（tree-item-content）/ Left-click + drag initiation on tree-item-content
    TREE_CONTAINER.querySelectorAll('.tree-item-content').forEach(el => {
      // 点击：选中节点（刚结束拖拽时跳过）/ Click: select node (skip if just finished dragging)
      el.addEventListener('click', (e) => {
        if (wasDragging) {
          wasDragging = false;
          e.stopPropagation();
          return;
        }
        e.stopPropagation();
        const id = parseInt(el.dataset.id);
        selectNode(id, e);
      });

      // 按下：启动长按拖拽计时器 / Mousedown: start long-press timer for drag
      el.addEventListener('mousedown', (e) => {
        if (e.button !== 0) return;          // 仅左键 / left button only
        if (e.ctrlKey || e.metaKey) return;  // 不干扰多选 / leave multi-select alone

        dragStartX = e.clientX;
        dragStartY = e.clientY;
        dragCurrentX = e.clientX;
        dragCurrentY = e.clientY;

        // 按在已选中的行上时，拖拽整组；否则只拖当前行
        // Pressing a selected row drags the whole selection; otherwise one row
        const pressedId = parseInt(el.dataset.id);
        const dragIds = (selectedIds.has(pressedId) && selectedIds.size > 1)
          ? [...selectedIds]
          : [pressedId];

        dragTimer = setTimeout(() => {
          // 使用实时追踪的鼠标位置，而非 mousedown 时的位置
          // use the live pointer position, not the one from mousedown
          startDrag(dragIds, el, dragCurrentX, dragCurrentY);
          dragTimer = null;
        }, LONG_PRESS_MS);
      });

      // 阻止浏览器原生拖拽（防止干扰自定义拖拽）
      // Block native HTML5 drag so it cannot interfere
      el.addEventListener('dragstart', (e) => {
        e.preventDefault();
      });

      // 右键：打开上下文菜单（同时启用展开抑制守卫）/ Right-click: context menu (also arms the expand-suppression guard)
      el.addEventListener('contextmenu', (e) => {
        e.preventDefault();
        e.stopPropagation();
        const id = parseInt(el.dataset.id);
        // macOS 上 Ctrl+左键会触发 contextmenu 而不是 click；这里按多选处理
        // On macOS Ctrl+left-click fires contextmenu instead of click; treat it
        // as a multi-select toggle rather than opening the context menu
        if (e.ctrlKey && !e.metaKey) {
          selectNode(id, e);
          return;
        }
        rightClickedNodeId = id;
        showContextMenu(e, id);
      });
    });
  }

  // 文档级拖拽事件处理 / Document-level drag handlers
  document.addEventListener('mousemove', (e) => {
    // 实时追踪鼠标位置（长按等待期间也更新，供 setTimeout 回调使用）
    // Track the pointer live so the setTimeout callback sees the latest position
    if (dragTimer && !dragState) {
      dragCurrentX = e.clientX;
      dragCurrentY = e.clientY;
      return;
    }
    // 拖拽进行中，更新位置
    // Dragging in progress: keep the ghost and target updated
    if (dragState) {
      e.preventDefault();
      updateDrag(e);
    }
  });

  document.addEventListener('mouseup', () => {
    if (dragTimer) {
      clearTimeout(dragTimer);
      dragTimer = null;
    }
    if (dragState) {
      endDrag();
      wasDragging = true;
      setTimeout(() => { wasDragging = false; }, 100);
    }
  });

  // ─── 搜索 / Search ───

  function countDescendants(nodeOrId) {
    if (typeof nodeOrId === 'object' && nodeOrId.children) {
      let count = 0;
      for (const child of nodeOrId.children) {
        count += 1 + countDescendants(child);
      }
      return count;
    }
    // 兜底：使用 allNodes 扁平列表 / Fallback: use allNodes flat list
    let count = 0;
    const children = allNodes.filter(n => n.parent_id === nodeOrId);
    for (const child of children) {
      count += 1 + countDescendants(child.id);
    }
    return count;
  }

  function filterTree(nodes, keyword) {
    const kw = keyword.toLowerCase();
    const result = [];
    for (const node of nodes) {
      const titleMatch = node.title.toLowerCase().includes(kw);
      const filteredChildren = node.children ? filterTree(node.children, kw) : [];
      if (titleMatch || filteredChildren.length > 0) {
        result.push({ ...node, children: filteredChildren });
      }
    }
    return result;
  }

  // ─── 选择 / Selection ───

  // 返回某节点到根的路径（顶层 → 该节点）的 id 数组
  // Return the node's path to the root (top level -> node) as an id array
  function getAncestorIds(id) {
    const chain = [];
    let cur = allNodes.find(n => n.id === id);
    while (cur) {
      chain.push(cur.id);
      cur = cur.parent_id != null ? allNodes.find(n => n.id === cur.parent_id) : null;
    }
    return chain.reverse();
  }

  async function selectNode(id, event) {
    // 右键触发的节点不执行展开
    // A right-click should not toggle expansion
    if (rightClickedNodeId !== null) {
      const suppress = rightClickedNodeId === id;
      rightClickedNodeId = null;
      if (suppress) return;
    }

    if (event && (event.ctrlKey || event.metaKey)) {
      // Ctrl+点击：切换多选 / Ctrl+click: toggle multi-select
      if (selectedIds.has(id)) {
        selectedIds.delete(id);
        // 若取消选中的是当前激活节点，保留激活但移出多选 / If deselecting the active node, keep it active but unselected
        if (activeId === id) {
          // 保留 activeId，仅从多选集合移除 / Keep activeId, just remove from multi-select
        }
      } else {
        selectedIds.add(id);
      }
      renderTree();
      return;
    }

    // 普通点击：单选 / Normal click: single select
    selectedIds.clear();
    selectedIds.add(id);
    activeId = id;

    // 手风琴：展开完整祖先链，保证选中节点可见（每层只展开一个子节点）；搜索时失效。
    // Accordion: expand the full ancestor chain so the selected node stays
    // visible (one open child per level). Inactive while searching.
    if (!searchKeyword) {
      const chain = getAncestorIds(id);
      expandedChildIds[null] = chain[0]; // 根节点选中的子节点 = 顶层祖先 / root's chosen child = the top-level ancestor
      for (let i = 0; i < chain.length - 1; i++) {
        expandedChildIds[chain[i]] = chain[i + 1];
      }
    }

    // 为编辑器加载节点内容 / Fetch node content for editor
    try {
      const res = await fetch(`/api/nodes/${id}`);
      const node = await res.json();
      if (node.content === null && node.owner_id && node.owner_id !== currentUserId) {
        showToast(I18n.t('tree.noPermissionView'), 'error');
      }
      if (typeof WikiEditor !== 'undefined') {
        WikiEditor.loadContent(id, node.content || '', node.grantees || [], node.is_owner, node.locked, node.unlocked, node.title, node.read_position);
      }
    } catch (e) {
      showToast(I18n.t('tree.loadContentFailed'), 'error');
    }
    renderTree();
  }

  // ─── 右键菜单 / Context Menu ───

  function showContextMenu(e, nodeId) {
    contextNodeId = nodeId;

    // 右键节点不在多选集合内时，将其设为唯一选中项 / If right-clicked node is not in selection, make it the sole selection
    if (!selectedIds.has(nodeId)) {
      selectedIds.clear();
      selectedIds.add(nodeId);
      activeId = nodeId;
      renderTree();
    }

    const menu = document.getElementById('context-menu');
    const node = allNodes.find(n => n.id === nodeId);
    const isOwner = node && node.owner_id === currentUserId;
    const hasOwnedSelection = [...selectedIds].some(id => {
      const n = allNodes.find(an => an.id === id);
      return n && n.owner_id === currentUserId;
    });
    const hasProtectedSelection = [...selectedIds].some(id => isInProtectedSubtree(id));

    // 按所有权显示/隐藏菜单项 / Show/hide items based on ownership
    const deleteItem = menu.querySelector('[data-action="delete"]');
    const batchAuthItem = menu.querySelector('[data-action="batch-authorize"]');
    const batchRevokeItem = menu.querySelector('[data-action="batch-revoke"]');
    const transferItem = menu.querySelector('[data-action="transfer"]');
    const apiProtectItem = menu.querySelector('[data-action="api-protect"]');

    deleteItem.style.display = isOwner ? '' : 'none';

    // 文档保护：仅所有者可用，文案随当前状态切换
    // Document protection: owner only; label follows the current state
    if (apiProtectItem) {
      apiProtectItem.style.display = isOwner ? '' : 'none';
      if (isOwner && node) {
        const stateKey = node.api_hidden ? 'tree.apiProtectOn' : 'tree.apiProtectOff';
        const label = apiProtectItem.querySelector('span');
        label.setAttribute('data-i18n', stateKey);
        label.textContent = I18n.t(stateKey);
      }
    }

    // 批量操作 / Batch operations
    // 最高保密：受保护节点（含受保护子树内的节点）禁止授权与转让
    // Top secret: protected nodes (and nodes inside protected subtrees) cannot be granted or transferred
    const showAuthSection = hasOwnedSelection;
    batchAuthItem.style.display = showAuthSection && !hasProtectedSelection ? '' : 'none';
    batchRevokeItem.style.display = showAuthSection ? '' : 'none';
    transferItem.style.display = showAuthSection && selectedIds.size === 1 && !hasProtectedSelection ? '' : 'none';

    // 带边界检查定位菜单 / Position the menu with bounds checking
    menu.style.display = 'block';
    const menuRect = menu.getBoundingClientRect();
    const x = Math.min(e.clientX, window.innerWidth - menuRect.width - 8);
    const y = Math.min(e.clientY, window.innerHeight - menuRect.height - 8);
    menu.style.left = x + 'px';
    menu.style.top = y + 'px';
  }

  function showEmptyContextMenu(e) {
    const menu = document.getElementById('empty-context-menu');
    menu.style.display = 'block';
    const menuRect = menu.getBoundingClientRect();
    const x = Math.min(e.clientX, window.innerWidth - menuRect.width - 8);
    const y = Math.min(e.clientY, window.innerHeight - menuRect.height - 8);
    menu.style.left = x + 'px';
    menu.style.top = y + 'px';
  }

  // 点击其它位置时隐藏所有右键菜单 / Hide all context menus on click elsewhere
  document.addEventListener('click', () => {
    document.getElementById('context-menu').style.display = 'none';
    document.getElementById('empty-context-menu').style.display = 'none';
  });

  document.addEventListener('contextmenu', (e) => {
    // 阻止浏览器默认右键菜单 / Prevent default browser context menu
    if (e.target.closest('#tree-container') || e.target.closest('#sidebar')) {
      e.preventDefault();
      // 在树容器空白处右键 / If right-clicking on empty space within tree container
      if (!e.target.closest('.tree-item-content')) {
        document.getElementById('context-menu').style.display = 'none';
        showEmptyContextMenu(e);
      }
    }
  });

  // ─── 增删改操作 / CRUD Operations ───

  async function addNode(parentId, type) {
    const label = type === 'document' ? I18n.t('tree.docLabel') : I18n.t('tree.articleLabel');
    const title = prompt(I18n.t('tree.promptNewTitle', { label }));
    if (!title || !title.trim()) return;

    try {
      const res = await fetch('/api/nodes', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ parent_id: parentId, title: title.trim(), type }),
      });
      if (!res.ok) {
        const data = await res.json();
        showToast(data.error || I18n.t('tree.createFailed'), 'error');
        return;
      }
      const newNode = await res.json();
      pendingSelectId = newNode.id;
      await loadTree();
      showToast(I18n.t('tree.createSuccess', { label }), 'success');
    } catch (e) {
      showToast(I18n.t('tree.createNodeFailed'), 'error');
    }
  }

  async function deleteNode(id) {
    if (!confirm(I18n.t('tree.confirmDelete'))) return;

    try {
      const res = await fetch(`/api/nodes/${id}`, { method: 'DELETE' });
      if (!res.ok) {
        const data = await res.json();
        showToast(data.error || I18n.t('tree.deleteFailed'), 'error');
        return;
      }
      if (activeId === id) {
        activeId = null;
        if (typeof WikiEditor !== 'undefined') WikiEditor.showPlaceholder();
      }
      selectedIds.delete(id);
      await loadTree();
      showToast(I18n.t('tree.deleted'), 'success');
    } catch (e) {
      showToast(I18n.t('tree.deleteNodeFailed'), 'error');
    }
  }

  // ─── 批量导入辅助 / Batch Import Helpers ───

  // 批量上传多个文件，返回 { success, failed, firstError } 计数
  // Upload files one by one, returning { success, failed, firstError } counts
  async function batchUploadFiles(files, apiUrl) {
    let success = 0;
    let failed = 0;
    let lastSuccessId = null;
    let firstError = null;

    for (let i = 0; i < files.length; i++) {
      const formData = new FormData();
      formData.append('file', files[i]);

      try {
        const res = await fetch(apiUrl, { method: 'POST', body: formData });
        if (res.ok) {
          const data = await res.json();
          lastSuccessId = data.id;
          success++;
        } else {
          failed++;
          try {
            const data = await res.json();
            if (!firstError && data.error) firstError = data.error;
          } catch (_) {}
          console.warn(`导入文件 "${files[i].name}" 失败`);
        }
      } catch (e) {
        failed++;
        console.warn(`导入文件 "${files[i].name}" 异常:`, e);
      }
    }

    return { success, failed, lastSuccessId, firstError };
  }

  // 显示批量导入结果
  // Report the batch import result
  function showBatchResult(result, typeLabel) {
    if (result.success > 0 && result.failed === 0) {
      showToast(I18n.t('tree.importSuccess', { count: result.success, label: typeLabel }), 'success');
    } else if (result.success > 0 && result.failed > 0) {
      const summary = I18n.t('tree.importPartial', { success: result.success, failed: result.failed });
      showToast(result.firstError ? `${summary}: ${result.firstError}` : summary, 'error');
    } else if (result.firstError) {
      showToast(result.firstError, 'error');
    } else {
      showToast(I18n.t('tree.importFailed', { label: typeLabel }), 'error');
    }
  }

  function importMarkdown(parentId) {
    const input = document.createElement('input');
    input.type = 'file';
    input.accept = '.md,.txt,.markdown,.py,.js,.html,.css,.json,.xml,.yaml,.yml,.toml,.ini,.cfg,.conf,.log,.csv,.tsv,.sql,.sh,.bat,.rst,.tex';
    input.multiple = true;
    input.onchange = async () => {
      const files = [...input.files];
      if (files.length === 0) return;

      const result = await batchUploadFiles(files, `/api/nodes/${parentId}/import`);
      if (result.lastSuccessId) pendingSelectId = result.lastSuccessId;
      await loadTree();
      showBatchResult(result, 'Markdown');
    };
    input.click();
  }

  function importWord(parentId) {
    const input = document.createElement('input');
    input.type = 'file';
    input.accept = '.docx,.doc';
    input.multiple = true;
    input.onchange = async () => {
      const files = [...input.files];
      if (files.length === 0) return;

      const result = await batchUploadFiles(files, `/api/nodes/${parentId}/import-word`);
      if (result.lastSuccessId) pendingSelectId = result.lastSuccessId;
      await loadTree();
      showBatchResult(result, 'Word');
    };
    input.click();
  }

  function importExcel(parentId) {
    const input = document.createElement('input');
    input.type = 'file';
    input.accept = '.xlsx,.xls';
    input.multiple = true;
    input.onchange = async () => {
      const files = [...input.files];
      if (files.length === 0) return;

      const result = await batchUploadFiles(files, `/api/nodes/${parentId}/import-excel`);
      if (result.lastSuccessId) pendingSelectId = result.lastSuccessId;
      await loadTree();
      showBatchResult(result, 'Excel');
    };
    input.click();
  }

  function renameNodeById(id) {
    const node = allNodes.find(n => n.id === id);
    if (!node) return;
    const dialog = document.getElementById('rename-dialog');
    const input = document.getElementById('rename-input');
    input.value = node.title;
    dialog.style.display = 'flex';
    dialog.dataset.nodeId = id;
    input.focus();
    input.select();
  }

  async function renameNode(id, newTitle) {
    try {
      const res = await fetch(`/api/nodes/${id}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ title: newTitle }),
      });
      if (!res.ok) {
        const data = await res.json();
        showToast(data.error || I18n.t('tree.renameFailed'), 'error');
        return;
      }
      await loadTree();
      showToast(I18n.t('tree.renameSuccess'), 'success');
    } catch (e) {
      showToast(I18n.t('tree.renameFailed'), 'error');
    }
  }

  // ─── 文档保护：开启后 API（只读对接）无法读取该节点及其子树 ───
  // ─── Document protection: when on, the API cannot read this node or its subtree ───

  async function toggleApiProtect(id) {
    const node = allNodes.find(n => n.id === id);
    if (!node) return;
    const next = !node.api_hidden;
    try {
      const res = await fetch(`/api/nodes/${id}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ api_hidden: next }),
      });
      if (!res.ok) {
        const data = await res.json();
        showToast(data.error || I18n.t('tree.apiProtectEnabled'), 'error');
        return;
      }
      await loadTree();
      showToast(I18n.t(next ? 'tree.apiProtectEnabled' : 'tree.apiProtectDisabled'), 'success');
    } catch (e) {
      showToast(I18n.t(next ? 'tree.apiProtectEnabled' : 'tree.apiProtectDisabled'), 'error');
    }
  }

  // ─── 右键菜单动作分发 / Context Menu Action Dispatcher ───

  function handleContextAction(action) {
    const id = contextNodeId;
    document.getElementById('context-menu').style.display = 'none';

    switch (action) {
      case 'add-child':
        addNode(id, 'article');
        break;
      case 'import':
        importMarkdown(id);
        break;
      case 'import-word':
        importWord(id);
        break;
      case 'import-excel':
        importExcel(id);
        break;
      case 'rename':
        renameNodeById(id);
        break;
      case 'api-protect':
        toggleApiProtect(id);
        break;
      case 'delete':
        deleteNode(id);
        break;
      case 'batch-authorize':
        if (typeof App !== 'undefined' && App.openBatchAuthDialog) {
          App.openBatchAuthDialog('grant');
        }
        break;
      case 'batch-revoke':
        if (typeof App !== 'undefined' && App.openBatchAuthDialog) {
          App.openBatchAuthDialog('revoke');
        }
        break;
      case 'transfer':
        if (typeof App !== 'undefined' && App.openTransferDialog) {
          App.openTransferDialog();
        }
        break;
    }
  }

  function handleEmptyContextAction(action) {
    document.getElementById('empty-context-menu').style.display = 'none';
    switch (action) {
      case 'add-root':
        addNode(null, 'document');
        break;
    }
  }

  // 绑定右键菜单动作 / Bind context menu actions
  document.querySelectorAll('#context-menu .context-menu-item').forEach(item => {
    item.addEventListener('click', (e) => {
      e.stopPropagation();
      const action = item.dataset.action;
      if (action) handleContextAction(action);
    });
  });

  document.querySelectorAll('#empty-context-menu .context-menu-item').forEach(item => {
    item.addEventListener('click', (e) => {
      e.stopPropagation();
      const action = item.dataset.action;
      if (action) handleEmptyContextAction(action);
    });
  });

  // ─── 供鉴权模块调用的公共辅助 / Public helpers for auth integration ───

  function setCurrentUserId(id) {
    currentUserId = id;
  }

  function resetCurrentUserId() {
    currentUserId = null;
  }

  // ─── 加载 / Load ───

  async function loadTree() {
    try {
      const data = await fetchTree();
      allNodes = data;
      treeData = buildTree(data, null);

      // 若尚未设置则获取当前用户 ID / Get current user ID if not already set
      if (!currentUserId) {
        try {
          const userRes = await fetch('/api/auth/me');
          if (userRes.ok) {
            const user = await userRes.json();
            currentUserId = user.id;
          }
        } catch (_) {}
      }

      renderTree();
    } catch (e) {
      TREE_CONTAINER.innerHTML = '<div class="tree-placeholder">' + I18n.t('sidebar.loadFailed') + '</div>';
    }
  }

  // ─── 搜索输入 / Search Input ───

  let searchTimer = null;
  SEARCH_INPUT.addEventListener('input', () => {
    clearTimeout(searchTimer);
    searchTimer = setTimeout(() => {
      searchKeyword = SEARCH_INPUT.value.trim();
      renderTree();
    }, 300);
  });

  // 清空关键词搜索（供语义搜索跳转/模式切换时恢复完整树）
  // Clear the keyword search so the full tree returns when leaving semantic mode
  function clearSearch() {
    clearTimeout(searchTimer);
    searchKeyword = '';
    if (SEARCH_INPUT.value) SEARCH_INPUT.value = '';
    renderTree();
  }

  // 语言切换后重渲染：空态、无匹配、锁定提示等文案随之更新
  // Re-render on language change: empty state, no-match and lock hints follow
  I18n.onChange(() => renderTree());

  return {
    loadTree,
    selectNode,
    clearSearch,
    getSelectedIds: () => [...selectedIds],
    getActiveId: () => activeId,
    countDescendants,
    renameNode,
    setCurrentUserId,
    resetCurrentUserId,
  };
})();
