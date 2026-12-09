// Maria's front door: bootstrap, the live event stream, global shortcuts and wiring between the parts.

import { get, patch, post, connectEvents, download } from './api.js';
import { state, emit, on } from './state.js';
import { $, h, iconEl, installTooltips, toast, toastError, handleEscape, overlayOpen, copyText, modal, debounce, confirmDialog } from './ui.js';
import { applyAppearance, particles, startClock } from './effects.js';
import {
  initChat, openConversation, newConversation, updateHeader, stop, send, closeApproval, approvalCard, approvalTitle,
  textOf, notify, showSuggestions, persistDreams,
} from './chat.js';
import { initComposer, focusEnd, managePrompts } from './composer.js';
import { initSidebar, toggleSidebar, refresh as refreshSidebar, paintBadges } from './sidebar.js';
import { openPanel } from './panels.js';
import { openWorkshop } from './workshop.js';
import { openPalette, openSearch, showShortcuts } from './palette.js';
import { openGuide } from './guide.js';
import { startOnboarding } from './onboarding.js';
import { speak, stopSpeaking, speakingNow } from './voice.js';
import { sound } from './effects.js';

async function boot() {
  paintIcons();
  installTooltips();
  particles.attach($('#particles'));
  let data;
  try {
    data = await get('/api/bootstrap');
  } catch (error) {
    fatal(error);
    return;
  }
  Object.assign(state, {
    settings: data.settings, status: data.status, conversations: data.conversations || [], greeting: data.greeting,
    intensityNames: data.intensity_names || [], memoryKinds: data.memory_kinds || [], catalog: data.catalog || [],
    prompts: data.prompts || [], rituals: data.rituals || [], models: data.models || [], memoryStats: data.status?.memory || null,
  });
  try { state.dreams = JSON.parse(sessionStorage.getItem('maria:dreams') || '[]'); } catch { state.dreams = []; }
  applyAppearance(state.settings.ui);
  startClock();
  initChat();
  initComposer();
  initSidebar();
  paintBadges();
  wire();
  keyboard();
  for (const approval of data.approvals || []) globalApproval(approval);
  const routed = await route(location.hash, { quiet: true });
  if (!routed) newConversation();
  document.body.classList.add('ready');
  connect();
  const exposed = data.status?.privacy?.problems || [];
  if (exposed.length) {
    toast(`Others may be able to open some of Maria's files. ${exposed[0]} Run “maria doctor --repair” to make her folders private again.`,
      { kind: 'warn', timeout: 20000 });
  }
  if (!state.settings.onboarded) startOnboarding();
  registerServiceWorker();
  setInterval(refreshStatus, 60000);
  window.addEventListener('hashchange', () => route(location.hash));
}

// Static buttons in index.html name their icon in data-icon; paint them before anything else is drawn.
function paintIcons() {
  document.querySelectorAll('[data-icon]').forEach((el) => {
    el.prepend(iconEl(el.dataset.icon));
    el.removeAttribute('data-icon');
  });
}

// #c/<id> opens a conversation; #new and #dream begin one (the installed app's shortcuts use these);
// #journal, #archive, #covenants, #rituals and #workshop open her rooms. Returns true when a conversation was chosen.
async function route(hash, { quiet = false } = {}) {
  const conversation = /^#c\/(.+)$/.exec(hash || '');
  if (conversation) {
    const id = decodeURIComponent(conversation[1]);
    if (id !== state.conversation?.id) await openConversation(id, { quiet });
    return true;
  }
  if (hash === '#dream' || hash === '#new') {
    newConversation({ dream: hash === '#dream' });
    history.replaceState(null, '', location.pathname);
    return true;
  }
  const room = /^#(journal|archive|covenants|rituals|workshop)$/.exec(hash || '');
  if (room) {
    history.replaceState(null, '', location.pathname);
    setTimeout(() => emit('open-panel', { name: room[1] }), 0);
  }
  return false;
}

function fatal(error) {
  const locked = error.status === 401;
  document.getElementById('thread-inner').replaceChildren(h('div', { class: 'hero' },
    h('h2', { class: 'hero-greeting' }, locked ? 'She does not recognise you.' : 'The clocktower is silent.'),
    h('p', { class: 'muted' }, locked ? 'Open Maria from the maria command (or its desktop shortcut) so she can let you in.'
      : `She could not be reached: ${error.message}. Is the maria server running?`),
    h('button', { type: 'button', class: 'btn btn-primary', onclick: () => location.reload() }, iconEl('refresh'), 'Try again')));
}

async function refreshStatus() {
  try {
    state.status = await get('/api/status');
    state.memoryStats = state.status.memory;
    emit('status', state.status);
    paintBadges();
  } catch { /* offline: the event stream reports it */ }
}

const refreshSettings = debounce(async () => {
  try {
    state.settings = await get('/api/settings');
    emit('settings', state.settings);
  } catch { /* keep */ }
}, 150);

const refreshModelsSoon = debounce(async () => {
  try { state.models = (await get('/api/models')).models || []; emit('models', state.models); } catch { /* keep */ }
}, 300);

const refreshPrompts = async () => {
  try { state.prompts = (await get('/api/prompts')).prompts || []; emit('prompts-loaded'); } catch { /* keep */ }
};

// -- wiring between parts ---------------------------------------------------------------------------------------
function wire() {
  on('settings', (settings) => { if (settings?.ui) applyAppearance(settings.ui); refreshModelsSoon(); });
  on('settings-changed', () => refreshSettings());
  on('settings-patch', async (value) => {
    try { state.settings = await patch('/api/settings', value); emit('settings', state.settings); } catch (error) { toastError(error); }
  });
  on('open-panel', (options) => {
    if (options?.name === 'workshop') openWorkshop(options.tab);
    else openPanel(options || {});
  });
  on('toggle-sidebar', () => toggleSidebar());
  on('palette', () => openPalette());
  on('guide', (topic) => openGuide(typeof topic === 'string' ? topic : undefined));
  $('#help-btn')?.addEventListener('click', () => openGuide());
  on('search', (q) => openSearch(q || ''));
  on('shortcuts', () => showShortcuts());
  on('onboarding', () => startOnboarding());
  on('prompts-changed', () => refreshPrompts());
  on('prompts-manage', () => managePrompts());
  on('onboarded', () => { refreshStatus(); if (!state.messages.length) newConversation(); });
  on('export', (format) => {
    if (!state.conversation) return;
    download(`/api/conversations/${state.conversation.id}/export`, `conversation.${format}`, { format }).catch(toastError);
  });
  on('approval-closed', ({ id }) => globalToasts.get(id)?.close());
  on('rest', () => letHerRest());
}

// "Let her rest": stop the server from the window, for launches that have no terminal (desktop shortcuts).
async function letHerRest() {
  const busy = (state.status?.runs || []).length;
  const ok = await confirmDialog(
    `She will stop her server and this window will fall quiet.${busy ? ' An answer still being written will be cut short.' : ''} Everything already saved is kept. Wake her again with her shortcut or the maria command.`,
    { title: 'Let her rest?', ok: 'Let her rest', cancel: 'Not yet', iconName: 'moon' });
  if (!ok) return;
  try {
    await post('/api/rest');
  } catch (error) {
    toastError(error);
    return;
  }
  state.resting = true;
  offlineToast?.close();
  offlineToast = null;
  document.body.classList.add('resting');
  document.getElementById('thread-inner').replaceChildren(h('div', { class: 'hero' },
    h('h2', { class: 'hero-greeting' }, 'She rests.'),
    h('p', { class: 'muted' }, 'The clocktower is quiet. You may close this window; wake her again with her shortcut or the maria command.'),
    h('button', { type: 'button', class: 'btn btn-ghost', onclick: () => location.reload() }, iconEl('refresh'), 'She is awake again')));
}

// -- the live event stream ----------------------------------------------------------------------------------------
let offlineToast = null;
function connect() {
  connectEvents({
    onStatus: (online) => {
      if (online === 'locked') {
        toast('She no longer recognises this window. Open Maria again from the maria command.', { kind: 'error', timeout: 0 });
        return;
      }
      const was = state.online;
      state.online = online;
      emit('status', state.status);
      if (!online) {
        if (state.resting) return;
        offlineToast = offlineToast || toast('The connection to the maria server is lost. Reconnecting…', { kind: 'warn', timeout: 0, iconName: 'hourglass' });
      } else {
        offlineToast?.close();
        offlineToast = null;
        if (was === false) {
          toast('She is back.', { kind: 'ok', timeout: 2000 });
          refreshSettings();
          refreshSidebar();
          refreshStatus();
        }
      }
    },
    onEvent: onBus,
  });
}

const sidebarSoon = debounce(() => refreshSidebar(), 300);
const statusSoon = debounce(() => refreshStatus(), 800);

function onBus({ event, data }) {
  switch (event) {
    case 'settings':
      refreshSettings();
      break;
    case 'conversation': {
      if (state.conversation?.id === data.id) {
        const { id, ...rest } = data;
        Object.assign(state.conversation, rest);
        updateHeader();
      }
      const dream = state.dreams.find((d) => d.id === data.id);
      if (dream && data.title) { dream.title = data.title; persistDreams(); }
      sidebarSoon();
      break;
    }
    case 'conversation_deleted':
      if (state.conversation?.id === data.id && !state.run) newConversation();
      sidebarSoon();
      break;
    case 'approval':
      if (!(state.run && state.run.id && state.run.id === data.run_id)) globalApproval(data);
      break;
    case 'approval_closed':
      closeApproval(data.id, data.decision);
      break;
    case 'suggestions':
      if (state.conversation?.id === data.conversation_id) showSuggestions(data.message_id, data.items);
      break;
    case 'reflection':
      statusSoon();
      emit('memories-changed');
      if (data.added || data.updated) {
        toast(data.pending ? `She would inscribe ${data.added} new memor${data.added === 1 ? 'y' : 'ies'}; they await your blessing.`
          : `She inscribed ${data.added} new and revised ${data.updated} memor${data.added + data.updated === 1 ? 'y' : 'ies'}.`,
        { iconName: 'brain', actions: [{ label: 'Open her journal', onClick: () => emit('open-panel', { name: 'journal', tab: data.pending ? 'pending' : 'memories' }) }] });
      }
      break;
    case 'memory_added':
    case 'memory_updated':
    case 'memory_forgotten':
    case 'journal_synced':
      statusSoon();
      emit('memories-changed');
      break;
    case 'notes_changed':
      emit('notes-changed');
      break;
    case 'mcp_status':
      emit('mcp-changed');
      if (data.state === 'failed') toast(`The covenant “${data.name}” failed: ${data.error || 'see Covenants'}.`, { kind: 'warn', actions: [{ label: 'Covenants', onClick: () => emit('open-panel', { name: 'covenants' }) }] });
      break;
    case 'mcp_error':
      toast(data.error, { kind: 'error', title: 'Covenants' });
      break;
    case 'ritual_started':
      toast(`The ritual “${data.title}” begins.`, { iconName: 'ritual', timeout: 3000 });
      sidebarSoon();
      break;
    case 'ritual_done':
      emit('rituals-changed');
      sidebarSoon();
      if (state.conversation?.id === data.conversation_id && !state.run) openConversation(data.conversation_id, { quiet: true });
      toast(`${data.title}: ${data.status === 'ok' ? 'performed' : data.status}.`, {
        kind: data.status === 'ok' ? 'ok' : 'warn', iconName: 'ritual',
        actions: data.conversation_id ? [{ label: 'Read it', onClick: () => openConversation(data.conversation_id) }] : [],
      });
      notify(`Ritual: ${data.title}`, data.preview || '');
      break;
    case 'background_error':
      console.warn('[maria] background work failed:', data.error);
      break;
    default:
      break;
  }
}

// -- approvals that arrive outside the open answer ------------------------------------------------------------------
const globalToasts = new Map();
function globalApproval(record) {
  if (globalToasts.has(record.id) || document.querySelector(`.approval[data-approval-id="${CSS.escape(record.id)}"]`)) return;
  if (state.run && record.conversation_id && record.conversation_id === state.run.conversationId) return;
  state.approvals.set(record.id, record);
  const t = toast(approvalTitle(record), {
    title: 'SHE ASKS YOUR WORD', iconName: 'bell', timeout: 0,
    actions: [{ label: 'Review', kind: 'primary', onClick: () => { reviewApproval(record); return false; } },
      record.conversation_id ? { label: 'Open the conversation', onClick: () => openConversation(record.conversation_id) } : null].filter(Boolean),
  });
  globalToasts.set(record.id, t);
  notify('Maria asks for your word', approvalTitle(record));
  sound.chime(392);
}

function reviewApproval(record) {
  const m = modal({ title: 'She asks your word', iconName: 'bell', wide: true, body: approvalCard(record) });
  const off = on('approval-closed', ({ id }) => { if (id === record.id) { off(); setTimeout(() => m.close(), 600); } });
}

// -- keyboard -------------------------------------------------------------------------------------------------------------
function keyboard() {
  document.addEventListener('keydown', (event) => {
    const mod = event.ctrlKey || event.metaKey;
    const key = event.key.toLowerCase();
    const typing = event.target.closest?.('input, textarea, select, [contenteditable="true"]');
    if (event.key === 'Escape') {
      if (handleEscape()) { event.preventDefault(); return; }
      if (speakingNow()) { stopSpeaking(); event.preventDefault(); return; }
      if (state.run) { stop(); event.preventDefault(); return; }
      if (document.querySelector('#app.sidebar-open')) { toggleSidebar(false); return; }
      return;
    }
    if (event.key === 'F1') { event.preventDefault(); openGuide(); return; }
    if (mod && key === 'k') { event.preventDefault(); openPalette(); return; }
    if (mod && event.shiftKey && key === 'o') { event.preventDefault(); newConversation(); return; }
    if (mod && event.shiftKey && key === 'd') { event.preventDefault(); newConversation({ dream: true }); return; }
    if (mod && event.shiftKey && key === 'f') { event.preventDefault(); openSearch(); return; }
    if (mod && event.shiftKey && key === 'c' && !String(window.getSelection?.() || '')) {
      const last = lastAnswer();
      if (last) { event.preventDefault(); copyText(textOf(last.content)).then((ok) => toast(ok ? 'Her last answer is on your clipboard.' : 'Copy refused.', { kind: 'ok', timeout: 1600 })); }
      return;
    }
    if (mod && event.shiftKey && key === 'r') { const last = lastAnswer(); if (last && !state.run) { event.preventDefault(); send({ regenerate: last.id }); } return; }
    if (mod && event.shiftKey && key === 's') {
      const last = lastAnswer();
      if (!last) return;
      event.preventDefault();
      if (speakingNow()) { stopSpeaking(); return; }
      const p = state.settings?.persona || {};
      speak(textOf(last.content), { id: last.id, voiceName: p.voice_name, rate: p.voice_rate, pitch: p.voice_pitch });
      return;
    }
    if (mod && key === 'b') { event.preventDefault(); toggleSidebar(); return; }
    if (mod && key === 'j') { event.preventDefault(); emit('open-panel', { name: 'journal' }); return; }
    if (mod && key === ',') { event.preventDefault(); emit('open-panel', { name: 'workshop' }); return; }
    if (mod && key === '/') { event.preventDefault(); showShortcuts(); return; }
    if (mod && key === 'l') { event.preventDefault(); focusEnd(); return; }
    if (event.altKey && (event.key === 'ArrowUp' || event.key === 'ArrowDown') && !typing) {
      event.preventDefault();
      const list = state.conversations;
      if (!list.length) return;
      const index = list.findIndex((c) => c.id === state.conversation?.id);
      const next = event.key === 'ArrowUp' ? Math.max(0, index - 1) : Math.min(list.length - 1, index + 1);
      if (list[next] && list[next].id !== state.conversation?.id) openConversation(list[next].id);
      return;
    }
    if (!typing && !mod && !event.altKey && !overlayOpen() && (event.key === '/' || (event.key.length === 1 && /\S/.test(event.key)))) {
      // typing anywhere lands in the composer
      const input = $('#input');
      if (document.activeElement !== input) {
        input.focus();
        if (event.key === '/' && !input.value) { event.preventDefault(); input.value = '/'; input.dispatchEvent(new Event('input')); }
      }
    }
  });
}

function lastAnswer() {
  return [...state.messages].reverse().find((m) => m.role === 'assistant');
}

// -- the service worker: lets the installed app show a gentle page when the server sleeps ------------------------------------
function registerServiceWorker() {
  if (!('serviceWorker' in navigator) || location.protocol === 'file:') return;
  navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch(() => { /* not essential */ });
}

boot();
