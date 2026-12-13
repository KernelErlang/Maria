// The conversation: rendering the thread, streaming answers live (thoughts, tool use, approvals),
// branches, message actions, the header controls and the context meter.

import { get, post, patch, del, followRun, download, api } from './api.js';
import { icon } from './icons.js';
import { sigil, clocktower, divider, candle, moonPhase } from './art.js';
import { renderMarkdown, stripMarkdown } from './markdown.js';
import {
  h, fill, $, $$, svg, iconEl, iconButton, button, toast, toastError, menu, confirmDialog, promptDialog, modal,
  clockTime, fullTime, fmtTokens, fmtNum, fmtBytes, copyText, lightbox, relTime,
} from './ui.js';
import {
  state, emit, on, ui, isDream, modelLabel, modelInfo, effectiveModel, effectiveVeil, localityOf, isDemo, saveLocal, loadLocal,
} from './state.js';
import { sound } from './effects.js';
import { speak, stopSpeaking, speakingNow, canSpeak } from './voice.js';

let thread;
let inner;
let stick = true;
const baseTitle = 'Maria';

export function textOf(content) {
  if (typeof content === 'string') return content;
  if (Array.isArray(content)) {
    return content.map((p) => (typeof p === 'string' ? p : p?.type === 'text' ? p.text : '')).filter(Boolean).join('\n');
  }
  return String(content ?? '');
}

// -- scrolling ----------------------------------------------------------------------------------------------------
const atBottom = () => thread.scrollHeight - thread.scrollTop - thread.clientHeight < 90;
export function scrollToBottom(force = false) {
  if (!force && !stick) return;
  thread.scrollTop = thread.scrollHeight;
  stick = true;
  updateJump();
}
function updateJump() {
  const jump = $('#jump');
  if (jump) jump.hidden = atBottom() || !state.messages.length && !state.run;
}

export function initChat() {
  thread = $('#thread');
  inner = $('#thread-inner');
  thread.addEventListener('scroll', () => { stick = atBottom(); updateJump(); }, { passive: true });
  $('#jump').addEventListener('click', () => { thread.scrollTo({ top: thread.scrollHeight, behavior: 'smooth' }); stick = true; });
  inner.addEventListener('click', onThreadClick);
  $('#model-chip').addEventListener('click', (event) => modelMenu(event.currentTarget));
  $('#veil-chip').addEventListener('click', (event) => veilMenu(event.currentTarget));
  $('#conv-menu').addEventListener('click', (event) => conversationMenu(event.currentTarget));
  const title = $('#conv-title');
  title.addEventListener('dblclick', startRename);
  title.addEventListener('keydown', (event) => {
    if (event.key === 'Enter') { event.preventDefault(); title.blur(); }
    if (event.key === 'Escape') { title.textContent = state.conversation?.title || ''; title.blur(); }
  });
  title.addEventListener('blur', finishRename);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) document.title = currentTitle(); });
  on('settings', () => { updateHeader(); if (!state.messages.length) renderThread(); });
  on('models', () => updateHeader());
}

// -- the thread ----------------------------------------------------------------------------------------------------
export function renderThread({ keepScroll = false } = {}) {
  const wasBottom = atBottom();
  const top = thread.scrollTop;
  inner.classList.add('no-anim');
  inner.replaceChildren();
  if (!state.messages.length && !state.run) {
    inner.classList.remove('no-anim');
    inner.append(hero());
    updateHeader();
    thread.scrollTop = 0;
    updateJump();
    return;
  }
  const upto = state.conversation?.summary_upto;
  state.messages.forEach((m, i) => {
    inner.append(renderMessage(m, { last: i === state.messages.length - 1 }));
    if (upto && m.id === upto && i < state.messages.length - 1) inner.append(condensedMarker());
  });
  const last = state.messages.at(-1);
  if (last?.role === 'assistant' && last.meta?.suggestions?.length && ui().suggestions !== false && !state.run) {
    inner.append(suggestionsEl(last.meta.suggestions));
  }
  requestAnimationFrame(() => inner.classList.remove('no-anim'));
  if (!keepScroll || wasBottom) scrollToBottom(true);
  else thread.scrollTop = top;
  updateHeader();
  updateContextFromMessages();
}

function condensedMarker() {
  return h('div', { class: 'notice', style: { justifyContent: 'center', fontStyle: 'italic' } }, iconEl('compress'),
    h('span', {}, 'The pages above are condensed into her summary; she reads the summary, not the pages.'),
    button('Read it', () => modal({ title: 'What she remembers of the earlier pages', iconName: 'scroll', wide: true,
      body: h('div', { class: 'prose', html: renderMarkdown(state.conversation?.summary || '(no summary yet)') }) }), { small: true, kind: 'ghost' }));
}

function hero() {
  const moon = moonPhase();
  const stats = state.memoryStats || state.status?.memory || {};
  const store = state.status?.store || {};
  const dream = state.pending.dream;
  const demo = isDemo(effectiveModel());
  const cards = [
    { icon: 'feather', title: 'Inscribe a memory', text: 'Tell her something worth keeping.', run: () => emit('composer:fill', { text: 'Remember that ' }) },
    { icon: 'globe', title: 'Search the night', text: 'Answer with a fresh web search.', run: () => emit('composer:mode', 'web') },
    { icon: 'book', title: 'Consult your archive', text: 'Answers from your notes, quoted.', run: () => (state.status?.vault?.ok ? emit('composer:mode', 'notes') : emit('open-panel', { name: 'archive' })) },
    { icon: 'clip', title: 'Hand her a document', text: 'PDF, Word, code, images and more.', run: () => emit('composer:attach') },
    (store.conversations || 0) < 5   // newcomers are offered the guide; later, rituals take its place
      ? { icon: 'help', title: 'New here?', text: 'How to use Maria, step by step.', run: () => emit('guide') }
      : { icon: 'ritual', title: 'Appoint a ritual', text: 'A task she performs on a schedule.', run: () => emit('open-panel', { name: 'rituals' }) },
    { icon: 'dream', title: dream ? 'Wake from the dream' : 'Begin a dream', text: dream ? 'Return to remembered conversation.' : 'Incognito: nothing is remembered.',
      run: () => newConversation({ dream: !dream }) },
  ];
  return h('div', { class: 'hero' },
    h('div', { class: 'hero-art', html: clocktower() + `<div class="candles">${candle()}${candle()}</div>` }),
    h('h2', { class: 'hero-greeting' }, dream ? 'Sleep, then, and dream a while. Nothing said here will be kept.' : state.greeting || 'Welcome home, good hunter.'),
    h('p', { class: 'hero-sub' }, moon.name, h('span', { class: 'sep' }, '✦'), `${Math.round(moon.illumination * 100)}% lit`,
      h('span', { class: 'sep' }, '✦'), new Date().toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long' })),
    svg(divider()),
    dream ? h('div', { class: 'dream-banner' }, '☾ A dream: unremembered, unrecorded, gone when Maria sleeps.') : null,
    demo ? h('div', { class: 'notice warn', style: { maxWidth: '640px', marginBottom: '.4rem', textAlign: 'left' } }, iconEl('warn'),
      h('div', { class: 'grow' }, h('b', {}, 'She speaks through the demo vessel. '),
        'Bind a real model (Ollama or LM Studio on this machine, or a free cloud key) and she will truly answer.'),
      button('Bind a vessel', () => emit('open-panel', { name: 'workshop', tab: 'vessels' }), { small: true, kind: 'primary' })) : null,
    h('div', { class: 'hero-cards' }, cards.map((c) => h('button', { type: 'button', class: 'hero-card', onclick: c.run }, iconEl(c.icon),
      h('div', {}, h('b', {}, c.title), c.text)))),
    h('div', { class: 'hero-foot' },
      h('span', {}, `Insight ${fmtNum(stats.insight || 0)}: she remembers ${fmtNum(stats.active || 0)} things`),
      h('button', { type: 'button', onclick: () => emit('open-panel', { name: 'journal' }) }, 'Open her journal'),
      store.conversations ? h('span', {}, `${fmtNum(store.conversations)} conversations kept`) : null,
      h('button', { type: 'button', onclick: () => emit('palette') }, 'Commands (Ctrl K)')));
}

// -- one message ----------------------------------------------------------------------------------------------------
export function renderMessage(m, { last = false } = {}) {
  const user = m.role === 'user';
  const el = h('article', {
    class: ['msg', user ? 'msg-user' : 'msg-assistant', m.status === 'error' && 'error', m.pinned && 'pinned', last && 'last'],
    dataset: { id: m.id }, 'aria-label': user ? 'Your message' : 'Maria',
  });
  if (!user) el.append(h('div', { class: 'msg-avatar', html: sigil(40) }));
  const body = h('div', { class: 'msg-body' });
  el.append(body);
  if (user) {
    const mode = m.meta?.mode;
    if (mode || m.meta?.ritual) {
      body.append(h('div', { class: 'msg-head' }, m.meta?.ritual ? h('span', { class: 'badge gold' }, iconEl('ritual'), 'ritual') : null,
        mode ? h('span', { class: 'badge gold' }, iconEl(MODE_ICON[mode] || 'spark'), MODE_LABEL[mode] || mode) : null));
    }
    const bubble = h('div', { class: 'bubble' }, h('div', { class: 'msg-content', text: textOf(m.content) }), attachmentsEl(m.meta?.attachments));
    body.append(bubble);
  } else {
    body.append(headEl(m));
    if (m.meta?.division) body.append(divisionEl(m.meta.division));
    const steps = stepsEl(m.meta?.steps || []);
    if (steps) body.append(steps);
    for (const n of (m.meta?.notices || []).filter((x) => x.level !== 'info')) body.append(noticeEl(n));
    if (m.meta?.grounded) body.append(groundedEl(m.meta.grounded));
    body.append(h('div', { class: 'msg-content prose', html: renderMarkdown(textOf(m.content)) }));
    const files = filesEl(m.meta?.sources);
    if (files) body.append(files);
    const sources = sourcesEl(m.meta?.sources);
    if (sources) body.append(sources);
  }
  body.append(footEl(m));
  return el;
}

const MODE_LABEL = { ask: 'no tools', notes: 'from your notes', web: 'with a web search', divide: 'divided', normal: '' };
const MODE_ICON = { ask: 'ask', notes: 'book', web: 'globe', divide: 'divide' };

function headEl(m, live = false) {
  const ref = m.model && m.model !== 'maria/local' ? m.model : '';
  const locality = m.meta?.locality || (ref ? localityOf(ref) : 'local');
  return h('div', { class: 'msg-head' },
    h('span', { class: 'msg-name' }, 'MARIA'),
    h('span', { class: 'msg-time', title: m.created ? fullTime(m.created) : '' }, m.created ? clockTime(m.created) : live ? 'now' : ''),
    ref ? h('span', { class: 'badge model-badge', 'data-tip': `${ref}\n${locality === 'local' ? 'Ran on this machine' : 'A cloud service'}` },
      iconEl(locality === 'local' ? 'candle' : 'cloud'), modelLabel(ref)) : h('span', { class: 'badge model-badge', hidden: !live }),
    m.meta?.local ? h('span', { class: 'badge', 'data-tip': 'Answered by Maria herself; no model saw it.' }, iconEl('feather'), 'by her own hand') : null,
    m.meta?.ritual ? h('span', { class: 'badge gold' }, iconEl('ritual'), 'ritual') : null,
    m.meta?.edited ? h('span', { class: 'badge' }, 'corrected') : null,
    m.status === 'stopped' ? h('span', { class: 'badge warn' }, 'stopped') : null);
}

function attachmentsEl(items) {
  if (!items?.length) return null;
  return h('div', { class: 'msg-attachments' }, items.map((a) => (String(a.mime).startsWith('image/')
    ? h('img', { src: `/api/attachments/${encodeURIComponent(a.id)}`, alt: a.name, loading: 'lazy', onclick: (e) => lightbox(e.target.src, a.name) })
    : h('button', { type: 'button', class: 'file-chip', title: a.name, onclick: () => download(`/api/attachments/${encodeURIComponent(a.id)}`, a.name).catch(toastError) },
      iconEl('scroll'), h('span', {}, a.name)))));
}

const TOOL_ICONS = { get_datetime: 'clock', calculate: 'sliders', remember: 'feather', recall: 'brain', list_notes: 'folder', search_notes: 'search',
  read_note: 'note', find_passages: 'book', create_note: 'feather', edit_note: 'edit', web_search: 'globe', fetch_url: 'link' };
const GROUP_ICONS = { memory: 'brain', notes: 'book', web: 'globe', mcp: 'covenant', util: 'tool' };

function stepsEl(steps, container = null) {
  const wrap = container || h('div', { class: 'steps' });
  let any = false;
  for (const step of steps) {
    if (step.reasoning?.trim() && ui().show_reasoning !== false) { wrap.append(thoughtsEl(step.reasoning)); any = true; }
    for (const tool of step.tools || []) { wrap.append(toolCard(tool)); any = true; }
  }
  return any || container ? wrap : null;
}

function thoughtsEl(text, live = false) {
  const words = text.trim().split(/\s+/).length;
  return h('details', { class: 'thoughts' },
    h('summary', {}, iconEl('chevronRight', 'chev'), iconEl('brain'),
      h('span', { class: live ? 'shimmer thought-label' : 'thought-label' }, live ? 'She is musing…' : `Her thoughts · ${fmtNum(words)} words`)),
    h('div', { class: 'thought-text', text }));
}

function toolCard(t) {
  const state_ = t.running ? 'running' : t.ok ? 'ok' : 'fail';
  const card = h('details', { class: ['tool-card', state_], dataset: { toolId: t.id || '' } },
    h('summary', {},
      h('span', { class: 'tool-icon', html: icon(TOOL_ICONS[t.name] || GROUP_ICONS[t.group] || 'tool') }),
      h('span', { class: 'tool-name' }, t.label || t.name),
      h('span', { class: 'tool-args', title: t.args || '' }, t.args || ''),
      h('span', { class: 'tool-state' }, t.running ? h('span', { class: 'spinner' }) : iconEl(t.ok ? 'check' : 'x'),
        t.running ? 'working' : t.ms ? `${t.ms < 1000 ? `${t.ms} ms` : `${(t.ms / 1000).toFixed(1)} s`}` : '')),
    h('div', { class: 'tool-detail' },
      t.summary ? h('div', { class: 'tool-summary' }, t.summary) : null,
      t.server ? h('div', { class: 'tiny faint' }, `Covenant: ${t.server}`) : null,
      t.data?.diff ? diffEl(t.data.diff) : null,
      t.preview ? h('pre', { class: 'tool-preview', text: t.preview }) : null,
      filesEl(t.sources),
      sourcesEl(t.sources)));
  return card;
}

// -- the hunt, divided: subtasks, their tiers and vessels ------------------------------------------------------------------
const TIER_LABEL = { strong: 'Strong', standard: 'Standard', light: 'Light' };
const fmtMs = (ms) => (ms < 1000 ? `${ms} ms` : `${(ms / 1000).toFixed(1)} s`);

function pips(n, cls, label) {
  return h('span', { class: `pips ${cls}`, 'data-tip': `${label} ${n} of 5`, 'aria-label': `${label} ${n} of 5` },
    [1, 2, 3, 4, 5].map((i) => h('i', { class: i <= n ? 'on' : '' })));
}

function subtaskRow(t, tasks, n) {
  if (!t) return null;
  const local = t.locality ? t.locality === 'local' : t.model ? localityOf(t.model) === 'local' : true;
  const deps = (t.depends_on || []).map((d) => tasks.get(d)?.title || d);
  const stateIcon = t.status === 'running' ? h('span', { class: 'spinner' })
    : t.status === 'done' ? iconEl('check') : t.status === 'failed' ? iconEl('x') : iconEl('hourglass');
  const stateText = t.status === 'done' && t.ms ? fmtMs(t.ms) : t.status === 'running' ? 'working' : t.status === 'failed' ? 'failed' : 'waiting';
  return h('li', { class: ['subtask', `tier-${t.tier}`, `is-${t.status}`], dataset: { id: t.id } },
    h('details', {},
      h('summary', {},
        h('span', { class: 'subtask-n' }, String(n)),
        h('span', { class: `tier-badge ${t.tier}` }, TIER_LABEL[t.tier] || t.tier),
        h('span', { class: 'subtask-title' }, t.title),
        h('span', { class: 'subtask-meta' },
          pips(t.complexity, 'complexity', 'Complexity'),
          pips(t.importance, 'importance', 'Importance'),
          t.model ? h('span', { class: 'badge model-badge', 'data-tip': `${t.model}\n${local ? 'On this machine' : 'A cloud service'}` },
            iconEl(local ? 'candle' : 'cloud'), modelLabel(t.model)) : h('span', { class: 'badge warn' }, 'no vessel'),
          h('span', { class: 'tool-state' }, stateIcon, stateText))),
      h('div', { class: 'subtask-detail' },
        h('div', { class: 'small muted subtask-instructions' }, t.instructions),
        deps.length ? h('div', { class: 'tiny faint' }, `Built on: ${deps.join(' · ')}`) : null,
        t.tried?.length ? h('div', { class: 'tiny faint' }, `Handed on after: ${t.tried.map(modelLabel).join(', ')}`) : null,
        t.error ? h('div', { class: 'tiny warn-text' }, t.error) : null,
        t.output ? h('div', { class: 'prose subtask-output', html: renderMarkdown(t.output) }) : null)));
}

function divisionEl(d, { live = false } = {}) {
  const tasks = new Map((d.subtasks || []).map((t) => [t.id, t]));
  const order = d.order?.length ? d.order : [...tasks.keys()];
  const all = [...tasks.values()];
  const done = all.filter((t) => t.status === 'done').length;
  const failed = all.filter((t) => t.status === 'failed').length;
  const vessels = new Set(all.map((t) => t.model).filter(Boolean)).size;
  return h('details', { class: ['division-card', live && 'live'], open: live },
    h('summary', {}, iconEl('chevronRight', 'chev'), h('span', { class: 'tool-icon', html: icon('divide') }),
      h('span', { class: 'division-title' }, 'The hunt, divided'),
      h('span', { class: 'division-sum' }, `${done}/${tasks.size} parts${failed ? ` · ${failed} failed` : ''} · ${vessels} vessel${vessels === 1 ? '' : 's'}${d.ms ? ` · ${fmtMs(d.ms)}` : ''}`)),
    h('ol', { class: 'division-list' }, order.map((id, i) => subtaskRow(tasks.get(id), tasks, i + 1))),
    h('div', { class: 'tiny faint division-foot' },
      `${d.planner ? `Planned by ${modelLabel(d.planner)}. ` : ''}Hardest parts first, on the strongest vessel; each part saw only its instructions and the results it needed.`));
}

function diffEl(diff) {
  return h('div', { class: 'diff' }, String(diff || '').split('\n').slice(0, 1500).map((line) => h('div', {
    class: line.startsWith('+++') || line.startsWith('---') ? 'meta' : line.startsWith('@@') ? 'hunk' : line.startsWith('+') ? 'add' : line.startsWith('-') ? 'del' : '',
    text: line || ' ',
  })));
}

function noticeEl(n) {
  return h('div', { class: `notice ${n.level === 'warn' ? 'warn' : n.level === 'error' ? 'error' : ''}` }, iconEl(n.level === 'info' ? 'info' : 'warn'), h('div', {}, n.text));
}

function groundedEl(g) {
  const ok = g.verified;
  return h('div', { class: `notice ${ok ? '' : 'warn'}` }, iconEl(ok ? 'shield' : 'warn'),
    h('div', {}, ok ? `Grounded in ${g.passages} passage${g.passages === 1 ? '' : 's'} of your notes; every quotation was checked against the text.`
      : 'Some quotations could not be verified against your notes; treat them with suspicion.'));
}

// What she made (presentations, documents, spreadsheets, quizzes, email drafts, events): cards apart from her sources.
const KINDS = {
  presentation: { label: 'PowerPoint presentation', icon: 'present', action: 'Download' },
  document: { label: 'Word document', icon: 'wordDoc', action: 'Download' },
  spreadsheet: { label: 'Excel workbook', icon: 'sheet', action: 'Download' },
  quiz: { label: 'Quiz', icon: 'quiz', action: 'Download the quiz page' },
  email: { label: 'Email draft', icon: 'mail', action: 'Download the draft' },
  event: { label: 'Calendar event', icon: 'calendar', action: 'Add to calendar' },
};

function saveFile(f) {
  download(`/api/attachments/${encodeURIComponent(f.id)}`, f.name).catch((error) => toastError(error, 'Not downloaded'));
}

function filesEl(sources) {
  const files = (sources || []).filter((s) => s.type === 'file' && s.id);
  if (!files.length) return null;
  return h('div', { class: 'file-cards' }, files.map((f) => {
    const kind = KINDS[f.kind] || KINDS.presentation;
    const detail = f.detail || (f.slides ? `${f.slides} slides` : '');
    const card = h('div', { class: 'file-card' },
      h('div', { class: 'file-icon' }, iconEl(kind.icon)),
      h('div', { class: 'grow', style: { minWidth: 0 } },
        h('div', { class: 'file-name', title: f.name }, f.name),
        h('div', { class: 'faint small' }, [kind.label, detail, fmtBytes(f.size || 0)].filter(Boolean).join(' · ')
          + (f.saved ? ` · also saved to ${f.saved}` : ''))),
      f.kind === 'email' ? null : button(kind.action, () => saveFile(f), { kind: 'primary', small: true, iconName: 'download' }));
    if (f.kind === 'quiz' && Array.isArray(f.quiz?.questions)) return h('div', { class: 'craft' }, card, quizEl(f.quiz));
    if (f.kind === 'email' && f.email) return h('div', { class: 'craft' }, card, emailEl(f, f.email));
    return card;
  }));
}

// A quiz taken in the chat: answers are checked here, and nothing is sent anywhere.
function quizEl(quiz) {
  // Only well-formed questions (an imported conversation could carry anything).
  const usable = quiz.questions.filter((q) => q && Array.isArray(q.options) && Array.isArray(q.answer));
  const items = usable.map((q, n) => {
    const kind = q.type === 'multiple' ? 'checkbox' : 'radio';
    const options = q.options.map((option, i) => h('label', { class: 'quiz-option' },
      h('input', { type: kind, name: `q${n}-${Math.random().toString(36).slice(2, 7)}`, value: String(i) }), h('span', {}, option)));
    const why = h('div', { class: 'quiz-why', hidden: true }, q.explanation || '');
    return { q, box: h('div', { class: 'quiz-q' },
      h('div', { class: 'quiz-text' }, h('span', { class: 'quiz-n' }, `${n + 1}.`), q.question),
      q.type === 'multiple' ? h('div', { class: 'faint small' }, 'Choose every right answer.') : null,
      ...options, why), options, why };
  });
  const score = h('div', { class: 'quiz-score', 'aria-live': 'polite' });
  const check = () => {
    let right = 0;
    for (const item of items) {
      const picked = item.options.map((label, i) => (label.querySelector('input').checked ? i : -1)).filter((i) => i >= 0);
      item.options.forEach((label, i) => {
        label.classList.toggle('right', item.q.answer.includes(i));
        label.classList.toggle('wrong', !item.q.answer.includes(i) && picked.includes(i));
      });
      if (picked.length === item.q.answer.length && picked.every((i) => item.q.answer.includes(i))) right += 1;
      item.why.hidden = !item.q.explanation;
    }
    score.textContent = `You scored ${right} of ${items.length}.`;
  };
  const again = () => {
    for (const item of items) {
      item.options.forEach((label) => { label.classList.remove('right', 'wrong'); label.querySelector('input').checked = false; });
      item.why.hidden = true;
    }
    score.textContent = '';
  };
  return h('div', { class: 'quiz' },
    quiz.description ? h('p', { class: 'faint' }, quiz.description) : null,
    ...items.map((item) => item.box), score,
    h('div', { class: 'row' }, button('Check my answers', check, { kind: 'primary', small: true, iconName: 'check' }),
      button('Try again', again, { kind: 'ghost', small: true, iconName: 'refresh' })));
}

// An email draft: she never sends it; the user opens it in their own mail program.
function emailEl(file, mail) {
  const field = (label, value) => (value ? h('div', { class: 'mail-field' }, h('span', { class: 'faint' }, label), h('span', {}, value)) : null);
  const list = (value) => (Array.isArray(value) ? value.join(', ') : '');
  const link = typeof mail.mailto === 'string' && mail.mailto.startsWith('mailto:') ? mail.mailto : null;
  return h('div', { class: 'mail' },
    field('To', list(mail.to)), field('Cc', list(mail.cc)), field('Subject', mail.subject),
    field('Attached', list(mail.attachments)),
    h('pre', { class: 'mail-body', text: mail.body || '' }),
    h('div', { class: 'faint small' }, 'A draft: nothing has been sent. Open it in your mail program, check it, and send it yourself.'
      + (mail.attachments?.length ? ' The attachments are in the draft file (a mail link cannot carry them).' : '')),
    h('div', { class: 'row wrap' },
      link ? h('a', { class: 'btn btn-primary btn-sm', href: link, rel: 'noopener' }, iconEl('mail'), 'Open in my mail app') : null,
      button('Copy the text', async () => toast((await copyText(`Subject: ${mail.subject}\n\n${mail.body}`)) ? 'Copied.' : 'Copy refused.', { timeout: 1500 }),
        { small: true, kind: 'ghost', iconName: 'copy' }),
      button('Download the draft', () => saveFile(file), { small: true, kind: 'ghost', iconName: 'download' })));
}

function sourcesEl(sources) {
  sources = (sources || []).filter((s) => s.type !== 'file');
  if (!sources.length) return null;
  return h('div', { class: 'sources' }, sources.slice(0, 16).map((s, i) => {
    if (s.type === 'web' && s.url) {
      let host = s.url;
      try { host = new URL(s.url).hostname.replace(/^www\./, ''); } catch { /* keep */ }
      return h('a', { class: 'source', href: s.url, target: '_blank', rel: 'noopener noreferrer', 'data-tip': `${s.title || ''}\n${s.url}` },
        h('span', { class: 'n' }, String(i + 1)), iconEl('globe'), h('span', {}, s.title || host));
    }
    if (s.type === 'note' && s.path) {
      return h('button', { type: 'button', class: 'source', 'data-tip': `Open ${s.path}${s.lines ? ` (lines ${s.lines})` : ''}`,
        onclick: () => emit('open-panel', { name: 'archive', note: s.path }) },
      h('span', { class: 'n' }, String(i + 1)), iconEl('note'), h('span', {}, `${s.path}${s.lines ? ` · ${s.lines}` : ''}`));
    }
    return h('span', { class: 'source' }, h('span', { class: 'n' }, String(i + 1)), h('span', {}, s.title || s.path || s.id || 'source'));
  }));
}

export function showSuggestions(messageId, items) {
  const last = state.messages.at(-1);
  if (!last || last.id !== messageId || state.run || ui().suggestions === false || !items?.length) return;
  last.meta = { ...(last.meta || {}), suggestions: items };
  inner.querySelectorAll('.suggestions').forEach((el) => el.remove());
  inner.append(suggestionsEl(items));
  scrollToBottom();
}

function suggestionsEl(items) {
  return h('div', { class: 'suggestions', 'aria-label': 'Suggested follow-ups' },
    items.slice(0, 4).map((text, i) => h('button', { type: 'button', class: 'suggestion', style: { animationDelay: `${i * 70}ms` }, onclick: () => send({ text }) }, text)));
}

function footEl(m) {
  const user = m.role === 'user';
  const text = textOf(m.content);
  const actions = h('div', { class: 'msg-actions' });
  const add = (name, label, fn, cls = '') => actions.append(iconButton(name, label, fn, { cls }));
  add('copy', 'Copy', async () => toast((await copyText(text)) ? 'Copied to your clipboard.' : 'Copying was refused by the browser.', { kind: 'ok', timeout: 1800 }));
  if (user) {
    add('edit', 'Edit and ask again (keeps the original as a branch)', () => emit('composer:edit', m));
    add('feather', 'Inscribe in her journal', () => inscribe(m));
  } else {
    if (canSpeak) add(speakingNow() === m.id ? 'stop' : 'speaker', 'Read aloud', () => toggleSpeech(m), speakingNow() === m.id ? 'on' : '');
    add('refresh', 'Answer again', () => send({ regenerate: m.id }));
    add('duel', 'Duel: answer again with another vessel', (event) => duelMenu(event.currentTarget, m));
    add('feather', 'Inscribe in her journal', () => inscribe(m));
    add('pin', m.pinned ? 'Unpin' : 'Pin', () => togglePin(m), m.pinned ? 'on' : '');
    add('edit', 'Correct this answer', () => correct(m));
  }
  add('trash', 'Delete (and what follows it)', () => removeMessage(m));
  const foot = h('div', { class: 'msg-foot' }, actions);
  if ((m.siblings?.length || 0) > 1) {
    const i = m.branch_index ?? m.siblings.indexOf(m.id);
    foot.append(h('div', { class: 'branch-nav', 'aria-label': 'Branches' },
      iconButton('chevronLeft', 'Previous branch', () => switchBranch(m.siblings[i - 1]), { disabled: i <= 0 }),
      h('span', {}, `${i + 1} / ${m.siblings.length}`),
      iconButton('chevronRight', 'Next branch', () => switchBranch(m.siblings[i + 1]), { disabled: i >= m.siblings.length - 1 })));
  }
  if (!user && m.meta) foot.append(auditEl(m));
  return foot;
}

function auditEl(m) {
  const meta = m.meta || {};
  const bits = [];
  const usage = meta.usage || {};
  if (usage.prompt_tokens || usage.completion_tokens) {
    bits.push(h('span', { class: 'badge', 'data-tip': `Prompt ${fmtNum(usage.prompt_tokens)} tokens · answer ${fmtNum(usage.completion_tokens)} tokens` },
      `${fmtTokens(usage.prompt_tokens || 0)} → ${fmtTokens(usage.completion_tokens || 0)}`));
  }
  const timing = meta.timing || {};
  if (timing.total_ms) {
    bits.push(h('span', { class: 'badge', 'data-tip': timing.first_token_ms ? `First words after ${(timing.first_token_ms / 1000).toFixed(1)} s` : 'Total time' },
      iconEl('hourglass'), `${(timing.total_ms / 1000).toFixed(1)} s`));
  }
  if (meta.memories?.length) {
    bits.push(h('span', { class: 'badge gold', 'data-tip': `Memories she drew on:\n${meta.memories.map((x) => `· ${x.text}`).join('\n')}` }, iconEl('brain'), String(meta.memories.length)));
  }
  if (meta.echoes?.length) {
    bits.push(h('span', { class: 'badge', 'data-tip': `Echoes of earlier conversations:\n${meta.echoes.map((x) => `· ${x.title}`).join('\n')}` }, iconEl('thread'), String(meta.echoes.length)));
  }
  if (meta.tool_mode) bits.push(h('span', { class: 'badge', 'data-tip': meta.tool_mode === 'json' ? 'Tools through the JSON protocol (the model has no native tool calling)' : 'Native tool calling' }, meta.tool_mode));
  if (meta.route && meta.route !== 'manual' && meta.route !== 'explicit') bits.push(h('span', { class: 'badge', 'data-tip': 'Routing chose this category' }, meta.route));
  if (meta.compacted) bits.push(h('span', { class: 'badge', 'data-tip': 'Older pages were condensed to fit the context window' }, iconEl('compress')));
  return h('div', { class: 'msg-audit' }, bits);
}

// -- message actions ------------------------------------------------------------------------------------------------
function toggleSpeech(m) {
  if (speakingNow() === m.id) { stopSpeaking(); refreshMessage(m.id); return; }
  const p = state.settings?.persona || {};
  speak(textOf(m.content), { id: m.id, voiceName: p.voice_name, rate: p.voice_rate, pitch: p.voice_pitch, onEnd: () => refreshMessage(m.id) });
  refreshMessage(m.id);
}

function refreshMessage(id) {
  const i = state.messages.findIndex((x) => x.id === id);
  const el = inner.querySelector(`.msg[data-id="${CSS.escape(id)}"]`);
  if (i < 0 || !el) return;
  el.replaceWith(renderMessage(state.messages[i], { last: i === state.messages.length - 1 }));
}

async function inscribe(m) {
  const selection = String(window.getSelection?.() || '').trim();
  const text = textOf(m.content);
  const seed = selection && text.includes(selection) ? selection : stripMarkdown(text).split(/(?<=[.!?])\s/).slice(0, 2).join(' ');
  const value = await promptDialog('Inscribe in her journal', {
    value: seed.slice(0, 380), multiline: true, ok: 'Inscribe', iconName: 'feather',
    help: 'One durable fact, in a sentence. She refuses secrets (keys, passwords) and keeps the journal small.',
  });
  if (!value?.trim()) return;
  try {
    const result = await post('/api/memories', { text: value.trim(), kind: 'fact', importance: 0.75 });
    toast(result.created ? 'Inscribed in her journal.' : 'She already knew; the memory grows stronger.', { kind: 'ok' });
  } catch (error) { toastError(error, 'She would not inscribe it'); }
}

async function togglePin(m) {
  try {
    const updated = await patch(`/api/messages/${m.id}`, { pinned: !m.pinned });
    m.pinned = updated?.pinned ?? !m.pinned;
    refreshMessage(m.id);
    toast(m.pinned ? 'Pinned: she keeps this answer in view.' : 'Unpinned.', { timeout: 1800 });
  } catch (error) { toastError(error); }
}

async function correct(m) {
  const value = await promptDialog('Correct her answer', { value: textOf(m.content), multiline: true, ok: 'Keep this version', iconName: 'edit',
    help: 'The corrected text replaces the answer in this conversation (and in what she reads from now on).' });
  if (value === null || value === textOf(m.content)) return;
  try {
    const updated = await patch(`/api/messages/${m.id}`, { content: value });
    Object.assign(m, { content: updated.content, meta: updated.meta });
    refreshMessage(m.id);
  } catch (error) { toastError(error); }
}

async function removeMessage(m) {
  const later = state.messages.length - state.messages.findIndex((x) => x.id === m.id) - 1;
  const ok = await confirmDialog(later > 0 ? `Delete this message and the ${later} that follow it on this branch?` : 'Delete this message?',
    { title: 'Strike it from the record', ok: 'Delete', danger: true, iconName: 'trash' });
  if (!ok) return;
  try {
    const result = await del(`/api/messages/${m.id}`);
    state.messages = result.messages || [];
    renderThread({ keepScroll: true });
  } catch (error) { toastError(error); }
}

async function switchBranch(messageId) {
  if (!messageId || !state.conversation) return;
  if (state.run) { toast('Let her finish (or stop her) before changing branches.'); return; }
  try {
    const result = await post(`/api/conversations/${state.conversation.id}/branch`, { message_id: messageId });
    state.messages = result.messages || [];
    renderThread({ keepScroll: true });
  } catch (error) { toastError(error); }
}

function duelMenu(anchor, m) {
  const current = m.model;
  const items = availableModels().filter((x) => x.ref !== current).slice(0, 30).map((x) => ({
    label: x.model, hint: `${x.provider_name} · ${x.locality}`, icon: x.locality === 'local' ? 'candle' : 'cloud', onClick: () => send({ regenerate: m.id, model: x.ref }),
  }));
  menu(anchor, [{ heading: 'Let another vessel answer' }, ...(items.length ? items : [{ label: 'No other vessel is ready', disabled: true }])]);
}

export function availableModels() {
  return state.models.filter((x) => x.available && x.enabled !== false);
}

// -- clicks inside rendered markdown ------------------------------------------------------------------------------
async function onThreadClick(event) {
  const action = event.target.closest('[data-act]');
  if (action) {
    const block = action.closest('.codeblock');
    if (action.dataset.act === 'copy-code' && block) {
      const ok = await copyText(block.querySelector('code').innerText);
      const label = action.querySelector('span');
      if (label) { label.textContent = ok ? 'Copied' : 'Refused'; setTimeout(() => { label.textContent = 'Copy'; }, 1400); }
    }
    if (action.dataset.act === 'wrap-code' && block) block.classList.toggle('wrap');
    return;
  }
  const img = event.target.closest('.prose img');
  if (img) lightbox(img.src, img.alt);
}

// -- sending and streaming --------------------------------------------------------------------------------------------
export async function send({ text = '', attachments = [], mode = state.mode, parentId, regenerate, model } = {}) {
  if (state.run) { toast('She is still answering. Stop her first (Esc) or wait a moment.'); return false; }
  const conversation = state.conversation;
  const body = { text, attachments: attachments.map((a) => a.id), mode: regenerate ? 'normal' : mode, conversation_id: conversation?.id ?? null };
  if (!conversation) {
    if (state.pending.veil) body.veil = state.pending.veil;
    body.dream = state.pending.dream;
    if (state.pending.model) body.model = state.pending.model;
  }
  if (model) body.model = model;
  if (parentId !== undefined) body.parent_id = parentId;
  if (regenerate) body.regenerate = regenerate;

  if (!state.messages.length) inner.replaceChildren();
  inner.querySelectorAll('.suggestions').forEach((el) => el.remove());
  inner.querySelector('.msg.last')?.classList.remove('last');
  let optimistic = null;
  if (regenerate) {
    const index = state.messages.findIndex((x) => x.id === regenerate);
    const target = state.messages[index];
    const cut = target?.role === 'assistant' ? index : index + 1;
    if (cut >= 0) {
      for (const m of state.messages.slice(cut)) inner.querySelector(`.msg[data-id="${CSS.escape(m.id)}"]`)?.remove();
      state.messages = state.messages.slice(0, cut);
    }
  } else {
    optimistic = { id: `pending-${Date.now()}`, role: 'user', content: text, meta: { attachments: attachments.map(({ id, name, mime, size }) => ({ id, name, mime, size })), mode: mode !== 'normal' ? mode : undefined }, created: Date.now() / 1000 };
    inner.append(renderMessage(optimistic));
  }
  const live = new LiveAnswer({ optimistic });
  inner.append(live.el);
  scrollToBottom(true);
  sound.quill();
  maybeAskNotifications();

  const run = { id: null, conversationId: conversation?.id || null, controller: new AbortController(), live };
  state.run = run;
  emit('run', run);
  let result;
  try {
    result = await post('/api/chat', body);
  } catch (error) {
    live.fail(error.message);
    state.run = null;
    emit('run', null);
    if (optimistic) emit('composer:restore', { text, attachments });
    return false;
  }
  run.id = result.run_id;
  run.conversationId = result.conversation_id;
  if (!conversation) {
    const dream = isDream(result.conversation_id);
    state.conversation = { id: result.conversation_id, title: '', veil: body.veil || state.settings?.privacy?.default_veil || 'ask', model: body.model || '', dream, pinned: false };
    state.pending = { veil: null, model: '', dream: false };
    if (dream) { state.dreams.unshift({ id: result.conversation_id, title: 'A dream', created: Date.now() / 1000 }); persistDreams(); }
    setHash(result.conversation_id);
    emit('conversation-opened', result.conversation_id);
    emit('conversations-changed');
  }
  updateHeader();
  follow(run);
  return true;
}

async function follow(run, after = 0) {
  let final = null;
  try {
    final = await followRun(run.id, { signal: run.controller.signal, after, onEvent: (event) => run.live.handle(event) });
  } catch (error) {
    run.live.fail(error.status === 404 ? 'The answer was lost (the server restarted?).' : error.message);
  }
  if (run.controller.signal.aborted) return;
  await finishRun(run, final);
}

async function finishRun(run, final) {
  if (state.run !== run) return;
  state.run = null;
  emit('run', null);
  run.live.finish(final?.status);
  const status = final?.status || 'error';
  if (state.conversation?.id === run.conversationId) await reload({ keepScroll: true });
  emit('conversations-changed');
  const answer = [...state.messages].reverse().find((m) => m.role === 'assistant');
  if (status === 'ok') {
    sound.chime(answer?.meta?.local ? 659.25 : 523.25);
    if (document.hidden) {
      document.title = `✦ ${currentTitle()}`;
      notify('Maria has answered', stripMarkdown(textOf(answer?.content || '')).slice(0, 180));
    }
    if (state.settings?.persona?.auto_speak && answer && !answer.meta?.local) toggleSpeech(answer);
  }
}

export function stop() {
  const run = state.run;
  if (!run) return false;
  if (run.id) post(`/api/runs/${run.id}/cancel`).catch(() => {});
  run.live.setStatus('Stopping…');
  return true;
}

function detachRun() {
  const run = state.run;
  if (!run) return;
  run.controller.abort();
  state.run = null;
  emit('run', null);
}

class LiveAnswer {
  constructor({ optimistic = null, replay = false } = {}) {
    this.optimistic = optimistic;
    this.replay = replay;
    this.steps = [];
    this.current = -1;
    this.texts = [];
    this.tools = new Map();
    this.thoughts = new Map();
    this.started = Date.now();
    this.firstWords = false;
    this.frame = 0;
    this.head = headEl({ created: Date.now() / 1000, meta: {} }, true);
    this.status = h('div', { class: 'status-line shimmer' }, 'She considers your words…');
    this.typing = h('div', { class: 'typing', 'aria-hidden': 'true' }, h('i'), h('i'), h('i'));
    this.stepsEl = h('div', { class: 'steps' });
    this.notices = h('div');
    this.content = h('div', { class: 'msg-content prose', 'aria-live': 'polite' });
    this.el = h('article', { class: 'msg msg-assistant streaming', 'aria-busy': 'true' },
      h('div', { class: 'msg-avatar', html: sigil(40, { animated: true }) }),
      h('div', { class: 'msg-body' }, this.head, this.stepsEl, this.notices, this.status, this.typing, this.content));
    this.timer = setInterval(() => this.tickStatus(), 1000);
  }

  setStatus(text) {
    this.statusText = text;
    this.status.textContent = text;
    this.status.hidden = false;
  }

  tickStatus() {
    if (this.firstWords || !this.status.isConnected) return;
    const seconds = Math.round((Date.now() - this.started) / 1000);
    if (seconds >= 3) this.status.textContent = `${this.statusText || 'She considers your words…'} ${seconds}s`;
  }

  handle(event) {
    switch (event.type) {
      case 'user_message':
        if (this.optimistic && !event.regenerate) {
          const el = inner.querySelector(`.msg[data-id="${CSS.escape(this.optimistic.id)}"]`);
          if (el) el.dataset.id = event.message.id;
          this.optimistic = null;
        }
        break;
      case 'model': {
        const badge = this.head.querySelector('.model-badge');
        if (badge) {
          badge.hidden = false;
          badge.replaceChildren(iconEl(event.locality === 'local' ? 'candle' : 'cloud'), modelLabel(event.ref));
          badge.setAttribute('data-tip', `${event.ref} · ${event.provider}\n${event.locality === 'local' ? 'On this machine' : 'A cloud service'}${event.route ? ` · route: ${event.route}` : ''}`);
        }
        this.setStatus(`She consults ${modelLabel(event.ref)}${event.locality === 'local' ? '' : ' (cloud)'}…`);
        break;
      }
      case 'context':
        setContext(event.stats);
        break;
      case 'step':
        this.current = event.n;
        this.steps[event.n] = { reasoning: '', text: '' };
        this.texts[event.n] = '';
        break;
      case 'reasoning': {
        if (ui().show_reasoning === false) break;
        const step = this.ensureStep();
        step.reasoning += event.text;
        let el = this.thoughts.get(this.current);
        if (!el) {
          el = thoughtsEl(step.reasoning, true);
          this.thoughts.set(this.current, el);
          this.stepsEl.append(el);
        }
        el.querySelector('.thought-text').textContent = step.reasoning;
        this.typing.hidden = true;
        this.setStatus('She is musing…');
        break;
      }
      case 'text':
        this.ensureStep();
        this.texts[this.current] = (this.texts[this.current] || '') + event.text;
        this.words();
        break;
      case 'step_text':
        this.ensureStep();
        this.texts[this.current] = event.text;
        this.words();
        break;
      case 'reset':
        this.steps = []; this.texts = []; this.current = -1;
        this.tools.clear(); this.thoughts.clear();
        this.stepsEl.replaceChildren();
        this.content.replaceChildren();
        this.firstWords = false;
        break;
      case 'tool_start': {
        this.settleThoughts();
        const card = toolCard({ ...event, running: true });
        this.tools.set(event.id, card);
        this.stepsEl.append(card);
        this.typing.hidden = true;
        this.setStatus(`${event.label || event.name}…`);
        this.firstWords = false;
        scrollToBottom();
        break;
      }
      case 'tool_end': {
        const old = this.tools.get(event.id);
        const card = toolCard({ ...event, label: old?.querySelector('.tool-name')?.textContent, args: old?.querySelector('.tool-args')?.textContent, running: false });
        if (old) { card.open = old.open; old.replaceWith(card); } else this.stepsEl.append(card);
        this.tools.set(event.id, card);
        this.setStatus('She weighs what she found…');
        break;
      }
      case 'division':
        if (event.stage === 'planning') this.setStatus('She divides the hunt…');
        else if (event.stage === 'plan') {
          this.division = { planner: event.planner, order: event.order, subtasks: event.subtasks.map((t) => ({ ...t })) };
          this.renderDivision();
          this.setStatus('Her vessels take up their parts…');
        } else if (event.stage === 'assembling') this.setStatus('She assembles the parts into one answer…');
        break;
      case 'subtask': {
        const t = this.division?.subtasks.find((x) => x.id === event.id);
        if (!t) break;
        if (event.status === 'running') Object.assign(t, { status: 'running', model: event.model, locality: event.locality });
        else if (event.status === 'retry') t.tried = [...(t.tried || []), event.model];
        else if (event.status === 'done') Object.assign(t, { status: 'done', model: event.model, locality: event.locality, ms: event.ms, output: event.output });
        else if (event.status === 'failed') Object.assign(t, { status: 'failed', error: event.error });
        this.renderDivision();
        if (event.status === 'running') this.setStatus(`${t.title} · ${modelLabel(event.model)}…`);
        break;
      }
      case 'approval':
        this.stepsEl.append(approvalCard(event));
        state.approvals.set(event.id, event);
        this.setStatus('She awaits your word…');
        this.typing.hidden = true;
        scrollToBottom(true);
        notify('Maria asks for your word', approvalTitle(event));
        sound.chime(392);
        break;
      case 'approval_closed':
        closeApproval(event.id, event.decision);
        break;
      case 'notice':
        if (event.level !== 'info') this.notices.append(noticeEl(event));
        else this.setStatus(event.text);
        break;
      case 'status':
        this.setStatus(event.text);
        break;
      case 'error':
        this.notices.append(noticeEl({ level: 'error', text: event.error }));
        if (event.kind === 'empty' && this.optimistic) inner.querySelector(`.msg[data-id="${CSS.escape(this.optimistic.id)}"]`)?.remove();
        break;
      default:
        break;
    }
  }

  renderDivision() {
    const el = divisionEl(this.division, { live: true });
    if (this.divisionEl) {
      el.open = this.divisionEl.open;
      for (const open of this.divisionEl.querySelectorAll('li.subtask > details[open]')) {
        el.querySelector(`li.subtask[data-id="${CSS.escape(open.parentElement.dataset.id)}"] > details`)?.setAttribute('open', '');
      }
      this.divisionEl.replaceWith(el);
    } else this.stepsEl.before(el);
    this.divisionEl = el;
    scrollToBottom();
  }

  ensureStep() {
    if (this.current < 0) { this.current = 0; this.steps[0] = { reasoning: '', text: '' }; this.texts[0] = ''; }
    return this.steps[this.current];
  }

  settleThoughts() {
    for (const el of this.thoughts.values()) {
      const label = el.querySelector('.thought-label');
      if (label?.classList.contains('shimmer')) {
        label.classList.remove('shimmer');
        label.textContent = `Her thoughts · ${fmtNum(el.querySelector('.thought-text').textContent.trim().split(/\s+/).length)} words`;
      }
    }
  }

  words() {
    if (!this.firstWords) {
      this.firstWords = true;
      this.settleThoughts();
      this.status.hidden = true;
      this.typing.hidden = true;
    }
    if (this.frame) return;
    this.frame = requestAnimationFrame(() => {
      this.frame = 0;
      this.content.innerHTML = renderMarkdown(this.texts.filter((t) => t && t.trim()).join('\n\n'), { streaming: true });
      scrollToBottom();
    });
  }

  fail(text) {
    clearInterval(this.timer);
    this.el.classList.remove('streaming');
    this.status.hidden = true;
    this.typing.hidden = true;
    this.notices.append(noticeEl({ level: 'error', text }));
  }

  finish() {
    clearInterval(this.timer);
    cancelAnimationFrame(this.frame);
    this.el.classList.remove('streaming');
    this.el.removeAttribute('aria-busy');
    this.settleThoughts();
  }
}

// -- approvals ------------------------------------------------------------------------------------------------------
export function approvalTitle(record) {
  const p = record.payload || {};
  switch (record.kind) {
    case 'note_write': return p.new_file ? `Create the note ${p.path}?` : `Change the note ${p.path}?`;
    case 'tool': return `Use ${p.label || p.tool}?`;
    case 'consent': return `Let ${p.provider} (a cloud service) see this conversation?`;
    case 'memory': return 'Inscribe a memory?';
    default: return 'She asks for your word.';
  }
}

export function approvalCard(record) {
  const p = record.payload || {};
  const body = [];
  let choices;
  if (record.kind === 'note_write' && p.file) {
    body.push(h('p', {}, `She would save a new file, ${p.path} (${fmtBytes(p.bytes || 0)}), in a folder you granted read and write. It never replaces an existing file.`), diffEl(p.diff));
    choices = [['allow', 'Seal it', 'primary', 'check'], ['deny', 'Forbid', 'ghost', 'x']];
  } else if (record.kind === 'note_write') {
    body.push(h('p', {}, p.new_file ? 'She would create a new note. Nothing is written unless you allow it; a backup is kept of anything she changes.'
      : `She would ${p.action || 'edit'} this note. The change, exactly:`), diffEl(p.diff));
    choices = [['allow', 'Seal it', 'primary', 'check'], ['deny', 'Forbid', 'ghost', 'x']];
  } else if (record.kind === 'tool') {
    body.push(h('p', {}, `${p.description || 'A tool from a covenant you bound.'}`),
      p.arguments ? h('pre', { class: 'tool-preview', text: p.arguments }) : null,
      h('p', { class: 'small faint' }, `${p.server ? `Covenant “${p.server}”. ` : ''}${p.read_only ? 'The server marks it read-only.' : 'It may change things outside Maria.'}`));
    choices = [['allow', 'Allow once', 'primary', 'check'], ['always', 'Always allow this tool', 'ghost', 'unlock'], ['deny', 'Refuse', 'ghost', 'x']];
  } else if (record.kind === 'consent') {
    const shares = [p.shares_memories && 'memories relevant to it', p.shares_notes && 'note excerpts she quotes'].filter(Boolean);
    body.push(h('p', {}, `${p.provider} runs ${p.model} outside this machine. To answer, it would receive this conversation${shares.length ? ` and ${shares.join(' and ')}` : ''}. Secrets she can recognise are redacted first.`));
    choices = [['allow', 'For this conversation', 'primary', 'check'], ['always', `Always trust ${p.provider}`, 'ghost', 'unlock'], ['deny', 'Keep it here', 'ghost', 'lock']];
  } else if (record.kind === 'memory') {
    body.push(h('p', {}, h('span', { class: 'badge gold' }, p.kind || 'fact'), ' ', p.text));
    choices = [['allow', 'Inscribe it', 'primary', 'feather'], ['deny', 'Let it pass', 'ghost', 'x']];
  } else {
    body.push(h('pre', { class: 'tool-preview', text: JSON.stringify(p, null, 2) }));
    choices = [['allow', 'Allow', 'primary', 'check'], ['deny', 'Refuse', 'ghost', 'x']];
  }
  const actions = h('div', { class: 'approval-actions' }, choices.map(([decision, label, kind, iconName]) => button(label, async (event) => {
    actions.querySelectorAll('button').forEach((b) => { b.disabled = true; });
    try {
      await post(`/api/approvals/${record.id}`, { decision });
      closeApproval(record.id, decision);
    } catch (error) {
      if (error.status === 404) closeApproval(record.id, 'expired');
      else { toastError(error); actions.querySelectorAll('button').forEach((b) => { b.disabled = false; }); }
    }
    event.stopPropagation();
  }, { kind, iconName, small: true })));
  return h('div', { class: 'approval', dataset: { approvalId: record.id }, role: 'group', 'aria-label': approvalTitle(record) },
    h('h4', {}, iconEl(record.kind === 'consent' ? 'veil' : record.kind === 'memory' ? 'feather' : record.kind === 'tool' ? 'covenant' : 'note'), approvalTitle(record)),
    ...body, actions, h('div', { class: 'verdict' }));
}

const VERDICTS = { allow: 'Granted', always: 'Granted, always', deny: 'Refused', expired: 'Already answered or expired', timeout: 'Expired unanswered' };
export function closeApproval(id, decision) {
  state.approvals.delete(id);
  $$(`.approval[data-approval-id="${CSS.escape(id)}"]`).forEach((card) => {
    card.classList.add('closed');
    const verdict = card.querySelector('.verdict');
    if (verdict) verdict.textContent = VERDICTS[decision] || decision;
  });
  emit('approval-closed', { id, decision });
}

// -- opening, reloading, creating ---------------------------------------------------------------------------------------------------
export async function openConversation(id, { quiet = false } = {}) {
  if (!id) { newConversation(); return; }
  if (state.run && state.run.conversationId !== id) detachRun();
  let data;
  try {
    data = await get(`/api/conversations/${encodeURIComponent(id)}`);
  } catch (error) {
    if (!quiet) toast(error.status === 404 ? 'That conversation is gone (dreams fade when Maria sleeps).' : error.message, { kind: 'warn' });
    if (isDream(id)) { state.dreams = state.dreams.filter((d) => d.id !== id); persistDreams(); emit('conversations-changed'); }
    newConversation();
    return;
  }
  state.conversation = data.conversation;
  state.messages = data.messages || [];
  state.mode = 'normal';
  stopSpeaking();
  renderThread();
  setHash(id);
  emit('conversation-opened', id);
  if (data.run && !state.run) {
    const live = new LiveAnswer({ replay: true });
    inner.append(live.el);
    const run = { id: data.run.id, conversationId: id, controller: new AbortController(), live };
    state.run = run;
    emit('run', run);
    scrollToBottom(true);
    follow(run, 0);
  }
}

export async function reload({ keepScroll = true } = {}) {
  const id = state.conversation?.id;
  if (!id) return;
  try {
    const data = await get(`/api/conversations/${encodeURIComponent(id)}`);
    if (state.conversation?.id !== id) return;
    state.conversation = data.conversation;
    state.messages = data.messages || [];
    if (!state.run) renderThread({ keepScroll });
  } catch { /* stays as is */ }
}

export function newConversation({ dream = false } = {}) {
  detachRun();
  stopSpeaking();
  state.conversation = null;
  state.messages = [];
  state.pending = { veil: dream ? null : null, model: '', dream };
  state.mode = 'normal';
  setContext(null);
  renderThread();
  setHash('');
  emit('conversation-opened', null);
  emit('composer:focus');
}

export function setHash(id) {
  const target = id ? `#c/${id}` : '#';
  if (location.hash !== target && !(target === '#' && !location.hash)) history.replaceState(null, '', target === '#' ? location.pathname : target);
}

export function persistDreams() {
  try { sessionStorage.setItem('maria:dreams', JSON.stringify(state.dreams.slice(0, 30))); } catch { /* ignore */ }
}

// -- the header ------------------------------------------------------------------------------------------------------
export function currentTitle() {
  const c = state.conversation;
  const title = c?.title || (c ? (c.dream ? 'A dream' : 'Untitled') : state.pending.dream ? 'A new dream' : 'New conversation');
  return `${title} · ${baseTitle}`;
}

export function updateHeader() {
  const c = state.conversation;
  const title = $('#conv-title');
  if (title && title.getAttribute('contenteditable') !== 'true') {
    title.textContent = c?.title || (c ? (c.dream ? 'A dream' : 'Untitled conversation') : state.pending.dream ? 'A new dream' : 'A new conversation');
  }
  const sub = $('#conv-sub');
  if (sub) {
    const count = state.messages.length;
    fill(sub,
      (c?.dream || state.pending.dream) ? h('span', { class: 'badge gold' }, iconEl('dream'), 'dream') : null,
      c?.pinned ? h('span', {}, iconEl('pin')) : null,
      count ? h('span', {}, `${count} message${count === 1 ? '' : 's'}`) : h('span', { class: 'flavour' }, 'Speak, and she listens.'),
      c?.updated ? h('span', {}, relTime(c.updated)) : null);
  }
  const ref = effectiveModel();
  const chip = $('#model-chip');
  if (chip) {
    const info = modelInfo(ref);
    const locality = localityOf(ref);
    const problem = info && !info.available ? info.reason : state.status?.active_model === ref && state.status?.active_model_ok === false ? state.status.active_model_problem : '';
    fill(chip, iconEl(locality === 'local' ? 'candle' : 'cloud'), h('span', { class: 'chip-label' }, modelLabel(ref)),
      h('span', { class: `loc ${locality}` }, locality), problem ? iconEl('warn') : null, iconEl('chevronDown'));
    chip.setAttribute('data-tip', `${ref || 'No vessel'}${c?.model ? '\n(chosen for this conversation)' : '\n(the default vessel)'}${problem ? `\n⚠ ${problem}` : ''}`);
  }
  const veil = effectiveVeil();
  const veilChip = $('#veil-chip');
  if (veilChip) {
    veilChip.className = `chip veil-${veil}`;
    veilChip.replaceChildren(iconEl(veil === 'veiled' ? 'lock' : veil === 'open' ? 'eye' : 'veil'), h('span', { class: 'chip-label' }, VEIL_LABEL[veil]));
    veilChip.setAttribute('data-tip', VEIL_HELP[veil]);
  }
  const composer = $('#composer');
  composer?.classList.toggle('dream', Boolean(c?.dream || state.pending.dream));
  document.title = currentTitle();
}

const VEIL_LABEL = { open: 'Unveiled', ask: 'Veil: ask', veiled: 'Veiled' };
const VEIL_HELP = {
  open: 'Unveiled: cloud vessels may read this conversation without asking.',
  ask: 'Ask: each cloud provider needs your consent before it may read this conversation.',
  veiled: 'Veiled: only vessels on this machine (or your network) may read this conversation.',
};

function startRename() {
  if (!state.conversation) return;
  const title = $('#conv-title');
  title.setAttribute('contenteditable', 'true');
  title.focus();
  document.getSelection()?.selectAllChildren(title);
}

async function finishRename() {
  const title = $('#conv-title');
  if (title.getAttribute('contenteditable') !== 'true') return;
  title.removeAttribute('contenteditable');
  const value = title.textContent.trim().slice(0, 200);
  if (!state.conversation || value === state.conversation.title) { updateHeader(); return; }
  await renameConversation(state.conversation.id, value);
}

export async function renameConversation(id, value) {
  try {
    await patch(`/api/conversations/${id}`, { title: value });
    if (state.conversation?.id === id) state.conversation.title = value;
    const dream = state.dreams.find((d) => d.id === id);
    if (dream) { dream.title = value; persistDreams(); }
    emit('conversations-changed');
    updateHeader();
  } catch (error) { toastError(error); }
}

export async function setConversationField(fields) {
  if (!state.conversation) {
    if ('veil' in fields) state.pending.veil = fields.veil;
    if ('model' in fields) state.pending.model = fields.model;
    updateHeader();
    return;
  }
  try {
    const updated = await patch(`/api/conversations/${state.conversation.id}`, fields);
    Object.assign(state.conversation, updated || fields);
    updateHeader();
    emit('conversations-changed');
  } catch (error) { toastError(error); }
}

function modelMenu(anchor) {
  const chosen = state.conversation?.model || state.pending.model || '';
  const fallback = state.settings?.active_model;
  const items = [{ heading: 'The vessel for this conversation' },
    { label: `Default · ${modelLabel(fallback)}`, icon: 'sigil', checked: !chosen, keep: true, onClick: () => setConversationField({ model: '' }) }];
  const groups = new Map();
  for (const m of state.models.filter((x) => x.enabled !== false)) {
    if (!groups.has(m.provider_name)) groups.set(m.provider_name, []);
    groups.get(m.provider_name).push(m);
  }
  for (const [provider, models] of groups) {
    items.push({ heading: provider });
    for (const m of models) {                 // every model: the search box at the top finds one among hundreds
      items.push({
        label: m.model, icon: m.locality === 'local' ? 'candle' : 'cloud', checked: chosen === m.ref, disabled: !m.available,
        hint: m.available ? (m.context ? `${fmtTokens(m.context)} ctx` : m.locality) : 'unavailable', title: m.available ? m.ref : m.reason,
        onClick: () => setConversationField({ model: m.ref }),
      });
    }
  }
  items.push({ sep: true }, { label: 'Make this the default vessel…', icon: 'check', disabled: !chosen, onClick: async () => {
    try { await patch('/api/settings', { active_model: chosen }); emit('settings-changed'); toast(`${modelLabel(chosen)} is now her default vessel.`, { kind: 'ok' }); } catch (error) { toastError(error); }
  }, keep: true }, { label: 'Manage vessels…', icon: 'workshop', keep: true, onClick: () => emit('open-panel', { name: 'workshop', tab: 'vessels' }) });
  const count = items.filter((i) => i.label && !i.keep).length;
  menu(anchor, items, { align: 'end', width: '21rem', filter: count > 12 ? `Find a vessel among ${count}…` : undefined });
}

function veilMenu(anchor) {
  const veil = effectiveVeil();
  menu(anchor, [{ heading: 'Who may read this conversation' },
    ...['open', 'ask', 'veiled'].map((v) => ({ label: VEIL_LABEL[v], icon: v === 'veiled' ? 'lock' : v === 'open' ? 'eye' : 'veil', checked: veil === v,
      title: VEIL_HELP[v], onClick: () => setConversationField({ veil: v }) })),
    { sep: true },
    { label: 'Revoke all cloud consents…', icon: 'shield', onClick: async () => {
      if (!(await confirmDialog('Every cloud provider will have to ask again before reading any conversation.', { title: 'Revoke consents', ok: 'Revoke all' }))) return;
      try { await del('/api/privacy/consents'); toast('Every consent is withdrawn.', { kind: 'ok' }); } catch (error) { toastError(error); }
    } }], { align: 'end', width: '18rem' });
}

function conversationMenu(anchor) {
  const c = state.conversation;
  const id = c?.id;
  const dream = Boolean(c?.dream);
  menu(anchor, [
    { label: 'New conversation', icon: 'plus', hint: 'Ctrl Shift O', onClick: () => newConversation() },
    { label: 'Begin a dream', icon: 'dream', hint: 'Ctrl Shift D', onClick: () => newConversation({ dream: true }) },
    { sep: true },
    { label: 'Rename', icon: 'edit', disabled: !id, onClick: startRename },
    { label: c?.pinned ? 'Unpin' : 'Pin to the top', icon: 'pin', disabled: !id || dream, onClick: () => setConversationField({ pinned: !c.pinned }) },
    { label: 'Condense now', icon: 'compress', disabled: !id, title: 'Summarise older pages to free the context window', onClick: () => compactNow() },
    { label: 'Reflect into memory now', icon: 'brain', disabled: !id || dream, onClick: () => reflectNow() },
    { sep: true },
    { label: 'Export as Markdown', icon: 'download', disabled: !id, onClick: () => download(`/api/conversations/${id}/export`, 'conversation.md', { format: 'md' }).catch(toastError) },
    { label: 'Export as JSON', icon: 'download', disabled: !id, onClick: () => download(`/api/conversations/${id}/export`, 'conversation.json', { format: 'json' }).catch(toastError) },
    { label: 'Copy as Markdown', icon: 'copy', disabled: !id, onClick: () => copyConversation() },
    { label: 'Print or save as PDF', icon: 'scroll', disabled: !id, onClick: () => window.print() },
    { sep: true },
    { label: 'Archive', icon: 'archive', disabled: !id || dream, onClick: () => archiveConversation(id, true) },
    { label: 'Delete', icon: 'trash', danger: true, disabled: !id, onClick: () => deleteConversation(id) },
  ], { align: 'end', width: '17rem' });
}

async function copyConversation() {
  try {
    const response = await api(`/api/conversations/${state.conversation.id}/export`, { raw: true, query: { format: 'md' } });
    toast((await copyText(await response.text())) ? 'The conversation is on your clipboard.' : 'Copying was refused.', { kind: 'ok' });
  } catch (error) { toastError(error); }
}

export async function compactNow() {
  if (!state.conversation) return;
  const t = toast('Condensing older pages…', { timeout: 0, iconName: 'compress' });
  try {
    const result = await post(`/api/conversations/${state.conversation.id}/compact`);
    t.close();
    toast(result.compacted ? `Condensed ${result.messages} older messages into her summary.` : result.reason, { kind: result.compacted ? 'ok' : 'warn' });
    await reload();
  } catch (error) { t.close(); toastError(error); }
}

async function reflectNow() {
  const t = toast('She reflects on this conversation…', { timeout: 0, iconName: 'brain' });
  try {
    const r = await post(`/api/conversations/${state.conversation.id}/reflect`);
    t.close();
    toast(`Added ${r.added}, strengthened ${r.reinforced}, revised ${r.updated} memories${r.pending ? ' (awaiting your blessing in the journal)' : ''}.`, { kind: 'ok', iconName: 'brain' });
  } catch (error) { t.close(); toastError(error); }
}

export async function archiveConversation(id, archived) {
  try {
    await patch(`/api/conversations/${id}`, { archived });
    toast(archived ? 'Archived. Find it under “Show archived”.' : 'Restored from the archive.', {
      kind: 'ok', actions: archived ? [{ label: 'Undo', onClick: () => archiveConversation(id, false) }] : [] });
    if (archived && state.conversation?.id === id) newConversation();
    emit('conversations-changed');
  } catch (error) { toastError(error); }
}

export async function deleteConversation(id) {
  const ok = await confirmDialog('This conversation and everything in it will be erased. Memories already inscribed remain.',
    { title: 'Erase the conversation', ok: 'Erase', danger: true, iconName: 'trash' });
  if (!ok) return;
  try {
    await del(`/api/conversations/${id}`);
    state.dreams = state.dreams.filter((d) => d.id !== id);
    persistDreams();
    if (state.conversation?.id === id) newConversation();
    emit('conversations-changed');
    toast('Erased.', { kind: 'ok', timeout: 2000 });
  } catch (error) { toastError(error); }
}

// -- the context meter ----------------------------------------------------------------------------------------------------
export function setContext(stats) {
  const meter = $('#ctx-meter');
  if (!meter) return;
  if (!stats || !stats.window) { meter.hidden = true; return; }
  meter.hidden = false;
  const used = Math.min(1, (stats.total || 0) / stats.window);
  const ring = meter.querySelector('.fill');
  const length = 2 * Math.PI * 15;
  ring.style.strokeDasharray = `${length}`;
  ring.style.strokeDashoffset = `${length * (1 - used)}`;
  meter.classList.toggle('high', used > 0.7);
  meter.classList.toggle('full', used > 0.9);
  meter.querySelector('span').textContent = `${Math.round(used * 100)}`;
  meter.setAttribute('data-tip', [
    `Context: ${fmtNum(stats.total)} of ${fmtNum(stats.window)} tokens (${Math.round(used * 100)}%)`,
    `Her nature and memories ${fmtNum(stats.system)} · tools ${fmtNum(stats.tools)} · conversation ${fmtNum(stats.history)}`,
    `Room kept for the answer: ${fmtNum(stats.reserve)}`,
    stats.dropped ? `${stats.dropped} older message${stats.dropped === 1 ? '' : 's'} left out or condensed` : 'Nothing was left out',
  ].join('\n'));
}

function updateContextFromMessages() {
  const last = [...state.messages].reverse().find((m) => m.role === 'assistant' && m.meta?.context?.window);
  setContext(last?.meta?.context || null);
}

// -- notifications --------------------------------------------------------------------------------------------------------
let askedNotifications = false;
function maybeAskNotifications() {
  if (askedNotifications || !('Notification' in window) || ui().notifications === false) return;
  askedNotifications = true;
  if (Notification.permission === 'default') Notification.requestPermission().catch(() => {});
}

export function notify(title, body) {
  if (!document.hidden || ui().notifications === false || !('Notification' in window) || Notification.permission !== 'granted') return;
  try {
    const n = new Notification(title, { body, icon: '/static/art/icon.svg', tag: 'maria', silent: !ui().sounds });
    n.onclick = () => { window.focus(); n.close(); };
  } catch { /* some browsers only allow notifications from a service worker */ }
}
