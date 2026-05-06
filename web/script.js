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
  if (typeof clearSuggestions === 'function') clearSuggestions();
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
        <button class="flex-1 bg-green-500/20 hover:bg-green-500/30 border border-green-500/40 text-green-400
                       text-xs font-semibold py-2 rounded-xl transition-all active:scale-95 booking-confirm-btn"
                data-action="confirm">
          ✅ Confirm
        </button>
        <button class="flex-1 bg-red-500/10 hover:bg-red-500/20 border border-red-500/30 text-red-400
                       text-xs font-semibold py-2 rounded-xl transition-all active:scale-95 booking-confirm-btn"
                data-action="cancel">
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

// ── Category badge colour map ────────────────────────────────
const CATEGORY_COLOURS = {
  'Adventure':         'bg-orange-500/20 text-orange-300 border-orange-500/30',
  'Adventure/Cultural':'bg-amber-500/20  text-amber-300  border-amber-500/30',
  'Cultural':          'bg-purple-500/20 text-purple-300 border-purple-500/30',
  'Beach':             'bg-cyan-500/20   text-cyan-300   border-cyan-500/30',
  'Wildlife':          'bg-green-500/20  text-green-300  border-green-500/30',
  'Safari':            'bg-yellow-500/20 text-yellow-300 border-yellow-500/30',
  'Hill Country':      'bg-emerald-500/20 text-emerald-300 border-emerald-500/30',
};
function categoryBadgeClass(cat) {
  if (!cat) return 'bg-gray-600/30 text-gray-400 border-gray-500/30';
  for (const [key, cls] of Object.entries(CATEGORY_COLOURS)) {
    if (cat.toLowerCase().includes(key.toLowerCase())) return cls;
  }
  return 'bg-blue-500/20 text-blue-300 border-blue-500/30';
}

/**
 * Render a package_list dict as a column of rich package cards.
 * Each card has a category badge, duration, price, and a subtle hover lift.
 */
function renderPackageList(response) {
  const packages = response.data || [];
  const container = document.createElement('div');
  container.className = 'flex flex-col gap-2 max-w-[82%] lg:max-w-[72%] animate-fade-in';

  // Intro label
  if (response.message) {
    const label = document.createElement('p');
    label.className = 'text-gray-400 text-xs font-medium uppercase tracking-wider px-1 mb-1';
    label.textContent = response.message;
    container.appendChild(label);
  }

  if (packages.length === 0) {
    const empty = document.createElement('p');
    empty.className = 'text-gray-500 text-sm px-2';
    empty.textContent = 'No packages available at the moment.';
    container.appendChild(empty);
  }

  packages.forEach(pkg => {
    const badgeCls = categoryBadgeClass(pkg.category);
    const card = document.createElement('div');
    card.className = [
      'group relative bg-surface-raised border border-surface-border',
      'rounded-2xl px-4 py-3 flex flex-col gap-1.5',
      'hover:-translate-y-0.5 hover:border-brand/40 hover:shadow-lg hover:shadow-brand/5',
      'transition-all duration-200 cursor-default',
    ].join(' ');

    card.innerHTML = `
      <!-- Package name -->
      <div class="flex items-start justify-between gap-2">
        <span class="text-gray-100 font-semibold text-sm leading-snug">${escHtml(pkg.name)}</span>
        <span class="shrink-0 text-xs font-medium px-2 py-0.5 rounded-full border ${badgeCls}">
          ${escHtml(pkg.category)}
        </span>
      </div>
      <!-- Duration & price row -->
      <div class="flex items-center gap-3 text-xs">
        <!-- Clock icon -->
        <span class="flex items-center gap-1 text-gray-400">
          <svg class="w-3 h-3 shrink-0" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24">
            <circle cx="12" cy="12" r="10"/><path d="M12 6v6l4 2"/>
          </svg>
          ${escHtml(pkg.duration)}
        </span>
        <!-- Price tag icon -->
        <span class="flex items-center gap-1 text-brand font-semibold">
          <svg class="w-3 h-3 shrink-0" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24">
            <path d="M20.59 13.41l-7.17 7.17a2 2 0 01-2.83 0L2 12V2h10l8.59 8.59a2 2 0 010 2.82z"/>
            <line x1="7" y1="7" x2="7.01" y2="7"/>
          </svg>
          LKR ${escHtml(pkg.price)}<span class="text-gray-500 font-normal">/person</span>
        </span>
      </div>`;
    container.appendChild(card);
  });

  // Footer hint
  const hint = document.createElement('p');
  hint.className = 'text-gray-500 text-xs px-1 mt-1';
  hint.textContent = '💡 Ask me for details, itinerary, or to book any of these packages!';
  container.appendChild(hint);

  appendBotBubble(container);
}

/**
 * Render a company_info dict as a premium, multi-section card.
 * Includes description, certification badge pills, and a contact list with icons.
 */
function renderCompanyInfo(response) {
  const d = response.data || {};
  const certs   = Array.isArray(d.certifications) ? d.certifications : [];
  const contact = d.contact || {};

  // Build certification badges HTML
  const certBadges = certs.length
    ? certs.map(c =>
        `<span class="inline-flex items-center gap-1 text-xs font-medium px-2.5 py-1
                      bg-amber-500/15 text-amber-300 border border-amber-500/25 rounded-full">
          <svg class="w-3 h-3 shrink-0" fill="currentColor" viewBox="0 0 20 20">
            <path fill-rule="evenodd" d="M6.267 3.455a3.066 3.066 0 001.745-.723 3.066 3.066 0 013.976 0 3.066 3.066 0 001.745.723 3.066 3.066 0 012.812 2.812c.051.643.304 1.254.723 1.745a3.066 3.066 0 010 3.976 3.066 3.066 0 00-.723 1.745 3.066 3.066 0 01-2.812 2.812 3.066 3.066 0 00-1.745.723 3.066 3.066 0 01-3.976 0 3.066 3.066 0 00-1.745-.723 3.066 3.066 0 01-2.812-2.812 3.066 3.066 0 00-.723-1.745 3.066 3.066 0 010-3.976 3.066 3.066 0 00.723-1.745 3.066 3.066 0 012.812-2.812zm7.44 5.252a1 1 0 00-1.414-1.414L9 10.586 7.707 9.293a1 1 0 00-1.414 1.414l2 2a1 1 0 001.414 0l4-4z" clip-rule="evenodd"/>
          </svg>
          ${escHtml(c)}
        </span>`
      ).join('')
    : '<span class="text-gray-500 text-xs">N/A</span>';

  // Build contact rows HTML
  const CONTACT_ICONS = {
    'WhatsApp': `<svg class="w-3.5 h-3.5 text-green-400 shrink-0" fill="currentColor" viewBox="0 0 24 24">
      <path d="M17.472 14.382c-.297-.149-1.758-.867-2.03-.967-.273-.099-.471-.148-.67.15-.197.297-.767.966-.94 1.164-.173.199-.347.223-.644.075-.297-.15-1.255-.463-2.39-1.475-.883-.788-1.48-1.761-1.653-2.059-.173-.297-.018-.458.13-.606.134-.133.298-.347.446-.52.149-.174.198-.298.298-.497.099-.198.05-.371-.025-.52-.075-.149-.669-1.612-.916-2.207-.242-.579-.487-.5-.669-.51-.173-.008-.371-.01-.57-.01-.198 0-.52.074-.792.372-.272.297-1.04 1.016-1.04 2.479 0 1.462 1.065 2.875 1.213 3.074.149.198 2.096 3.2 5.077 4.487.709.306 1.262.489 1.694.625.712.227 1.36.195 1.871.118.571-.085 1.758-.719 2.006-1.413.248-.694.248-1.289.173-1.413-.074-.124-.272-.198-.57-.347m-5.421 7.403h-.004a9.87 9.87 0 01-5.031-1.378l-.361-.214-3.741.982.998-3.648-.235-.374a9.86 9.86 0 01-1.51-5.26c.001-5.45 4.436-9.884 9.888-9.884 2.64 0 5.122 1.03 6.988 2.898a9.825 9.825 0 012.893 6.994c-.003 5.45-4.437 9.884-9.885 9.884m8.413-18.297A11.815 11.815 0 0012.05 0C5.495 0 .16 5.335.157 11.892c0 2.096.547 4.142 1.588 5.945L.057 24l6.305-1.654a11.882 11.882 0 005.683 1.448h.005c6.554 0 11.89-5.335 11.893-11.893a11.821 11.821 0 00-3.48-8.413z"/>
    </svg>`,
    'Email': `<svg class="w-3.5 h-3.5 text-blue-400 shrink-0" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24">
      <path d="M3 8l7.89 5.26a2 2 0 002.22 0L21 8M5 19h14a2 2 0 002-2V7a2 2 0 00-2-2H5a2 2 0 00-2 2v10a2 2 0 002 2z"/>
    </svg>`,
    'Facebook': `<svg class="w-3.5 h-3.5 text-indigo-400 shrink-0" fill="currentColor" viewBox="0 0 24 24">
      <path d="M24 12.073c0-6.627-5.373-12-12-12s-12 5.373-12 12c0 5.99 4.388 10.954 10.125 11.854v-8.385H7.078v-3.47h3.047V9.43c0-3.007 1.792-4.669 4.533-4.669 1.312 0 2.686.235 2.686.235v2.953H15.83c-1.491 0-1.956.925-1.956 1.874v2.25h3.328l-.532 3.47h-2.796v8.385C19.612 23.027 24 18.062 24 12.073z"/>
    </svg>`,
  };

  const contactRows = Object.entries(contact).map(([label, value]) => {
    const icon  = CONTACT_ICONS[label] || '';
    const isEmail = label === 'Email';
    const isFb    = label === 'Facebook';
    const href    = isEmail ? `mailto:${value}` : isFb ? `https://${value.replace(/^https?:\/\//, '')}` : null;
    const valueHtml = href
      ? `<a href="${escHtml(href)}" target="_blank" rel="noopener"
              class="text-blue-400 hover:text-blue-300 hover:underline transition-colors">
           ${escHtml(value)}
         </a>`
      : `<span class="text-gray-200">${escHtml(value)}</span>`;
    return `<div class="flex items-center gap-2">
      ${icon}
      <span class="text-gray-500 text-xs w-16 shrink-0">${escHtml(label)}</span>
      <span class="text-xs">${valueHtml}</span>
    </div>`;
  }).join('');

  const card = document.createElement('div');
  card.className = 'rounded-2xl rounded-tl-sm overflow-hidden border border-surface-border max-w-[80%] lg:max-w-[70%] animate-fade-in';

  card.innerHTML = `
    <!-- Header -->
    <div class="bg-gradient-to-r from-brand/25 to-purple-500/10 border-b border-surface-border px-4 py-3 flex items-center gap-3">
      <div class="w-8 h-8 rounded-full bg-brand/20 border border-brand/40 flex items-center justify-center shrink-0">
        <svg class="w-4 h-4 text-brand" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24">
          <path d="M19 21V5a2 2 0 00-2-2H7a2 2 0 00-2 2v16m14 0h2m-2 0h-5m-9 0H3m2 0h5M9 7h1m-1 4h1m4-4h1m-1 4h1m-5 10v-5a1 1 0 011-1h2a1 1 0 011 1v5m-4 0h4"/>
        </svg>
      </div>
      <div>
        <p class="text-white font-bold text-sm leading-tight">${escHtml(d.title)}</p>
        <p class="text-brand/70 text-xs">Official Company Profile</p>
      </div>
    </div>

    <!-- Description -->
    ${ d.description ? `
    <div class="bg-surface-raised px-4 py-3 border-b border-surface-border">
      <p class="text-gray-300 text-xs leading-relaxed">${escHtml(d.description)}</p>
    </div>` : '' }

    <!-- Certifications -->
    ${ certs.length ? `
    <div class="bg-surface-raised px-4 py-3 border-b border-surface-border">
      <p class="text-gray-500 text-xs uppercase tracking-wider font-medium mb-2">🏆 Awards &amp; Certifications</p>
      <div class="flex flex-wrap gap-1.5">${certBadges}</div>
    </div>` : '' }

    <!-- Contact -->
    ${ Object.keys(contact).length ? `
    <div class="bg-surface px-4 py-3">
      <p class="text-gray-500 text-xs uppercase tracking-wider font-medium mb-2.5">📞 Contact Us</p>
      <div class="flex flex-col gap-2">${contactRows}</div>
    </div>` : '' }`;

  appendBotBubble(card);
}

/** Render a booking_list dict as a column of user-booking cards. */
function renderBookingList(response) {
  const bookings = response.data || [];
  const container = document.createElement('div');
  container.className = 'flex flex-col gap-2 max-w-[82%] lg:max-w-[72%] animate-fade-in';

  // Intro label
  if (response.message) {
    const label = document.createElement('p');
    label.className = 'text-gray-400 text-xs font-medium uppercase tracking-wider px-1 mb-1';
    label.textContent = response.message;
    container.appendChild(label);
  }

  bookings.forEach((b, idx) => {
    // Status badge colours
    const statusRaw = (b.status || 'pending').toLowerCase();
    const statusMap = {
      confirmed: { cls: 'bg-green-500/20 text-green-300 border-green-500/30',  label: '✅ Confirmed' },
      pending:   { cls: 'bg-amber-500/20  text-amber-300  border-amber-500/30', label: '⏳ Pending'   },
      cancelled: { cls: 'bg-red-500/20    text-red-300    border-red-500/30',   label: '❌ Cancelled' },
    };
    const { cls: statusCls, label: statusLabel } = statusMap[statusRaw] || statusMap.pending;

    const card = document.createElement('div');
    card.className = [
      'bg-surface-raised border border-surface-border rounded-2xl px-4 py-3',
      'hover:-translate-y-0.5 hover:border-brand/40 transition-all duration-200',
    ].join(' ');

    card.innerHTML = `
      <!-- Header row: package name + status badge -->
      <div class="flex items-start justify-between gap-2 mb-2">
        <span class="text-gray-100 font-bold text-sm leading-snug">${escHtml(b.package_name)}</span>
        <span class="shrink-0 text-xs font-semibold px-2 py-0.5 rounded-full border ${statusCls}">
          ${statusLabel}
        </span>
      </div>
      <!-- Detail grid -->
      <div class="grid grid-cols-2 gap-x-4 gap-y-1 text-xs">
        <span class="text-gray-500">📅 Travel Date</span>
        <span class="text-gray-200">${escHtml(b.travel_date || '—')}</span>

        <span class="text-gray-500">👥 Travellers</span>
        <span class="text-gray-200">${escHtml(String(b.pax_count || '—'))}</span>

        <span class="text-gray-500">🏷️ Travel Type</span>
        <span class="text-purple-300 font-medium">${escHtml(b.travel_type || '—')}</span>

        ${b.remarks ? `
        <span class="text-gray-500">📝 Remarks</span>
        <span class="text-gray-400 italic col-span-1">${escHtml(b.remarks)}</span>` : ''}
      </div>`;
    container.appendChild(card);
  });

  appendBotBubble(container);
}

/**
 * Render a user_profile dict as a sleek ID-card style panel.
 */
function renderUserProfile(response) {
  const d = response.data || {};
  const fullName  = `${d.first_name || ''} ${d.last_name || ''}`.trim() || 'User';
  const initial   = fullName.charAt(0).toUpperCase();
  // Format member-since date
  const memberSince = d.created_at
    ? new Date(d.created_at).toLocaleDateString('en-GB', { year: 'numeric', month: 'long', day: 'numeric' })
    : null;

  const card = document.createElement('div');
  card.className = 'rounded-2xl rounded-tl-sm overflow-hidden border border-surface-border max-w-[70%] lg:max-w-[60%] animate-fade-in';

  card.innerHTML = `
    <!-- Gradient header with avatar -->
    <div class="bg-gradient-to-r from-brand/30 to-purple-600/15 border-b border-surface-border px-5 py-4 flex items-center gap-4">
      <!-- Avatar circle -->
      <div class="w-12 h-12 rounded-full bg-brand/30 border-2 border-brand/50
                  flex items-center justify-center shrink-0 text-brand font-bold text-xl">
        ${initial}
      </div>
      <div>
        <p class="text-white font-bold text-sm leading-tight">${escHtml(fullName)}</p>
        <p class="text-brand/70 text-xs mt-0.5">Verified Account</p>
      </div>
    </div>

    <!-- Profile fields -->
    <div class="bg-surface-raised px-5 py-3 space-y-2.5">

      <div class="flex items-center gap-3">
        <svg class="w-3.5 h-3.5 text-gray-500 shrink-0" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24">
          <path d="M20 21v-2a4 4 0 00-4-4H8a4 4 0 00-4 4v2"/><circle cx="12" cy="7" r="4"/>
        </svg>
        <span class="text-gray-500 text-xs w-20 shrink-0">Full Name</span>
        <span class="text-gray-100 text-xs font-medium">${escHtml(fullName)}</span>
      </div>

      <div class="flex items-center gap-3">
        <svg class="w-3.5 h-3.5 text-blue-400 shrink-0" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24">
          <path d="M3 8l7.89 5.26a2 2 0 002.22 0L21 8M5 19h14a2 2 0 002-2V7a2 2 0 00-2-2H5a2 2 0 00-2 2v10a2 2 0 002 2z"/>
        </svg>
        <span class="text-gray-500 text-xs w-20 shrink-0">Email</span>
        <a href="mailto:${escHtml(d.email || '')}"
           class="text-blue-400 hover:text-blue-300 hover:underline transition-colors text-xs">
          ${escHtml(d.email || '—')}
        </a>
      </div>

      ${memberSince ? `
      <div class="flex items-center gap-3">
        <svg class="w-3.5 h-3.5 text-gray-500 shrink-0" fill="none" stroke="currentColor" stroke-width="2" viewBox="0 0 24 24">
          <rect x="3" y="4" width="18" height="18" rx="2" ry="2"/><line x1="16" y1="2" x2="16" y2="6"/><line x1="8" y1="2" x2="8" y2="6"/><line x1="3" y1="10" x2="21" y2="10"/>
        </svg>
        <span class="text-gray-500 text-xs w-20 shrink-0">Member Since</span>
        <span class="text-gray-300 text-xs">${escHtml(memberSince)}</span>
      </div>` : ''}

    </div>`;

  appendBotBubble(card);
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
    case 'package_list':
      renderPackageList(response);
      break;
    case 'company_info':
      renderCompanyInfo(response);
      break;
    case 'booking_list':
      renderBookingList(response);
      break;
    case 'user_profile':
      renderUserProfile(response);
      break;
    case 'text':
    default:
      renderText(response.message);
      break;
  }
}

// ── Suggestions ────────────────────────────────────────────
function clearSuggestions() {
  const container = document.getElementById('suggestion-container');
  if (container) container.innerHTML = '';
}

function renderSuggestions(suggestions) {
  clearSuggestions();
  const container = document.getElementById('suggestion-container');
  if (!container || !suggestions || suggestions.length === 0) return;
  
  suggestions.forEach(sug => {
    const pill = document.createElement('button');
    pill.className = 'border border-surface-border text-gray-300 rounded-full px-3 py-1.5 text-xs hover:bg-white/5 cursor-pointer transition-colors whitespace-nowrap active:scale-95';
    pill.textContent = sug;
    pill.onclick = () => {
      document.getElementById('chat-input').value = sug;
      sendMessage();
    };
    container.appendChild(pill);
  });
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
  if (typeof clearSuggestions === 'function') clearSuggestions();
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
    if (result.response && result.response.suggestions) {
      renderSuggestions(result.response.suggestions);
    }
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

// ── Booking Confirmation Button Handler (Event Delegation) ─────
/**
 * When a booking confirmation button is clicked, we handle it here instead of
 * relying on inline onclick attributes. This ensures proper handling of dynamically
 * rendered elements.
 */
document.addEventListener('click', async (event) => {
  const btn = event.target.closest('.booking-confirm-btn');
  if (!btn) return;

  const action = btn.dataset.action; // 'confirm' or 'cancel'
  btn.disabled = true;
  btn.style.opacity = '0.6';

  try {
    // Determine the message to send
    const message = action === 'confirm' ? 'yes' : 'no';

    // Send message to bot via the same path as sendMessage()
    appendMessage(message, 'user');
    showTyping();

    const token = loadToken();
    const result = await eel.get_bot_response_js(message, token, currentConversationId)();
    hideTyping();

    // Update conversation tracking
    if (result.conversation_id && result.conversation_id !== currentConversationId) {
      currentConversationId = result.conversation_id;
      const btnExport = document.getElementById('btn-export');
      if (btnExport) btnExport.classList.remove('hidden');
      loadHistoryList();
      highlightHistoryItem(currentConversationId);
    }

    renderBotResponse(result.response);
  } catch (err) {
    hideTyping();
    renderText('⚠️ Booking confirmation failed. Please try again.');
    console.error('[Nexus] bookingConfirmBtn error:', err);
  } finally {
    btn.disabled = false;
    btn.style.opacity = '1';
  }
});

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
