/* KODRIXA account registration, sign-in and sign-out UI. */
window.KX = window.KX || {};
(function (K) {
  'use strict';
  K.ui.injectChrome();
  const $ = K.core.$;
  let mode = 'login';
  const form = $('#authForm');
  const message = $('#authMessage');
  const authPanel = $('#authPanel');
  const accountPanel = $('#accountPanel');

  function setMode(next) {
    mode = next;
    const register = mode === 'register';
    $('#signInTab').classList.toggle('active', !register);
    $('#registerTab').classList.toggle('active', register);
    $('#signInTab').setAttribute('aria-selected', String(!register));
    $('#registerTab').setAttribute('aria-selected', String(register));
    $('#authTitle').textContent = register ? 'Create your account' : 'Welcome back';
    $('#authCopy').textContent = register ? 'Create an account to start using your KODRIXA workspace.' : 'Sign in to continue to your KODRIXA workspace.';
    $('#authSubmit').textContent = register ? 'Create account' : 'Sign in';
    $('#authPassword').setAttribute('autocomplete', register ? 'new-password' : 'current-password');
    $('#passwordHint').hidden = !register;
    message.textContent = '';
  }
  function showAccount(user) {
    authPanel.hidden = true;
    accountPanel.hidden = false;
    $('#accountEmail').textContent = user.email;
  }
  function showAuth() {
    accountPanel.hidden = true;
    authPanel.hidden = false;
  }
  $('#signInTab').addEventListener('click', () => setMode('login'));
  $('#registerTab').addEventListener('click', () => setMode('register'));
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const submit = $('#authSubmit');
    submit.disabled = true;
    message.textContent = 'Please wait…';
    try {
      const data = await K.api.auth(mode, {
        email: $('#authEmail').value.trim(),
        password: $('#authPassword').value
      });
      $('#authPassword').value = '';
      message.textContent = '';
      showAccount(data.user);
    } catch (error) {
      message.textContent = error.message || 'Unable to complete the request. Please try again.';
    } finally {
      submit.disabled = false;
    }
  });
  $('#signOut').addEventListener('click', async () => {
    const button = $('#signOut');
    button.disabled = true;
    try {
      await K.api.auth('logout');
      $('#accountMessage').textContent = 'You have been signed out.';
      showAuth();
      setMode('login');
    } catch (error) {
      $('#accountMessage').textContent = error.message || 'Sign out failed. Please refresh and try again.';
    } finally {
      button.disabled = false;
    }
  });
  K.api.getSession(true).then((user) => { if (user) showAccount(user); }).catch(() => showAuth());
})(window.KX);
