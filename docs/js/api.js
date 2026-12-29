/* Same-origin KODRIXA API client with cookie sessions and CSRF protection. */
window.KX = window.KX || {};
(function (K) {
  'use strict';
  let mode = 'checking';
  let detectPromise = null;
  let csrfToken = null;
  let currentUser = null;
  let sessionChecked = false;
  const listeners = [];
  function emit() { listeners.forEach((fn) => fn(mode)); }
  function onMode(fn) { listeners.push(fn); fn(mode); }
  async function detect() {
    if (detectPromise) return detectPromise;
    detectPromise = (async () => {
      try {
        const ctrl = new AbortController();
        const timeout = setTimeout(() => ctrl.abort(), 1800);
        let res;
        try {
          res = await fetch('api/health', { signal: ctrl.signal, headers: { Accept: 'application/json' } });
        } finally {
          clearTimeout(timeout);
        }
        if (!res.ok) throw new Error('no backend');
        const j = await res.json();
        mode = j && j.configured === true ? 'live' : 'demo';
      } catch (e) { mode = 'demo'; }
      emit();
      return mode;
    })();
    return detectPromise;
  }
  async function readJson(res) {
    let j = null;
    try { j = await res.json(); } catch (e) { /* non-JSON response */ }
    if (!res.ok) throw new Error((j && j.error) || ('Backend error ' + res.status));
    return j || {};
  }
  async function getSession(force) {
    if (sessionChecked && !force) return currentUser;
    try {
      const res = await fetch('api/auth/me', { headers: { Accept: 'application/json' }, credentials: 'same-origin' });
      const j = await readJson(res);
      currentUser = j.user || null;
      csrfToken = j.csrf || null;
    } catch (e) {
      currentUser = null;
      csrfToken = null;
    }
    sessionChecked = true;
    return currentUser;
  }
  async function ensureCsrf() {
    if (!csrfToken) {
      const csrfRes = await fetch('api/auth/csrf', {
        headers: { Accept: 'application/json' }, credentials: 'same-origin'
      });
      const csrfData = await readJson(csrfRes);
      csrfToken = csrfData.csrf || null;
    }
    if (!csrfToken) throw new Error('Security token unavailable. Refresh the page and try again.');
  }
  async function postAccount(path, payload) {
    await ensureCsrf();
    const res = await fetch('api/auth/' + path, {
      method: 'POST',
      credentials: 'same-origin',
      headers: {
        'Content-Type': 'application/json',
        Accept: 'application/json',
        'X-CSRF-Token': csrfToken
      },
      body: JSON.stringify(payload || {})
    });
    return readJson(res);
  }
  async function auth(action, payload) {
    if (action === 'logout') await getSession();
    const j = await postAccount(action, payload);
    if (action === 'logout' || action === 'password/reset/confirm') {
      currentUser = null;
      csrfToken = null;
      sessionChecked = false;
    } else if (j.mfa_required) {
      currentUser = null;
      // The pre-authentication CSRF token remains valid for the short MFA challenge.
      sessionChecked = true;
    } else {
      currentUser = j.user || currentUser;
      csrfToken = j.csrf || csrfToken;
      sessionChecked = true;
    }
    return j;
  }
  async function accountAction(action, payload) {
    const j = await postAccount(action, payload);
    if (j.user) currentUser = j.user;
    if (action === 'mfa/enable' && currentUser) {
      currentUser = Object.assign({}, currentUser, { mfa_enabled: true });
    }
    if (action === 'password/reset/confirm') {
      currentUser = null;
      csrfToken = null;
      sessionChecked = false;
    }
    return j;
  }
  async function call(op, payload) {
    await getSession();
    if (!currentUser || !csrfToken) throw new Error('Please sign in to use KODRIXA AI tools.');
    const res = await fetch('api/' + op, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', Accept: 'application/json', 'X-CSRF-Token': csrfToken },
      body: JSON.stringify(payload)
    });
    return readJson(res);
  }
  async function workspaceRequest(path, options) {
    await getSession();
    if (!currentUser || !csrfToken) throw new Error('Sign in to save and sync your projects.');
    const config = Object.assign({ credentials: 'same-origin', headers: { Accept: 'application/json' } }, options || {});
    config.headers = Object.assign({}, config.headers || {});
    if (config.method && config.method !== 'GET') {
      await ensureCsrf();
      config.headers['Content-Type'] = 'application/json';
      config.headers['X-CSRF-Token'] = csrfToken;
    }
    const res = await fetch('api/workspace/' + path, config);
    return readJson(res);
  }
  const workspace = {
    list: async () => (await workspaceRequest('projects')).projects || [],
    get: async (id) => (await workspaceRequest('projects/' + encodeURIComponent(id))).project,
    revisions: async (id) => (await workspaceRequest('projects/' + encodeURIComponent(id) + '/revisions')).revisions || [],
    revision: async (id, version) => (await workspaceRequest('projects/' + encodeURIComponent(id) + '/revisions/' + encodeURIComponent(version))).revision,
    save: async (project) => {
      const path = project.id ? 'save' : 'projects';
      return (await workspaceRequest(path, { method: 'POST', body: JSON.stringify(project) })).project;
    },
    remove: async (id) => workspaceRequest('delete', { method: 'POST', body: JSON.stringify({ id }) })
  };
  K.api = {
    detect, isLive: () => mode === 'live', call, onMode, auth, accountAction, getSession, workspace,
    get user() { return currentUser; },
    get mode() { return mode; }
  };
})(window.KX);
