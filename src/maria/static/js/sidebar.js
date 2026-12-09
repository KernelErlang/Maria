// The sidebar: conversations grouped by when they were last touched, search, dreams, the archived shelf,
// the panel buttons and the state of her vessel.

import { get, post, patch, pickFile, readFileText } from './api.js';
import { icon } from './icons.js';
import { sigil } from './art.js';
import { h, $, iconEl, iconButton, menu, toast, toastError, debounce, relTime, promptDialog } from './ui.js';
import { state, emit, on, modelLabel, localityOf, saveLocal, loadLocal } from './state.js';
import { openConversation, newConversation, renameConversation, archiveConversation, deleteConversation, persistDreams } from './chat.js';

let list;
let query = '';
let showArchived = false;
let archived = [];

export function initSidebar() {
  list = $('#conv-list');
  $('#brand').innerHTML = `${sigil(38, { animated: true })}<span class="wordmark"><b>MARIA</b><small>of the Astral Clocktower</small></span>`;
  $('#brand').addEventListener('click', () => newConversation());
  $('#new-chat').addEventListener('click', () => { newConversation(); closeOnMobile(); });
  $('#new-dream').addEventListener('click', () => { newConversation({ dream: true }); closeOnMobile(); });
  $('#sb-collapse').addEventListener('click', () => toggleSidebar(false));
  $('#sb-toggle').addEventListener('click', () => toggleSidebar());
  $('#scrim').addEventListener('click', () => toggleSidebar(false));
  const search = $('#sb-search');
  const refetch = debounce(() => refresh(), 220);
  search.addEventListener('input', () => { query = search.value.trim(); refetch(); });
  search.addEventListener('keydown', (event) => {
    if (event.key === 'Enter' && query) { event.preventDefault(); emit('search', query); }
    if (event.key === 'Escape' && search.value) { event.stopPropagation(); search.value = ''; query = ''; refresh(); }
  });
  document.querySelectorAll('.nav-btn[data-panel]').forEach((b) => b.addEventListener('click', () => { emit('open-panel', { name: b.dataset.panel }); closeOnMobile(); }));
  $('#vessel-status').addEventListener('click', () => emit('open-panel', { name: 'workshop', tab: 'vessels' }));
  list.addEventListener('click', onListClick);
  list.addEventListener('contextmenu', onContextMenu);
  on('conversations-changed', () => refresh());
  on('conversation-opened', () => paint());
  on('run', () => paint());
  on('status', () => paintStatus());
  on('settings', () => paintStatus());
  on('models', () => paintStatus());
  on('badges', () => paintBadges());
  if (loadLocal('sidebar-collapsed', false) && window.innerWidth > 860) $('#app').classList.add('sidebar-collapsed');
  paint();
  paintStatus();
}

export function toggleSidebar(force) {
  const app = $('#app');
  const mobile = window.innerWidth <= 860;
  if (mobile) {
    const open = force ?? !app.classList.contains('sidebar-open');
    app.classList.toggle('sidebar-open', open);
    app.classList.remove('sidebar-collapsed');
    if (open) setTimeout(() => $('#sb-search')?.focus({ preventScroll: true }), 200);
  } else {
    const collapsed = force === undefined ? !app.classList.contains('sidebar-collapsed') : !force;
    app.classList.toggle('sidebar-collapsed', collapsed);
    saveLocal('sidebar-collapsed', collapsed);
  }
}

function closeOnMobile() {
  if (window.innerWidth <= 860) toggleSidebar(false);
}

export async function refresh() {
  try {
    const data = await get('/api/conversations', { q: query || undefined });
    state.conversations = data.conversations || [];
    if (showArchived) archived = (await get('/api/conversations', { archived: true, q: query || undefined })).conversations || [];
  } catch { /* the event stream will tell us when she is back */ }
  paint();
}

function groupOf(c) {
  if (c.pinned) return 'Pinned';
  const now = new Date();
  const start = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime() / 1000;
  const t = c.updated || c.created || 0;
  if (t >= start) return 'Today';
  if (t >= start - 86400) return 'Yesterday';
  if (t >= start - 6 * 86400) return 'This week';
  if (t >= start - 29 * 86400) return 'This month';
  return 'Long ago';
}

function paint() {
  if (!list) return;
  const active = state.conversation?.id;
  const runningId = state.run?.conversationId;
  const frag = document.createDocumentFragment();
  const dreams = state.dreams.filter((d) => !query || (d.title || '').toLowerCase().includes(query.toLowerCase()));
  if (dreams.length) {
    frag.append(h('div', { class: 'conv-group-title' }, 'Dreams'));
    dreams.forEach((d) => frag.append(item({ ...d, dream: true }, active, runningId)));
  }
  const groups = new Map();
  for (const c of state.conversations) {
    const g = groupOf(c);
    if (!groups.has(g)) groups.set(g, []);
    groups.get(g).push(c);
  }
  for (const [name, items] of groups) {
    frag.append(h('div', { class: 'conv-group-title' }, name));
    items.forEach((c) => frag.append(item(c, active, runningId)));
  }
  if (!state.conversations.length && !dreams.length) {
    frag.append(h('div', { class: 'conv-empty' }, query ? 'No conversation answers to that name.' : 'No conversations yet. Speak, and the first is written.'));
  }
  frag.append(h('div', { class: 'row', style: { justifyContent: 'space-between', padding: '.8rem .5rem 0', fontSize: '.82rem' } },
    h('button', { type: 'button', class: 'btn btn-ghost btn-sm', onclick: async () => { showArchived = !showArchived; await refresh(); } },
      iconEl('archive'), showArchived ? 'Hide archived' : 'Show archived'),
    h('button', { type: 'button', class: 'btn btn-ghost btn-sm', onclick: importConversation, title: 'Import a conversation exported from Maria (JSON)' }, iconEl('upload'), 'Import')));
  if (showArchived) {
    frag.append(h('div', { class: 'conv-group-title' }, 'Archived'));
    if (!archived.length) frag.append(h('div', { class: 'conv-empty' }, 'The archive shelf is empty.'));
    archived.forEach((c) => frag.append(item({ ...c, archived: true }, active, runningId)));
  }
  list.replaceChildren(frag);
}

function item(c, active, runningId) {
  const untitled = !c.title;
  return h('div', {
    class: ['conv-item', c.id === active && 'active', c.dream && 'dream'], role: 'link', tabindex: '0', dataset: { id: c.id, archived: c.archived ? '1' : '' },
    title: `${c.title || 'Untitled'}${c.updated ? ` · ${relTime(c.updated)}` : ''}`, 'aria-current': c.id === active ? 'page' : null,
    onkeydown: (event) => { if (event.key === 'Enter') { openConversation(c.id); closeOnMobile(); } },
  },
  h('span', { class: ['conv-title', untitled && 'untitled'] }, c.title || (c.dream ? 'A dream' : 'Untitled')),
  h('span', { class: 'conv-flags' },
    c.id === runningId ? h('span', { class: 'live', 'data-tip': 'She is answering', html: icon('drop') }) : null,
    c.veil === 'veiled' ? h('span', { 'data-tip': 'Veiled: local vessels only', html: icon('lock') }) : null,
    c.model ? h('span', { 'data-tip': `Vessel: ${c.model}`, html: icon(localityOf(c.model) === 'local' ? 'candle' : 'cloud') }) : null,
    c.origin === 'ritual' ? h('span', { 'data-tip': 'Kept by a ritual', html: icon('ritual') }) : null),
  h('span', { class: 'conv-actions' },
    iconButton('more', 'More', (event) => { event.stopPropagation(); itemMenu(event.currentTarget, c); })));
}

function onListClick(event) {
  const el = event.target.closest('.conv-item');
  if (!el || event.target.closest('.conv-actions')) return;
  openConversation(el.dataset.id);
  closeOnMobile();
}

function onContextMenu(event) {
  const el = event.target.closest('.conv-item');
  if (!el) return;
  event.preventDefault();
  const c = [...state.conversations, ...archived, ...state.dreams.map((d) => ({ ...d, dream: true }))].find((x) => x.id === el.dataset.id);
  if (c) itemMenu({ x: event.clientX, y: event.clientY }, { ...c, archived: el.dataset.archived === '1' });
}

function itemMenu(anchor, c) {
  menu(anchor, [
    { label: 'Open', icon: 'chevronRight', onClick: () => { openConversation(c.id); closeOnMobile(); } },
    { label: 'Rename', icon: 'edit', onClick: async () => {
      const value = await promptDialog('Rename the conversation', { value: c.title || '' });
      if (value !== null) renameConversation(c.id, value.trim());
    } },
    !c.dream ? { label: c.pinned ? 'Unpin' : 'Pin to the top', icon: 'pin', onClick: async () => {
      try { await patch(`/api/conversations/${c.id}`, { pinned: !c.pinned }); refresh(); } catch (error) { toastError(error); }
    } } : null,
    !c.dream ? { label: c.archived ? 'Restore from the archive' : 'Archive', icon: 'archive', onClick: () => archiveConversation(c.id, !c.archived) } : null,
    { sep: true },
    { label: 'Delete', icon: 'trash', danger: true, onClick: () => deleteConversation(c.id) },
  ]);
}

async function importConversation() {
  const file = await pickFile('application/json,.json');
  if (!file) return;
  try {
    const payload = JSON.parse(await readFileText(file));
    const conversation = await post('/api/conversations/import', payload);
    toast(`Imported “${conversation.title || 'a conversation'}”.`, { kind: 'ok' });
    await refresh();
    openConversation(conversation.id);
  } catch (error) {
    toastError(error instanceof SyntaxError ? new Error('That file is not JSON.') : error, 'Import failed');
  }
}

function paintStatus() {
  const el = $('#vessel-status');
  if (!el || !state.settings) return;
  const ref = state.settings.active_model;
  const ok = state.status?.active_model_ok !== false;
  const locality = localityOf(ref);
  el.replaceChildren(h('span', { class: `dot ${state.online ? (ok ? 'ok' : 'warn') : 'err'}` }),
    h('span', { class: 'grow ellipsis' }, state.online ? modelLabel(ref) : 'She has gone quiet…'),
    h('span', { class: `loc ${locality}` }, locality));
  el.setAttribute('data-tip', state.online ? `Default vessel: ${ref}${ok ? '' : `\n⚠ ${state.status?.active_model_problem || 'unavailable'}`}\nClick to tend the vessels.`
    : 'The connection to the maria server was lost. Reconnecting…');
}

export function paintBadges() {
  const journal = document.querySelector('.nav-btn[data-panel="journal"]');
  const pending = state.memoryStats?.pending || 0;
  journal?.querySelector('.badge-dot')?.remove();
  if (pending) journal?.append(h('span', { class: 'badge-dot', 'data-tip': `${pending} memories await your blessing` }, String(pending)));
}

export function addDream(dream) {
  state.dreams.unshift(dream);
  persistDreams();
  paint();
}
