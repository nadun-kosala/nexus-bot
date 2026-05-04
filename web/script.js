// ============================================================
// script.js  —  Nexus Frontend Logic
// ============================================================

// ── Constants ──────────────────────────────────────────────
const LS_TOKEN = 'nexus_token';
const LS_USER  = 'nexus_user';
const LS_THEME = 'nexus_theme';

const VALID_THEMES = ['theme-dark', 'theme-ocean', 'theme-forest', 'theme-sunset'];


// ── Theme system ─────────────────────────────────────

/**
 * Apply themeId by setting it as the sole theme class on <body>.
 * Also updates the active state of the colour swatches.
 */
function applyTheme(themeId) {
  const id = VALID_THEMES.includes(themeId) ? themeId : 'theme-dark';
  // Remove all existing theme classes and apply the new one
  document.body.classList.remove(...VALID_THEMES);
  document.body.classList.add(id);
  // Sync swatch active ring
  VALID_THEMES.forEach(t => {
    const el = document.getElementById(`swatch-${t}`);
    if (el) el.classList.toggle('active', t === id);
  });
}

/**
 * Called when a user clicks a swatch in the Profile view.
 * Immediately previews the theme and persists it to the DB.
 */
async function selectTheme(themeId) {
  applyTheme(themeId);
  localStorage.setItem(LS_THEME, themeId);
  const token = loadToken();
  if (!token) return;          // guest — just apply locally, no DB call
  try {
    await eel.update_theme_js(token, themeId)();
  } catch (err) {
    console.error('[Nexus] update_theme_js error:', err);
  }
}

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
// ── Chat history state ──────────────────────────────────────
let currentConversationId = null;

/** Remove all chat bubbles and re-inject the static welcome message. */
function clearChatUI() {
  chatMessages.innerHTML = `
    <div class="flex items-start gap-2 animate-fade-in">
      <div class="w-7 h-7 rounded-full bg-brand/20 border border-brand/40
                  flex items-center justify-center shrink-0 mt-0.5">
        <svg class="w-3.5 h-3.5 text-brand" fill="currentColor" viewBox="0 0 20 20">
          <path d="M2 5a2 2 0 012-2h7a2 2 0 012 2v4a2 2 0 01-2 2H9l-3 3v-3H4a2 2 0 01-2-2V5z"/>
          <path d="M15 7v2a4 4 0 01-4 4H9.828l-1.766 1.767c.28.149.599.233.938.233h2l3 3v-3h2a2 2 0 002-2V9a2 2 0 00-2-2h-1z"/>
        </svg>
      </div>
      <div class="bg-surface-raised rounded-2xl rounded-tl-sm px-4 py-2.5 max-w-[70%] lg:max-w-[60%]">
        <p class="text-gray-200 text-sm">
          👋 Ayubowan! I'm <span class="gradient-text font-semibold">Nexus</span>, your Sri Lanka travel assistant.<br/>
          Ask me about tour packages, itineraries, or bookings!
        </p>
      </div>
    </div>`;
}

// ── Sidebar toggle ────────────────────────────────────────────
let sidebarOpen = false;
function toggleSidebar() {
  const sidebar = document.getElementById('sidebar');
  sidebarOpen = !sidebarOpen;
  sidebar.classList.toggle('sidebar-hidden', !sidebarOpen);
}

// ── History list rendering ────────────────────────────────────
function renderHistoryList(conversations) {
  const list  = document.getElementById('history-list');
  const empty = document.getElementById('history-empty');
  list.querySelectorAll('.hist-item').forEach(el => el.remove());

  if (!conversations || conversations.length === 0) {
    if (empty) { empty.textContent = 'No conversations yet.'; empty.classList.remove('hidden'); }
    return;
  }
  if (empty) empty.classList.add('hidden');

  conversations.forEach(conv => {
    const btn = document.createElement('button');
    btn.className = 'hist-item w-full text-left px-3 py-2 rounded-xl text-xs text-gray-400 ' +
      'hover:bg-white/5 hover:text-gray-200 transition-all truncate';
    btn.dataset.id = conv.id;
    btn.textContent = conv.title || 'Untitled';
    btn.title = conv.title || 'Untitled';
    btn.onclick = () => openConversation(conv.id);
    list.appendChild(btn);
  });
}

function highlightHistoryItem(convId) {
  document.querySelectorAll('.hist-item').forEach(el => {
    const match = String(el.dataset.id) === String(convId);
    el.classList.toggle('bg-white/10', match);
    el.classList.toggle('text-white', match);
  });
}

/** Load & display a past conversation. */
async function openConversation(convId) {
  const token = loadToken();
  if (!token) return;
  try {
    const result = await eel.load_conversation_js(token, convId)();
    if (!result.ok) return;
    clearChatUI();
    currentConversationId = result.conversation_id;
    highlightHistoryItem(convId);
    const btnExport = document.getElementById('btn-export');
    if (btnExport) btnExport.classList.remove('hidden');
    result.messages.forEach(m => {
      if (m.sender === 'user') {
        appendMessage(m.content, 'user');
      } else {
        if (m.response_type !== 'text') {
          try { renderBotResponse(JSON.parse(m.content)); }
          catch { renderText(m.content); }
        } else {
          renderText(m.content);
        }
      }
    });
  } catch (err) {
    console.error('[Nexus] openConversation error:', err);
  }
}

/** Start a fresh conversation. */
async function startNewChat() {
  currentConversationId = null;
  clearChatUI();
  highlightHistoryItem(null);
  const btnExport = document.getElementById('btn-export');
  if (btnExport) btnExport.classList.add('hidden');
  const token = loadToken();
  if (token) {
    try { await eel.new_conversation_js(token)(); } catch(e) { console.warn(e); }
  }
  chatInput.focus();
}

/** Trigger a .txt download of the current conversation. */
async function exportChat() {
  const token = loadToken();
  if (!token || !currentConversationId) return;
  try {
    const result = await eel.export_conversation_js(token, currentConversationId)();
    if (!result.ok) return;
    const blob = new Blob([result.text], { type: 'text/plain' });
    const url  = URL.createObjectURL(blob);
    const a    = document.createElement('a');
    a.href = url; a.download = 'nexus_chat_export.txt';
    document.body.appendChild(a); a.click();
    document.body.removeChild(a); URL.revokeObjectURL(url);
  } catch (err) {
    console.error('[Nexus] exportChat error:', err);
  }
}

/** Fetch the user's conversation list and populate the sidebar. */
async function loadHistoryList() {
  const token = loadToken();
  if (!token) return;
  try {
    const result = await eel.get_history_list_js(token)();
    if (result.ok) renderHistoryList(result.data);
  } catch (err) {
    console.error('[Nexus] loadHistoryList error:', err);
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

// ── Bot bubble factory ───────────────────────────────────
const BOT_AVATAR_SVG = `<svg class="w-3.5 h-3.5 text-brand" fill="currentColor" viewBox="0 0 20 20">
  <path d="M2 5a2 2 0 012-2h7a2 2 0 012 2v4a2 2 0 01-2 2H9l-3 3v-3H4a2 2 0 01-2-2V5z"/>
  <path d="M15 7v2a4 4 0 01-4 4H9.828l-1.766 1.767c.28.149.599.233.938.233h2l3 3v-3h2a2 2 0 002-2V9a2 2 0 00-2-2h-1z"/>
</svg>`;

function makeBotAvatar() {
  const av = document.createElement('div');
  av.className = 'w-7 h-7 rounded-full bg-brand/20 border border-brand/40 flex items-center justify-center shrink-0 mt-0.5';
  av.innerHTML = BOT_AVATAR_SVG;
  return av;
}

/** Wrap any element in a left-aligned bubble row and append to chat. */
function appendBotBubble(innerEl) {
  const wrapper = document.createElement('div');
  wrapper.className = 'flex items-start gap-2 animate-fade-in';
  wrapper.appendChild(makeBotAvatar());
  wrapper.appendChild(innerEl);
  chatMessages.appendChild(wrapper);
  chatMessages.scrollTop = chatMessages.scrollHeight;
}

// ── Chat: append message bubble ────────────────────────────
function appendMessage(text, sender) {
  const isUser = sender === 'user';

  const wrapper = document.createElement('div');
  wrapper.className = `flex items-start gap-2 animate-fade-in ${isUser ? 'justify-end' : ''}`;

  if (!isUser) wrapper.appendChild(makeBotAvatar());

  const bubble = document.createElement('div');
  if (isUser) {
    bubble.className = 'bg-brand text-white text-sm rounded-2xl rounded-tr-sm px-4 py-2.5 max-w-[70%] lg:max-w-[55%]';
    const p = document.createElement('p');
    p.style.wordBreak = 'break-word';
    p.textContent = text;
    bubble.appendChild(p);
  } else {
    bubble.className = 'bg-surface-raised rounded-2xl rounded-tl-sm px-4 py-3 max-w-[70%] lg:max-w-[60%]';
    const content = document.createElement('div');
    content.className = 'bot-content';
    content.innerHTML = (typeof marked !== 'undefined') ? marked.parse(text) : text.replace(/</g, '&lt;');
    bubble.appendChild(content);
  }

  wrapper.appendChild(bubble);
  chatMessages.appendChild(wrapper);
  chatMessages.scrollTop = chatMessages.scrollHeight;
}

// ── Rich renderers ──────────────────────────────────────────

/** Render a plain-text / Markdown bot reply. */
function renderText(message) {
  if (!message) return;
  const bubble = document.createElement('div');
  bubble.className = 'bg-surface-raised rounded-2xl rounded-tl-sm px-4 py-3 max-w-[70%] lg:max-w-[60%]';
  const content = document.createElement('div');
  content.className = 'bot-content';
  content.innerHTML = (typeof marked !== 'undefined') ? marked.parse(message) : message.replace(/</g, '&lt;');
  bubble.appendChild(content);
  appendBotBubble(bubble);
}

/** Render a booking_summary dict as a structured confirmation card. */
function renderBookingSummary(response) {
  const d = response.data || {};
  const card = document.createElement('div');
  card.className = 'rounded-2xl rounded-tl-sm overflow-hidden border border-surface-border max-w-[75%] lg:max-w-[65%] animate-fade-in';

  // Header
  card.innerHTML = `
    <div class="bg-brand/20 border-b border-surface-border px-4 py-3 flex items-center gap-2">
      <span class="text-brand text-lg">📋</span>
      <span class="text-white font-semibold text-sm">Booking Summary</span>
    </div>
    <div class="bg-surface-raised px-4 py-3 space-y-2 text-sm">
      <div class="grid grid-cols-2 gap-x-4 gap-y-1.5">
        <span class="text-gray-500 text-xs uppercase tracking-wider font-medium">Package</span>
        <span class="text-gray-100 font-semibold">${escHtml(d.package_name)}</span>

        <span class="text-gray-500 text-xs uppercase tracking-wider font-medium">Name</span>
        <span class="text-gray-200">${escHtml(d.customer_name)}</span>

        <span class="text-gray-500 text-xs uppercase tracking-wider font-medium">Email</span>
        <span class="text-gray-200">${escHtml(d.email)}</span>

        <span class="text-gray-500 text-xs uppercase tracking-wider font-medium">Phone</span>
        <span class="text-gray-200">${escHtml(d.phone)}</span>

        <span class="text-gray-500 text-xs uppercase tracking-wider font-medium">Travel Date</span>
        <span class="text-gray-200">${escHtml(d.travel_date)}</span>

        <span class="text-gray-500 text-xs uppercase tracking-wider font-medium">Travellers</span>
        <span class="text-gray-200">${escHtml(String(d.pax_count))}</span>

        <span class="text-gray-500 text-xs uppercase tracking-wider font-medium">Travel Type</span>
        <span class="text-purple-300 font-medium">${escHtml(d.travel_type)}</span>

        <span class="text-gray-500 text-xs uppercase tracking-wider font-medium">Remarks</span>
        <span class="text-gray-400 italic">${escHtml(d.remarks)}</span>
      </div>
    </div>
    <div class="bg-surface border-t border-surface-border px-4 py-3">
      <p class="text-gray-400 text-xs mb-2">Shall I confirm this booking?</p>
      <div class="flex gap-2">
        <button onclick="sendMessage()" id="_confirm-yes"
                class="flex-1 bg-green-500/20 hover:bg-green-500/30 border border-green-500/40 text-green-400
                       text-xs font-semibold py-2 rounded-xl transition-all active:scale-95"
                onclick="document.getElementById('chat-input').value='yes'; sendMessage();">
          ✅ Confirm
        </button>
        <button
                class="flex-1 bg-red-500/10 hover:bg-red-500/20 border border-red-500/30 text-red-400
                       text-xs font-semibold py-2 rounded-xl transition-all active:scale-95"
                onclick="document.getElementById('chat-input').value='no'; sendMessage();">
          ❌ Cancel
        </button>
      </div>
    </div>
  `;
  appendBotBubble(card);
}

/** Safely escape HTML to prevent injection from data fields. */
function escHtml(str) {
  return String(str ?? '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}

/** Main dispatcher: inspect response.type and call the right renderer. */
function renderBotResponse(response) {
  if (!response) return;
  // Handle legacy plain strings (safety net)
  if (typeof response === 'string') { renderText(response); return; }

  switch (response.type) {
    case 'booking_summary':
      renderBookingSummary(response);
      break;
    case 'text':
    default:
      renderText(response.message);
      break;
  }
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
    const result = await eel.get_bot_response_js(text, token, currentConversationId)();
    hideTyping();

    // Update conversation tracking
    if (result.conversation_id && result.conversation_id !== currentConversationId) {
      currentConversationId = result.conversation_id;
      // Show export button now that we have a saved conversation
      const btnExport = document.getElementById('btn-export');
      if (btnExport) btnExport.classList.remove('hidden');
      // Refresh sidebar to show the new conversation
      loadHistoryList();
      highlightHistoryItem(currentConversationId);
    }

    renderBotResponse(result.response);
  } catch (err) {
    hideTyping();
    renderText('⚠️ Something went wrong. Please try again.');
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
      const themeId = result.data.theme_id || 'theme-dark';
      const userData = { name: result.data.name, email: result.data.email };
      saveSession(result.data.token, userData);
      localStorage.setItem(LS_THEME, themeId);
      applyTheme(themeId);
      refreshAuthUI();
      // Clear fields
      document.getElementById('login-email').value    = '';
      document.getElementById('login-password').value = '';
      showView('chat');
      appendMessage(`Welcome back, ${userData.name.split(' ')[0]}! 🎉 How can I help you today?`, 'bot');
      // Load history into sidebar
      loadHistoryList();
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
  localStorage.removeItem(LS_THEME);
  applyTheme('theme-dark');
  currentConversationId = null;
  refreshAuthUI();
  clearChatUI();
  // Clear sidebar history
  renderHistoryList([]);
  document.getElementById('history-empty').textContent = 'Sign in to see history';
  document.getElementById('history-empty').classList.remove('hidden');
  const btnExport = document.getElementById('btn-export');
  if (btnExport) btnExport.classList.add('hidden');
  showView('chat');
  renderText('You have been signed out. See you again soon! 👋');
}

// ── Initialise on page load ────────────────────────────────
(function init() {
  // Restore saved theme before anything renders
  const savedTheme = localStorage.getItem(LS_THEME) || 'theme-dark';
  applyTheme(savedTheme);

  refreshAuthUI();
  showView('chat');
  chatInput.focus();

  // If already logged in, load history list into sidebar
  if (loadToken()) {
    loadHistoryList();
  }
})();
