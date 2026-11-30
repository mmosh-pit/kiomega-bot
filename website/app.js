const dialog = document.querySelector('#welcome-dialog');
const title = document.querySelector('#dialog-title');
const body = document.querySelector('#dialog-body');
const eyebrow = document.querySelector('#dialog-eyebrow');
let opener;
const responses = {
  learn: 'Start with a question. The Hive Mind Guide would help you explore Ki, Omega, or beneficial intelligence, then suggest a small way to participate.',
  contribute: 'Start with what you enjoy doing. The Guide would help you look for a project or Alliance where your skills, interests, and available time fit.',
  project: 'Start with the change you want to make. The Guide would help you shape a project, find collaborators, and decide on a useful first step.'
};
function selectInterest(interest) {
  body.querySelectorAll('[data-choice]').forEach(button => button.setAttribute('aria-pressed', String(button.dataset.choice === interest)));
  body.querySelector('.dialog-response').textContent = responses[interest];
}
function openPreview(mode, interest) {
  eyebrow.textContent = mode === 'about' ? 'ABOUT THIS WEBSITE' : 'EXPERIENCE PREVIEW';
  if (mode === 'about') {
    title.textContent = 'An invitation to build together.';
    body.innerHTML = '<p>Kimega introduces the Ki + Omega collaboration, supported by the Hive Mind DUNA in Kiduna.</p><p>This is a content and experience preview. The welcome illustrates the journey we’re designing. It is not a live AI conversation.</p><p class="preview-disclosure">No accounts are created, and no personal information is collected through these previews. Signup, login, and automatic onboarding handoff are not connected.</p>';
  } else if (mode === 'login') {
    title.textContent = 'Welcome back to Kimega.';
    body.innerHTML = '<p>The planned experience uses your regular Kiduna account. When you enter through Kimega, the aim is to bring your Ki–Omega purpose with you and welcome you through the Hive Mind Guide.</p><button class="button primary" id="view-welcome">Preview the welcome</button><p class="preview-disclosure" style="margin-top:24px">Login is a preview only. This page does not ask for credentials or sign you in.</p>';
    body.querySelector('#view-welcome').addEventListener('click', () => openPreview('join'));
  } else {
    title.innerHTML = 'Find your place<br>in Hive Mind.';
    body.innerHTML = '<p>“Welcome. What would you like to understand, build, or contribute?”</p><div class="dialog-options" aria-label="Choose an interest"><button data-choice="learn" aria-pressed="false">I’m here to learn</button><button data-choice="contribute" aria-pressed="false">I want to contribute</button><button data-choice="project" aria-pressed="false">I have a project in mind</button></div><div class="dialog-response" role="status" aria-live="polite">Choose a starting point to explore your welcome.</div><p class="preview-disclosure">Welcome preview only. In the planned experience, you’ll complete regular Kiduna signup or login before meeting your Guide. Your selection here is not saved or sent.</p>';
    body.querySelectorAll('[data-choice]').forEach(button => button.addEventListener('click', () => selectInterest(button.dataset.choice)));
    if (interest) selectInterest(interest);
  }
  if (!dialog.open) dialog.showModal();
}
document.querySelectorAll('[data-open]').forEach(button => button.addEventListener('click', () => {
  opener = button;
  openPreview(button.dataset.open, button.dataset.interest);
}));
document.querySelector('.dialog-close').addEventListener('click', () => dialog.close());
dialog.addEventListener('click', event => { if (event.target === dialog) { const r = dialog.getBoundingClientRect(); if (event.clientX < r.left || event.clientX > r.right || event.clientY < r.top || event.clientY > r.bottom) dialog.close(); } });
dialog.addEventListener('close', () => opener?.focus());
