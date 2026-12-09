// The side panels: her Journal (memories), the Archive (your notes), Covenants (MCP servers) and Rituals.

import { get, post, put, patch, del, download, pickFile, readFileText } from './api.js';
import { icon } from './icons.js';
import { renderMarkdown } from './markdown.js';
import {
  h, $, iconEl, iconButton, button, toast, toastError, sheet, activeSheet, confirmDialog, promptDialog, modal, relTime, fullTime, fmtBytes,
  fmtNum, toggle, select, segmented, field, fieldRow, section, copyText, debounce,
} from './ui.js';
import { state, emit, on, modelLabel } from './state.js';
import { openConversation } from './chat.js';

export function openPanel({ name, tab, note } = {}) {
  const builders = { journal: journalSheet, archive: archiveSheet, covenants: covenantSheet, rituals: ritualSheet };
  const build = builders[name];
  if (!build) return emit('open-workshop', { tab });
  const s = build(tab);
  if (note && name === 'archive') { archiveState.open = note; s.setTab('notes'); }
  return s;
}

// =====================================================================================================
// The Journal: memories
// =====================================================================================================
const journalState = { q: '', kind: '', status: 'active', adding: false };

function journalSheet(tab) {
  return sheet({
    name: 'journal', title: 'HER JOURNAL', sub: 'What Maria remembers of you, kept small and in your keeping', iconName: 'journal',
    tabs: [{ id: 'memories', label: 'Memories' }, { id: 'pending', label: 'Awaiting blessing' }, { id: 'file', label: 'The journal file' }, { id: 'insight', label: 'Insight' }],
    tab, render: renderJournal,
  });
}

async function renderJournal(tab, body, s) {
  if (tab === 'memories') return memoriesTab(body, s);
  if (tab === 'pending') return pendingTab(body, s);
  if (tab === 'file') return journalFileTab(body, s);
  return insightTab(body, s);
}

function importance(value) {
  const on = Math.round((value || 0) * 5);
  return h('span', { class: 'importance', 'data-tip': `Importance ${(value || 0).toFixed(2)}` }, [0, 1, 2, 3, 4].map((i) => h('i', { class: i < on ? 'on' : '' })));
}

function memoryCard(m, s, { pending = false } = {}) {
  const text = h('div', { class: 'mem-text', text: m.text, title: 'Double-click to amend' });
  const save = async () => {
    text.removeAttribute('contenteditable');
    const value = text.textContent.trim();
    if (!value || value === m.text) { text.textContent = m.text; return; }
    try { await patch(`/api/memories/${m.id}`, { text: value }); toast('Amended.', { kind: 'ok', timeout: 1500 }); s.refresh(); } catch (error) { toastError(error); text.textContent = m.text; }
  };
  text.addEventListener('dblclick', () => { text.setAttribute('contenteditable', 'true'); text.focus(); });
  text.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') { event.preventDefault(); text.blur(); }
    if (event.key === 'Escape') { event.stopPropagation(); text.textContent = m.text; text.blur(); }
  });
  text.addEventListener('blur', save);
  const act = async (fn, message) => { try { await fn(); if (message) toast(message, { kind: 'ok', timeout: 1600 }); s.refresh(); } catch (error) { toastError(error); } };
  const actions = pending ? [
    button('Bless', () => act(() => patch(`/api/memories/${m.id}`, { status: 'active' }), 'Inscribed.'), { small: true, kind: 'primary', iconName: 'check' }),
    button('Refuse', () => act(() => del(`/api/memories/${m.id}`, { hard: true }), 'Let go.'), { small: true, kind: 'ghost', iconName: 'x' }),
  ] : [
    iconButton('pin', m.pinned ? 'Unpin (stop keeping it always in mind)' : 'Pin: always in mind', () => act(() => patch(`/api/memories/${m.id}`, { pinned: !m.pinned })), { cls: m.pinned ? 'on' : '' }),
    iconButton('edit', 'Amend', () => { text.setAttribute('contenteditable', 'true'); text.focus(); document.getSelection()?.selectAllChildren(text); }),
    m.status === 'archived'
      ? iconButton('refresh', 'Restore', () => act(() => patch(`/api/memories/${m.id}`, { status: 'active' }), 'Restored.'))
      : iconButton('archive', 'Archive (she stops using it)', () => act(() => del(`/api/memories/${m.id}`), 'Archived.')),
    iconButton('trash', 'Erase forever', async () => {
      if (await confirmDialog('This memory will be erased completely, not archived.', { title: 'Erase the memory', ok: 'Erase', danger: true })) act(() => del(`/api/memories/${m.id}`, { hard: true }), 'Erased.');
    }),
  ];
  return h('div', { class: ['card', 'memory', pending && 'pending', m.status === 'archived' && 'archived'] },
    h('div', { class: 'kind' }, m.kind),
    h('div', { class: 'grow' }, text,
      h('div', { class: 'mem-meta' }, importance(m.importance), m.pinned ? h('span', {}, iconEl('pin'), ' pinned') : null,
        h('span', { 'data-tip': `Created ${fullTime(m.created)}\nUpdated ${fullTime(m.updated)}` }, relTime(m.updated)),
        m.uses ? h('span', {}, `used ${m.uses}×`) : null, h('span', {}, `from ${m.source}`), h('span', { class: 'mono faint' }, m.id))),
    h('div', { class: 'card-actions' }, actions));
}

async function memoriesTab(body, s) {
  const data = await get('/api/memories', { status: journalState.status, kind: journalState.kind || undefined, q: journalState.q || undefined });
  state.memoryStats = data.stats;
  emit('badges');
  const search = h('input', { class: 'input', type: 'search', placeholder: 'Search her memories…', value: journalState.q });
  search.addEventListener('input', debounce(() => { journalState.q = search.value.trim(); s.refresh(); }, 300));
  const kinds = select([{ value: '', label: 'Every kind' }, ...state.memoryKinds.map((k) => ({ value: k, label: k }))], journalState.kind, (v) => { journalState.kind = v; s.refresh(); });
  const statuses = select([{ value: 'active', label: 'Active' }, { value: 'archived', label: 'Archived' }, { value: 'pending', label: 'Pending' }, { value: 'all', label: 'All' }],
    journalState.status, (v) => { journalState.status = v; s.refresh(); });
  body.append(h('div', { class: 'row wrap', style: { marginBottom: '.9rem' } }, h('div', { class: 'grow', style: { minWidth: '12rem' } }, search), kinds, statuses,
    button('Inscribe', () => addMemoryDialog(s), { kind: 'primary', iconName: 'feather' })));
  const memories = data.memories || [];
  if (!memories.length) {
    body.append(h('div', { class: 'empty' }, journalState.q || journalState.kind ? 'No memory answers to that.' : 'Her journal is empty. Tell her “remember that …”, or let her reflect on your conversations.'));
    return;
  }
  body.append(h('div', { class: 'faint small', style: { marginBottom: '.5rem' } }, `${memories.length} memor${memories.length === 1 ? 'y' : 'ies'} · double-click any to amend it`));
  memories.forEach((m) => body.append(memoryCard(m, s)));
}

function addMemoryDialog(s) {
  const text = h('textarea', { class: 'textarea', rows: 3, maxLength: 400, placeholder: 'e.g. Prefers answers with examples in Python' });
  let kind = 'fact';
  let level = 0.75;
  let pinned = false;
  const range = h('input', { type: 'range', class: 'range', min: 0, max: 1, step: 0.05, value: level, oninput: () => { level = Number(range.value); } });
  modal({
    title: 'Inscribe a memory', iconName: 'feather',
    body: h('div', { class: 'stack' },
      field('What she should remember', text, 'Durable facts about you, in one sentence. Secrets are refused.'),
      h('div', { class: 'grid-2' },
        field('Kind', select(state.memoryKinds.map((k) => ({ value: k, label: k })), kind, (v) => { kind = v; })),
        field('Importance', range)),
      fieldRow('Pin it', 'Pinned memories are always in her mind.', toggle(false, (v) => { pinned = v; }))),
    actions: [{ label: 'Cancel', kind: 'ghost' }, { label: 'Inscribe', kind: 'primary', icon: 'feather', onClick: async () => {
      if (!text.value.trim()) return false;
      try {
        const r = await post('/api/memories', { text: text.value.trim(), kind, importance: level, pinned });
        toast(r.created ? 'Inscribed.' : 'She already knew; it grows stronger.', { kind: 'ok' });
        s.refresh();
      } catch (error) { toastError(error, 'She would not inscribe it'); return false; }
      return true;
    } }],
  });
}

async function pendingTab(body, s) {
  const data = await get('/api/memories', { status: 'pending' });
  state.memoryStats = data.stats;
  emit('badges');
  body.append(h('p', { class: 'muted' }, 'When her memory autonomy is set to “ask”, what she learns by reflection waits here for your blessing.'));
  const items = data.memories || [];
  if (!items.length) { body.append(h('div', { class: 'empty' }, 'Nothing awaits your blessing.')); return; }
  body.append(h('div', { class: 'row', style: { marginBottom: '.7rem' } },
    button('Bless them all', async () => {
      try { await Promise.all(items.map((m) => patch(`/api/memories/${m.id}`, { status: 'active' }))); toast('All inscribed.', { kind: 'ok' }); s.refresh(); } catch (error) { toastError(error); }
    }, { kind: 'primary', iconName: 'check', small: true }),
    button('Refuse them all', async () => {
      try { await Promise.all(items.map((m) => del(`/api/memories/${m.id}`, { hard: true }))); s.refresh(); } catch (error) { toastError(error); }
    }, { kind: 'ghost', iconName: 'x', small: true })));
  items.forEach((m) => body.append(memoryCard(m, s, { pending: true })));
}

async function journalFileTab(body, s) {
  const data = await get('/api/memory/journal');
  const area = h('textarea', { class: 'textarea code', rows: 22, spellcheck: false });
  area.value = data.text || '';
  const preview = h('div', { class: 'card prose', hidden: true, html: renderMarkdown(data.text || '') });
  let previewing = false;
  body.append(
    h('p', { class: 'muted' }, 'Her journal is also a plain Markdown file on your disk; edit it here or in any editor, and she reads your changes back. ',
      h('span', { class: 'mono' }, data.path)),
    h('div', { class: 'row wrap', style: { marginBottom: '.6rem' } },
      button('Preview', (event) => {
        previewing = !previewing;
        preview.innerHTML = renderMarkdown(area.value);
        preview.hidden = !previewing;
        area.hidden = previewing;
        event.currentTarget.lastChild.textContent = previewing ? 'Edit' : 'Preview';
      }, { small: true, iconName: 'eye' }),
      button('Copy path', async () => toast((await copyText(data.path)) ? 'Path copied.' : 'Copy refused.'), { small: true, kind: 'ghost', iconName: 'copy' }),
      h('span', { class: 'spacer' }),
      button('Save the journal', async () => {
        try {
          const r = await put('/api/memory/journal', { text: area.value });
          toast(`Read back: ${r.added ?? 0} added, ${r.updated ?? 0} amended, ${r.archived ?? r.removed ?? 0} set aside.`, { kind: 'ok' });
          s.refresh();
        } catch (error) { toastError(error, 'The journal was not accepted'); }
      }, { kind: 'primary', iconName: 'check' })),
    area, preview);
}

async function insightTab(body, s) {
  const [memories, status] = await Promise.all([get('/api/memories', { status: 'active' }), get('/api/status')]);
  const stats = memories.stats;
  state.memoryStats = stats;
  const store = status.store || {};
  const byKind = Object.entries(stats.by_kind || {}).sort((a, b) => b[1] - a[1]);
  const max = Math.max(1, ...byKind.map(([, n]) => n));
  body.append(
    h('div', { class: 'grid-3', style: { marginBottom: '1.2rem' } },
      h('div', { class: 'stat' }, h('b', {}, fmtNum(stats.insight)), h('span', {}, 'INSIGHT')),
      h('div', { class: 'stat' }, h('b', {}, fmtNum(stats.active)), h('span', {}, 'ACTIVE MEMORIES')),
      h('div', { class: 'stat' }, h('b', {}, fmtBytes(store.bytes)), h('span', {}, 'ALL SHE KEEPS ON DISK'))),
    section('What she knows, by kind', byKind.length ? h('div', { class: 'kind-bars' }, byKind.map(([kind, n]) => h('div', { class: 'kind-bar' },
      h('span', {}, kind), h('span', { class: 'bar' }, h('i', { style: { width: `${(n / max) * 100}%` } })), h('span', { class: 'mono' }, String(n)))))
      : h('div', { class: 'empty' }, 'Nothing yet.')),
    section('Her archive on disk',
      h('div', { class: 'grid-3' },
        h('div', { class: 'stat' }, h('b', {}, fmtNum(store.conversations)), h('span', {}, 'CONVERSATIONS')),
        h('div', { class: 'stat' }, h('b', {}, fmtNum(store.messages)), h('span', {}, 'MESSAGES')),
        h('div', { class: 'stat' }, h('b', {}, fmtNum(stats.archived)), h('span', {}, 'ARCHIVED MEMORIES'))),
      h('p', { class: 'muted small' }, 'Messages are compressed; memories are capped (Workshop → Memory) and the weakest are archived first, so the journal stays small however long you talk.'),
      h('div', { class: 'row wrap' },
        button('Tidy and compact', async () => {
          try { const r = await post('/api/memory/maintenance'); toast(`Tidied: ${r.archived ?? 0} memories archived, ${r.removed ?? 0} erased, ${r.pruned_messages ?? 0} old messages pruned${r.reclaimed ? ', disk space reclaimed' : ''}.`, { kind: 'ok' }); s.refresh(); } catch (error) { toastError(error); }
        }, { iconName: 'sliders' }),
        button('Export memories', () => download('/api/memory/export', 'maria-memories.json').catch(toastError), { iconName: 'download', kind: 'ghost' }),
        button('Import memories', async () => {
          const file = await pickFile('application/json,.json');
          if (!file) return;
          try { const r = await post('/api/memory/import', JSON.parse(await readFileText(file))); toast(`Imported: ${r.added} new, ${r.reinforced} strengthened, ${r.rejected} refused.`, { kind: 'ok' }); s.refresh(); } catch (error) { toastError(error, 'Import failed'); }
        }, { iconName: 'upload', kind: 'ghost' }))),
    section('How she remembers', h('div', { class: 'prose small', html: renderMarkdown([
      '- **Explicitly**: say *remember that…*, use `/remember`, or press the feather on any message.',
      '- **By reflection**: every few exchanges she reflects and inscribes durable facts, strengthens what recurs and revises what changed.',
      '- **Episodes**: each conversation leaves a one-line episode, so she can recall *that* you spoke of something, and find it again.',
      '- **In context**: only the memories relevant to your message (plus pinned ones) enter her context, within a budget you control.',
      '- **Dreams** are never remembered.',
    ].join('\n')) })));
}

// =====================================================================================================
// The Archive: your notes
// =====================================================================================================
const archiveState = { open: null, editing: false, query: '', expanded: new Set() };

function archiveSheet(tab) {
  return sheet({
    name: 'archive', title: 'THE ARCHIVE', sub: 'Your notes, which she may read and, with your leave, amend', iconName: 'archive',
    tabs: [{ id: 'notes', label: 'Notes' }, { id: 'search', label: 'Search' }, { id: 'connect', label: 'Folders & index' }],
    tab, render: renderArchive,
  });
}

async function renderArchive(tab, body, s) {
  const tree = await get('/api/notes/tree');
  if (!tree.connected || tab === 'connect') return connectTab(body, s, tree);
  if (tab === 'search') return notesSearchTab(body, s);
  const treeEl = h('nav', { class: 'note-tree', 'aria-label': 'Notes' });
  const view = h('div', { class: 'note-view' });
  const paintInto = (items, container, parent) => {
    for (const item of items) {
      if (item.type === 'folder') {
        const key = `${parent}/${item.name}`;
        const open = archiveState.expanded.has(key) || (archiveState.open || '').startsWith(`${key.slice(1)}/`);
        const children = h('div', { class: 'tree-children', hidden: !open });
        container.append(h('button', { type: 'button', class: ['tree-item', item.granted && 'tree-grant'], onclick: () => {
          children.hidden = !children.hidden;
          if (children.hidden) archiveState.expanded.delete(key); else archiveState.expanded.add(key);
        } }, iconEl(item.granted && !item.writable ? 'lock' : 'folder'), item.name,
          item.granted ? accessBadge(item.writable) : null), children);
        paintInto(item.children, children, key);
      } else {
        container.append(noteButton(item));
      }
    }
  };
  const noteButton = (item) => h('button', { type: 'button', class: ['tree-item', archiveState.open === item.path && 'on'], title: item.path,
    onclick: () => { archiveState.open = item.path; archiveState.editing = false; s.refresh(); } }, iconEl('note'), item.name.replace(/\.(md|markdown|txt)$/i, ''));
  paintInto(tree.tree || [], treeEl, '');
  if (!tree.tree?.length) treeEl.append(h('div', { class: 'empty' }, 'No notes here yet.'));
  const where = tree.single
    ? [h('span', { class: 'mono faint grow ellipsis', title: tree.root }, tree.root), accessBadge(tree.writable)]
    : [h('span', { class: 'faint grow' }, `${tree.folders.length} granted folders`)];
  const writableNames = (tree.folders || []).filter((f) => f.writable).map((f) => f.label);
  body.append(h('div', { class: 'row wrap', style: { marginBottom: '.8rem' } },
    ...where,
    tree.listing?.notes !== undefined ? h('span', { class: 'badge' }, `${tree.listing.notes} notes`) : null,
    !tree.writable ? null : button('New note', async () => {
      const help = tree.single ? 'A relative path inside your notes folder. Markdown (.md) is best.'
        : `Begin with the folder's name. Only these may hold new notes: ${writableNames.join(', ')}.`;
      const path = await promptDialog('A new note', { placeholder: tree.single ? 'folder/name.md' : `${writableNames[0]}/name.md`, ok: 'Create', help });
      if (!path?.trim()) return;
      archiveState.open = path.trim().endsWith('.md') || /\.\w+$/.test(path.trim()) ? path.trim() : `${path.trim()}.md`;
      archiveState.editing = true;
      archiveState.creating = true;
      s.refresh();
    }, { small: true, iconName: 'plus' }),
    iconButton('refresh', 'Reload', () => s.refresh())),
  h('div', { class: 'notes-layout' }, treeEl, view));
  await noteView(view, s);
}

async function noteView(view, s) {
  const path = archiveState.open;
  if (!path) {
    view.append(h('div', { class: 'empty' }, 'Choose a note to read it. She can search, quote and (with your leave) amend them.'));
    return;
  }
  let note = { path, content: '' };
  if (!archiveState.creating) {
    try { note = await get('/api/notes/read', { path }); } catch (error) {
      view.append(h('div', { class: 'notice error' }, iconEl('warn'), error.message));
      return;
    }
  }
  const head = h('div', { class: 'row wrap', style: { marginBottom: '.6rem' } }, h('span', { class: 'note-path grow' }, note.path));
  view.append(head);
  if (archiveState.editing) {
    const area = h('textarea', { class: 'textarea code', rows: 24, spellcheck: true });
    area.value = note.content;
    head.append(
      button('Cancel', () => { archiveState.editing = false; archiveState.creating = false; if (!note.content && !archiveState.creating) archiveState.open = null; s.refresh(); }, { small: true, kind: 'ghost' }),
      button('Save', async () => {
        try {
          await post('/api/notes/save', { path: note.path, content: area.value });
          toast('Saved. A backup of the previous version was kept.', { kind: 'ok' });
          archiveState.editing = false;
          archiveState.creating = false;
          s.refresh();
        } catch (error) { toastError(error, 'Not saved'); }
      }, { small: true, kind: 'primary', iconName: 'check' }));
    view.append(area);
    requestAnimationFrame(() => area.focus());
    return;
  }
  head.append(
    button('Ask her about it', () => {
      emit('composer:fill', { text: `About the note “${note.path}”: `, mode: 'notes' });
      activeSheet()?.close();
    }, { small: true, iconName: 'feather' }),
    note.writable ? button('Edit', () => { archiveState.editing = true; s.refresh(); }, { small: true, iconName: 'edit' })
      : h('span', { class: 'badge', 'data-tip': note.note || 'Read only' }, iconEl('lock'), 'Read only'),
    iconButton('copy', 'Copy the text', async () => toast((await copyText(note.content)) ? 'Copied.' : 'Copy refused.', { timeout: 1500 })));
  if (note.total_chars && note.total_chars > (note.content || '').length) view.append(h('div', { class: 'notice' }, iconEl('info'), 'Only the first part of a long note is shown.'));
  view.append(h('div', { class: 'card prose', html: renderMarkdown(note.content || '*(empty)*') }));
}

async function notesSearchTab(body, s) {
  const input = h('input', { class: 'input', type: 'search', placeholder: 'Search your notes (exact words first, then related words)…', value: archiveState.query });
  const results = h('div', { class: 'stack', style: { marginTop: '.8rem' } });
  const run = async () => {
    archiveState.query = input.value.trim();
    if (!archiveState.query) { results.replaceChildren(h('div', { class: 'empty' }, 'Type, then press Enter.')); return; }
    results.replaceChildren(h('div', { class: 'row' }, h('span', { class: 'spinner' }), 'Searching…'));
    try {
      const data = await get('/api/notes/search', { q: archiveState.query });
      const info = data.info || {};
      results.replaceChildren(
        h('div', { class: 'faint small' }, `${data.results.length} result${data.results.length === 1 ? '' : 's'} · ${info.mode === 'keywords' ? 'related words (no exact match)' : 'exact matches'} · searched ${info.checked ?? '?'} of ${info.total ?? '?'} notes`),
        ...data.results.map((r) => h('div', { class: 'card' },
          h('div', { class: 'card-head' }, iconEl('note'), h('button', { type: 'button', class: 'btn btn-ghost btn-sm', onclick: () => { archiveState.open = r.path; archiveState.editing = false; s.setTab('notes'); } }, r.path),
            r.terms ? h('span', { class: 'faint small' }, r.terms.join(', ')) : null),
          ...(r.matches || []).slice(0, 4).map((m) => h('div', { class: 'small muted', style: { marginTop: '.25rem' } }, h('span', { class: 'mono faint' }, `${m.line}: `), m.text)))));
      if (!data.results.length) results.append(h('div', { class: 'empty' }, 'Nothing found.'));
    } catch (error) { results.replaceChildren(h('div', { class: 'notice error' }, iconEl('warn'), error.message)); }
  };
  input.addEventListener('keydown', (event) => { if (event.key === 'Enter') run(); });
  body.append(input, results);
  if (archiveState.query) run(); else results.append(h('div', { class: 'empty' }, 'Type, then press Enter.'));
  requestAnimationFrame(() => input.focus());
}

function accessBadge(writable) {
  return writable
    ? h('span', { class: 'badge ok', 'data-tip': 'She may read and change notes here; every change waits for your approval' }, 'read & write')
    : h('span', { class: 'badge', 'data-tip': 'She may read notes here, and never change them' }, iconEl('lock'), 'read only');
}

const ACCESS_CHOICES = [{ value: 'read', label: 'Read only' }, { value: 'write', label: 'Read & write' }];

async function connectTab(body, s, tree) {
  const v = state.settings?.vault || {};
  const grants = (v.folders || []).map((g) => ({ path: g.path, access: g.access, label: g.label || null }));
  const status = tree.grants || [];
  // The settings the server returns are used at once, so the redrawn tab never shows a stale grant.
  const apply = async (vaultPatch) => {
    state.settings = await patch('/api/settings', { vault: vaultPatch });
    emit('settings', state.settings);
  };
  const saveVault = async (patchValue, message) => {
    try { await apply(patchValue); if (message) toast(message, { kind: 'ok' }); s.refresh(); } catch (error) { toastError(error); }
  };
  const saveGrants = async (list, message, added) => {
    try {
      await apply({ folders: list });
      if (added) {      // a refused grant is taken back at once, and the reason shown
        const fresh = await get('/api/notes/tree');
        const refused = (fresh.grants || []).find((g) => g.path === added && !g.ok);
        if (refused) {
          await apply({ folders: list.filter((g) => g.path !== added) });
          toast(`Not granted: ${refused.error}`, { kind: 'error', timeout: 9000 });
          s.refresh();
          return;
        }
      }
      if (message) toast(message, { kind: 'ok' });
      s.refresh();
    } catch (error) { toastError(error); }
  };
  const path = h('input', { class: 'input code', placeholder: '/home/you/Notes or C:\\Users\\you\\Notes' });
  const name = h('input', { class: 'input', placeholder: '(optional) the name her paths use' });
  let access = 'read';
  const backup = h('input', { class: 'input code', placeholder: '(default: the backups folder in her data, outside your notes)', value: v.backup_dir || '' });
  const rows = grants.map((grant, index) => {
    const info = status.find((g) => g.path === grant.path) || {};
    const warn = info.error || (grant.access === 'write' && info.ok && !info.disk_writable
      ? 'This account may not write here, so she treats it as read only.' : '');
    return h('div', { class: 'grant-row' },
      h('div', { class: 'grow', style: { minWidth: 0 } },
        h('div', { class: 'row', style: { gap: '.45rem' } }, iconEl(grant.access === 'write' ? 'folder' : 'lock'),
          h('b', {}, info.name || grant.label || grant.path.split(/[\\/]/).filter(Boolean).pop() || grant.path)),
        h('div', { class: 'mono faint small ellipsis', title: grant.path }, grant.path),
        warn ? h('div', { class: 'small', style: { color: 'var(--blood-hi, #d66)' } }, iconEl('warn'), ' ', warn) : null),
      segmented(ACCESS_CHOICES, grant.access, (value) => saveGrants(grants.map((g, i) => (i === index ? { ...g, access: value } : g)),
        value === 'write' ? 'She may now change notes there, each change with your approval.' : 'She may now only read there.')),
      button('Revoke', async () => {
        if (!(await confirmDialog(`She will no longer read or change anything in ${grant.path}. The notes themselves are untouched.`,
          { title: 'Revoke this folder?', ok: 'Revoke', cancel: 'Keep it', iconName: 'lock' }))) return;
        saveGrants(grants.filter((_, i) => i !== index), 'Revoked.');
      }, { small: true, kind: 'ghost' }));
  });
  body.append(
    h('div', { class: 'notice' }, iconEl('shield'), h('div', {},
      'She may use only the folders you grant here, nothing else on your computer. ',
      h('b', {}, 'Read only'), ': she may list, search, read and quote notes, and can never change them. ',
      h('b', {}, 'Read & write'), ': she may also propose changes, and each one waits for your approval as an exact diff. ',
      'Hidden and sensitive files (keys, .env, …) are never read, and only .md, .markdown and .txt notes are used.')),
    section('Granted folders',
      rows.length ? h('div', { class: 'stack', style: { gap: '.5rem' } }, ...rows)
        : h('div', { class: 'empty' }, 'No folder is granted yet. Point her at a folder of Markdown notes (an Obsidian vault works).'),
      h('div', { class: 'grant-add' },
        field('Folder', path),
        field('Name', name, 'With more than one folder, note paths begin with this name, e.g. Research/Plan.md.'),
        fieldRow('Access', 'Read only unless you choose otherwise.', segmented(ACCESS_CHOICES, access, (value) => { access = value; })),
        h('div', { class: 'row' }, button('Grant', () => {
          const p = path.value.trim();
          if (!p) { toast('Name a folder first.', { kind: 'warn' }); return; }
          saveGrants([...grants.filter((g) => g.path !== p), { path: p, access, label: name.value.trim() || null }],
            access === 'write' ? 'Granted: read & write.' : 'Granted: read only.', p);
        }, { kind: 'primary', iconName: 'link' })))),
    section('Safekeeping',
      field('Backups of changed notes', backup, 'Before she changes a note, the original is kept here, outside your folders.'),
      h('div', { class: 'row' }, button('Save', () => saveVault({ backup_dir: backup.value.trim() || null }, 'Kept.'), { small: true })),
      fieldRow('Kind of folder', 'A plain folder of notes or an Obsidian vault. The same guards apply to both: only .md, .markdown and .txt notes, and hidden folders such as .obsidian are never read.',
        segmented([{ value: 'folder', label: 'Folder' }, { value: 'vault', label: 'Vault' }], v.access_mode || 'folder', (value) => saveVault({ access_mode: value })))),
    section('Finding passages',
      fieldRow('Retrieval', 'Lexical: exact and related words (no model needed). Hybrid: adds meaning-based search with an embedding model.',
        segmented([{ value: 'lexical', label: 'Lexical' }, { value: 'hybrid', label: 'Hybrid' }], v.retrieval || 'lexical', (value) => saveVault({ retrieval: value }))),
      fieldRow('Embedding model', 'For hybrid retrieval: e.g. ollama/nomic-embed-text (local) or an OpenAI-compatible embedding model.',
        (() => { const i = h('input', { class: 'input code', value: v.embedding_model || '', placeholder: 'ollama/nomic-embed-text' }); i.addEventListener('change', () => saveVault({ embedding_model: i.value.trim() || null })); return i; })()),
      fieldRow('Grounded answers', 'In /notes mode, she quotes passages and every quotation is verified against your notes.',
        toggle(v.grounded_answers !== false, (value) => saveVault({ grounded_answers: value }))),
      tree.connected && v.retrieval === 'hybrid' ? h('div', { class: 'row' },
        button('Rebuild the index', async () => {
          const t = toast('Indexing your notes…', { timeout: 0, iconName: 'book' });
          try { const r = await post('/api/notes/index/rebuild'); t.close(); toast(`Indexed ${r.notes} notes into ${r.passages} passages${r.embedded ? ` (${r.embedded} embedded)` : ''}.`, { kind: 'ok' }); if (r.notice) toast(r.notice, { kind: 'warn', timeout: 12000 }); } catch (error) { t.close(); toastError(error); }
        }, { iconName: 'refresh' }),
        button('Clear the index', async () => { try { await del('/api/notes/index'); toast('Index cleared.', { kind: 'ok' }); } catch (error) { toastError(error); } }, { kind: 'ghost' })) : null));
}

// =====================================================================================================
// Covenants: MCP servers
// =====================================================================================================
function covenantSheet(tab) {
  return sheet({
    name: 'covenants', title: 'COVENANTS', sub: 'Tools from MCP servers, bound by your leave', iconName: 'covenant',
    tabs: [{ id: 'bound', label: 'Bound' }, { id: 'catalog', label: 'Catalog' }, { id: 'config', label: 'mcp.json' }, { id: 'serve', label: 'Maria as a server' }],
    tab, render: renderCovenants,
  });
}

const STATE_BADGE = { running: 'ok', ready: 'ok', starting: 'warn', stopped: '', failed: 'err', disabled: '' };

async function renderCovenants(tab, body, s) {
  const data = await get('/api/mcp');
  if (tab === 'catalog') return catalogTab(body, s, data);
  if (tab === 'config') return configTab(body, s, data);
  if (tab === 'serve') return serveTab(body);
  const runtimes = data.runtimes || {};
  if (!runtimes.npx || !runtimes.uvx) {
    body.append(h('div', { class: 'notice warn' }, iconEl('warn'), h('div', {},
      !runtimes.npx ? 'Node.js (npx) was not found: covenants run with npx will not start. ' : '',
      !runtimes.uvx ? 'uv (uvx) was not found: covenants run with uvx will not start. ' : '',
      'Install them, then restart the covenant.')));
  }
  body.append(fieldRow('New tools default to', 'Whether tools from covenants run freely or ask you first. Each tool can be set below.',
    segmented([{ value: 'ask', label: 'Ask me' }, { value: 'allow', label: 'Allow' }], data.default, async (value) => {
      try { await patch('/api/settings', { tools: { mcp_default: value } }); emit('settings-changed'); } catch (error) { toastError(error); }
    })));
  const servers = data.servers || [];
  if (!servers.length) {
    body.append(h('div', { class: 'empty' }, 'No covenants are bound. Choose one from the catalog, or paste your Claude Desktop mcp.json.'),
      h('div', { class: 'row', style: { justifyContent: 'center' } }, button('Open the catalog', () => s.setTab('catalog'), { kind: 'primary', iconName: 'covenant' })));
    return;
  }
  const permissions = data.permissions || {};
  const setPermission = async (key, level) => {
    try { await patch('/api/mcp/permissions', { [key]: level }); toast('So be it.', { timeout: 1200 }); } catch (error) { toastError(error); }
  };
  const level = (key, fallback) => select([{ value: 'default', label: fallback }, { value: 'allow', label: 'Allow' }, { value: 'ask', label: 'Ask' }, { value: 'deny', label: 'Deny' }],
    permissions[key] || 'default', (v) => setPermission(key, v));
  for (const server of servers) {
    const action = async (verb) => { try { await post(`/api/mcp/servers/${encodeURIComponent(server.name)}/${verb}`); setTimeout(() => s.refresh(), 700); } catch (error) { toastError(error); } };
    const stateName = server.disabled ? 'disabled' : server.state;
    body.append(h('div', { class: 'card' },
      h('div', { class: 'card-head' }, iconEl('covenant'), h('b', {}, server.name), h('span', { class: `badge ${STATE_BADGE[stateName] || ''}` }, stateName),
        h('span', { class: 'badge' }, server.transport), server.offline ? h('span', { class: 'badge', 'data-tip': 'Never touches the network: usable in veiled conversations' }, 'offline') : null,
        h('span', { class: 'faint small' }, `${server.tools.length} tools`),
        h('div', { class: 'card-actions' },
          server.disabled ? button('Enable', () => action('enable'), { small: true, kind: 'primary' }) : button('Disable', () => action('disable'), { small: true, kind: 'ghost' }),
          !server.disabled ? iconButton('refresh', 'Restart', () => action('restart')) : null,
          !server.disabled && server.state === 'running' ? iconButton('stop', 'Stop', () => action('stop')) : null,
          iconButton('trash', 'Unbind', async () => {
            if (!(await confirmDialog(`Unbind the covenant “${server.name}”?`, { ok: 'Unbind', danger: true }))) return;
            try { await del(`/api/mcp/servers/${encodeURIComponent(server.name)}`); s.refresh(); } catch (error) { toastError(error); }
          }))),
      h('div', { class: 'mono faint', style: { marginTop: '.35rem', wordBreak: 'break-all' } }, server.command),
      server.error ? h('div', { class: 'notice error' }, iconEl('warn'), server.error) : null,
      server.log?.length && server.state === 'failed' ? h('pre', { class: 'stderr', text: server.log.join('\n') }) : null,
      fieldRow('Every tool of this covenant', 'Overrides the default; single tools below override this.', level(`mcp:${server.name}`, `Default (${data.default})`)),
      server.tools.length ? h('div', { class: 'server-tools' }, server.tools.map((t) => h('div', { class: 'server-tool' },
        h('span', { class: 'name' }, t.name), h('span', { class: 'desc', title: t.description }, t.description || ''),
        t.read_only ? h('span', { class: 'badge ok' }, 'read-only') : null,
        level(t.id, 'Inherit')))) : null));
  }
}

function catalogTab(body, s, data) {
  const bound = new Set((data.servers || []).map((x) => x.catalog).filter(Boolean));
  body.append(h('p', { class: 'muted' }, 'Well-known MCP servers. Each runs on your machine as its own program; you approve its tools as she uses them.'),
    h('div', { class: 'catalog' }, (data.catalog || []).map((entry) => h('div', { class: ['card', bound.has(entry.id) && 'hl'] },
      h('div', { class: 'card-head' }, iconEl('covenant'), h('b', { class: 'grow' }, entry.name),
        h('span', { class: 'badge' }, entry.runtime === 'node' ? 'npx' : entry.runtime === 'python' ? 'uvx' : entry.runtime || 'remote'),
        entry.offline ? h('span', { class: 'badge ok' }, 'offline') : null),
      h('p', {}, entry.description),
      h('div', { class: 'row' },
        bound.has(entry.id) ? h('span', { class: 'badge gold' }, iconEl('check'), 'bound') : button('Bind', () => bindDialog(entry, s), { small: true, kind: 'primary', iconName: 'link' }),
        entry.docs ? h('a', { href: entry.docs, target: '_blank', rel: 'noopener noreferrer', class: 'small' }, 'About it') : null)))));
}

function bindDialog(entry, s) {
  const inputs = (entry.inputs || []).map((item) => ({ item, el: h('input', { class: 'input code', type: item.kind === 'secret' ? 'password' : 'text', placeholder: item.placeholder || (item.kind === 'path' ? '/full/path' : ''), autocomplete: 'off' }) }));
  const name = h('input', { class: 'input', value: entry.id, placeholder: entry.id });
  modal({
    title: `Bind ${entry.name}`, iconName: 'covenant',
    body: h('div', { class: 'stack' }, h('p', {}, entry.description),
      ...inputs.map(({ item, el }) => field(item.label, el, item.kind === 'secret' ? 'Stored in her private secrets file, never in mcp.json; passed to the server as an environment value.' : '')),
      field('Name', name, 'How the covenant is known (tool names start with it).')),
    actions: [{ label: 'Cancel', kind: 'ghost' }, { label: 'Bind', kind: 'primary', icon: 'link', onClick: async () => {
      const values = Object.fromEntries(inputs.map(({ item, el }) => [item.key, el.value.trim()]));
      try {
        await post(`/api/mcp/catalog/${entry.id}`, { values, name: name.value.trim() || entry.id });
        toast(`${entry.name} is bound; it is starting.`, { kind: 'ok' });
        s.setTab('bound');
        setTimeout(() => s.refresh(), 1500);
      } catch (error) { toastError(error, 'Not bound'); return false; }
      return true;
    } }],
  });
}

function configTab(body, s, data) {
  const area = h('textarea', { class: 'textarea code', rows: 22, spellcheck: false });
  area.value = data.config || '{\n  "mcpServers": {}\n}';
  body.append(h('p', { class: 'muted' }, 'The same format as Claude Desktop’s configuration: paste yours to bring every server across. ',
    'Use ${NAME} for secrets; she fills them from your environment or her secrets file.'),
  area,
  h('div', { class: 'row', style: { marginTop: '.6rem' } },
    button('Validate', () => { try { JSON.parse(area.value); toast('Well-formed JSON.', { kind: 'ok', timeout: 1500 }); } catch (error) { toast(error.message, { kind: 'error' }); } }, { kind: 'ghost' }),
    h('span', { class: 'spacer' }),
    button('Save and restart covenants', async () => {
      try { JSON.parse(area.value); } catch (error) { toast(error.message, { kind: 'error', title: 'Not valid JSON' }); return; }
      try { await put('/api/mcp/config', { text: area.value }); toast('Saved; the covenants are restarting.', { kind: 'ok' }); s.setTab('bound'); } catch (error) { toastError(error); }
    }, { kind: 'primary', iconName: 'check' })));
}

function serveTab(body) {
  const snippet = JSON.stringify({ mcpServers: { maria: { command: 'maria', args: ['mcp', 'serve'] } } }, null, 2);
  const code = (text) => h('div', { class: 'codebox' }, h('pre', { text }), iconButton('copy', 'Copy', async () => toast((await copyText(text)) ? 'Copied.' : 'Copy refused.', { timeout: 1400 })));
  body.append(h('div', { class: 'prose', html: renderMarkdown([
    'Maria can also serve **other** assistants and editors as an MCP server, over stdio. They gain these tools:',
    '',
    '- `recall` and `remember`: her long-term memory (the same journal you see here)',
    '- `journal`: the journal as Markdown',
    '- `ask_maria`: ask her a question; she answers with her own vessel, memories and tools (unattended: nothing that needs approval)',
    '- `search_notes` and `read_note`: your archive, when one is connected',
    '',
    'Add this to the client’s configuration (Claude Desktop, Cursor, VS Code and others use the same shape):',
  ].join('\n')) }), code(snippet), h('p', { class: 'muted' }, 'Or test it from a terminal:'), code('maria mcp serve'));
}

// =====================================================================================================
// Rituals: scheduled prompts
// =====================================================================================================
function ritualSheet(tab) {
  return sheet({
    name: 'rituals', title: 'RITUALS', sub: 'Prompts she performs on a schedule, while the server runs', iconName: 'ritual',
    tabs: [{ id: 'list', label: 'Rituals' }, { id: 'new', label: 'Appoint a ritual' }], tab, render: renderRituals,
  });
}

let editingRitual = null;

async function renderRituals(tab, body, s) {
  const data = await get('/api/rituals');
  state.rituals = data.rituals || [];
  if (tab === 'new') return ritualForm(body, s, editingRitual);
  if (!state.rituals.length) {
    body.append(h('div', { class: 'empty' }, 'No rituals yet. A morning brief, a weekly review of your notes, a daily word of encouragement…'),
      h('div', { class: 'row', style: { justifyContent: 'center' } }, button('Appoint one', () => { editingRitual = null; s.setTab('new'); }, { kind: 'primary', iconName: 'plus' })));
    return;
  }
  body.append(h('div', { class: 'row', style: { marginBottom: '.7rem' } }, h('span', { class: 'grow muted small' }, 'Rituals run unattended: anything that needs your approval is refused, and cloud vessels need consent given beforehand.'),
    button('Appoint a ritual', () => { editingRitual = null; s.setTab('new'); }, { kind: 'primary', iconName: 'plus', small: true })));
  for (const r of state.rituals) {
    body.append(h('div', { class: ['card', !r.enabled && 'archived'] },
      h('div', { class: 'card-head' }, iconEl('ritual'), h('b', {}, r.title), h('span', { class: 'badge gold' }, r.description),
        r.model ? h('span', { class: 'badge' }, modelLabel(r.model)) : null,
        h('div', { class: 'card-actions' },
          toggle(r.enabled, async (enabled) => { try { await post('/api/rituals', { ...pick(r), enabled }); s.refresh(); } catch (error) { toastError(error); } }, 'Enabled'),
          iconButton('play', 'Perform now', async () => { try { await post(`/api/rituals/${r.id}/run`); toast(`“${r.title}” begins.`, { kind: 'ok', iconName: 'ritual' }); setTimeout(() => s.refresh(), 1500); } catch (error) { toastError(error); } }),
          iconButton('edit', 'Edit', () => { editingRitual = r; s.setTab('new'); }),
          iconButton('trash', 'Delete', async () => {
            if (!(await confirmDialog(`End the ritual “${r.title}”? Its conversation is kept.`, { ok: 'End it', danger: true }))) return;
            try { await del(`/api/rituals/${r.id}`); s.refresh(); } catch (error) { toastError(error); }
          }))),
      h('div', { class: 'small muted', style: { whiteSpace: 'pre-wrap', margin: '.4rem 0' } }, r.prompt.length > 280 ? `${r.prompt.slice(0, 280)}…` : r.prompt),
      h('div', { class: 'mem-meta' },
        r.enabled && r.next_run ? h('span', {}, iconEl('clock'), ` next ${new Date(r.next_run * 1000).toLocaleString()}`) : null,
        r.last_run ? h('span', {}, `last ${relTime(r.last_run)} · ${r.last_status || '…'}`) : h('span', {}, 'never performed'),
        r.conversation_id ? h('button', { type: 'button', class: 'btn btn-ghost btn-sm', onclick: () => { activeSheet()?.close(); openConversation(r.conversation_id); } }, iconEl('thread'), 'Its conversation') : null)));
  }
}

const pick = (r) => ({ id: r.id, title: r.title, prompt: r.prompt, schedule: r.schedule, enabled: r.enabled, model: r.model || '' });
const DAYS = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'];

function parseSchedule(text = 'daily@09:00') {
  const t = text.toLowerCase();
  let m;
  if (t === 'hourly') return { kind: 'hourly' };
  if ((m = /^every@(\d+)([mhd])$/.exec(t))) return { kind: 'every', n: m[1], unit: m[2] };
  if ((m = /^(daily|weekdays|weekends)@(\d{1,2}:\d{2})$/.exec(t))) return { kind: m[1], time: m[2].padStart(5, '0') };
  if ((m = /^weekly@(\w{3})@(\d{1,2}:\d{2})$/.exec(t))) return { kind: 'weekly', day: m[1], time: m[2].padStart(5, '0') };
  if ((m = /^once@(\d{4}-\d{2}-\d{2})[t ](\d{2}:\d{2})$/.exec(t))) return { kind: 'once', at: `${m[1]}T${m[2]}` };
  return { kind: 'daily', time: '09:00' };
}

function composeSchedule(v) {
  switch (v.kind) {
    case 'hourly': return 'hourly';
    case 'every': return `every@${Math.max(1, parseInt(v.n || '30', 10))}${v.unit || 'm'}`;
    case 'weekly': return `weekly@${v.day || 'mon'}@${v.time || '09:00'}`;
    case 'once': return `once@${(v.at || '').replace('T', 'T')}`;
    default: return `${v.kind}@${v.time || '09:00'}`;
  }
}

function ritualForm(body, s, ritual) {
  const r = ritual || { title: '', prompt: '', schedule: 'daily@08:30', enabled: true, model: '' };
  const title = h('input', { class: 'input', value: r.title, placeholder: 'Morning brief' });
  const prompt = h('textarea', { class: 'textarea', rows: 6, placeholder: 'Greet me, tell me the date and what my notes say I planned for today. Keep it brief.' });
  prompt.value = r.prompt;
  const sched = parseSchedule(r.schedule);
  const preview = h('span', { class: 'badge gold' });
  const controls = h('div', { class: 'row wrap' });
  const paintControls = () => {
    const time = h('input', { class: 'input', type: 'time', value: sched.time || '09:00', style: { width: '8rem' }, onchange: (e) => { sched.time = e.target.value; update(); } });
    const parts = [];
    if (sched.kind === 'every') {
      parts.push(h('input', { class: 'input', type: 'number', min: 1, value: sched.n || 30, style: { width: '6rem' }, oninput: (e) => { sched.n = e.target.value; update(); } }),
        select([{ value: 'm', label: 'minutes' }, { value: 'h', label: 'hours' }, { value: 'd', label: 'days' }], sched.unit || 'm', (v) => { sched.unit = v; update(); }));
    } else if (sched.kind === 'weekly') {
      parts.push(select(DAYS.map((d) => ({ value: d, label: d })), sched.day || 'mon', (v) => { sched.day = v; update(); }), time);
    } else if (sched.kind === 'once') {
      parts.push(h('input', { class: 'input', type: 'datetime-local', value: sched.at || '', onchange: (e) => { sched.at = e.target.value; update(); } }));
    } else if (sched.kind !== 'hourly') parts.push(time);
    controls.replaceChildren(select(['hourly', 'every', 'daily', 'weekdays', 'weekends', 'weekly', 'once'].map((k) => ({ value: k, label: k })), sched.kind,
      (v) => { sched.kind = v; paintControls(); update(); }), ...parts, preview);
  };
  const update = () => { preview.textContent = composeSchedule(sched); };
  paintControls();
  update();
  const models = [{ value: '', label: `Default vessel (${modelLabel(state.settings?.active_model)})` },
    ...state.models.filter((m) => m.available).map((m) => ({ value: m.ref, label: `${m.model} · ${m.provider_name}` }))];
  let model = r.model || '';
  body.append(
    section(ritual ? `Edit “${ritual.title}”` : 'A new ritual',
      field('Title', title),
      field('What she should do', prompt, 'Written as you would ask her. Each performance is added to the ritual’s own conversation.'),
      field('When', controls, 'Times are this machine’s local time. Rituals run while the maria server runs; missed ones run once when it returns.'),
      field('Vessel', select(models, model, (v) => { model = v; }), 'Local vessels are best: unattended rituals cannot ask your consent for cloud ones.'),
      h('div', { class: 'row' },
        ritual ? button('Cancel', () => { editingRitual = null; s.setTab('list'); }, { kind: 'ghost' }) : null,
        h('span', { class: 'spacer' }),
        button(ritual ? 'Save' : 'Appoint', async () => {
          if (!title.value.trim() || !prompt.value.trim()) { toast('A ritual needs a title and words to perform.', { kind: 'warn' }); return; }
          try {
            await post('/api/rituals', { id: ritual?.id, title: title.value.trim(), prompt: prompt.value.trim(), schedule: composeSchedule(sched), enabled: r.enabled !== false, model });
            toast(ritual ? 'Saved.' : 'Appointed.', { kind: 'ok', iconName: 'ritual' });
            editingRitual = null;
            s.setTab('list');
          } catch (error) { toastError(error, 'Not saved'); }
        }, { kind: 'primary', iconName: 'check' }))));
  requestAnimationFrame(() => title.focus());
}

on('notes-changed', () => { if (activeSheet()?.name === 'archive' && !archiveState.editing) activeSheet().refresh(); });
on('memories-changed', () => { if (activeSheet()?.name === 'journal') activeSheet().refresh(); });
on('mcp-changed', () => { if (activeSheet()?.name === 'covenants' && activeSheet().tab === 'bound') activeSheet().refresh(); });
on('rituals-changed', () => { if (activeSheet()?.name === 'rituals' && activeSheet().tab === 'list') activeSheet().refresh(); });
