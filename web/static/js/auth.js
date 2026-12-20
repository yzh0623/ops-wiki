const Auth = (() => {
  let currentUser = null;
  let registrationEnabled = false;
  let totpRequired = true;
  // 空库引导信息（仅当管理员从未登录且仍为初始密码时由后端返回）
  // Bootstrap info (returned only while the admin has never logged in and
  // still uses the initial password)
  let bootstrap = null;
  // 注册弹窗复用模式：'public' 公开注册（默认关闭）| 'admin-create' 管理员新建用户
  // Register modal mode: public registration (off by default) or admin creating a user
  let registerMode = 'public';
  // 刚登录时输入的密码，用于自动填充“强制改密”的当前密码框；改密成功后立即清除
  // The password typed at login, used to prefill the forced-change dialog; cleared after success
  let pendingLoginPassword = '';

  async function loadConfig() {
    try {
      const res = await fetch('/api/auth/config');
      if (!res.ok) throw new Error('config failed');
      const data = await res.json();
      registrationEnabled = !!data.registration_enabled;
      totpRequired = !!data.totp_required;
      bootstrap = data.bootstrap || null;
    } catch (_) {
      // 配置读取失败时保守处理：显示 TOTP，隐藏注册入口，不显示引导提示
      // Fail safe: show TOTP, hide registration and the bootstrap hint
      registrationEnabled = false;
      totpRequired = true;
      bootstrap = null;
    }
    applyConfig();
  }

  function applyConfig() {
    const totpField = document.getElementById('login-totp-field');
    if (totpField) totpField.style.display = totpRequired ? '' : 'none';
    const registerSwitch = document.getElementById('register-switch');
    if (registerSwitch) registerSwitch.style.display = registrationEnabled ? '' : 'none';
    if (!registrationEnabled) {
      const registerModal = document.getElementById('register-modal');
      if (registerModal) registerModal.style.display = 'none';
    }
  }

  // ─── 引导管理员提示 / Bootstrap admin dialog ───

  function showBootstrapIfPending() {
    if (!bootstrap || !bootstrap.show) return;
    const overlay = document.getElementById('bootstrap-overlay');
    if (!overlay) return;
    document.getElementById('bootstrap-user').textContent = bootstrap.username || 'admin';
    document.getElementById('bootstrap-pass').textContent = bootstrap.password || '';
    overlay.style.display = 'flex';
  }

  // ─── 注册弹窗：公开注册 / 管理员新建用户 复用同一弹窗 ───
  // ─── Register modal reused for public sign-up and admin-created users ───

  function openRegisterModal(mode) {
    registerMode = mode;
    document.getElementById('auth-overlay').style.display = 'flex';
    document.getElementById('login-modal').style.display = 'none';
    document.getElementById('register-modal').style.display = 'block';
    document.getElementById('login-error').textContent = '';
    document.getElementById('register-error').textContent = '';
    applyRegisterMode();
  }

  function applyRegisterMode() {
    const pwdField = document.getElementById('reg-password-field');
    const regPwd = document.getElementById('reg-password');
    const title = document.getElementById('register-title');
    const modal = document.getElementById('register-modal');
    // 样式层面切换：admin-mode 下隐藏“已有账号？”整行，用左上角 × 取消
    // Style-level switch: admin-mode hides the whole “already have an account”
    // row and relies on the top-left × to cancel
    if (modal) modal.classList.toggle('admin-mode', registerMode === 'admin-create');
    if (registerMode === 'admin-create') {
      if (pwdField) pwdField.style.display = 'none';
      if (regPwd) regPwd.required = false;
      if (title) title.textContent = I18n.t('admin.createUserTitle');
    } else {
      if (pwdField) pwdField.style.display = '';
      if (regPwd) regPwd.required = true;
      if (title) title.textContent = I18n.t('auth.registerTitle');
    }
  }

  function closeAuthOverlay() {
    registerMode = 'public';
    applyRegisterMode();
    document.getElementById('auth-overlay').style.display = 'none';
    document.getElementById('register-modal').style.display = 'none';
    document.getElementById('register-error').textContent = '';
  }

  // 管理员从“用户管理”进入新建用户：关闭管理面板，弹出复用的注册表单
  // Entry point from the admin panel: close it and reuse the register form
  function openCreateUser() {
    openRegisterModal('admin-create');
  }

  function cancelCreateUser() {
    closeAuthOverlay();
    if (typeof AdminPanel !== 'undefined' && AdminPanel.open) AdminPanel.open();
  }

  async function submitAdminCreate() {
    const email = document.getElementById('reg-email').value;
    const nickname = document.getElementById('reg-nickname').value;
    const errorEl = document.getElementById('register-error');
    errorEl.textContent = '';

    try {
      const res = await fetch('/api/admin/users', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email, nickname }),
      });
      const data = await res.json();
      if (res.ok) {
        errorEl.style.color = '#10b981';
        errorEl.textContent = I18n.t('admin.createUserSuccess');
        document.getElementById('reg-email').value = '';
        document.getElementById('reg-nickname').value = '';
        if (typeof AdminPanel !== 'undefined' && AdminPanel.reload) AdminPanel.reload();
        setTimeout(() => {
          closeAuthOverlay();
          if (typeof AdminPanel !== 'undefined' && AdminPanel.open) AdminPanel.open();
        }, 1800);
      } else {
        errorEl.style.color = '#ef4444';
        errorEl.textContent = data.error || I18n.t('admin.operationFailed');
      }
    } catch (err) {
      errorEl.textContent = I18n.t('auth.networkRetry');
    }
  }

  // ─── 强制改密 / Forced password change ───

  function openForceChange(prefillCurrent) {
    const overlay = document.getElementById('force-change-overlay');
    if (!overlay) return;
    document.getElementById('fc-current').value = prefillCurrent || '';
    document.getElementById('fc-new').value = '';
    document.getElementById('fc-confirm').value = '';
    document.getElementById('force-change-error').textContent = '';
    overlay.style.display = 'flex';
  }

  async function submitForceChange() {
    const currentPassword = document.getElementById('fc-current').value;
    const newPassword = document.getElementById('fc-new').value;
    const confirmPassword = document.getElementById('fc-confirm').value;
    const errorEl = document.getElementById('force-change-error');
    errorEl.textContent = '';
    if (!currentPassword || !newPassword) {
      errorEl.textContent = I18n.t('profile.fillAll');
      return;
    }
    if (newPassword !== confirmPassword) {
      errorEl.textContent = I18n.t('profile.passwordMismatch');
      return;
    }
    const ok = await changePasswordRequest(currentPassword, newPassword, errorEl);
    if (ok) {
      pendingLoginPassword = '';
      document.getElementById('force-change-overlay').style.display = 'none';
    }
  }

  async function changePasswordRequest(currentPassword, newPassword, errorEl) {
    try {
      const res = await fetch('/api/auth/change-password', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          current_password: currentPassword,
          new_password: newPassword,
        }),
      });
      const data = await res.json();
      if (res.ok) {
        if (currentUser) currentUser.must_change_password = false;
        showToast(data.message || I18n.t('editor.passwordUpdated'), 'success');
        return true;
      }
      if (errorEl) errorEl.textContent = data.error || I18n.t('admin.operationFailed');
      return false;
    } catch (err) {
      if (errorEl) errorEl.textContent = I18n.t('auth.networkRetry');
      return false;
    }
  }

  // ─── 个人资料 / Profile: nickname, password, API key ───

  function formatKeyMeta(data) {
    const parts = [];
    if (data.created_at) {
      parts.push(I18n.t('profile.createdAt', {
        time: new Date(data.created_at).toLocaleString(I18n.locale()),
      }));
    }
    if (data.last_used_at) {
      parts.push(I18n.t('profile.lastUsed', {
        time: new Date(data.last_used_at).toLocaleString(I18n.locale()),
      }));
    } else {
      parts.push(I18n.t('profile.never'));
    }
    return parts.join(' · ');
  }

  async function openProfile() {
    if (!currentUser) return;
    const overlay = document.getElementById('profile-overlay');
    document.getElementById('profile-email').textContent =
      currentUser.email || I18n.t('profile.emailEmpty');
    document.getElementById('profile-nickname').value = currentUser.nickname || '';
    ['pf-current', 'pf-new', 'pf-confirm'].forEach(id => {
      const el = document.getElementById(id);
      if (el) el.value = '';
    });
    document.getElementById('pwd-error').textContent = '';

    const hint = document.getElementById('apikey-hint');
    const info = document.getElementById('apikey-info');
    const plain = document.getElementById('apikey-plain');
    plain.style.display = 'none';
    info.style.display = 'none';
    hint.style.display = 'none';
    hint.textContent = '';

    // 所有账号（含管理员）都能查看/轮换自己的 Key；接口只会返回本人的 Key
    // Every account, admins included, can view and rotate its own key
    try {
      const res = await fetch('/api/auth/api-key');
      const data = await res.json();
      if (res.ok && data.has_key) {
        info.style.display = '';
        document.getElementById('apikey-prefix').textContent = data.key_prefix + '…';
        document.getElementById('apikey-meta').textContent = formatKeyMeta(data);
      } else if (res.ok) {
        hint.style.display = '';
        hint.textContent = I18n.t('profile.apiKeyNone');
      } else {
        hint.style.display = '';
        hint.textContent = data.error || I18n.t('admin.operationFailed');
      }
    } catch (err) {
      hint.style.display = '';
      hint.textContent = I18n.t('admin.networkError');
    }
    overlay.style.display = 'flex';
  }

  async function saveNickname() {
    const nickname = document.getElementById('profile-nickname').value;
    try {
      const res = await fetch('/api/auth/profile', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ nickname }),
      });
      const data = await res.json();
      if (res.ok) {
        currentUser = data;
        updateUI();
        showToast(data.message || I18n.t('editor.saved'), 'success');
      } else {
        showToast(data.error || I18n.t('admin.operationFailed'), 'error');
      }
    } catch (err) {
      showToast(I18n.t('admin.networkError'), 'error');
    }
  }

  async function saveProfilePassword() {
    const currentPassword = document.getElementById('pf-current').value;
    const newPassword = document.getElementById('pf-new').value;
    const confirmPassword = document.getElementById('pf-confirm').value;
    const errorEl = document.getElementById('pwd-error');
    errorEl.textContent = '';
    if (!currentPassword || !newPassword) {
      errorEl.textContent = I18n.t('profile.fillAll');
      return;
    }
    if (newPassword !== confirmPassword) {
      errorEl.textContent = I18n.t('profile.passwordMismatch');
      return;
    }
    const ok = await changePasswordRequest(currentPassword, newPassword, errorEl);
    if (ok) {
      ['pf-current', 'pf-new', 'pf-confirm'].forEach(id => {
        document.getElementById(id).value = '';
      });
    }
  }

  async function regenerateApiKey() {
    if (!window.confirm(I18n.t('profile.apiKeyRegenConfirm'))) return;
    try {
      const res = await fetch('/api/auth/api-key/regenerate', { method: 'POST' });
      const data = await res.json();
      if (res.ok) {
        document.getElementById('apikey-info').style.display = 'none';
        const plain = document.getElementById('apikey-plain');
        document.getElementById('apikey-plain-value').textContent = data.key;
        plain.style.display = '';
        showToast(I18n.t('profile.apiKeyRegenerated'), 'success');
      } else {
        showToast(data.error || I18n.t('admin.operationFailed'), 'error');
      }
    } catch (err) {
      showToast(I18n.t('admin.networkError'), 'error');
    }
  }

  async function copyApiKey() {
    const text = document.getElementById('apikey-plain-value').textContent;
    let copied = false;
    try {
      await navigator.clipboard.writeText(text);
      copied = true;
    } catch (_) {
      // 非安全上下文等场景回退到 execCommand
      // Fallback for contexts where the async clipboard API is unavailable
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.style.position = 'fixed';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      try { copied = document.execCommand('copy'); } catch (_) {}
      document.body.removeChild(ta);
    }
    showToast(copied ? I18n.t('profile.copied') : I18n.t('profile.copyFailed'), copied ? 'success' : 'error');
  }

  function init() {
    document.getElementById('show-register').addEventListener('click', (e) => {
      e.preventDefault();
      if (!registrationEnabled) return;
      openRegisterModal('public');
    });

    document.getElementById('show-login').addEventListener('click', (e) => {
      e.preventDefault();
      if (registerMode === 'admin-create') {
        cancelCreateUser();
        return;
      }
      document.getElementById('login-modal').style.display = 'block';
      document.getElementById('register-modal').style.display = 'none';
      document.getElementById('register-error').textContent = '';
    });

    document.getElementById('login-form').addEventListener('submit', async (e) => {
      e.preventDefault();
      const account = document.getElementById('login-email').value;
      const password = document.getElementById('login-password').value;
      const totp = document.getElementById('login-totp').value.trim();
      const errorEl = document.getElementById('login-error');
      errorEl.textContent = '';

      try {
        const res = await fetch('/api/auth/login', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ email: account, password, totp }),
        });
        const data = await res.json();
        if (res.ok) {
          currentUser = data;
          pendingLoginPassword = password;
          document.getElementById('login-password').value = '';
          document.getElementById('login-totp').value = '';
          document.getElementById('auth-overlay').style.display = 'none';
          updateUI();
          if (typeof Tree !== 'undefined' && Tree.setCurrentUserId) Tree.setCurrentUserId(data.id);
          if (typeof Tree !== 'undefined' && Tree.loadTree) Tree.loadTree();
          // 初始密码账号：登录后强制改密，改完才能继续使用
          // Initial-password accounts must set a new password before continuing
          if (data.must_change_password) openForceChange(password);
        } else {
          errorEl.textContent = data.error || I18n.t('auth.loginFailed');
        }
      } catch (err) {
        errorEl.textContent = I18n.t('auth.networkRetry');
      }
    });

    document.getElementById('register-form').addEventListener('submit', async (e) => {
      e.preventDefault();
      if (registerMode === 'admin-create') {
        await submitAdminCreate();
        return;
      }
      const email = document.getElementById('reg-email').value;
      const password = document.getElementById('reg-password').value;
      const nickname = document.getElementById('reg-nickname').value;
      const errorEl = document.getElementById('register-error');
      errorEl.textContent = '';

      try {
        const res = await fetch('/api/auth/register', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ email, password, nickname }),
        });
        const data = await res.json();
        if (res.ok) {
          errorEl.style.color = '#10b981';
          errorEl.textContent = I18n.t('auth.registerSuccess');
          document.getElementById('reg-email').value = '';
          document.getElementById('reg-password').value = '';
          document.getElementById('reg-nickname').value = '';
        } else {
          errorEl.style.color = '#ef4444';
          errorEl.textContent = data.error || I18n.t('auth.registerFailed');
        }
      } catch (err) {
        errorEl.textContent = I18n.t('auth.networkRetry');
      }
    });

    document.getElementById('force-change-form').addEventListener('submit', (e) => {
      e.preventDefault();
      submitForceChange();
    });

    document.getElementById('btn-logout').addEventListener('click', async () => {
      try {
        await fetch('/api/auth/logout', { method: 'POST' });
      } catch (_) {}
      currentUser = null;
      pendingLoginPassword = '';
      if (typeof Tree !== 'undefined' && Tree.resetCurrentUserId) {
        Tree.resetCurrentUserId();
      }
      ['force-change-overlay', 'profile-overlay', 'bootstrap-overlay'].forEach(id => {
        const el = document.getElementById(id);
        if (el) el.style.display = 'none';
      });
      document.getElementById('auth-overlay').style.display = 'flex';
      document.getElementById('login-modal').style.display = 'block';
      document.getElementById('register-modal').style.display = 'none';
      document.getElementById('login-error').textContent = '';
      document.getElementById('login-email').value = '';
      document.getElementById('login-password').value = '';
      document.getElementById('login-totp').value = '';
      updateUI();
      // 登出时清理界面状态 / Clear UI state on logout
      document.getElementById('tree-container').innerHTML = '<div class="tree-placeholder" data-i18n="sidebar.empty"></div>';
      I18n.apply(document.getElementById('tree-container'));
      if (typeof WikiEditor !== 'undefined' && WikiEditor.showPlaceholder) {
        WikiEditor.showPlaceholder();
      }
    });

    document.getElementById('btn-profile').addEventListener('click', openProfile);
    document.getElementById('btn-profile-save').addEventListener('click', saveNickname);
    document.getElementById('btn-pwd-save').addEventListener('click', saveProfilePassword);
    document.getElementById('btn-apikey-regen').addEventListener('click', regenerateApiKey);
    document.getElementById('btn-apikey-copy').addEventListener('click', copyApiKey);

    const registerClose = document.getElementById('register-close');
    if (registerClose) {
      registerClose.addEventListener('click', () => {
        if (registerMode === 'admin-create') {
          cancelCreateUser();
        } else {
          closeAuthOverlay();
        }
      });
    }

    initUserMenu();

    const bootstrapLogin = document.getElementById('btn-bootstrap-login');
    if (bootstrapLogin) {
      bootstrapLogin.addEventListener('click', () => {
        document.getElementById('bootstrap-overlay').style.display = 'none';
        const loginModal = document.getElementById('login-modal');
        loginModal.style.display = 'block';
        const input = document.getElementById('login-email');
        if (input) input.focus();
      });
    }
  }

  // ─── 账号下拉菜单 / Account dropdown ───

  const USER_MENU = document.getElementById('user-menu');
  const USER_MENU_TRIGGER = document.getElementById('btn-user-menu');
  const USER_MENU_POP = document.getElementById('user-menu-pop');

  function openUserMenu() {
    if (!USER_MENU_POP || !USER_MENU_TRIGGER) return;
    USER_MENU_POP.classList.add('is-open');
    USER_MENU_TRIGGER.setAttribute('aria-expanded', 'true');
  }

  function closeUserMenu() {
    if (!USER_MENU_POP || !USER_MENU_TRIGGER) return;
    USER_MENU_POP.classList.remove('is-open');
    USER_MENU_TRIGGER.setAttribute('aria-expanded', 'false');
  }

  function toggleUserMenu() {
    if (!USER_MENU_POP) return;
    if (USER_MENU_POP.classList.contains('is-open')) closeUserMenu();
    else openUserMenu();
  }

  function initUserMenu() {
    if (!USER_MENU_TRIGGER || !USER_MENU_POP) return;
    USER_MENU_TRIGGER.addEventListener('click', (e) => {
      e.stopPropagation();
      toggleUserMenu();
    });
    // 点菜单项后自动收起（菜单项的既有事件监听照常触发）
    // Close after choosing an item; the item handlers still run
    USER_MENU_POP.querySelectorAll('.menu-item').forEach((item) => {
      item.addEventListener('click', closeUserMenu);
    });
    document.addEventListener('click', (e) => {
      if (!e.target.closest('#user-menu')) closeUserMenu();
    });
    document.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') closeUserMenu();
    });
  }

  function updateUI() {
    const userInfo = document.getElementById('user-info');
    const avatar = document.getElementById('user-avatar');
    const btnLogout = document.getElementById('btn-logout');
    const btnAdmin = document.getElementById('btn-admin');
    const btnProfile = document.getElementById('btn-profile');
    const btnFixImages = document.getElementById('btn-fix-images');
    if (currentUser) {
      const label = currentUser.nickname || currentUser.email || '';
      userInfo.textContent = label;
      // 头像用昵称/邮箱首字（中文、英文都可用）
      // Avatar shows the first character of the nickname or email
      if (avatar) avatar.textContent = (label.trim().charAt(0) || '·').toUpperCase();
      if (USER_MENU) USER_MENU.style.display = '';
      btnLogout.style.display = '';
      btnProfile.style.display = '';
      btnAdmin.style.display = currentUser.is_admin ? '' : 'none';
      if (btnFixImages) btnFixImages.style.display = '';
    } else {
      userInfo.textContent = '';
      if (avatar) avatar.textContent = '';
      if (USER_MENU) USER_MENU.style.display = 'none';
      closeUserMenu();
      btnLogout.style.display = 'none';
      btnProfile.style.display = 'none';
      btnAdmin.style.display = 'none';
      if (btnFixImages) btnFixImages.style.display = 'none';
    }
  }

  async function checkSession() {
    try {
      const res = await fetch('/api/auth/me');
      if (res.ok) {
        currentUser = await res.json();
        document.getElementById('auth-overlay').style.display = 'none';
        updateUI();
        if (typeof Tree !== 'undefined' && Tree.setCurrentUserId) Tree.setCurrentUserId(currentUser.id);
        if (typeof Tree !== 'undefined' && Tree.loadTree) Tree.loadTree();
        // 会话恢复的初始密码账号同样必须先改密
        // Session-restored initial-password accounts must change it too
        if (currentUser.must_change_password) openForceChange('');
      } else {
        document.getElementById('auth-overlay').style.display = 'flex';
        document.getElementById('login-modal').style.display = 'block';
        document.getElementById('register-modal').style.display = 'none';
        showBootstrapIfPending();
      }
    } catch (_) {
      document.getElementById('auth-overlay').style.display = 'flex';
      document.getElementById('login-modal').style.display = 'block';
      document.getElementById('register-modal').style.display = 'none';
      showBootstrapIfPending();
    }
  }

  function getUser() { return currentUser; }

  // 语言切换后清掉残留报错：后端消息按请求语言生成，切换后必然与新语言不一致
  // Clear stale errors on language change: server messages are language-specific
  I18n.onChange(() => {
    document.getElementById('login-error').textContent = '';
    document.getElementById('register-error').textContent = '';
    // 管理员新建用户模式下，标题与取消链接是动态设置的，语言切换后重新应用
    // In admin-create mode the title and the cancel link are dynamic; reapply them
    if (registerMode === 'admin-create') applyRegisterMode();
  });

  document.addEventListener('DOMContentLoaded', () => {
    document.getElementById('btn-admin').addEventListener('click', () => {
      if (typeof AdminPanel !== 'undefined' && AdminPanel.open) {
        AdminPanel.open();
      }
    });
  });

  return { init, checkSession, loadConfig, getUser, updateUI, openCreateUser };
})();

document.addEventListener('DOMContentLoaded', async () => {
  Auth.init();
  // 顺序执行：先拿到 /config（引导信息），再判断会话，
  // 否则 /me 先返回会导致引导弹窗因配置未就绪而丢失
  // Sequential: load /config (bootstrap info) before checking the session,
  // otherwise a faster /me response swallows the bootstrap dialog
  await Auth.loadConfig();
  await Auth.checkSession();
});
