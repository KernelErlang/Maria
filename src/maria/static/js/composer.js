// The composer: where you write to her. Slash commands, attachments (drop, paste, pick), dictation,
// modes, incantations (saved prompts), per-conversation drafts and editing a sent message.

import { upload, post, del, download } from './api.js';
import { icon } from './icons.js';
import { h, $, iconEl, iconButton, toast, toastError, position, onEscape, promptDialog, fmtBytes, debounce, modal, button, confirmDialog } from './ui.js';
import { state, emit, on, ui, isDream, saveLocal, loadLocal, modelLabel } from './state.js';
import { send, stop, newConversation, setConversationField, compactNow, persistDreams, setHash, renderThread, updateHeader } from './chat.js';
import { Dictation, canDictate } from './voice.js';
import { THEMES } from './effects.js';

const MAX_FILES = 12;
const MAX_BYTES = 20 * 1024 * 1024;
const MODES = [
  { id: 'normal', label: 'Converse', icon: 'feather', tip: 'She chooses her own tools' },
  { id: 'ask', label: 'No tools', icon: 'ask', tip: 'Pure conversation: no tools, no searching' },
  { id: 'notes', label: 'Notes', icon: 'book', tip: 'Answer only from your notes, with verified quotations' },
  { id: 'web', label: 'Web', icon: 'globe', tip: 'Search the web first, then answer with sources' },
  { id: 'divide', label: 'Divide', icon: 'divide', tip: 'Split a large task into parts: the hardest go first to your strongest vessel, the rest to lighter ones' },
];

let input;
let tray;
let slash;
let sendBtn;
let attachments = [];
let editing = null;
let slashItems = [];
let slashIndex = 0;
let dictation = null;
let dictationBase = '';

const draftKey = () => `draft:${state.conversation?.id || (state.pending.dream ? 'dream' : 'new')}`;
const saveDraft = debounce(() => {
  if (editing) return;
  const value = input.value;
  if (value.trim()) saveLocal(draftKey(), value);
  else try { localStorage.removeItem(`maria:${draftKey()}`); } catch { /* ignore */ }
}, 400);

export function initComposer() {
  input = $('#input');
  tray = $('#attach-tray');
  slash = $('#slash-menu');
  sendBtn = $('#send');
  renderModes();
  input.addEventListener('input', () => { autogrow(); updateSlash(); updateSend(); saveDraft(); updateHint(); });
  input.addEventListener('keydown', onKey);
  input.addEventListener('paste', onPaste);
  input.addEventListener('blur', () => setTimeout(() => { if (!slash.contains(document.activeElement)) closeSlash(); }, 150));
  sendBtn.addEventListener('click', () => (state.run ? stop() : submit()));
  $('#attach').addEventListener('click', () => $('#file').click());
  $('#file').addEventListener('change', (event) => { addFiles([...event.target.files]); event.target.value = ''; });
  $('#incant').addEventListener('click', (event) => incantations(event.currentTarget));
  const mic = $('#mic');
  if (canDictate) {
    dictation = new Dictation({
      onText: (committed, interim) => { input.value = dictationBase + committed + interim; autogrow(); updateSend(); },
      onState: (active, error) => {
        mic.classList.toggle('recording', active);
        mic.setAttribute('aria-pressed', String(active));
        if (error && error !== 'no-speech' && error !== 'aborted') toast(`Dictation stopped: ${error}`, { kind: 'warn' });
      },
    });
    mic.addEventListener('click', () => {
      if (!dictation.active) dictationBase = input.value ? `${input.value.replace(/\s*$/, '')} ` : '';
      dictation.toggle();
      input.focus();
    });
  } else {
    mic.hidden = true;
  }
  const zone = $('#main');
  let depth = 0;
  zone.addEventListener('dragenter', (event) => { if (hasFiles(event)) { depth++; $('#composer').classList.add('dragover'); event.preventDefault(); } });
  zone.addEventListener('dragover', (event) => { if (hasFiles(event)) event.preventDefault(); });
  zone.addEventListener('dragleave', () => { depth = Math.max(0, depth - 1); if (!depth) $('#composer').classList.remove('dragover'); });
  zone.addEventListener('drop', (event) => {
    if (!hasFiles(event)) return;
    event.preventDefault();
    depth = 0;
    $('#composer').classList.remove('dragover');
    addFiles([...event.dataTransfer.files]);
  });
  on('run', () => updateSend());
  on('conversation-opened', () => { cancelEdit(false); restoreDraft(); renderModes(); renderNote(); });
  on('settings', () => { updateHint(); renderNote(); });
  on('composer:fill', ({ text, mode }) => { if (mode) setMode(mode); input.value = text; autogrow(); updateSend(); focusEnd(); });
  on('composer:mode', (mode) => { setMode(mode); focusEnd(); });
  on('composer:attach', () => $('#file').click());
  on('composer:focus', () => focusEnd());
  on('composer:edit', (message) => beginEdit(message));
  on('composer:restore', ({ text, attachments: items }) => {
    if (!input.value.trim()) input.value = text;
    if (items?.length && !attachments.length) { attachments = items; renderTray(); }
    autogrow(); updateSend();
  });
  restoreDraft();
  updateHint();
  renderNote();
}

const hasFiles = (event) => [...(event.dataTransfer?.types || [])].includes('Files');

export function focusEnd() {
  input.focus();
  input.setSelectionRange(input.value.length, input.value.length);
}

function autogrow() {
  input.style.height = 'auto';
  input.style.height = `${Math.min(input.scrollHeight + 2, Math.round(window.innerHeight * 0.4))}px`;
}

function updateSend() {
  const running = Boolean(state.run);
  const uploading = attachments.some((a) => a.status === 'uploading');
  sendBtn.classList.toggle('stop', running);
  sendBtn.innerHTML = icon(running ? 'stop' : 'send');
  sendBtn.setAttribute('aria-label', running ? 'Stop her (Esc)' : 'Send (Enter)');
  sendBtn.setAttribute('data-tip', running ? 'Stop her (Esc)' : uploading ? 'Waiting for attachments…' : 'Send');
  sendBtn.disabled = !running && (uploading || (!input.value.trim() && !attachments.some((a) => a.status === 'ready')));
}

function updateHint() {
  const hint = $('#composer-hint');
  if (!hint) return;
  const enter = ui().enter_to_send !== false;
  const chars = input.value.length;
  hint.textContent = chars > 2000 ? `≈ ${Math.round(chars / 4).toLocaleString()} tokens` : enter ? 'Enter to send · Shift Enter for a new line' : 'Ctrl Enter to send';
}

function renderNote() {
  const note = $('#composer-note');
  if (!note) return;
  const dream = state.conversation?.dream || state.pending.dream;
  note.replaceChildren(
    dream ? h('span', { class: 'flavour' }, '☾ A dream: nothing here is remembered.') : h('span', { class: 'flavour' }, 'She keeps a journal of what matters; you may read and amend it.'),
    h('span', { class: 'kbd-hint' }, 'Ctrl K for commands · / for incantations'));
}

function restoreDraft() {
  if (!input) return;
  input.value = loadLocal(draftKey(), '') || '';
  autogrow();
  updateSend();
  updateHint();
}

// -- modes -----------------------------------------------------------------------------------------------------
function renderModes() {
  const wrap = $('#modes');
  wrap.replaceChildren(...MODES.filter((m) => m.id !== 'normal').map((m) => h('button', {
    type: 'button', class: ['mode-chip', state.mode === m.id && 'on'], 'aria-pressed': String(state.mode === m.id), 'data-tip': m.tip,
    onclick: () => { setMode(state.mode === m.id ? 'normal' : m.id); input.focus(); },
  }, iconEl(m.icon), h('span', {}, m.label))));
  const placeholder = { normal: 'Speak, and she listens…', ask: 'Ask her plainly; she will use no tools…', notes: 'Ask about your notes; she answers with quotations…', web: 'What shall she seek on the web?', divide: 'Give her a large task; she divides it among her vessels…' };
  input.placeholder = editing ? 'Rewrite your message…' : (state.conversation?.dream || state.pending.dream) ? 'Speak freely; this is a dream…' : placeholder[state.mode] || placeholder.normal;
}

export function setMode(mode) {
  state.mode = MODES.some((m) => m.id === mode) ? mode : 'normal';
  renderModes();
}

// -- sending ------------------------------------------------------------------------------------------------------
async function submit() {
  closeSlash();
  const text = input.value.trim();
  const ready = attachments.filter((a) => a.status === 'ready');
  if (attachments.some((a) => a.status === 'uploading')) { toast('The attachments are still on their way.'); return; }
  if (!text && !ready.length) return;
  if (text.startsWith('/') && !ready.length && !editing) {
    const handled = await runClientCommand(text);
    if (handled) { clear(); return; }
  }
  if (dictation?.active) dictation.stop();
  const options = { text, attachments: ready, mode: state.mode };
  if (editing) {
    const message = editing;
    const index = state.messages.findIndex((m) => m.id === message.id);
    if (index >= 0) {
      state.messages = state.messages.slice(0, index);
      renderThread({ keepScroll: true });
    }
    options.parentId = message.parent_id || '';
    cancelEdit(false);
  }
  clear();
  const ok = await send(options);
  if (!ok) return;
}

function clear() {
  input.value = '';
  attachments = [];
  renderTray();
  autogrow();
  updateSend();
  updateHint();
  saveDraft.flush();
}

function onKey(event) {
  if (event.isComposing || event.keyCode === 229) return;
  if (!slash.hidden && slashItems.length) {
    if (event.key === 'ArrowDown') { event.preventDefault(); moveSlash(1); return; }
    if (event.key === 'ArrowUp') { event.preventDefault(); moveSlash(-1); return; }
    if (event.key === 'Tab' || (event.key === 'Enter' && !event.shiftKey && shouldCompleteOnEnter())) { event.preventDefault(); chooseSlash(slashItems[slashIndex]); return; }
    if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); closeSlash(); return; }
  }
  if (event.key === 'Enter' && !event.shiftKey && (ui().enter_to_send !== false || event.ctrlKey || event.metaKey)) {
    event.preventDefault();
    if (!state.run) submit();
    return;
  }
  if (event.key === 'ArrowUp' && !input.value && !editing) {
    const last = [...state.messages].reverse().find((m) => m.role === 'user');
    if (last) { event.preventDefault(); beginEdit(last); }
  }
  if (event.key === 'Escape' && editing) { event.preventDefault(); event.stopPropagation(); cancelEdit(); }
}

// -- editing a sent message ---------------------------------------------------------------------------------------------
function beginEdit(message) {
  if (state.run) { toast('Let her finish first.'); return; }
  editing = message;
  const banner = $('#composer-edit');
  banner.hidden = false;
  banner.replaceChildren(iconEl('edit'), h('span', { class: 'grow' }, 'Rewriting your message; the original stays as a branch.'),
    h('button', { type: 'button', class: 'btn btn-ghost btn-sm', onclick: () => cancelEdit() }, 'Cancel (Esc)'));
  input.value = typeof message.content === 'string' ? message.content : (message.content || []).map((p) => p.text || '').join('\n');
  renderModes();
  autogrow();
  updateSend();
  focusEnd();
}

function cancelEdit(restore = true) {
  if (!editing) return;
  editing = null;
  $('#composer-edit').hidden = true;
  if (restore) { input.value = ''; restoreDraft(); }
  renderModes();
}

// -- slash commands ---------------------------------------------------------------------------------------------------------
const COMMANDS = [
  { cmd: '/new', desc: 'Begin a new conversation', run: () => newConversation() },
  { cmd: '/dream', desc: 'Begin a dream: nothing is remembered', run: () => newConversation({ dream: true }) },
  { cmd: '/veil', args: 'open | ask | veiled', desc: 'Who may read this conversation', run: (arg) => {
    if (!['open', 'ask', 'veiled'].includes(arg)) { toast('Say /veil open, /veil ask or /veil veiled.'); return true; }
    setConversationField({ veil: arg }); toast(`The veil is now “${arg}”.`, { kind: 'ok' }); return true;
  } },
  { cmd: '/model', args: 'name', desc: 'Choose the vessel for this conversation', run: (arg) => {
    const found = arg && state.models.find((m) => m.available && (m.ref === arg || m.model.toLowerCase().includes(arg.toLowerCase())));
    if (!found) { document.getElementById('model-chip').click(); return true; }
    setConversationField({ model: found.ref }); toast(`She will answer through ${modelLabel(found.ref)}.`, { kind: 'ok' }); return true;
  } },
  { cmd: '/compact', desc: 'Condense older pages now', run: () => { compactNow(); return true; } },
  { cmd: '/export', args: 'md | json', desc: 'Export this conversation', run: (arg) => {
    if (!state.conversation) { toast('Nothing to export yet.'); return true; }
    const format = arg === 'json' ? 'json' : 'md';
    download(`/api/conversations/${state.conversation.id}/export`, `conversation.${format}`, { format }).catch(toastError); return true;
  } },
  { cmd: '/clear', desc: 'Start afresh (the old conversation is kept)', run: () => newConversation() },
  { cmd: '/theme', args: THEMES.map((t) => t.id).join(' | '), desc: 'Change the look', run: (arg) => {
    const theme = THEMES.find((t) => t.id === arg || t.name.toLowerCase().includes((arg || '').toLowerCase()));
    if (!theme || !arg) { emit('open-panel', { name: 'workshop', tab: 'appearance' }); return true; }
    emit('settings-patch', { ui: { theme: theme.id } }); return true;
  } },
  { cmd: '/search', args: 'words', desc: 'Search every conversation and memory', run: (arg) => { emit('search', arg); return true; } },
  { cmd: '/journal', desc: 'Open her journal (memories)', run: () => { emit('open-panel', { name: 'journal' }); return true; } },
  { cmd: '/archive', desc: 'Open the archive (your notes)', run: () => { emit('open-panel', { name: 'archive' }); return true; } },
  { cmd: '/rituals', desc: 'Scheduled rituals', run: () => { emit('open-panel', { name: 'rituals' }); return true; } },
  { cmd: '/covenants', desc: 'MCP covenants (tools)', run: () => { emit('open-panel', { name: 'covenants' }); return true; } },
  { cmd: '/workshop', desc: 'Settings', run: () => { emit('open-panel', { name: 'workshop' }); return true; } },
  { cmd: '/guide', desc: 'How to use Maria: every task, step by step', run: () => { emit('guide'); return true; } },
  { cmd: '/rest', desc: 'Let her rest: stop the Maria server', run: () => { emit('rest'); return true; } },
  { cmd: '/remember', args: 'a fact', desc: 'Inscribe a memory', server: true },
  { cmd: '/memory', args: 'list | search | edit | forget | pin | stats', desc: 'Tend memories by command', server: true },
  { cmd: '/personality', args: 'show | set … | reset | intensity 0-3', desc: 'Adjust her manner', server: true },
  { cmd: '/ask', args: 'question', desc: 'Ask without tools', server: true },
  { cmd: '/notes', args: 'question', desc: 'Answer from your notes, quoted', server: true },
  { cmd: '/web', args: 'question', desc: 'Answer with a web search', server: true },
  { cmd: '/divide', args: 'task', desc: 'Divide a large task among vessels by difficulty', server: true },
  { cmd: '/help', desc: 'Every command she knows', server: true },
];

async function runClientCommand(text) {
  const [word, ...rest] = text.split(/\s+/);
  const command = COMMANDS.find((c) => c.cmd === word.toLowerCase() && !c.server);
  if (!command) return false;
  const result = await command.run(rest.join(' ').trim());
  return result !== false;
}

function shouldCompleteOnEnter() {
  const item = slashItems[slashIndex];
  if (!item) return false;
  const typed = input.value.trim();
  if (item.prompt) return true;
  return typed !== item.cmd;
}

function updateSlash() {
  const value = input.value;
  if (!value.startsWith('/') || value.includes('\n') || /^\/\S+\s/.test(value)) { closeSlash(); return; }
  const query = value.slice(1).toLowerCase();
  const prompts = state.prompts.map((p) => ({ cmd: `/${slug(p.title)}`, desc: p.title, prompt: p }));
  slashItems = [...COMMANDS, ...prompts].filter((c) => c.cmd.slice(1).startsWith(query) || (query.length > 1 && c.desc.toLowerCase().includes(query))).slice(0, 12);
  if (!slashItems.length) { closeSlash(); return; }
  slashIndex = Math.min(slashIndex, slashItems.length - 1);
  paintSlash();
}

const slug = (s) => s.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 30) || 'incantation';

function paintSlash() {
  slash.hidden = false;
  slash.replaceChildren(...slashItems.map((item, i) => h('button', {
    type: 'button', class: ['slash-item', i === slashIndex && 'active'], role: 'option', 'aria-selected': String(i === slashIndex),
    onmousedown: (event) => { event.preventDefault(); chooseSlash(item); },
  }, h('b', {}, item.cmd), item.args ? h('span', { class: 'faint' }, item.args) : null, h('span', { class: 'grow' }, item.prompt ? `✦ ${item.desc}` : item.desc))));
  slash.querySelector('.active')?.scrollIntoView({ block: 'nearest' });
}

function moveSlash(delta) {
  slashIndex = (slashIndex + delta + slashItems.length) % slashItems.length;
  paintSlash();
}

function chooseSlash(item) {
  if (!item) return;
  closeSlash();
  if (item.prompt) {
    usePrompt(item.prompt);
    return;
  }
  if (!item.args && !item.server) { input.value = ''; runClientCommand(item.cmd); updateSend(); return; }
  if (!item.args && item.server) { input.value = item.cmd; submit(); return; }
  input.value = `${item.cmd} `;
  autogrow();
  updateSend();
  focusEnd();
}

function closeSlash() {
  if (!slash) return;
  slash.hidden = true;
  slashItems = [];
  slashIndex = 0;
}

// -- attachments --------------------------------------------------------------------------------------------------------------
async function ensureDreamConversation() {
  if (state.conversation || !state.pending.dream) return state.conversation?.id;
  const created = await post('/api/conversations', { dream: true, veil: state.pending.veil || undefined });
  state.conversation = { ...created, dream: true };
  state.pending = { veil: null, model: '', dream: false };
  state.dreams.unshift({ id: created.id, title: 'A dream', created: Date.now() / 1000 });
  persistDreams();
  setHash(created.id);
  updateHeader();
  emit('conversations-changed');
  return created.id;
}

export async function addFiles(files) {
  const room = MAX_FILES - attachments.length;
  if (files.length > room) toast(`She can hold ${MAX_FILES} attachments at once; the rest were left aside.`, { kind: 'warn' });
  for (const file of files.slice(0, Math.max(0, room))) {
    if (file.size > MAX_BYTES) { toast(`${file.name} is larger than ${fmtBytes(MAX_BYTES)}.`, { kind: 'warn' }); continue; }
    const item = { key: `${Date.now()}-${Math.random()}`, name: file.name || 'pasted', size: file.size, mime: file.type, status: 'uploading',
      preview: file.type.startsWith('image/') ? URL.createObjectURL(file) : null };
    attachments.push(item);
    renderTray();
    updateSend();
    try {
      const conversationId = state.conversation?.id || (state.pending.dream ? await ensureDreamConversation() : undefined);
      const result = await upload(file, conversationId);
      Object.assign(item, { id: result.id, name: result.name, mime: result.mime, size: result.size, text_chars: result.text_chars, status: 'ready' });
    } catch (error) {
      item.status = 'failed';
      item.error = error.message;
      toast(`${file.name}: ${error.message}`, { kind: 'error', title: 'Attachment refused' });
    }
    renderTray();
    updateSend();
  }
  input.focus();
}

function renderTray() {
  tray.hidden = !attachments.length;
  tray.replaceChildren(...attachments.map((a) => h('div', { class: ['attach-chip', a.status], title: a.error || a.name },
    a.preview ? h('img', { src: a.preview, alt: '' }) : h('span', { class: 'file-ico', html: icon(a.status === 'failed' ? 'warn' : 'scroll') }),
    h('div', { class: 'meta' }, h('b', {}, a.name),
      h('span', { class: 'faint' }, a.status === 'uploading' ? 'carrying…' : a.status === 'failed' ? 'refused' : `${fmtBytes(a.size)}${a.text_chars ? ` · ${a.text_chars.toLocaleString()} chars read` : ''}`)),
    a.status === 'uploading' ? h('span', { class: 'spinner' }) : iconButton('x', `Remove ${a.name}`, () => {
      attachments = attachments.filter((x) => x !== a);
      if (a.preview) URL.revokeObjectURL(a.preview);
      renderTray();
      updateSend();
    }))));
}

function onPaste(event) {
  const files = [...(event.clipboardData?.files || [])];
  if (files.length) {
    event.preventDefault();
    addFiles(files.map((f, i) => (f.name && f.name !== 'image.png' ? f : new File([f], `pasted-${Date.now()}-${i}.${(f.type.split('/')[1] || 'bin').replace('jpeg', 'jpg')}`, { type: f.type }))));
    return;
  }
  const text = event.clipboardData?.getData('text/plain') || '';
  if (text.length > 24000) {
    event.preventDefault();
    addFiles([new File([text], `pasted-${new Date().toISOString().slice(0, 16).replace(/[:T]/g, '-')}.txt`, { type: 'text/plain' })]);
    toast('That was long, so she took it as an attachment instead.', { iconName: 'scroll' });
  }
}

// -- incantations (saved prompts) ------------------------------------------------------------------------------------------------
async function usePrompt(prompt) {
  const current = input.value.trim();
  let body = prompt.body;
  body = body.includes('{{input}}') ? body.replaceAll('{{input}}', current) : current && !current.startsWith('/') ? `${body}\n\n${current}` : body;
  input.value = body;
  autogrow();
  updateSend();
  focusEnd();
  post(`/api/prompts/${prompt.id}/use`).catch(() => {});
}

let incantPopover = null;
function incantations(anchor) {
  if (incantPopover) { incantPopover.close(); return; }
  const search = h('input', { class: 'input', placeholder: 'Find an incantation…', type: 'search' });
  const list = h('div', { class: 'stack', style: { gap: '.15rem', marginTop: '.4rem' } });
  const paint = () => {
    const q = search.value.toLowerCase();
    const items = state.prompts.filter((p) => !q || p.title.toLowerCase().includes(q) || p.body.toLowerCase().includes(q));
    list.replaceChildren(...(items.length ? items.slice(0, 40).map((p) => h('button', {
      type: 'button', class: 'menu-item', title: p.body.slice(0, 300), onclick: () => { close(); usePrompt(p); },
    }, iconEl('scroll'), h('span', { class: 'grow ellipsis' }, p.title), h('span', { class: 'hint' }, p.uses ? `${p.uses}×` : '')))
      : [h('div', { class: 'empty', style: { padding: '1rem' } }, state.prompts.length ? 'None match.' : 'No incantations yet. Write a prompt you use often, then save it here.')]));
  };
  search.addEventListener('input', paint);
  const el = h('div', { class: 'popover', style: { width: '22rem' } }, search, list,
    h('div', { class: 'menu-sep' }),
    h('button', { type: 'button', class: 'menu-item', onclick: () => { close(); saveCurrentAsPrompt(); } }, iconEl('plus'), 'Save what I have written as an incantation'),
    h('button', { type: 'button', class: 'menu-item', onclick: () => { close(); managePrompts(); } }, iconEl('sliders'), 'Tend the incantations…'));
  document.getElementById('layer').append(el);
  position(el, anchor);
  const rect = el.getBoundingClientRect();
  const a = anchor.getBoundingClientRect();
  el.style.top = `${Math.max(8, a.top - rect.height - 8)}px`;
  paint();
  search.focus();
  const unregister = onEscape(() => close());
  const outside = (event) => { if (!el.contains(event.target) && !anchor.contains(event.target)) close(); };
  setTimeout(() => document.addEventListener('pointerdown', outside, true), 0);
  function close() {
    unregister();
    document.removeEventListener('pointerdown', outside, true);
    el.remove();
    incantPopover = null;
  }
  incantPopover = { close };
}

async function saveCurrentAsPrompt() {
  const body = input.value.trim();
  if (!body) { toast('Write the incantation in the composer first, then save it.'); input.focus(); return; }
  const title = await promptDialog('Name this incantation', { placeholder: 'e.g. Proofread gently', ok: 'Save', iconName: 'scroll',
    help: 'Tip: write {{input}} in a prompt and whatever is in the composer when you use it takes its place.' });
  if (!title?.trim()) return;
  try {
    await post('/api/prompts', { title: title.trim(), body });
    emit('prompts-changed');
    toast('Saved. Type / and its name to use it.', { kind: 'ok' });
  } catch (error) { toastError(error); }
}

export function managePrompts() {
  const body = h('div', { class: 'stack' });
  const paint = () => body.replaceChildren(...(state.prompts.length ? state.prompts.map((p) => h('div', { class: 'card' },
    h('div', { class: 'card-head' }, iconEl('scroll'), h('b', { class: 'grow' }, p.title), h('span', { class: 'faint small' }, `/${slug(p.title)}`),
      h('div', { class: 'card-actions' },
        iconButton('edit', 'Edit', async () => {
          const text = await promptDialog(`Edit “${p.title}”`, { value: p.body, multiline: true, ok: 'Save' });
          if (text === null) return;
          try { await post('/api/prompts', { id: p.id, title: p.title, body: text, tags: p.tags || [] }); emit('prompts-changed'); } catch (error) { toastError(error); }
        }),
        iconButton('trash', 'Delete', async () => {
          if (!(await confirmDialog(`Forget the incantation “${p.title}”?`, { ok: 'Forget', danger: true }))) return;
          try { await del(`/api/prompts/${p.id}`); emit('prompts-changed'); } catch (error) { toastError(error); }
        }))),
    h('div', { class: 'small muted', style: { whiteSpace: 'pre-wrap', marginTop: '.3rem' } }, p.body.slice(0, 400))))
    : [h('div', { class: 'empty' }, 'No incantations yet.')]));
  paint();
  const off = on('prompts-loaded', paint);
  modal({ title: 'Incantations', iconName: 'scroll', wide: true, onClose: off, body: h('div', {}, h('p', {}, 'Prompts you reuse. Type / and a name in the composer, or use the book beside it.'), body),
    actions: [{ label: 'New incantation', kind: 'primary', icon: 'plus', close: false, onClick: async () => {
      const title = await promptDialog('Name the incantation', { ok: 'Next' });
      if (!title?.trim()) return false;
      const text = await promptDialog(title, { multiline: true, ok: 'Save', help: 'Use {{input}} where the composer text should go.' });
      if (!text?.trim()) return false;
      try { await post('/api/prompts', { title: title.trim(), body: text }); emit('prompts-changed'); } catch (error) { toastError(error); }
      return false;
    } }, { label: 'Close', kind: 'ghost' }] });
}
