// The Workshop: every setting, grouped. Changes save as you make them.

import { get, post, put, patch, del, download } from './api.js';
import { renderMarkdown } from './markdown.js';
import {
  h, iconEl, iconButton, button, toast, toastError, sheet, confirmDialog, promptDialog, modal, toggle, select, segmented, field, fieldRow, section,
  fmtTokens, fmtBytes, relTime, copyText, debounce,
} from './ui.js';
import { state, emit, on, modelLabel } from './state.js';
import { THEMES, sound } from './effects.js';
import { voices, speak, canSpeak } from './voice.js';

const getPath = (obj, path) => path.split('.').reduce((o, k) => o?.[k], obj);
const toPatch = (path, value) => path.split('.').reduceRight((acc, key) => ({ [key]: acc }), value);

export async function saveSetting(path, value, { quiet = true } = {}) {
  try {
    const settings = await patch('/api/settings', toPatch(path, value));
    state.settings = settings;
    emit('settings', settings);
    if (!quiet) toast('Saved.', { kind: 'ok', timeout: 1200 });
    return true;
  } catch (error) {
    toastError(error, 'Not saved');
    return false;
  }
}

export async function refreshModels() {
  try {
    const data = await get('/api/models');
    state.models = data.models || [];
    emit('models', state.models);
  } catch { /* keep the old list */ }
}

async function refreshSettings() {
  try { state.settings = await get('/api/settings'); emit('settings', state.settings); } catch { /* keep */ }
}

// -- control builders bound to a settings path --------------------------------------------------------------------
const S = () => state.settings || {};
const bool = (path) => toggle(getPath(S(), path), (value) => saveSetting(path, value));
const seg = (path, options) => segmented(options, getPath(S(), path), (value) => saveSetting(path, value));
const choose = (path, options) => select(options, getPath(S(), path), (value) => saveSetting(path, value));
function number(path, { min, max, step = 1, width = '8rem', suffix } = {}) {
  const input = h('input', { class: 'input', type: 'number', min, max, step, value: getPath(S(), path), style: { width } });
  input.addEventListener('change', () => {
    const value = Number(input.value);
    if (Number.isNaN(value) || (min !== undefined && value < min) || (max !== undefined && value > max)) {
      toast(`Choose a number between ${min} and ${max}.`, { kind: 'warn' });
      input.value = getPath(S(), path);
      return;
    }
    saveSetting(path, step < 1 ? value : Math.round(value));
  });
  return suffix ? h('span', { class: 'row' }, input, h('span', { class: 'faint small' }, suffix)) : input;
}
function range(path, { min, max, step, format = (v) => v }) {
  const label = h('span', { class: 'mono', style: { minWidth: '3.5rem', textAlign: 'right' } }, format(getPath(S(), path)));
  const input = h('input', { type: 'range', class: 'range', min, max, step, value: getPath(S(), path), style: { width: '11rem' } });
  const save = debounce((v) => saveSetting(path, v), 350);
  input.addEventListener('input', () => { label.textContent = format(Number(input.value)); save(Number(input.value)); });
  return h('span', { class: 'row' }, input, label);
}
function text(path, { placeholder = '', width = '16rem', code = false, nullable = false } = {}) {
  const input = h('input', { class: ['input', code && 'code'], placeholder, value: getPath(S(), path) ?? '', style: { width } });
  input.addEventListener('change', () => saveSetting(path, nullable && !input.value.trim() ? null : input.value.trim()));
  return input;
}

// -- the sheet ------------------------------------------------------------------------------------------------------------
const TABS = [
  { id: 'vessels', label: 'Vessels' }, { id: 'manner', label: 'Manner & voice' }, { id: 'memory', label: 'Memory' },
  { id: 'privacy', label: 'Privacy' }, { id: 'context', label: 'Context' }, { id: 'tools', label: 'Tools' },
  { id: 'appearance', label: 'Appearance' }, { id: 'system', label: 'System' },
];

export function openWorkshop(tab) {
  return sheet({
    name: 'workshop', title: 'THE WORKSHOP', sub: 'Every setting; each change is kept at once', iconName: 'workshop',
    tabs: TABS, tab, render: renderTab,
  });
}

async function renderTab(tab, body, s) {
  await refreshSettings();
  switch (tab) {
    case 'vessels': return vessels(body, s);
    case 'manner': return manner(body, s);
    case 'memory': return memory(body);
    case 'privacy': return privacy(body, s);
    case 'context': return context(body);
    case 'tools': return tools(body);
    case 'appearance': return appearance(body, s);
    default: return system(body, s);
  }
}

// -- vessels ---------------------------------------------------------------------------------------------------------------
async function vessels(body, s) {
  await refreshModels();
  const available = state.models.filter((m) => m.available && m.enabled !== false);
  const options = (blank) => [
    ...(blank ? [{ value: '', label: blank }] : []),
    ...groupOptions(available),
  ];
  const routing = S().routing;
  body.append(
    section('Her vessels',
      h('p', { class: 'lead' }, 'Maria thinks through a model: a vessel. Local vessels (Ollama, LM Studio, llama.cpp…) keep everything on this machine; cloud vessels are free or paid services that see what you send them.'),
      fieldRow('Default vessel', 'Used unless a conversation chooses another.', choose('active_model', options())),
      fieldRow('Utility vessel', 'For titles, suggestions, summaries and reflection. A small local model is ideal; blank uses the conversation’s vessel.',
        choose('utility_model', options('Same as the conversation'))),
      fieldRow('Think before answering', 'Some models (such as Qwen3) think before they answer: often better, but much slower on a busy machine. Off: they answer at once. Small background work never waits for thinking.',
        bool('think_first')),
      fieldRow('Routing', 'Manual: always the chosen vessel. Auto: she picks a vessel per message by its nature (reasoning, coding and tools, images, quick replies).',
        segmented([{ value: 'manual', label: 'Manual' }, { value: 'auto', label: 'Auto' }], routing, async (value) => { await saveSetting('routing', value); s.refresh(); })),
      routing === 'auto' ? routesEditor(available, s) : null,
      h('div', { class: 'row wrap', style: { marginTop: '.6rem' } },
        button('Seek local vessels', async (event) => {
          const b = event.currentTarget;
          b.disabled = true;
          try {
            const r = await post('/api/providers/discover');
            const servers = (r.found || []).filter(Boolean);
            const found = servers.reduce((a, x) => a + (x.models?.length || 0), 0);
            toast(found ? `She found ${found} model${found === 1 ? '' : 's'} in ${servers.map((x) => x.name).join(', ')}.` : 'No local server answered. Start Ollama, LM Studio or another, then seek again.', { kind: found ? 'ok' : 'warn' });
            s.refresh();
          } catch (error) { toastError(error); } finally { b.disabled = false; }
        }, { kind: 'primary', iconName: 'search' }),
        button('Add a provider', () => addProvider(s), { iconName: 'plus' }))),
  );
  body.append(divisionSection(available, options, s));
  const providers = S().providers || [];
  const local = providers.filter((p) => p.locality_effective === 'local' && p.kind !== 'demo');
  const cloud = providers.filter((p) => p.locality_effective === 'cloud');
  const demo = providers.filter((p) => p.kind === 'demo');
  body.append(section('On this machine', ...local.map((p) => providerCard(p, s))),
    section('In the cloud', h('p', { class: 'lead' }, 'Free keys are enough for most: OpenRouter’s free models, Google AI Studio, Groq, GitHub Models and others. A conversation asks your consent before any cloud vessel reads it, unless you change that in Privacy.'),
      ...cloud.map((p) => providerCard(p, s))),
    section('Rehearsal', ...demo.map((p) => providerCard(p, s))));
}

function groupOptions(models) {
  const groups = new Map();
  for (const m of models) {
    const key = `${m.provider_name} (${m.locality})`;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push({ value: m.ref, label: `${m.model}${m.context ? ` · ${fmtTokens(m.context)}` : ''}` });
  }
  return [...groups].map(([label, opts]) => ({ label, options: opts }));
}

function modelListEditor(path, available, s) {
  const list = getPath(S(), path) || [];
  const save = (next) => saveSetting(path, next).then(() => s.refresh());
  return h('div', { class: 'model-list' },
    ...list.map((ref, i) => h('span', { class: 'model-pill' }, `${i + 1}. ${modelLabel(ref)}`,
      h('button', { type: 'button', 'aria-label': `Remove ${ref}`, onclick: () => save(list.filter((x) => x !== ref)), html: '×' }))),
    select([{ value: '', label: list.length ? '+ fallback' : '+ add' }, ...groupOptions(available.filter((m) => !list.includes(m.ref)))], '',
      (value) => value && save([...list, value]), { cls: 'select' }));
}

function divisionSection(available, options, s) {
  const tiers = [
    ['strong', 'Strong vessels', 'For the hardest parts. The place for a free tier of an otherwise paid model, with fallbacks after it. Empty: the “Hard reasoning” route.'],
    ['standard', 'Standard vessels', 'For ordinary parts. Empty: the “General conversation” route, then the conversation’s vessel.'],
    ['light', 'Light vessels', 'For simple parts. A small local model is ideal. Empty: the “Quick replies” route, then the standard vessels.'],
  ];
  return section('Dividing the hunt',
    h('p', { class: 'lead' }, 'Give her a large, many-sided task and she splits it into parts, rates each part’s complexity and importance, and sends the hardest first to your strongest vessel before switching to lighter, local or free vessels for the rest. Each part sees only its own instructions and the results it needs; the veil and your consent still apply. Choose the Divide mode, type /divide, or let her decide.'),
    fieldRow('Divide tasks', 'Off: never, even when asked.', bool('divide.enabled')),
    fieldRow('Decide for me', 'She divides large, multi-part requests on her own, but only when your tiers lead to different vessels.', bool('divide.auto')),
    ...tiers.map(([tier, label, hint]) => fieldRow(label, hint, modelListEditor(`divide.${tier}`, available, s))),
    fieldRow('Planner', 'The vessel that splits the task and rates each part.', choose('divide.planner', options('The conversation’s vessel'))),
    fieldRow('Strong from complexity', 'Parts rated at least this (of 5) go to the strong vessels.', number('divide.strong_at', { min: 2, max: 5 })),
    fieldRow('Parts at most', null, number('divide.max_subtasks', { min: 2, max: 12 })),
    fieldRow('Side by side', 'Independent light or standard parts that may run at once. Strong parts run one at a time, as free tiers are rate limited.', number('divide.parallel', { min: 1, max: 4 })),
    h('div', { class: 'row wrap', style: { marginTop: '.5rem' } },
      button('Suggest tiers from my vessels', async (event) => {
        const b = event.currentTarget;
        b.disabled = true;
        try {
          const { tiers: found } = await get('/api/divide/suggest');
          const describe = (list) => (list.length ? list.map(modelLabel).join(', ') : 'nothing suitable yet');
          const line = (label, list) => [h('b', {}, `${label}: `), describe(list), h('br')];
          const ok = await confirmDialog(h('span', {}, ...line('Strong', found.strong), ...line('Standard', found.standard), ...line('Light', found.light)),
            { title: 'Shall she arrange her vessels so?', ok: 'Arrange them', cancel: 'Leave them', iconName: 'divide' });
          if (!ok) return;
          await saveSetting('divide', { strong: found.strong, standard: found.standard, light: found.light });
          toast('Her vessels are arranged for dividing the hunt.', { kind: 'ok' });
          s.refresh();
        } catch (error) { toastError(error); } finally { b.disabled = false; }
      }, { iconName: 'spark' })));
}

function routesEditor(available, s) {
  const routes = S().routes || {};
  const names = { general: 'General conversation', reasoning: 'Hard reasoning', agentic: 'Tools and code', vision: 'Images', fast: 'Quick replies' };
  return h('div', { class: 'card', style: { margin: '.6rem 0' } },
    h('div', { class: 'small muted', style: { marginBottom: '.4rem' } }, 'For each kind of message, the vessels to try in order (the first that is ready answers; the rest are fallbacks).'),
    ...Object.keys(names).map((route) => {
      const list = routes[route] || [];
      const save = (next) => saveSetting('routes', { ...routes, [route]: next }).then(() => s.refresh());
      return fieldRow(names[route], null, h('div', { class: 'model-list' },
        ...list.map((ref, i) => h('span', { class: 'model-pill' }, `${i + 1}. ${modelLabel(ref)}`,
          h('button', { type: 'button', 'aria-label': 'Remove', onclick: () => save(list.filter((x) => x !== ref)), html: '×' }))),
        select([{ value: '', label: '+ add' }, ...groupOptions(available.filter((m) => !list.includes(m.ref)))], '', (value) => value && save([...list, value]), { cls: 'select' })));
    }));
}

function providerCard(p, s) {
  const models = state.models.filter((m) => m.provider === p.id);
  const key = p.key || {};
  const setProvider = async (changes, message) => {
    try { state.settings = await patch(`/api/providers/${p.id}`, changes); emit('settings', state.settings); if (message) toast(message, { kind: 'ok' }); await refreshModels(); s.refresh(); } catch (error) { toastError(error); }
  };
  const status = h('span', { class: 'small faint' });
  const url = h('input', { class: 'input code', value: p.base_url, style: { width: '100%' } });
  url.addEventListener('change', () => setProvider({ base_url: url.value.trim() }, 'Address saved.'));
  return h('div', { class: ['card', p.enabled && 'hl'], style: { opacity: p.enabled ? 1 : 0.78 } },
    h('div', { class: 'card-head' },
      iconEl(p.locality_effective === 'local' ? 'candle' : 'cloud'), h('b', {}, p.name),
      h('span', { class: `loc ${p.locality_effective}` }, p.locality_effective),
      key.present ? h('span', { class: 'badge ok', 'data-tip': key.source === 'env' ? 'From an environment variable' : 'In her private secrets file' }, iconEl('lock'), key.masked)
        : key.required ? h('span', { class: 'badge warn' }, 'needs a key') : null,
      h('div', { class: 'card-actions' }, toggle(p.enabled, (value) => setProvider({ enabled: value }), `Enable ${p.name}`))),
    p.preset?.blurb ? h('p', { class: 'small muted', style: { margin: '.35rem 0' } }, p.preset.blurb) : null,
    p.kind !== 'demo' ? h('div', { style: { margin: '.4rem 0' } }, url) : null,
    h('div', { class: 'row wrap' },
      p.kind !== 'demo' ? button('Test', async (event) => {
        const b = event.currentTarget;
        b.disabled = true;
        status.textContent = 'Testing…';
        try {
          const r = await post(`/api/providers/${p.id}/test`);
          status.textContent = r.ok ? `✓ answered in ${r.ms} ms with ${r.models} models` : `✗ ${r.error}`;
          status.style.color = r.ok ? 'var(--ok)' : 'var(--danger)';
        } catch (error) { status.textContent = `✗ ${error.message}`; } finally { b.disabled = false; }
      }, { small: true, iconName: 'spark' }) : null,
      p.kind !== 'demo' ? button('Find models', async (event) => {
        const b = event.currentTarget;
        b.disabled = true;
        try { const r = await post(`/api/providers/${p.id}/refresh`); toast(`${r.count} models listed.`, { kind: 'ok' }); await refreshModels(); s.refresh(); } catch (error) { toastError(error); } finally { b.disabled = false; }
      }, { small: true, iconName: 'refresh', kind: 'ghost' }) : null,
      p.locality_effective === 'cloud' || key.present || key.required ? button(key.present ? 'Change key' : 'Set key', async () => {
        const value = await promptDialog(`API key for ${p.name}`, { placeholder: 'paste the key', ok: 'Keep it', iconName: 'lock',
          help: 'Stored only on this machine, in a private file that backups skip. It is sent to this provider and nowhere else.' });
        if (!value?.trim()) return;
        try { const r = await put(`/api/providers/${p.id}/key`, { key: value.trim() }); state.settings = r.settings; emit('settings', r.settings); await refreshModels(); toast('Key kept.', { kind: 'ok' }); s.refresh(); } catch (error) { toastError(error); }
      }, { small: true, kind: key.present ? 'ghost' : 'primary', iconName: 'lock' }) : null,
      key.present && key.source !== 'env' ? button('Forget key', async () => {
        if (!(await confirmDialog(`Forget the API key for ${p.name}?`, { ok: 'Forget', danger: true }))) return;
        try { const r = await del(`/api/providers/${p.id}/key`); state.settings = r.settings; emit('settings', r.settings); s.refresh(); } catch (error) { toastError(error); }
      }, { small: true, kind: 'ghost' }) : null,
      p.preset?.signup_url ? h('a', { class: 'btn btn-ghost btn-sm', href: p.preset.signup_url, target: '_blank', rel: 'noopener noreferrer' }, iconEl('external'), key.required ? 'Get a key' : 'Get it') : null,
      p.custom ? button('Remove', async () => {
        if (!(await confirmDialog(`Remove ${p.name}?`, { ok: 'Remove', danger: true }))) return;
        try { state.settings = await del(`/api/providers/${p.id}`); emit('settings', state.settings); await refreshModels(); s.refresh(); } catch (error) { toastError(error); }
      }, { small: true, kind: 'danger' }) : null,
      status),
    models.length ? modelPills(models, s, p.id) : null);
}

// Every model of a provider, as buttons that make one the default vessel. A long list (OpenRouter lists hundreds)
// scrolls in its own box, with a filter above it (kept while the Workshop redraws, so a choice does not lose it).
const pillFilters = new Map();
function modelPills(models, s, key) {
  const pills = models.map((m) => h('button', {
    type: 'button', class: ['model-pill', m.ref === S().active_model && 'active'], title: m.available ? `Make ${m.ref} the default vessel` : m.reason,
    style: { opacity: m.available ? 1 : 0.55 }, dataset: { name: m.model.toLowerCase() },
    onclick: async () => { if (await saveSetting('active_model', m.ref)) { toast(`${m.model} is her default vessel now.`, { kind: 'ok' }); s.refresh(); } },
  }, m.ref === S().active_model ? iconEl('check') : null, m.model, m.suggested ? h('span', { class: 'faint' }, '?') : null));
  const list = h('div', { class: ['model-list', models.length > 24 && 'scroll'] }, pills);
  if (models.length <= 24) return list;
  const none = h('div', { class: 'small faint', hidden: true }, 'No model matches.');
  const search = h('input', { class: 'input model-filter', type: 'search', placeholder: `Find among ${models.length} models…`, autocomplete: 'off', spellcheck: false });
  const narrow = () => {
    pillFilters.set(key, search.value);
    const words = search.value.toLowerCase().split(/\s+/).filter(Boolean);
    let shown = 0;
    for (const pill of pills) {
      pill.hidden = !words.every((w) => pill.dataset.name.includes(w));
      if (!pill.hidden) shown += 1;
    }
    none.hidden = shown > 0;
  };
  search.addEventListener('input', () => { narrow(); list.scrollTop = 0; });
  search.value = pillFilters.get(key) || '';
  if (search.value) narrow();
  return h('div', { class: 'model-picker' }, search, list, none);
}

function addProvider(s) {
  const name = h('input', { class: 'input', placeholder: 'My server' });
  const url = h('input', { class: 'input code', placeholder: 'http://192.168.1.20:8080/v1' });
  const key = h('input', { class: 'input code', type: 'password', placeholder: '(optional)', autocomplete: 'off' });
  let kind = 'openai';
  let locality = 'auto';
  modal({
    title: 'Add a provider', iconName: 'chip',
    body: h('div', { class: 'stack' },
      h('p', {}, 'Any OpenAI-compatible server (most are), or an Ollama server elsewhere on your network.'),
      field('Name', name), field('Address', url, 'The API root, usually ending in /v1 (Ollama: just the host and port).'),
      h('div', { class: 'grid-2' },
        field('Speaks', segmented([{ value: 'openai', label: 'OpenAI API' }, { value: 'ollama', label: 'Ollama API' }], kind, (v) => { kind = v; })),
        field('Where it runs', segmented([{ value: 'auto', label: 'Detect' }, { value: 'local', label: 'Local' }, { value: 'cloud', label: 'Cloud' }], locality, (v) => { locality = v; }))),
      field('API key', key)),
    actions: [{ label: 'Cancel', kind: 'ghost' }, { label: 'Add', kind: 'primary', icon: 'plus', onClick: async () => {
      try {
        const r = await post('/api/providers', { name: name.value.trim(), base_url: url.value.trim(), kind, locality, key: key.value.trim() || null });
        state.settings = r.settings;
        emit('settings', r.settings);
        try { await post(`/api/providers/${r.id}/refresh`); } catch { /* listed later */ }
        await refreshModels();
        toast('Provider added.', { kind: 'ok' });
        s.refresh();
      } catch (error) { toastError(error, 'Not added'); return false; }
      return true;
    } }],
  });
}

// -- manner & voice ----------------------------------------------------------------------------------------------------------
const MANNER_SAMPLES = [
  'Understood. Here is what you need.',
  'Of course. I will be plain with you; here is the matter.',
  'Ah, a hunter in need. Very well; hear me, and listen closely.',
  'The stars wheel and the clock tolls, and still you come to me with questions. Good. Let us begin.',
];

function manner(body, s) {
  const persona = S().persona || {};
  const sample = h('p', { class: 'flavour', style: { margin: '.2rem 0 0', color: 'var(--gold-hi)' } }, `“${MANNER_SAMPLES[persona.intensity ?? 2]}”`);
  const names = state.intensityNames.length ? state.intensityNames : ['Veiled', 'Measured', 'Huntress', 'Astral'];
  const intensity = segmented(names.map((n, i) => ({ value: i, label: n })), persona.intensity ?? 2, (value) => {
    sample.textContent = `“${MANNER_SAMPLES[value]}”`;
    saveSetting('persona.intensity', value);
  });
  const style = h('textarea', { class: 'textarea', rows: 4, maxLength: 1600, placeholder: 'e.g. Use British spelling. Prefer short paragraphs. Call me “Captain” when I am being dramatic.' });
  style.value = persona.custom_style || '';
  style.addEventListener('change', () => saveSetting('persona.custom_style', style.value));
  body.append(
    section('Who you are to her',
      fieldRow('Your name', 'She uses it sparingly.', text('user_name', { placeholder: 'Your name' })),
      fieldRow('How she addresses you', 'Blank: your name, or “hunter”.', text('persona.address_as', { placeholder: 'hunter' }))),
    section('Her manner',
      h('p', { class: 'lead' }, 'Her nature (a noble huntress of few words, protective, dryly witty, never cruel) stays; how strongly it colours her speech is yours to choose. Facts, code and safety are never sacrificed for flavour.'),
      fieldRow('Intensity', null, intensity), sample,
      fieldRow('Length of answers', null, seg('persona.verbosity', [{ value: 'concise', label: 'Concise' }, { value: 'balanced', label: 'Balanced' }, { value: 'detailed', label: 'Detailed' }])),
      field('Your own instructions for her style', style, 'Added to her nature; they cannot override her honesty or safety.')),
  );
  if (!canSpeak) { body.append(section('Her voice', h('div', { class: 'empty' }, 'This browser cannot speak aloud.'))); return; }
  // The system may take a moment to list its voices: the tab does not wait; the list fills in when they come.
  const voiceRow = h('div', {}, choose('persona.voice_name', [{ value: '', label: 'Chosen for her' }]));
  voices().then((list) => {
    const english = list.filter((v) => /^en/i.test(v.lang));
    const others = list.filter((v) => !/^en/i.test(v.lang));
    voiceRow.replaceChildren(choose('persona.voice_name', [{ value: '', label: 'Chosen for her' },
      ...(english.length ? [{ label: 'English', options: english.map((v) => ({ value: v.name, label: `${v.name} (${v.lang})` })) }] : []),
      ...(others.length ? [{ label: 'Other languages', options: others.map((v) => ({ value: v.name, label: `${v.name} (${v.lang})` })) }] : [])]));
  });
  body.append(section('Her voice',
    fieldRow('Voice', 'Voices come from your system; British English voices suit her best.', voiceRow),
    fieldRow('Pace', null, range('persona.voice_rate', { min: 0.5, max: 2, step: 0.05, format: (v) => `${Number(v).toFixed(2)}×` })),
    fieldRow('Pitch', null, range('persona.voice_pitch', { min: 0, max: 2, step: 0.05, format: (v) => Number(v).toFixed(2) })),
    fieldRow('Read every answer aloud', 'Otherwise, press the speaker on any answer.', bool('persona.auto_speak')),
    h('div', { class: 'row' }, button('Hear her', () => {
      const p = S().persona || {};
      speak('A hunter must hunt. But you may rest a moment, here, by the clocktower. Tell me what troubles you.', { voiceName: p.voice_name, rate: p.voice_rate, pitch: p.voice_pitch });
    }, { iconName: 'speaker' }))));
}

// -- memory ---------------------------------------------------------------------------------------------------------------------
function memory(body) {
  const pct = (v) => `${Math.round(Number(v) * 100)}%`;
  body.append(
    section('Her memory',
      h('p', { class: 'lead' }, 'She keeps a small journal of durable facts about you, inscribed when you ask and by reflecting on your conversations. You can read, amend and erase every line (the Journal).'),
      fieldRow('Remember at all', 'Off: she forgets everything between conversations (memories are kept, unused).', bool('memory.enabled')),
      fieldRow('Autonomy', 'Auto: she inscribes what she learns. Ask: learned memories wait for your blessing. Off: only what you tell her.',
        seg('memory.autonomy', [{ value: 'auto', label: 'Auto' }, { value: 'ask', label: 'Ask' }, { value: 'off', label: 'Off' }])),
      fieldRow('Reflect on conversations', 'Every few exchanges she reflects: adds, strengthens, revises and retires memories.', bool('memory.reflect')),
      fieldRow('Reflect every', 'messages', number('memory.reflect_every', { min: 2, max: 100 })),
      fieldRow('Episodes', 'A one-line episode per conversation, so she can recall what you spoke of before.', bool('memory.use_episodes')),
      fieldRow('Journal file', 'Keep MARIA_MEMORY.md in step with her memory, and read back your edits to it.', bool('memory.journal_sync'))),
    section('Keeping it small',
      fieldRow('Active memories at most', 'Beyond this, the weakest (least important, least used, oldest) are archived.', number('memory.max_active', { min: 10, max: 5000 })),
      fieldRow('Archived memories at most', 'Beyond this, the oldest archived are erased.', number('memory.max_archived', { min: 0, max: 50000 })),
      fieldRow('Share of the context window', 'How much of each prompt her memories may take.', range('memory.context_share', { min: 0.02, max: 0.4, step: 0.01, format: pct })),
      fieldRow('Keep transcripts for', '0 keeps them forever; older messages are pruned (memories remain).', number('memory.transcript_retention_days', { min: 0, max: 36500, suffix: 'days' }))));
}

// -- privacy ---------------------------------------------------------------------------------------------------------------------
async function privacy(body, s) {
  const consents = (await get('/api/privacy/consents')).consents || [];
  body.append(
    section('The veil',
      h('p', { class: 'lead' }, 'Every conversation wears a veil. Unveiled: cloud vessels may read it. Ask: each cloud provider needs your consent first (once per conversation, or always). Veiled: only vessels on this machine or your own network.'),
      fieldRow('New conversations begin', null, seg('privacy.default_veil', [{ value: 'open', label: 'Unveiled' }, { value: 'ask', label: 'Ask' }, { value: 'veiled', label: 'Veiled' }]))),
    section('What cloud vessels may see',
      fieldRow('Relevant memories', 'Otherwise memories are only given to local vessels.', bool('privacy.share_memories_with_cloud')),
      fieldRow('Note excerpts', 'Otherwise your notes are only read by local vessels.', bool('privacy.share_notes_with_cloud')),
      fieldRow('Redact secrets', 'Keys, tokens and passwords she recognises are replaced with [redacted] before anything leaves this machine.', bool('privacy.redact_secrets_to_cloud')),
      fieldRow('Fetch private addresses', 'Allow her web tool to open addresses on your own network (off protects your router and services).', bool('privacy.allow_private_network_fetch'))),
    section('Consents given',
      consents.length ? h('div', { class: 'stack' }, consents.map((c) => h('div', { class: 'card' }, h('div', { class: 'card-head' },
        iconEl('unlock'), h('b', {}, c.provider_id), h('span', { class: 'small muted' }, c.conversation_id === '*' ? 'always, every conversation' : `one conversation (${c.conversation_id})`),
        h('span', { class: 'faint small' }, relTime(c.created)),
        h('div', { class: 'card-actions' }, button('Revoke', async () => { try { await del('/api/privacy/consents', { provider_id: c.provider_id }); s.refresh(); } catch (error) { toastError(error); } }, { small: true, kind: 'ghost' }))))))
        : h('div', { class: 'empty' }, 'No cloud provider has your consent.'),
      consents.length ? button('Revoke every consent', async () => { try { await del('/api/privacy/consents'); toast('All consents revoked.', { kind: 'ok' }); s.refresh(); } catch (error) { toastError(error); } }, { kind: 'danger' }) : null));
}

// -- context ---------------------------------------------------------------------------------------------------------------------
function context(body) {
  body.append(section('The context window',
    h('p', { class: 'lead' }, 'Each message she sends a vessel holds her nature, relevant memories, tools and as much of the conversation as fits. When it fills, she condenses older pages into a running summary rather than forgetting them. The ring at the top shows how full it is.'),
    fieldRow('Window when unknown', 'Used when a model does not report its own.', number('context.default_window', { min: 1024, max: 2000000, step: 1024, suffix: 'tokens' })),
    fieldRow('Largest window to use', 'Caps very large windows to keep answers quick.', number('context.max_window', { min: 2048, max: 2000000, step: 1024, suffix: 'tokens' })),
    fieldRow('Room kept for the answer', null, number('context.reserve_output', { min: 256, max: 65536, step: 256, suffix: 'tokens' })),
    fieldRow('Always keep the latest', 'messages verbatim, never condensed', number('context.keep_recent', { min: 2, max: 100 })),
    fieldRow('Condense automatically', null, bool('context.auto_compact')),
    fieldRow('Condense when the window is', null, range('context.compact_at', { min: 0.5, max: 0.98, step: 0.01, format: (v) => `${Math.round(v * 100)}% full` })),
    fieldRow('Ollama window (num_ctx)', 'Ollama defaults to a small window; Maria asks for this much.', number('context.ollama_num_ctx', { min: 2048, max: 1048576, step: 1024, suffix: 'tokens' }))));
}

// -- tools -----------------------------------------------------------------------------------------------------------------------
async function tools(body) {
  await refreshModels();
  // Only models a server has reported: until Ollama or LM Studio is asked, its names (such as gemma3) are suggestions.
  const seeing = state.models.filter((m) => m.available && m.enabled !== false && m.vision && !m.suggested && m.listed !== false);
  body.append(
    section('Her instruments',
      fieldRow('Notes', 'Search, read and (with your approval) write your notes.', bool('tools.notes')),
      fieldRow('Memory', 'Recall and inscribe memories during a conversation.', bool('tools.memory')),
      fieldRow('Web search', null, bool('tools.web_search')),
      fieldRow('Search engine', 'DuckDuckGo needs nothing; SearXNG is your own instance.', seg('tools.search_engine', [{ value: 'duckduckgo', label: 'DuckDuckGo' }, { value: 'searxng', label: 'SearXNG' }])),
      fieldRow('SearXNG address', null, text('tools.searxng_url', { placeholder: 'http://localhost:8888', code: true })),
      fieldRow('Read web pages', null, bool('tools.fetch')),
      fieldRow('Calculator and clock', null, bool('tools.calculator')),
      fieldRow('Presentations', 'She can make PowerPoint decks, offered when a conversation is about slides or a presentation. Pictures come from the web only when the conversation is not veiled.', bool('tools.presentations')),
      fieldRow('Word documents', 'Reports, essays, letters and handouts (.docx).', bool('tools.documents')),
      fieldRow('Spreadsheets', 'Excel workbooks (.xlsx). Only simple formulas are kept, so a web page cannot slip a harmful one in.', bool('tools.spreadsheets')),
      fieldRow('Quizzes', 'Quizzes you take in the chat, from research, a file or your notes.', bool('tools.quizzes')),
      fieldRow('Email drafts', 'She writes drafts you send from your own mail program. She cannot send mail.', bool('tools.email_drafts')),
      fieldRow('Calendar events', 'Event files (.ics) that Outlook and Apple Calendar open, and Google Calendar imports.', bool('tools.calendar_events')),
      fieldRow('Judge pictures by sight', 'For presentations and documents she looks at a few candidate pictures and chooses the best, or none. Local vessels always; a cloud one only with your consent.', bool('tools.judge_pictures')),
      fieldRow('Vessel that judges pictures', seeing.length ? 'A model that can see. Blank: the Images route, then her own vessel if it can see.'
        : 'No vessel that can see is ready. In LM Studio, load a vision model (such as Qwen2.5-VL 7B or Gemma 3 12B), then Seek local vessels.',
      choose('tools.picture_judge', [{ value: '', label: 'Choose for me' }, ...seeing.map((m) => ({ value: m.ref, label: `${m.model} (${m.provider_name})` }))]))),
    section('How she uses them',
      fieldRow('Tool calling', 'Auto: native tool calls where the model supports them, else a JSON protocol any model can follow (she switches by herself).',
        seg('tools.tool_mode', [{ value: 'auto', label: 'Auto' }, { value: 'native', label: 'Native' }, { value: 'json', label: 'JSON' }])),
      fieldRow('Steps per answer at most', 'A guard against loops.', number('tools.max_iterations', { min: 1, max: 50 })),
      fieldRow('Covenant tools', 'Tools from MCP servers: ask first, or allow. Set single tools in Covenants.', seg('tools.mcp_default', [{ value: 'ask', label: 'Ask me' }, { value: 'allow', label: 'Allow' }])),
      h('div', { class: 'row' }, button('Open the covenants', () => emit('open-panel', { name: 'covenants' }), { iconName: 'covenant', kind: 'ghost' }))));
}

// -- appearance --------------------------------------------------------------------------------------------------------------------
function appearance(body, s) {
  const ui = S().ui || {};
  body.append(section('Her world',
    h('div', { class: 'theme-cards' }, THEMES.map((t) => h('button', {
      type: 'button', class: ['theme-card', ui.theme === t.id && 'on'], 'aria-pressed': String(ui.theme === t.id),
      onclick: async () => { await saveSetting('ui.theme', t.id); s.refresh(); },
    }, h('span', { class: 'swatch', style: { background: `linear-gradient(to bottom, ${t.swatch[0]}, ${t.swatch[1]})` } },
      h('i', { style: { right: '18%', top: '18%', width: '26px', height: '26px', background: t.swatch[3], boxShadow: `0 0 18px ${t.swatch[3]}` } }),
      h('i', { style: { left: '12%', bottom: '14%', width: '10px', height: '10px', borderRadius: '2px', transform: 'rotate(45deg)', background: t.swatch[2] } })),
    h('span', { class: 'label' }, t.name, h('small', {}, t.blurb))))),
    fieldRow('The true moon', 'The moon in her sky follows the real lunar phase (and on a full moon, past midnight, it runs red).', bool('ui.lunar_theme'))),
  section('Motion and sound',
    fieldRow('Drifting particles', 'Motes, ash, rain, petals or snow, by theme.', bool('ui.particles')),
    fieldRow('Reduce motion', 'Stills animations (your system setting is honoured as well).', bool('ui.reduce_motion')),
    fieldRow('Sounds', 'A bell when she answers, a quill when you send.', h('span', { class: 'row' }, bool('ui.sounds'),
      iconButton('play', 'Hear the bell', () => { const was = sound.enabled; sound.enabled = true; sound.chime(); sound.enabled = was; }))),
    fieldRow('Night ambience', 'A quiet wind and a low organ drone.', bool('ui.ambience'))),
  section('Reading',
    fieldRow('Plain, highly readable font', 'For long sessions or easier reading.', bool('ui.readable_font')),
    fieldRow('Text size', null, range('ui.font_scale', { min: 0.75, max: 1.6, step: 0.05, format: (v) => `${Math.round(v * 100)}%` })),
    fieldRow('Density', null, seg('ui.density', [{ value: 'cozy', label: 'Cozy' }, { value: 'compact', label: 'Compact' }])),
    fieldRow('Show her thoughts', 'Reasoning models think before answering; show it (folded) above the answer.', bool('ui.show_reasoning')),
    fieldRow('Suggest follow-ups', 'Short suggestions after an answer.', bool('ui.suggestions'))),
  section('Habits',
    fieldRow('Enter sends', 'Otherwise Ctrl Enter sends, and Enter starts a new line.', bool('ui.enter_to_send')),
    fieldRow('Notifications', 'When she finishes or asks for your word while you are elsewhere.', h('span', { class: 'row' }, bool('ui.notifications'),
      'Notification' in window && Notification.permission !== 'granted' ? button('Allow in browser', () => Notification.requestPermission().then((p) => toast(p === 'granted' ? 'Notifications allowed.' : 'The browser refused.')), { small: true, kind: 'ghost' }) : null))));
}

// -- system -------------------------------------------------------------------------------------------------------------------------
// The examination probes model servers and folders, which can take seconds: the tab never waits for it. The last
// result is shown at once (marked as being renewed) and replaced when the new one arrives; one runs at a time.
let examination = null;          // { checks, at }
let examining = null;            // the request in flight, shared by every visit to the tab

function examine() {
  examining ||= get('/api/doctor')
    .then((result) => { examination = { checks: result.checks, at: Date.now() }; return examination; })
    .finally(() => { examining = null; });
  return examining;
}

function examinationEl() {
  const list = h('div', { class: 'check-list' });
  const note = h('div', { class: 'small faint row' });
  const paint = (result, renewing) => {
    list.replaceChildren(...result.checks.map((c) => h('div', { class: 'check' },
      h('span', { class: `dot ${c.ok === true ? 'ok' : c.ok === false ? 'err' : 'warn'}` }),
      h('div', { class: 'grow' }, h('b', {}, c.name), h('div', { class: 'small muted' }, c.detail), c.fix && c.ok !== true ? h('div', { class: 'fix' }, `→ ${c.fix}`) : null))));
    note.replaceChildren(...(renewing ? [h('span', { class: 'spinner' }), `Examined ${relTime(result.at / 1000)}; examining again…`]
      : [`Examined ${relTime(result.at / 1000)}.`]));
  };
  if (examination) paint(examination, true);
  else list.append(h('div', { class: 'row' }, h('span', { class: 'spinner' }), 'She examines herself…'));
  examine().then((result) => paint(result, false))
    .catch((error) => { note.replaceChildren(); list.replaceChildren(h('div', { class: 'notice error' }, iconEl('warn'), h('div', {}, error.message))); });
  return h('div', {}, note, list);
}

function system(body) {
  const places = h('div', {}, h('div', { class: 'row faint' }, h('span', { class: 'spinner' }), 'Looking…'));
  const version = h('span', { class: 'mono' }, '…');
  body.append(
    section('A physician’s examination', examinationEl()),
    section('Your phone', phoneAccess()),
    section('Safekeeping',
      h('p', { class: 'lead' }, 'A backup holds settings, covenants, the whole archive and her journal, in one zip. API keys are never included. Restore with “maria restore <file>”.'),
      h('div', { class: 'row wrap' },
        button('Download a backup', () => download('/api/backup', 'maria-backup.zip').catch(toastError), { kind: 'primary', iconName: 'download' }),
        button('Export her memories', () => download('/api/memory/export', 'maria-memories.json').catch(toastError), { kind: 'ghost', iconName: 'download' }))),
    section('Where she keeps things', places),
    section('Guidance',
      h('div', { class: 'row wrap' },
        button('How to use Maria', () => emit('guide'), { iconName: 'help', kind: 'primary' }),
        button('Keyboard shortcuts', () => emit('shortcuts'), { iconName: 'keyboard', kind: 'ghost' }),
        button('The first-night guide again', () => emit('onboarding'), { iconName: 'sigil', kind: 'ghost' }),
        button('Incantations', () => emit('prompts-manage'), { iconName: 'scroll', kind: 'ghost' }))),
    section('Rest',
      h('p', { class: 'lead' }, 'Stop her server, as Ctrl+C would in a terminal: for when she was opened from a shortcut. “maria stop” does the same.'),
      h('div', { class: 'row wrap' }, button('Let her rest', () => emit('rest'), { iconName: 'moon', kind: 'ghost' }))),
    section('About',
      fieldRow('Version', null, version),
      h('div', { class: 'prose small', html: renderMarkdown([
        `**Maria ${state.version || ''}**: a private companion that runs on your machine, remembers you in a journal you can read, and answers through the model you choose.`,
        '',
        'Fonts: Cinzel, Cormorant Garamond and IM Fell English, under the SIL Open Font License. All artwork here is original and drawn in code.',
        '',
        '*Maria is an unofficial fan tribute inspired by the gothic atmosphere of Bloodborne. It is not affiliated with or endorsed by FromSoftware or Sony Interactive Entertainment, and uses none of their assets.*',
      ].join('\n')) })));
  get('/api/status').then((status) => {
    places.replaceChildren(
      ...Object.entries(status.paths || {}).map(([k, v]) => fieldRow(k, null, h('span', { class: 'row' }, h('span', { class: 'mono', style: { wordBreak: 'break-all' } }, v),
        iconButton('copy', 'Copy', async () => toast((await copyText(v)) ? 'Copied.' : 'Copy refused.', { timeout: 1200 }))))),
      fieldRow('Database', null, h('span', { class: 'mono' }, `${fmtBytes(status.store?.bytes)} · ${status.store?.messages ?? 0} messages`)));
    version.textContent = `Maria ${status.version} · up ${Math.round((status.uptime || 0) / 60)} min · pid ${status.pid}`;
  }).catch((error) => places.replaceChildren(h('div', { class: 'notice error' }, iconEl('warn'), h('div', {}, error.message))));
}

// Phone access: a switch, and when it is on, the link as a QR code for the phone's camera.
function phoneAccess() {
  const holder = h('div', {}, h('div', { class: 'row' }, h('span', { class: 'spinner' }), 'Looking for this computer’s home network…'));
  const shorten = (url) => url.replace(/(token=.{6}).*/, '$1…');
  const paint = (st) => {
    const sw = toggle(st.on, async (value) => {
      sw.querySelector('input').disabled = true;
      try {
        const next = await put('/api/phone', { on: value });
        paint(next);
        if (value && next.on) toast('Your phone may use Maria now, on this Wi-Fi. Scan the code below.', { kind: 'ok' });
        else if (value) toast(next.problems?.[0] || 'Phone access could not be turned on.', { kind: 'warn', title: 'Not turned on' });
        else toast('Phone access is off: no other device can reach her now.', { kind: 'ok' });
      } catch (error) { toastError(error); paint(st); }
    }, 'Let my phone use Maria');
    const parts = [fieldRow('Let my phone use Maria',
      'A phone on the same Wi-Fi as this computer can open her and talk to her. It takes effect at once, and stays on the next time she starts. Off: nothing but this computer can reach her.', sw)];
    if (st.problems?.length) parts.push(h('div', { class: 'notice warn' }, iconEl('warn'), h('div', {}, st.problems.join(' '))));
    if (st.on && st.links?.length) {
      const url = st.links[0].url;
      parts.push(h('div', { class: 'phone-card' },
        h('img', { class: 'phone-qr', src: st.qr, alt: 'A QR code holding the link for your phone', width: 216, height: 216 }),
        h('div', { class: 'grow phone-steps' },
          h('b', {}, 'On your phone'),
          h('ol', { class: 'small' },
            h('li', {}, 'Connect it to the same Wi-Fi as this computer.'),
            h('li', {}, 'Open the camera and point it at the code. Tap the link that appears.'),
            h('li', {}, 'Maria opens in the phone’s browser. To keep her a tap away, choose “Add to Home screen” in the browser’s menu.')),
          ...st.links.map((l) => h('div', { class: 'mono small phone-link', title: 'The full link is copied by the button below' }, shorten(l.url))),
          h('div', { class: 'row wrap' },
            button('Copy the link', async () => toast((await copyText(url)) ? 'The link is copied. Send it only to your own phone.' : 'Copy refused.', { timeout: 2400 }),
              { small: true, kind: 'ghost', iconName: 'copy' }),
            button('Forge a new link', async () => {
              if (!(await confirmDialog('Every phone and other browser that has the old link is signed out. This window reloads and stays signed in.',
                { title: 'Forge a new link?', ok: 'Forge it' }))) return;
              try { await post('/api/phone/new-link'); location.reload(); } catch (error) { toastError(error); }
            }, { small: true, kind: 'ghost', iconName: 'lock' })),
          h('div', { class: 'small faint phone-cautions' },
            h('p', {}, 'Anyone who has this link can use Maria, so show the code only to your own phone. “Forge a new link” signs every other device out.'),
            h('p', {}, 'Home Wi-Fi only: the link is not encrypted, so do not turn this on at a café or on any public network.'),
            h('p', {}, 'The first time, Windows may ask whether Python may use the network: allow it on private networks only.'),
            h('p', {}, 'Dictation needs a secure page, so the phone’s microphone does not work here. Typing and reading aloud do.')))));
    }
    holder.replaceChildren(...parts);
  };
  get('/api/phone').then(paint).catch((error) => holder.replaceChildren(h('div', { class: 'notice error' }, iconEl('warn'), h('div', {}, error.message))));
  return holder;
}

on('open-workshop', ({ tab } = {}) => openWorkshop(tab));
