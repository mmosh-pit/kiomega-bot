/* Kimega account UI v1.0.0. Preview only: no transport, storage or account creation. */
(() => {
  'use strict';
  const dialog = document.querySelector('#account-dialog');
  const content = document.querySelector('#account-content');
  const scroll = dialog.querySelector('.account-scroll');
  const destinations = window.KIMEGA_DESTINATIONS;
  let opener, mode = 'signup', step = 0;
  const input = (name, label, type = 'text', extra = '') => `<div class="field"><label for="${name}">${label}</label><input id="${name}" name="${name}" type="${type}" autocomplete="off" ${extra}></div>`;
  const password = (name, label) => `<div class="field"><label for="${name}">${label}</label><div class="password-wrap"><input id="${name}" name="${name}" type="password" autocomplete="off"><button type="button" data-show="${name}" aria-label="Show ${label.toLowerCase()}">Show</button></div></div>`;
  const note = '<p class="prototype-note">Preview only. Use sample details or leave fields blank. Nothing is sent or saved; no Kiduna account, membership or access is created. Fields clear when you leave a step.</p>';
  function heading(title, description, label, count) {
    return `<p class="eyebrow">${label}</p>${count ? `<div class="progress" role="progressbar" aria-label="Account progress" aria-valuemin="0" aria-valuemax="8" aria-valuenow="${count}" aria-valuetext="Step ${count} of 8"><span style="width:${count / 8 * 100}%"></span></div>` : ''}<h2 id="account-title" tabindex="-1">${title}</h2><p>${description}</p>`;
  }
  function focusTitle() { content.querySelector('#account-title').focus(); scroll.scrollTop = 0; }
  function showMessage(text, error = false) {
    const target = content.querySelector('#account-message');
    target.textContent = text;
    target.classList.toggle('error', error);
  }
  // Personal information exists only in the active form DOM. Never copy it to state.
  function clearFields() { content.querySelectorAll('input').forEach(field => { field.value = ''; field.checked = false; }); }
  function render() {
    clearFields();
    dialog.classList.toggle('account-final', mode === 'signup' && step === 7);
    if (mode === 'login') { renderLogin(); return; }
    if (step === 7) { renderEntry(); return; }
    let title, description, fields;
    switch (step) {
      case 0:
        title = 'First, the basics.'; description = 'Let’s start with your name and email.';
        fields = input('firstName', 'First name') + input('email', 'Email address', 'email'); break;
      case 1:
        title = 'Check your inbox.'; description = 'Confirm the email for your account.';
        fields = input('emailCode', 'Six-digit verification code', 'text', 'inputmode="numeric" maxlength="6" pattern="[0-9]{6}"') + '<p class="hint">No email is sent in this preview. Leave blank to explore the next step.</p><button class="text-button" type="button" data-resend="email">Resend code</button>'; break;
      case 2:
        title = 'Set a password.'; description = 'Make it something only you would know.';
        fields = password('password', 'Password') + password('confirmPassword', 'Confirm password') + '<p class="hint">Use a sample password for this preview. Passwords are cleared when you leave this step.</p>'; break;
      case 3:
        title = 'Add your number.'; description = 'Add a number to help keep your account yours.';
        fields = '<div class="fields-row"><div class="field"><label for="country">Country</label><select id="country" name="country">' + ['+1', '+44', '+61', '+91', '+49', '+33', '+972'].map(code => `<option>${code}</option>`).join('') + '</select></div>' + input('phone', 'Phone number', 'tel') + '</div>'; break;
      case 4:
        title = 'Confirm your number.'; description = 'Confirm your number.';
        fields = input('phoneCode', 'Six-digit verification code', 'text', 'inputmode="numeric" maxlength="6" pattern="[0-9]{6}"') + '<p class="hint">No text is sent in this preview. Leave blank to continue.</p><button class="text-button" type="button" data-resend="phone">Resend code</button>'; break;
      case 5:
        title = 'Enter your Kinship Code.'; description = 'Recognize the person who welcomed you. Your Kinship Code connects your arrival to your referral lineage.';
        fields = input('kinship', 'Kinship Code') + '<label class="check-label"><input type="checkbox" name="noKinship">I don’t have a Kinship Code — I’ll add one later.</label><p class="hint">Entered codes are not checked in this preview.</p>'; break;
      case 6:
        title = 'Your Alliance Code.'; description = 'You’re invited to join the Friends of Kimega Alliance on Kiduna.';
        fields = input('alliance', 'Alliance Code', 'text', 'value="XXX-YYYYY" aria-describedby="alliance-help"') + '<p class="hint" id="alliance-help">Fictional preview code. This does not create Alliance membership.</p>'; break;
    }
    content.innerHTML = heading(title, description, `CREATE ACCOUNT · ${step + 1} OF 8`, step + 1) + `<form id="account-signup" method="dialog" autocomplete="off">${fields}<div id="account-message" class="status-message" role="status" aria-live="polite"></div><div class="form-actions">${step ? '<button class="back-button" type="button" data-back>Back</button>' : ''}<button class="button primary" type="submit">Continue</button></div></form>` + (step === 0 ? '<p class="form-switch">Already have an account? <button data-mode="login">Log in</button></p>' : '') + note;
    content.querySelector('form').addEventListener('submit', event => {
      event.preventDefault();
      if (step === 2) {
        const form = event.currentTarget;
        if (form.elements.password.value !== form.elements.confirmPassword.value) { showMessage('The passwords don’t match. Try again, or leave both blank for this preview.', true); return; }
      }
      step++; render(); focusTitle();
    });
    bind();
  }
  function renderLogin() {
    content.innerHTML = heading('Welcome back.', 'Log in with your Kiduna email address and password.', 'LOG IN') + `<form id="account-login" method="dialog" autocomplete="off">${input('loginEmail', 'Email address', 'email')}${password('loginPassword', 'Password')}<button class="text-button" type="button" data-recover>Forgot password?</button><div id="account-message" class="status-message" role="status" aria-live="polite"></div><div class="form-actions"><button class="button primary" type="submit">Log in</button></div></form><p class="form-switch">New to Kimega? <button data-mode="signup">Create account</button></p>` + note;
    content.querySelector('form').addEventListener('submit', event => {
      event.preventDefault(); clearFields();
      showMessage('This preview does not sign you in. Your details have been cleared. Returning members will resume their work in Kiduna without repeating onboarding.');
    });
    bind();
  }
  function externalLink(url, label, className = '') {
    // Fail closed for missing or non-HTTPS configuration; no URL comes from form input.
    if (!url || !/^https:\/\//.test(url)) return '<button class="entry-button" disabled>In development</button>';
    return `<a class="entry-button ${className}" href="${url.replace(/&/g, '&amp;').replace(/"/g, '&quot;')}" target="_blank" rel="noopener noreferrer">${label}<span class="sr-only"> (opens a new tab)</span></a>`;
  }
  function renderEntry() {
    content.innerHTML = heading('Enter Kiduna.', '<strong>Kimega lives on Kiduna.</strong>', 'CREATE ACCOUNT · 8 OF 8', 8) + `<p>Kiduna is the social fabric of the agentic era — a network of people, organizations, and intelligent agents working together to create a better world.</p><p>It's where you'll work with Kimega, connect with the Friends of Kimega Alliance, and discover a world of possibilities.</p><h3 class="entry-heading">Choose how to enter Kiduna</h3><p>Use Kiduna on your phone, tablet, or computer.</p><div class="entry-options">
      <section class="entry-card entry-google"><h4>Google Play</h4><p>Get Kiduna for Android.</p>${externalLink(destinations.googlePlay, '<img src="assets/google-play-badge.png" alt="Get it on Google Play" width="646" height="250">', 'play-badge')}</section>
      <section class="entry-card entry-apple"><h4>App Store <span class="entry-status">Coming Soon</span></h4><p>Until Kiduna is available in the App Store, use the Web App on your iPhone or iPad.</p><button class="entry-button" type="button" disabled>App Store — Coming Soon</button></section>
      <section class="entry-card entry-web"><h4>Web App</h4><p>The full Kiduna mobile app, right in your browser. No download required.</p>${externalLink(destinations.webApp, 'Open Web App', 'entry-primary')}</section>
      <section class="entry-card entry-learn"><h4>Learn more about Kiduna</h4><p>Discover the Kiduna network.</p>${externalLink(destinations.learnMore, 'Explore Kiduna')}</section>
    </div><p class="entry-support">You can access Kiduna across devices using the same account once account services are live.</p><div class="form-actions"><button class="back-button" type="button" data-back>Back</button><button class="button primary" type="button" data-done>Done</button></div>` + note;
    bind();
  }
  function bind() {
    content.querySelector('[data-back]')?.addEventListener('click', () => { step--; render(); focusTitle(); });
    content.querySelector('[data-done]')?.addEventListener('click', () => dialog.close());
    content.querySelectorAll('[data-mode]').forEach(button => button.addEventListener('click', () => { mode = button.dataset.mode; step = 0; render(); focusTitle(); }));
    content.querySelectorAll('[data-show]').forEach(button => button.addEventListener('click', () => {
      const field = content.querySelector(`#${button.dataset.show}`);
      field.type = field.type === 'password' ? 'text' : 'password';
      button.textContent = field.type === 'password' ? 'Show' : 'Hide';
      button.setAttribute('aria-label', `${button.textContent} ${content.querySelector(`label[for="${field.id}"]`).textContent.toLowerCase()}`);
    }));
    content.querySelectorAll('[data-resend]').forEach(button => button.addEventListener('click', () => showMessage(`No ${button.dataset.resend === 'email' ? 'email' : 'text'} was sent. Resending is simulated in this preview.`)));
    content.querySelector('[data-recover]')?.addEventListener('click', () => { clearFields(); showMessage('Password recovery is not connected in this preview. No email has been sent.'); });
    content.querySelector('[name="noKinship"]')?.addEventListener('change', event => {
      const field = content.querySelector('#kinship'); field.disabled = event.target.checked; if (field.disabled) field.value = '';
    });
  }
  document.querySelectorAll('[data-account]').forEach(button => button.addEventListener('click', () => {
    opener = button; mode = button.dataset.account; step = 0;
    render(); dialog.showModal(); focusTitle();
  }));
  dialog.querySelector('.account-close').addEventListener('click', () => dialog.close());
  dialog.addEventListener('click', event => {
    if (event.target !== dialog) return;
    const bounds = dialog.getBoundingClientRect();
    if (event.clientX < bounds.left || event.clientX > bounds.right || event.clientY < bounds.top || event.clientY > bounds.bottom) dialog.close();
  });
  dialog.addEventListener('close', () => { clearFields(); content.replaceChildren(); step = 0; opener?.focus(); });
  window.addEventListener('pagehide', () => { clearFields(); content.replaceChildren(); if (dialog.open) dialog.close(); });
})();
