/* KODRIXA account access, TOTP MFA and password-recovery flows. */
window.KX = window.KX || {};
(function (K) {
  'use strict';
  K.ui.injectChrome();
  const $ = K.core.$;
  let mode = 'login';
  let resetToken = '';
  const form = $('#authForm');
  const message = $('#authMessage');
  const authPanel = $('#authPanel');
  const accountPanel = $('#accountPanel');
  const forms = ['authForm', 'mfaChallengeForm', 'resetRequestForm', 'resetConfirmForm'];

  function showAuthView(id) {
    forms.forEach((formId) => { $(formId).hidden = formId !== id; });
    $('#authTabs').hidden = id !== 'authForm';
  }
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
    $('#forgotPassword').hidden = register;
    message.textContent = '';
  }
  function showAccount(user) {
    authPanel.hidden = true;
    accountPanel.hidden = false;
    $('#accountEmail').textContent = user.email;
    renderMfa(user);
  }
  function showAuth() {
    accountPanel.hidden = true;
    authPanel.hidden = false;
    showAuthView('authForm');
  }
  function renderMfa(user) {
    const enabled = !!(user && user.mfa_enabled);
    $('#mfaStatus').textContent = enabled
      ? 'Authenticator MFA is enabled. Your password and a fresh authenticator or recovery code are required at sign-in.'
      : 'Authenticator MFA is not enabled. Enable it to add a second sign-in factor.';
    $('#mfaSetupStartForm').hidden = enabled;
    $('#mfaSetupPanel').hidden = true;
    $('#mfaBackupPanel').hidden = true;
    $('#mfaDisableForm').hidden = !enabled;
  }

  $('#signInTab').addEventListener('click', () => setMode('login'));
  $('#registerTab').addEventListener('click', () => setMode('register'));
  $('#forgotPassword').addEventListener('click', () => {
    $('#resetEmail').value = $('#authEmail').value.trim();
    $('#resetRequestMessage').textContent = '';
    showAuthView('resetRequestForm');
  });
  $('#mfaBackToLogin').addEventListener('click', () => {
    showAuthView('authForm');
    setMode('login');
    $('#mfaLoginMessage').textContent = '';
  });
  $('#resetBackToLogin').addEventListener('click', () => {
    showAuthView('authForm');
    setMode('login');
    $('#resetRequestMessage').textContent = '';
  });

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
      if (data.mfa_required) {
        $('#mfaLoginCode').value = '';
        $('#mfaLoginMessage').textContent = '';
        showAuthView('mfaChallengeForm');
      } else {
        message.textContent = '';
        showAccount(data.user);
      }
    } catch (error) {
      message.textContent = error.message || 'Unable to complete the request. Please try again.';
    } finally {
      submit.disabled = false;
    }
  });

  $('#mfaChallengeForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    const button = event.currentTarget.querySelector('button[type=submit]');
    button.disabled = true;
    $('#mfaLoginMessage').textContent = 'Verifying…';
    try {
      const data = await K.api.auth('login/mfa', { code: $('#mfaLoginCode').value.trim() });
      $('#mfaLoginCode').value = '';
      showAccount(data.user);
    } catch (error) {
      $('#mfaLoginMessage').textContent = error.message || 'Verification failed. Try again or sign in again.';
    } finally {
      button.disabled = false;
    }
  });

  $('#resetRequestForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    const button = event.currentTarget.querySelector('button[type=submit]');
    button.disabled = true;
    $('#resetRequestMessage').textContent = 'Sending request…';
    try {
      const data = await K.api.accountAction('password/reset/request', {
        email: $('#resetEmail').value.trim()
      });
      $('#resetRequestMessage').textContent = data.message || 'If an account matches that address, a reset link will be sent.';
    } catch (error) {
      $('#resetRequestMessage').textContent = error.message || 'Unable to process the request. Please try again.';
    } finally {
      button.disabled = false;
    }
  });

  $('#resetConfirmForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    const button = event.currentTarget.querySelector('button[type=submit]');
    button.disabled = true;
    $('#resetConfirmMessage').textContent = 'Updating password…';
    try {
      await K.api.accountAction('password/reset/confirm', {
        token: resetToken,
        password: $('#newPassword').value
      });
      resetToken = '';
      $('#newPassword').value = '';
      showAuthView('authForm');
      setMode('login');
      message.textContent = 'Password updated. Sign in with your new password.';
    } catch (error) {
      $('#resetConfirmMessage').textContent = error.message || 'The reset link could not be used. Request a new one.';
    } finally {
      button.disabled = false;
    }
  });

  $('#mfaSetupStartForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    const button = event.currentTarget.querySelector('button[type=submit]');
    button.disabled = true;
    $('#securityMessage').textContent = 'Preparing authenticator setup…';
    try {
      const data = await K.api.accountAction('mfa/setup', {
        password: $('#mfaSetupPassword').value
      });
      $('#mfaSetupPassword').value = '';
      $('#mfaSecret').textContent = data.secret;
      $('#mfaSetupPanel').hidden = false;
      $('#mfaEnableCode').focus();
      $('#securityMessage').textContent = 'Enter the code shown by your authenticator app to finish setup.';
    } catch (error) {
      $('#securityMessage').textContent = error.message || 'Unable to start MFA setup.';
    } finally {
      button.disabled = false;
    }
  });

  $('#mfaEnableForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    const button = event.currentTarget.querySelector('button[type=submit]');
    button.disabled = true;
    try {
      const data = await K.api.accountAction('mfa/enable', {
        code: $('#mfaEnableCode').value.trim()
      });
      $('#mfaEnableCode').value = '';
      $('#mfaSetupPanel').hidden = true;
      renderMfa(Object.assign({}, K.api.user, { mfa_enabled: true }));
      $('#mfaBackupCodes').textContent = data.backup_codes.join('\n');
      $('#mfaBackupPanel').hidden = false;
      $('#securityMessage').textContent = 'MFA enabled. Save the recovery codes now; they are shown only once.';
    } catch (error) {
      $('#securityMessage').textContent = error.message || 'The code could not be verified.';
    } finally {
      button.disabled = false;
    }
  });

  $('#mfaDisableForm').addEventListener('submit', async (event) => {
    event.preventDefault();
    const button = event.currentTarget.querySelector('button[type=submit]');
    button.disabled = true;
    try {
      const data = await K.api.accountAction('mfa/disable', {
        password: $('#mfaDisablePassword').value,
        code: $('#mfaDisableCode').value.trim()
      });
      $('#mfaDisablePassword').value = '';
      $('#mfaDisableCode').value = '';
      renderMfa(data.user);
      $('#securityMessage').textContent = 'MFA disabled. Consider enabling it again after securing your authenticator.';
    } catch (error) {
      $('#securityMessage').textContent = error.message || 'Unable to disable MFA.';
    } finally {
      button.disabled = false;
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

  const params = new URLSearchParams(window.location.search);
  const incomingReset = params.get('reset');
  if (incomingReset) {
    resetToken = incomingReset;
    window.history.replaceState({}, document.title, window.location.pathname);
    showAuthView('resetConfirmForm');
  } else {
    showAuthView('authForm');
  }
  K.api.getSession(true).then((user) => {
    if (user && !incomingReset) showAccount(user);
  }).catch(() => showAuth());
})(window.KX);
