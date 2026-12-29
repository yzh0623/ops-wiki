/* Ops Wiki — 主应用控制器 / Main application controller */

const App = (() => {
  function init() {
    bindKeyboard();
    bindDialogs();
  }

  function bindKeyboard() {
    document.addEventListener('keydown', (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key === 's') {
        e.preventDefault();
        saveCurrentNode();
      }
    });
  }

  // 保存逻辑已统一收敛到编辑器模块（含手动 Ctrl+S 与后台自动保存）
  // Saving lives entirely in the editor module (manual Ctrl+S and autosave)
  function saveCurrentNode() {
    if (typeof WikiEditor !== 'undefined') WikiEditor.saveCurrentNode(false);
  }

  function getCurrentUserId() {
    return typeof Auth !== 'undefined' ? (Auth.getUser()?.id || null) : null;
  }

  // ─── 批量授权弹窗 / Batch Auth Dialog ───

  async function openBatchAuthDialog(mode) {
    const selectedIds = typeof Tree !== 'undefined' && Tree.getSelectedIds ? Tree.getSelectedIds() : [];
    if (selectedIds.length === 0) {
      showToast(I18n.t('admin.pleaseSelectArticle'), 'error');
      return;
    }

    const res = await fetch('/api/users');
    if (!res.ok) { showToast(I18n.t('admin.loadUsersFailed'), 'error'); return; }
    const data = await res.json();
    const currentUserId = getCurrentUserId();
    const activeUsers = (data.users || []).filter(u => u.is_active !== false && u.id !== currentUserId);

    const dialog = document.getElementById('batch-dialog');
    const userList = document.getElementById('batch-user-list');
    dialog.querySelector('.batch-dialog-title').textContent =
        mode === 'grant' ? I18n.t('admin.grant') : I18n.t('admin.revoke');

    const recursiveLabel = document.getElementById('batch-recursive-label');
    let totalDesc = 0;
    for (const id of selectedIds) {
      if (typeof Tree !== 'undefined' && Tree.countDescendants) {
        totalDesc += Tree.countDescendants(id);
      }
    }
    const total = selectedIds.length + totalDesc;
    if (totalDesc > 0) {
      dialog.querySelector('.batch-dialog-title').textContent +=
        I18n.t('admin.nodeSummary', { total, desc: totalDesc });
    }
    if (recursiveLabel) {
      recursiveLabel.style.display = totalDesc > 0 ? '' : 'none';
    }

    let html = '';
    for (const u of activeUsers) {
      html += `<label class="user-checkbox"><input type="checkbox" value="${u.id}" /> ${escapeHtml(u.nickname || u.email)}</label>`;
    }
    userList.innerHTML = html || '<p style="padding:12px;color:#94a3b8;font-size:13px">' + I18n.t('admin.noOtherUsers') + '</p>';

    dialog.style.display = 'flex';
    dialog.dataset.mode = mode;
    dialog.dataset.nodeIds = selectedIds.join(',');
  }

  // ─── 转让弹窗 / Transfer Dialog ───

  async function openTransferDialog() {
    const selectedIds = typeof Tree !== 'undefined' && Tree.getSelectedIds ? Tree.getSelectedIds() : [];
    if (selectedIds.length !== 1) {
      showToast(I18n.t('admin.onlyOneNode'), 'error');
      return;
    }

    const res = await fetch('/api/users');
    if (!res.ok) { showToast(I18n.t('admin.loadUsersFailed'), 'error'); return; }
    const data = await res.json();
    const currentUserId = getCurrentUserId();
    const activeUsers = (data.users || []).filter(u => u.is_active !== false && u.id !== currentUserId);

    const dialog = document.getElementById('transfer-dialog');
    const select = document.getElementById('transfer-user-select');
    select.innerHTML = '<option value="">' + I18n.t('admin.selectUserOption') + '</option>';
    for (const u of activeUsers) {
      select.innerHTML += `<option value="${u.id}">${escapeHtml(u.nickname || u.email)}</option>`;
    }

    let totalDesc = 0;
    if (typeof Tree !== 'undefined' && Tree.countDescendants) {
      totalDesc = Tree.countDescendants(selectedIds[0]);
    }
    dialog.querySelector('.modal-header h3').textContent =
      totalDesc > 0 ? I18n.t('admin.transferWithChildren', { desc: totalDesc }) : I18n.t('admin.transferTitle');

    const recursiveLabel = document.getElementById('transfer-recursive-label');
    if (recursiveLabel) {
      recursiveLabel.style.display = totalDesc > 0 ? '' : 'none';
    }

    dialog.style.display = 'flex';
    dialog.dataset.nodeId = selectedIds[0];
  }

  // ─── 弹窗保存处理 / Dialog Save Handlers ───

  async function handleBatchSave() {
    const dialog = document.getElementById('batch-dialog');
    const nodeIds = (dialog.dataset.nodeIds || '').split(',').map(Number);
    const selectedUsers = [...document.querySelectorAll('#batch-user-list input:checked')].map(el => parseInt(el.value));
    const mode = dialog.dataset.mode;
    const recursive = document.getElementById('batch-recursive')?.checked || false;

    if (selectedUsers.length === 0) { showToast(I18n.t('admin.pleaseSelectUsers'), 'error'); return; }

    const res = await fetch('/api/nodes/batch-authorize', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ node_ids: nodeIds, user_ids: selectedUsers, is_active: mode === 'grant', recursive }),
    });
    if (res.ok) {
      showToast(mode === 'grant' ? I18n.t('admin.granted') : I18n.t('admin.revoked'), 'success');
      dialog.style.display = 'none';
      // 刷新当前节点以更新分享栏 / Refresh current node to update share bar
      const activeId = typeof Tree !== 'undefined' ? Tree.getActiveId() : null;
      if (activeId) {
        try {
          const nodeRes = await fetch(`/api/nodes/${activeId}`);
          if (nodeRes.ok) {
            const node = await nodeRes.json();
            if (typeof WikiEditor !== 'undefined') {
              WikiEditor.loadContent(activeId, node.content || "", node.grantees || [], node.is_owner, node.locked, node.unlocked, node.title, node.read_position);
            }
          }
        } catch (_) {}
      }
    } else {
      const d = await res.json();
      showToast(d.error || I18n.t('admin.operationFailed'), 'error');
    }
  }

  async function handleTransferConfirm() {
    const dialog = document.getElementById('transfer-dialog');
    const nodeId = parseInt(dialog.dataset.nodeId);
    const newOwnerId = parseInt(document.getElementById('transfer-user-select').value);
    const recursive = document.getElementById('transfer-recursive')?.checked || false;

    if (!newOwnerId) { showToast(I18n.t('admin.pleaseSelectTarget'), 'error'); return; }

    const totalDescendant = typeof Tree !== 'undefined' && Tree.countDescendants ? Tree.countDescendants(nodeId) : 0;
    const totalNodes = recursive ? (1 + totalDescendant) : 1;
    const confirmMsg = recursive
      ? I18n.t('admin.confirmTransferChildren', { total: totalDescendant, count: totalNodes })
      : I18n.t('admin.confirmTransfer');
    if (!confirm(confirmMsg)) return;

    const res = await fetch(`/api/nodes/${nodeId}/transfer`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ new_owner_id: newOwnerId, recursive }),
    });
    if (res.ok) {
      showToast(I18n.t('admin.transferSuccess'), 'success');
      dialog.style.display = 'none';
      if (typeof Tree !== 'undefined' && Tree.loadTree) Tree.loadTree();
      // 刷新当前编辑器 — 当前用户已不再是所有者 / Refresh current editor — no longer owner
      const activeId = typeof Tree !== 'undefined' ? Tree.getActiveId() : null;
      if (activeId) {
        try {
          const nodeRes = await fetch(`/api/nodes/${activeId}`);
          if (nodeRes.ok) {
            const node = await nodeRes.json();
            if (typeof WikiEditor !== 'undefined') {
              WikiEditor.loadContent(activeId, node.content || "", node.grantees || [], node.is_owner, node.locked, node.unlocked, node.title, node.read_position);
            }
          }
        } catch (_) {}
      }
    } else {
      const d = await res.json();
      showToast(d.error || I18n.t('admin.transferFailed'), 'error');
    }
  }

  async function handleRenameConfirm() {
    const dialog = document.getElementById('rename-dialog');
    const nodeId = parseInt(dialog.dataset.nodeId);
    const newTitle = document.getElementById('rename-input').value.trim();
    if (!newTitle) { showToast(I18n.t('admin.titleRequired'), 'error'); return; }
    if (typeof Tree !== 'undefined' && Tree.renameNode) {
      await Tree.renameNode(nodeId, newTitle);
    }
    dialog.style.display = 'none';
  }

  function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
  }

  // 绑定弹窗事件 / Bind dialog event handlers
  function bindDialogs() {
    // CSP 不允许内联 onclick：统一用 data-close 关闭对话框
    // CSP forbids inline onclick: close dialogs through data-close
    document.querySelectorAll('[data-close]').forEach(btn => {
      btn.addEventListener('click', () => {
        const target = document.getElementById(btn.dataset.close);
        if (target) target.style.display = 'none';
      });
    });

    const batchSaveBtn = document.getElementById('btn-batch-save');
    if (batchSaveBtn) {
      batchSaveBtn.addEventListener('click', handleBatchSave);
    }

    const transferConfirmBtn = document.getElementById('btn-transfer-confirm');
    if (transferConfirmBtn) {
      transferConfirmBtn.addEventListener('click', handleTransferConfirm);
    }

    const renameConfirmBtn = document.getElementById('btn-rename-confirm');
    if (renameConfirmBtn) {
      renameConfirmBtn.addEventListener('click', handleRenameConfirm);
    }

    // 点击遮罩关闭弹窗 / Close dialogs on overlay click
    ['batch-dialog', 'transfer-dialog', 'rename-dialog'].forEach(id => {
      const el = document.getElementById(id);
      if (el) {
        el.addEventListener('click', (e) => {
          if (e.target === el) el.style.display = 'none';
        });
      }
    });
  }

  // 页面卸载时提示未保存改动 / Ensure unsaved changes warning on page unload
  window.addEventListener('beforeunload', (e) => {
    if (typeof WikiEditor !== 'undefined' && WikiEditor.isUnsaved()) {
      e.preventDefault();
      e.returnValue = '';
    }
  });

  // DOM 就绪后初始化 / Initialize when DOM is ready
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }

  return { saveCurrentNode, openBatchAuthDialog, openTransferDialog };
})();

/* Ops Wiki — 管理面板（用户管理）/ Admin panel (user management) */
const AdminPanel = (() => {
  const OVERLAY = document.getElementById('admin-overlay');
  const USER_LIST = document.getElementById('admin-user-list');
  const CLOSE_BTN = document.getElementById('btn-close-admin');
  const CREATE_BTN = document.getElementById('btn-admin-create');
  const EDIT_OVERLAY = document.getElementById('user-edit-overlay');

  // 最近一次列表数据，供“编辑”按钮按 id 取回完整用户信息
  // Latest list data, so the edit button can look users up by id
  let lastUsers = [];
  let editingUserId = null;

  CLOSE_BTN.addEventListener('click', () => {
    OVERLAY.style.display = 'none';
  });

  OVERLAY.addEventListener('click', (e) => {
    if (e.target === OVERLAY) OVERLAY.style.display = 'none';
  });

  CREATE_BTN.addEventListener('click', () => {
    OVERLAY.style.display = 'none';
    if (typeof Auth !== 'undefined' && Auth.openCreateUser) Auth.openCreateUser();
  });

  EDIT_OVERLAY.addEventListener('click', (e) => {
    if (e.target === EDIT_OVERLAY) EDIT_OVERLAY.style.display = 'none';
  });

  document.getElementById('btn-user-edit-save').addEventListener('click', saveUserEdit);

  async function open() {
    OVERLAY.style.display = 'flex';
    await loadUsers();
  }

  async function loadUsers() {
    try {
      const res = await fetch('/api/admin/users');
      if (!res.ok) {
        USER_LIST.innerHTML = '<p style="color:red;padding:16px">' + I18n.t('admin.loadFailed') + '</p>';
        return;
      }
      const data = await res.json();
      lastUsers = data.users || [];
      renderUsers(lastUsers);
    } catch (e) {
      USER_LIST.innerHTML = '<p style="color:red;padding:16px">' + I18n.t('admin.networkError') + '</p>';
    }
  }

  function renderUsers(users) {
    if (users.length === 0) {
      USER_LIST.innerHTML = '<p style="padding:16px;color:#94a3b8;font-size:13px">' + I18n.t('admin.noUsers') + '</p>';
      return;
    }

    const selfId = (typeof Auth !== 'undefined' && Auth.getUser && Auth.getUser())
      ? Auth.getUser().id : null;

    let html = '<table><thead><tr>';
    html += '<th>' + I18n.t('admin.thUser') + '</th><th>' + I18n.t('admin.thRole') + '</th><th>' +
        I18n.t('admin.thStatus') + '</th><th>' + I18n.t('admin.thRegistered') + '</th><th>' +
        I18n.t('admin.thLastLogin') + '</th><th>' + I18n.t('admin.thActions') + '</th>';
    html += '</tr></thead><tbody>';

    for (const u of users) {
      const statusClass = u.is_active ? 'status-active' : 'status-pending';
      const status = u.is_active ? I18n.t('admin.active') : I18n.t('admin.pending');
      const roleClass = u.is_admin ? 'role-admin' : 'role-user';
      const role = u.is_admin ? I18n.t('admin.roleAdmin') : I18n.t('admin.roleUser');
      const created = u.created_at ? new Date(u.created_at).toLocaleString(I18n.locale()) : '-';
      const lastLogin = u.last_login_at
        ? new Date(u.last_login_at).toLocaleString(I18n.locale())
        : `<span class="dim-text">${I18n.t('admin.neverLoggedIn')}</span>`;
      // 初始密码未修改的账号给出醒目徽标
      // Highlight accounts still on the initial password
      const defaultPwdBadge = u.must_change_password
        ? ` <span class="badge badge-warn">${I18n.t('admin.badgeDefaultPwd')}</span>` : '';
      const isSelf = selfId !== null && u.id === selfId;

      // 用户列合并“邮箱 + 昵称”，避免 8 列挤压
      // Merge email and nickname into one cell to avoid an 8-column squeeze
      html += `<tr>
        <td>
          <div class="user-cell-email">${escapeHtmlAdmin(u.email || I18n.t('profile.emailEmpty'))}</div>
          <div class="user-cell-name">${escapeHtmlAdmin(u.nickname || '-')} · #${u.id}</div>
        </td>
        <td><span class="${roleClass}">${role}</span></td>
        <td><span class="${statusClass}">${status}</span>${defaultPwdBadge}</td>
        <td>${created}</td>
        <td>${lastLogin}</td>
        <td>
          <button class="btn-edit" data-id="${u.id}">${I18n.t('admin.edit')}</button>
          ${!isSelf && u.is_active ? `<button class="btn-reset-pwd" data-id="${u.id}">${I18n.t('admin.resetPwd')}</button>` : ''}
          ${!u.is_active ? `<button class="btn-approve" data-id="${u.id}">${I18n.t('admin.approve')}</button>` : ''}
          ${u.is_active && !isSelf ? `<button class="btn-deactivate" data-id="${u.id}">${I18n.t('admin.deactivate')}</button>` : ''}
        </td>
      </tr>`;
    }

    html += '</tbody></table>';
    USER_LIST.innerHTML = html;

    USER_LIST.querySelectorAll('.btn-edit').forEach(btn => {
      btn.addEventListener('click', () => openEdit(parseInt(btn.dataset.id)));
    });
    USER_LIST.querySelectorAll('.btn-reset-pwd').forEach(btn => {
      btn.addEventListener('click', () => resetPassword(parseInt(btn.dataset.id)));
    });
    USER_LIST.querySelectorAll('.btn-approve').forEach(btn => {
      btn.addEventListener('click', () => approveUser(parseInt(btn.dataset.id)));
    });
    USER_LIST.querySelectorAll('.btn-deactivate').forEach(btn => {
      btn.addEventListener('click', () => deactivateUser(parseInt(btn.dataset.id)));
    });
  }

  // ─── 编辑用户（邮箱可换绑不可解绑；昵称可改） ───
  // ─── Edit a user (email can be replaced, never cleared; nickname editable) ───

  function openEdit(userId) {
    const user = lastUsers.find(u => u.id === userId);
    if (!user) return;
    editingUserId = userId;
    document.getElementById('user-edit-email').value = user.email || '';
    document.getElementById('user-edit-nickname').value = user.nickname || '';
    document.getElementById('user-edit-email-hint').textContent = user.email
      ? I18n.t('admin.emailBoundHint')
      : I18n.t('admin.setEmailHint');
    // 管理员角色指派：勾选/取消即可移交或收回（不能取消自己）
    // Admin role handover: tick or untick to grant or revoke (never for yourself)
    const adminBox = document.getElementById('user-edit-admin');
    const selfAdmin = typeof Auth !== 'undefined' && Auth.getUser && Auth.getUser()
      && Auth.getUser().id === userId;
    adminBox.checked = !!user.is_admin;
    adminBox.disabled = !!(selfAdmin && user.is_admin);
    const selfHint = document.getElementById('user-edit-self-admin-hint');
    if (selfHint) selfHint.style.display = (selfAdmin && user.is_admin) ? '' : 'none';
    document.getElementById('user-edit-error').textContent = '';
    EDIT_OVERLAY.style.display = 'flex';
  }

  async function saveUserEdit() {
    if (editingUserId === null) return;
    const email = document.getElementById('user-edit-email').value;
    const nickname = document.getElementById('user-edit-nickname').value;
    const isAdmin = document.getElementById('user-edit-admin').checked;
    const errorEl = document.getElementById('user-edit-error');
    errorEl.textContent = '';
    try {
      const res = await fetch(`/api/admin/users/${editingUserId}`, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email, nickname, is_admin: isAdmin }),
      });
      const data = await res.json();
      if (res.ok) {
        EDIT_OVERLAY.style.display = 'none';
        editingUserId = null;
        showToast(data.message || I18n.t('editor.saved'), 'success');
        await loadUsers();
      } else {
        errorEl.textContent = data.error || I18n.t('admin.operationFailed');
      }
    } catch (e) {
      errorEl.textContent = I18n.t('admin.networkError');
    }
  }

  // ─── 重置密码为初始密码，用户下次登录强制修改 ───
  // ─── Reset to the initial password; a change is forced at next login ───

  async function resetPassword(userId) {
    const user = lastUsers.find(u => u.id === userId);
    const label = user ? (user.email || I18n.t('profile.emailEmpty')) : `#${userId}`;
    if (!window.confirm(I18n.t('admin.resetConfirm', { email: label }))) return;
    try {
      const res = await fetch(`/api/admin/users/${userId}/reset-password`, { method: 'POST' });
      const data = await res.json();
      if (res.ok) {
        showToast(data.message || I18n.t('admin.userActivated'), 'success');
        await loadUsers();
      } else {
        showToast(data.error || I18n.t('admin.operationFailed'), 'error');
      }
    } catch (e) {
      showToast(I18n.t('admin.operationFailed'), 'error');
    }
  }

  async function approveUser(id) {
    try {
      const res = await fetch(`/api/admin/users/${id}/approve`, { method: 'POST' });
      if (res.ok) {
        showToast(I18n.t('admin.userActivated'), 'success');
        await loadUsers();
      } else {
        const data = await res.json();
        showToast(data.error || I18n.t('admin.operationFailed'), 'error');
      }
    } catch (e) {
      showToast(I18n.t('admin.operationFailed'), 'error');
    }
  }

  async function deactivateUser(id) {
    try {
      const res = await fetch(`/api/admin/users/${id}/deactivate`, { method: 'POST' });
      if (res.ok) {
        showToast(I18n.t('admin.userDeactivated'), 'success');
        await loadUsers();
      } else {
        const data = await res.json();
        showToast(data.error || I18n.t('admin.operationFailed'), 'error');
      }
    } catch (e) {
      showToast(I18n.t('admin.operationFailed'), 'error');
    }
  }

  function escapeHtmlAdmin(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
  }

  // 语言切换后：管理面板若开着，重渲染列表（表头/角色/状态/时间格式跟着变）
  // Re-render the admin list on language change so headers, roles and dates follow
  I18n.onChange(() => {
    if (OVERLAY.style.display !== 'none') loadUsers();
  });

  return { open, reload: loadUsers };
})();
