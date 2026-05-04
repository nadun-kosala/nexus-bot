// ============================================================
// script.js  —  Nexus Frontend Logic
// ============================================================

// ── Constants ──────────────────────────────────────────────
const LS_TOKEN = 'nexus_token';
const LS_USER  = 'nexus_user';

// ── DOM refs ───────────────────────────────────────────────
const views = {
  chat:     document.getElementById('view-chat'),
  login:    document.getElementById('view-login'),
  register: document.getElementById('view-register'),
  profile:  document.getElementById('view-profile'),
};

const chatMessages    = document.getElementById('chat-messages');
const chatInput       = document.getElementById('chat-input');
const btnShowLogin    = document.getElementById('btn-show-login');
const btnShowProfile  = document.getElementById('btn-show-profile');
const avatarInitials  = document.getElementById('avatar-initials');

// ── View Router ────────────────────────────────────────────
function showView(name) {
  Object.values(views).forEach(v => v.classList.remove('active'));
  const target = views[name];
  if (target) {
    target.classList.add('active');
    target.classList.add('animate-slide-in');
    setTimeout(() => target.classList.remove('animate-slide-in'), 300);
  }
}

// ── Auth header update ─────────────────────────────────────
function refreshAuthUI() {
  const user = loadUser();
  if (user) {
    btnShowLogin.classList.add('hidden');
    btnShowProfile.classList.remove('hidden');
    const initials = getInitials(user.name || user.email);
    avatarInitials.textContent = initials;
    document.getElementById('profile-initials').textContent       = initials;
    document.getElementById('profile-name').textContent           = user.name  || '—';
    document.getElementById('profile-email').textContent          = user.email || '—';
    document.getElementById('profile-name-detail').textContent    = user.name  || '—';
    document.getElementById('profile-email-detail').textContent   = user.email || '—';
  } else {
    btnShowLogin.classList.remove('hidden');
    btnShowProfile.classList.add('hidden');
  }
}

function getInitials(name) {
  if (!name) return '?';
  const parts = name.trim().split(/\s+/);
  if (parts.length >= 2) return (parts[0][0] + parts[1][0]).toUpperCase();
  return name.slice(0, 2).toUpperCase();
}

// ── localStorage helpers ───────────────────────────────────
function saveSession(token, user) {
  localStorage.setItem(LS_TOKEN, token);
  localStorage.setItem(LS_USER, JSON.stringify(user));
}

function clearSession() {
  localStorage.removeItem(LS_TOKEN);
  localStorage.removeItem(LS_USER);
}

function loadToken() {
  return localStorage.getItem(LS_TOKEN) || null;
}

function loadUser() {
  try {
    return JSON.parse(localStorage.getItem(LS_USER));
  } catch {
    return null;
  }
}

// ── Alert helpers ──────────────────────────────────────────
function showAlert(id, message, type = 'error') {
  const el = document.getElementById(id);
  if (!el) return;
  el.textContent = message;
  el.classList.remove('hidden', 'border-red-500/30', 'bg-red-500/10', 'text-red-400',
                                  'border-green-500/30', 'bg-green-500/10', 'text-green-400');
  if (type === 'error') {
    el.classList.add('border-red-500/30', 'bg-red-500/10', 'text-red-400');
  } else {
    el.classList.add('border-green-500/30', 'bg-green-500/10', 'text-green-400');
  }
  el.classList.remove('hidden');
}

function hideAlert(id) {
  const el = document.getElementById(id);
  if (el) el.classList.add('hidden');
}

// ── Button loading state ───────────────────────────────────
function setLoading(btnId, loading, defaultText) {
  const btn = document.getElementById(btnId);
  if (!btn) return;
  btn.disabled = loading;
  btn.textContent = loading ? 'Please wait…' : defaultText;
  btn.classList.toggle('opacity-60', loading);
  btn.classList.toggle('cursor-not-allowed', loading);
}

// ── Chat: append message bubble ────────────────────────────
function appendMessage(text, sender) {
  // sender: 'user' | 'bot'
  const isUser = sender === 'user';

  const wrapper = document.createElement('div');
  wrapper.className = `flex items-start gap-2 animate-fade-in ${isUser ? 'justify-end' : ''}`;

  if (!isUser) {
    // Bot avatar
    const av = document.createElement('div');
    av.className = 'w-7 h-7 rounded-full bg-brand/20 border border-brand/40 flex items-center justify-center shrink-0 mt-0.5';
    av.innerHTML = `<svg class="w-3.5 h-3.5 text-brand" fill="currentColor" viewBox="0 0 20 20">
      <path d="M2 5a2 2 0 012-2h7a2 2 0 012 2v4a2 2 0 01-2 2H9l-3 3v-3H4a2 2 0 01-2-2V5z"/>
      <path d="M15 7v2a4 4 0 01-4 4H9.828l-1.766 1.767c.28.149.599.233.938.233h2l3 3v-3h2a2 2 0 002-2V9a2 2 0 00-2-2h-1z"/>
    </svg>`;
    wrapper.appendChild(av);
  }

  const bubble = document.createElement('div');
  bubble.className = isUser
    ? 'bg-brand text-white text-sm rounded-2xl rounded-tr-sm px-4 py-2.5 max-w-[80%]'
    : 'bg-surface-raised text-gray-200 text-sm rounded-2xl rounded-tl-sm px-4 py-2.5 max-w-[80%]';

  const p = document.createElement('p');
  p.className = 'msg-text';
  p.textContent = text;
  bubble.appendChild(p);
  wrapper.appendChild(bubble);
  chatMessages.appendChild(wrapper);
  chatMessages.scrollTop = chatMessages.scrollHeight;
}

// ── Chat: typing indicator ─────────────────────────────────
function showTyping() {
  const wrapper = document.createElement('div');
  wrapper.id = 'typing-indicator';
  wrapper.className = 'flex items-start gap-2 animate-fade-in';

  const av = document.createElement('div');
  av.className = 'w-7 h-7 rounded-full bg-brand/20 border border-brand/40 flex items-center justify-center shrink-0 mt-0.5';
  av.innerHTML = `<svg class="w-3.5 h-3.5 text-brand" fill="currentColor" viewBox="0 0 20 20">
    <path d="M2 5a2 2 0 012-2h7a2 2 0 012 2v4a2 2 0 01-2 2H9l-3 3v-3H4a2 2 0 01-2-2V5z"/>
    <path d="M15 7v2a4 4 0 01-4 4H9.828l-1.766 1.767c.28.149.599.233.938.233h2l3 3v-3h2a2 2 0 002-2V9a2 2 0 00-2-2h-1z"/>
  </svg>`;

  const bubble = document.createElement('div');
  bubble.className = 'bg-surface-raised rounded-2xl rounded-tl-sm px-4 py-3 flex gap-1.5 items-center';
  bubble.innerHTML = '<div class="dot"></div><div class="dot"></div><div class="dot"></div>';

  wrapper.appendChild(av);
  wrapper.appendChild(bubble);
  chatMessages.appendChild(wrapper);
  chatMessages.scrollTop = chatMessages.scrollHeight;
}

function hideTyping() {
  const el = document.getElementById('typing-indicator');
  if (el) el.remove();
}

// ── Send message ───────────────────────────────────────────
async function sendMessage() {
  const text = chatInput.value.trim();
  if (!text) return;

  chatInput.value = '';
  appendMessage(text, 'user');
  showTyping();

  const token = loadToken();

  try {
    const botReply = await eel.get_bot_response_js(text, token)();
    hideTyping();
    appendMessage(botReply || '…', 'bot');
  } catch (err) {
    hideTyping();
    appendMessage('⚠️ Something went wrong. Please try again.', 'bot');
    console.error('[Nexus] sendMessage error:', err);
  }
}

// ── Login ──────────────────────────────────────────────────
async function handleLogin() {
  hideAlert('login-alert');
  const email    = document.getElementById('login-email').value.trim();
  const password = document.getElementById('login-password').value;

  if (!email || !password) {
    showAlert('login-alert', 'Please fill in all fields.', 'error');
    return;
  }

  setLoading('btn-login', true, 'Sign In');

  try {
    const result = await eel.login_user_js(email, password)();
    if (result.ok) {
      const userData = { name: result.data.name, email: result.data.email };
      saveSession(result.data.token, userData);
      refreshAuthUI();
      // Clear fields
      document.getElementById('login-email').value    = '';
      document.getElementById('login-password').value = '';
      showView('chat');
      appendMessage(`Welcome back, ${userData.name.split(' ')[0]}! 🎉 How can I help you today?`, 'bot');
    } else {
      showAlert('login-alert', result.error || 'Login failed. Please try again.', 'error');
    }
  } catch (err) {
    showAlert('login-alert', 'Connection error. Is the server running?', 'error');
    console.error('[Nexus] login error:', err);
  } finally {
    setLoading('btn-login', false, 'Sign In');
  }
}

// ── Register ───────────────────────────────────────────────
async function handleRegister() {
  hideAlert('register-alert');
  const firstName = document.getElementById('reg-firstname').value.trim();
  const lastName  = document.getElementById('reg-lastname').value.trim();
  const email     = document.getElementById('reg-email').value.trim();
  const password  = document.getElementById('reg-password').value;

  if (!firstName || !lastName || !email || !password) {
    showAlert('register-alert', 'Please fill in all fields.', 'error');
    return;
  }
  if (password.length < 6) {
    showAlert('register-alert', 'Password must be at least 6 characters.', 'error');
    return;
  }

  setLoading('btn-register', true, 'Create Account');

  try {
    const result = await eel.register_user_js(firstName, lastName, email, password)();
    if (result.ok) {
      showAlert('register-alert', result.message || 'Account created! You can now sign in.', 'success');
      // Clear fields
      document.getElementById('reg-firstname').value = '';
      document.getElementById('reg-lastname').value  = '';
      document.getElementById('reg-email').value     = '';
      document.getElementById('reg-password').value  = '';
      setTimeout(() => showView('login'), 1500);
    } else {
      showAlert('register-alert', result.message || 'Registration failed.', 'error');
    }
  } catch (err) {
    showAlert('register-alert', 'Connection error. Is the server running?', 'error');
    console.error('[Nexus] register error:', err);
  } finally {
    setLoading('btn-register', false, 'Create Account');
  }
}

// ── Logout ─────────────────────────────────────────────────
function handleLogout() {
  clearSession();
  refreshAuthUI();
  showView('chat');
  appendMessage('You have been signed out. See you again soon! 👋', 'bot');
}

// ── Initialise on page load ────────────────────────────────
(function init() {
  refreshAuthUI();
  showView('chat');
  chatInput.focus();
})();
