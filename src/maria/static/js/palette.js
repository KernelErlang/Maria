// The command palette (Ctrl K), searching everything (Ctrl Shift F) and the list of shortcuts.

import { get } from './api.js';
import { h, iconEl, modal, onEscape, toast, relTime, debounce } from './ui.js';
import { state, emit, modelLabel } from './state.js';
import { THEMES } from './effects.js';
import { newConversation, openConversation, setConversationField, compactNow, scrollToBottom } from './chat.js';

export const SHORTCUTS = [
  ['F1', 'How to use Maria: the step-by-step guide'],
  ['Ctrl K', 'Command palette: every action, conversation and incantation'],
  ['Ctrl Shift O', 'New conversation'],
  ['Ctrl Shift D', 'Begin a dream (nothing is remembered)'],
  ['Ctrl Shift F', 'Search every conversation and memory'],
  ['Ctrl B', 'Show or hide the sidebar'],
  ['Ctrl J', 'Her journal (memories)'],
  ['Ctrl ,', 'The workshop (settings)'],
  ['Alt ↑ / Alt ↓', 'Previous or next conversation'],
  ['Ctrl Shift C', 'Copy her last answer'],
  ['Ctrl Shift R', 'Ask her to answer again'],
  ['Ctrl Shift S', 'Read her last answer aloud (again to stop)'],
  ['Ctrl L or /', 'Focus the composer'],
  ['↑', 'Rewrite your last message (from an empty composer)'],
  ['Enter / Shift Enter', 'Send / new line (configurable)'],
  ['Esc', 'Stop her answering, or close what is open'],
  ['Ctrl /', 'This list'],
];

export function showShortcuts() {
  modal({ title: 'Keyboard shortcuts', iconName: 'keyboard', wide: true,
    body: h('div', { class: 'stack', style: { gap: '.35rem' } }, SHORTCUTS.map(([keys, what]) => h('div', { class: 'row', style: { justifyContent: 'space-between', borderBottom: '1px solid var(--line)', padding: '.35rem 0' } },
      h('span', {}, what), h('span', { class: 'row', style: { gap: '.25rem' } }, keys.split(' / ').map((k, i) => [i ? h('span', { class: 'faint' }, '/') : null, ...k.split(' ').map((part) => (part === 'or' ? h('span', { class: 'faint' }, 'or') : h('kbd', {}, part)))]))))),
    actions: [{ label: 'Close', kind: 'primary' }] });
}

function commands() {
  const c = state.conversation;
  const list = [
    { label: 'New conversation', icon: 'plus', hint: 'Ctrl Shift O', run: () => newConversation() },
    { label: 'Begin a dream', icon: 'dream', hint: 'Ctrl Shift D', run: () => newConversation({ dream: true }) },
    { label: 'Search everything…', icon: 'search', hint: 'Ctrl Shift F', run: () => openSearch() },
    { label: 'Her journal', icon: 'journal', hint: 'Ctrl J', run: () => emit('open-panel', { name: 'journal' }) },
    { label: 'Memories awaiting blessing', icon: 'feather', run: () => emit('open-panel', { name: 'journal', tab: 'pending' }) },
    { label: 'The journal file', icon: 'scroll', run: () => emit('open-panel', { name: 'journal', tab: 'file' }) },
    { label: 'The archive (your notes)', icon: 'archive', run: () => emit('open-panel', { name: 'archive' }) },
    { label: 'Search your notes…', icon: 'book', run: () => emit('open-panel', { name: 'archive', tab: 'search' }) },
    { label: 'Covenants (MCP tools)', icon: 'covenant', run: () => emit('open-panel', { name: 'covenants' }) },
    { label: 'Bind a covenant from the catalog', icon: 'link', run: () => emit('open-panel', { name: 'covenants', tab: 'catalog' }) },
    { label: 'Rituals', icon: 'ritual', run: () => emit('open-panel', { name: 'rituals' }) },
    { label: 'Appoint a ritual', icon: 'clock', run: () => emit('open-panel', { name: 'rituals', tab: 'new' }) },
    { label: 'Workshop: vessels', icon: 'chip', hint: 'Ctrl ,', run: () => emit('open-panel', { name: 'workshop', tab: 'vessels' }) },
    { label: 'Workshop: manner and voice', icon: 'feather', run: () => emit('open-panel', { name: 'workshop', tab: 'manner' }) },
    { label: 'Workshop: memory', icon: 'brain', run: () => emit('open-panel', { name: 'workshop', tab: 'memory' }) },
    { label: 'Workshop: privacy', icon: 'shield', run: () => emit('open-panel', { name: 'workshop', tab: 'privacy' }) },
    { label: 'Workshop: context window', icon: 'compress', run: () => emit('open-panel', { name: 'workshop', tab: 'context' }) },
    { label: 'Workshop: tools', icon: 'tool', run: () => emit('open-panel', { name: 'workshop', tab: 'tools' }) },
    { label: 'Workshop: appearance', icon: 'palette', run: () => emit('open-panel', { name: 'workshop', tab: 'appearance' }) },
    { label: 'Workshop: system and backup', icon: 'sliders', run: () => emit('open-panel', { name: 'workshop', tab: 'system' }) },
    { label: 'Incantations', icon: 'scroll', run: () => emit('prompts-manage') },
    { label: 'Show or hide the sidebar', icon: 'sidebar', hint: 'Ctrl B', run: () => emit('toggle-sidebar') },
    { label: 'Keyboard shortcuts', icon: 'keyboard', hint: 'Ctrl /', run: () => showShortcuts() },
    { label: state.settings?.ui?.sounds ? 'Silence the bells' : 'Let the bells sound', icon: 'bell', run: () => emit('settings-patch', { ui: { sounds: !state.settings?.ui?.sounds } }) },
    { label: state.settings?.ui?.ambience ? 'Still the night wind' : 'Let the night wind blow', icon: 'speaker', run: () => emit('settings-patch', { ui: { ambience: !state.settings?.ui?.ambience } }) },
    { label: state.settings?.ui?.particles !== false ? 'Still the particles' : 'Let the particles drift', icon: 'spark', run: () => emit('settings-patch', { ui: { particles: state.settings?.ui?.particles === false } }) },
    { label: 'How to use Maria (step-by-step guide)', icon: 'help', hint: 'F1', run: () => emit('guide') },
    { label: 'The first-night guide', icon: 'sigil', run: () => emit('onboarding') },
    { label: 'Let her rest (stop Maria)', icon: 'moon', run: () => emit('rest') },
    ...THEMES.map((t) => ({ label: `Theme: ${t.name}`, icon: 'palette', group: 'Theme', run: () => emit('settings-patch', { ui: { theme: t.id } }) })),
    ...['open', 'ask', 'veiled'].map((v) => ({ label: `Veil: ${v === 'open' ? 'unveiled' : v === 'ask' ? 'ask for consent' : 'veiled (local only)'}`, icon: v === 'veiled' ? 'lock' : 'veil', group: 'Veil', run: () => setConversationField({ veil: v }) })),
    ...state.models.filter((m) => m.available && m.enabled !== false).slice(0, 80).map((m) => ({ label: `Vessel: ${m.model}`, hint: `${m.provider_name} · ${m.locality}`, icon: m.locality === 'local' ? 'candle' : 'cloud', group: 'Vessel', run: () => { setConversationField({ model: m.ref }); toast(`She will answer through ${modelLabel(m.ref)}.`, { kind: 'ok', timeout: 1800 }); } })),
  ];
  if (c) {
    list.push(
      { label: 'Condense this conversation now', icon: 'compress', run: () => compactNow() },
      { label: 'Jump to the latest message', icon: 'chevronDown', run: () => scrollToBottom(true) },
      { label: 'Export as Markdown', icon: 'download', run: () => emit('export', 'md') },
      { label: 'Export as JSON', icon: 'download', run: () => emit('export', 'json') },
      { label: 'Print or save as PDF', icon: 'scroll', run: () => window.print() },
    );
  }
  for (const p of state.prompts) list.push({ label: `Incantation: ${p.title}`, icon: 'scroll', group: 'Incantation', run: () => emit('composer:fill', { text: p.body }) });
  for (const d of state.dreams) list.push({ label: d.title || 'A dream', icon: 'dream', group: 'Dream', run: () => openConversation(d.id) });
  for (const conv of state.conversations.slice(0, 300)) list.push({ label: conv.title || 'Untitled', hint: relTime(conv.updated), icon: conv.pinned ? 'pin' : 'thread', group: 'Conversation', run: () => openConversation(conv.id) });
  return list;
}

/** Subsequence match with bonuses for word starts and runs; returns null or {score, marks}. */
export function fuzzy(query, text) {
  if (!query) return { score: 0, marks: [] };
  const q = query.toLowerCase();
  const t = text.toLowerCase();
  const direct = t.indexOf(q);
  if (direct >= 0) return { score: 1000 - direct * 2 - t.length * 0.1 + (direct === 0 || /\W/.test(t[direct - 1]) ? 200 : 0), marks: [...Array(q.length).keys()].map((i) => direct + i) };
  let score = 0;
  let ti = 0;
  let run = 0;
  const marks = [];
  for (const ch of q) {
    if (ch === ' ') continue;
    const found = t.indexOf(ch, ti);
    if (found < 0) return null;
    run = found === ti ? run + 1 : 0;
    score += 10 + run * 6 + (found === 0 || /\W/.test(t[found - 1]) ? 14 : 0) - Math.min(8, found - ti);
    marks.push(found);
    ti = found + 1;
  }
  return { score: score - t.length * 0.1, marks };
}

function highlight(text, marks) {
  if (!marks?.length) return [text];
  const set = new Set(marks);
  const out = [];
  let buffer = '';
  let marking = false;
  for (let i = 0; i < text.length; i++) {
    const m = set.has(i);
    if (m !== marking) { if (buffer) out.push(marking ? h('mark', {}, buffer) : buffer); buffer = ''; marking = m; }
    buffer += text[i];
  }
  if (buffer) out.push(marking ? h('mark', {}, buffer) : buffer);
  return out;
}

let open = null;
export function openPalette(initial = '') {
  if (open) { open.close(); return; }
  const all = commands();
  const input = h('input', { type: 'text', placeholder: 'What would you have of her? (actions, conversations, vessels, themes…)', 'aria-label': 'Command', autocomplete: 'off', spellcheck: false });
  input.value = initial;
  const list = h('div', { class: 'palette-list', role: 'listbox' });
  let items = [];
  let index = 0;
  const paint = () => {
    const q = input.value.trim();
    items = (q ? all.map((item) => ({ item, m: fuzzy(q, `${item.group ? `${item.group} ` : ''}${item.label}`) })).filter((x) => x.m).sort((a, b) => b.m.score - a.m.score)
      : all.filter((x) => !x.group || x.group === 'Conversation').slice(0, 40).map((item) => ({ item, m: null }))).slice(0, 60);
    index = Math.min(index, Math.max(0, items.length - 1));
    list.replaceChildren(...(items.length ? items.map(({ item, m }, i) => {
      const offset = item.group ? item.group.length + 1 : 0;
      const marks = m?.marks?.map((x) => x - offset).filter((x) => x >= 0) || [];
      return h('button', { type: 'button', role: 'option', class: ['palette-item', i === index && 'active'], 'aria-selected': String(i === index),
        onmousemove: () => { if (index !== i) { index = i; paintActive(); } }, onclick: () => choose(i) },
      iconEl(item.icon || 'spark'), h('span', { class: 'p-label' }, ...highlight(item.label, marks)),
      item.group ? h('span', { class: 'p-group' }, item.group) : null, item.hint ? h('kbd', {}, item.hint) : null);
    }) : [h('div', { class: 'empty' }, 'Nothing answers to that.')]));
  };
  const paintActive = () => [...list.children].forEach((el, i) => { el.classList.toggle('active', i === index); el.setAttribute('aria-selected', String(i === index)); });
  const choose = (i) => { const entry = items[i]; close(); entry?.item.run(); };
  input.addEventListener('input', () => { index = 0; paint(); });
  input.addEventListener('keydown', (event) => {
    if (event.key === 'ArrowDown') { event.preventDefault(); index = (index + 1) % Math.max(1, items.length); paintActive(); list.children[index]?.scrollIntoView({ block: 'nearest' }); }
    if (event.key === 'ArrowUp') { event.preventDefault(); index = (index - 1 + items.length) % Math.max(1, items.length); paintActive(); list.children[index]?.scrollIntoView({ block: 'nearest' }); }
    if (event.key === 'Enter') { event.preventDefault(); choose(index); }
  });
  const overlay = h('div', { class: 'overlay', onclick: () => close() });
  const box = h('div', { class: 'palette', role: 'dialog', 'aria-label': 'Command palette' },
    h('div', { class: 'palette-input' }, iconEl('sigil'), input), list,
    h('div', { class: 'palette-foot' }, h('span', {}, h('kbd', {}, '↑'), ' ', h('kbd', {}, '↓'), ' to choose'), h('span', {}, h('kbd', {}, 'Enter'), ' to act'), h('span', {}, h('kbd', {}, 'Esc'), ' to close')));
  document.getElementById('modals').append(overlay, box);
  const unregister = onEscape(() => close());
  paint();
  requestAnimationFrame(() => input.focus());
  function close() {
    unregister();
    overlay.remove();
    box.remove();
    open = null;
  }
  open = { close };
}

// -- searching everything ----------------------------------------------------------------------------------------
export function openSearch(initial = '') {
  const input = h('input', { class: 'input', type: 'search', placeholder: 'Words from any conversation or memory…', value: initial });
  const results = h('div', { class: 'stack', style: { marginTop: '.8rem', maxHeight: '60vh', overflow: 'auto' } });
  const m = modal({ title: 'Search everything', iconName: 'search', wide: true, body: h('div', {}, input, results) });
  const run = debounce(async () => {
    const q = input.value.trim();
    if (!q) { results.replaceChildren(h('div', { class: 'empty' }, 'Every word you have exchanged with her is searchable here.')); return; }
    try {
      const data = await get('/api/search', { q });
      const blocks = [];
      if (data.conversations?.length) {
        blocks.push(h('div', { class: 'section-title' }, 'CONVERSATIONS'),
          ...data.conversations.map((c) => h('button', { type: 'button', class: 'menu-item', onclick: () => { m.close(); openConversation(c.id); } },
            iconEl(c.archived ? 'archive' : 'thread'), h('span', { class: 'grow ellipsis' }, c.title || 'Untitled'), h('span', { class: 'hint' }, relTime(c.updated)))));
      }
      if (data.messages?.length) {
        blocks.push(h('div', { class: 'section-title', style: { marginTop: '.6rem' } }, 'WORDS EXCHANGED'),
          ...data.messages.map((r) => h('button', { type: 'button', class: 'card', style: { textAlign: 'left', width: '100%' }, onclick: () => { m.close(); openConversation(r.conversation_id).then(() => flash(r.message_id)); } },
            h('div', { class: 'card-head' }, iconEl(r.role === 'user' ? 'feather' : 'sigil'), h('b', { class: 'grow ellipsis' }, r.conversation_title), h('span', { class: 'faint small' }, relTime(r.created))),
            h('div', { class: 'small muted', style: { marginTop: '.25rem' } }, ...highlightTerms(r.snippet, q)))));
      }
      if (data.memories?.length) {
        blocks.push(h('div', { class: 'section-title', style: { marginTop: '.6rem' } }, 'MEMORIES'),
          ...data.memories.map((x) => h('div', { class: 'card' }, h('div', { class: 'card-head' }, h('span', { class: 'badge gold' }, x.kind), h('span', { class: 'grow' }, x.text)))));
      }
      results.replaceChildren(...(blocks.length ? blocks : [h('div', { class: 'empty' }, 'Nothing found. (Very short or common words are ignored.)')]));
    } catch (error) { results.replaceChildren(h('div', { class: 'notice error' }, iconEl('warn'), error.message)); }
  }, 250);
  input.addEventListener('input', run);
  run();
  requestAnimationFrame(() => input.focus());
}

function highlightTerms(text, query) {
  const terms = query.toLowerCase().split(/\W+/).filter((t) => t.length > 2);
  if (!terms.length) return [text];
  const re = new RegExp(`(${terms.map((t) => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|')})`, 'gi');
  return text.split(re).map((part, i) => (i % 2 ? h('mark', { style: { background: 'none', color: 'var(--gold-hi)', textDecoration: 'underline' } }, part) : part));
}

function flash(messageId) {
  const el = document.querySelector(`.msg[data-id="${CSS.escape(messageId)}"]`);
  if (!el) { toast('That message is on another branch of the conversation.', { timeout: 2500 }); return; }
  el.scrollIntoView({ block: 'center', behavior: 'smooth' });
  el.animate([{ background: 'var(--blood-bg)' }, { background: 'transparent' }], { duration: 2200, easing: 'ease-out' });
}
