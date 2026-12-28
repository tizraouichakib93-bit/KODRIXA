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
  async function auth(action, payload) {
    if (action === 'logout') await getSession();
    if (!csrfToken) {
      const csrfRes = await fetch('api/auth/csrf', { headers: { Accept: 'application/json' }, credentials: 'same-origin' });
      const csrfData = await readJson(csrfRes);
      csrfToken = csrfData.csrf;
    }
    const res = await fetch('api/auth/' + action, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', Accept: 'application/json', 'X-CSRF-Token': csrfToken },
      body: JSON.stringify(payload || {})
    });
    const j = await readJson(res);
    if (action === 'logout') {
      currentUser = null;
      csrfToken = null;
    } else {
      currentUser = j.user || null;
      csrfToken = j.csrf || null;
    }
    sessionChecked = true;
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
  K.api = {
    detect, isLive: () => mode === 'live', call, onMode, auth, getSession,
    get user() { return currentUser; },
    get mode() { return mode; }
  };
})(window.KX);
