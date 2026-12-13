// The first-night guide: name, vessel, veil, manner, archive and look, each saved as it is chosen.

import { get, post, put, patch } from './api.js';
import { skyline, cameo } from './art.js';
import { h, iconEl, modal, toast, toastError, field, segmented, button, toggle, fieldRow } from './ui.js';
import { state, emit, modelLabel } from './state.js';
import { THEMES } from './effects.js';
import { refreshModels, saveSetting } from './workshop.js';

const MANNERS = [
  { title: 'Veiled', text: 'Plain and modern. Her nature only in small courtesies.' },
  { title: 'Measured', text: 'Composed and formal; a touch of old-world grace.' },
  { title: 'Huntress', text: 'Her own voice: noble, wry, protective. (Recommended)' },
  { title: 'Astral', text: 'Fully in character: candlelight, stars and old blood.' },
];
const VEILS = [
  { value: 'ask', title: 'Ask me first', text: 'Each cloud provider needs your consent before reading a conversation. (Recommended)' },
  { value: 'veiled', title: 'Veiled', text: 'Only vessels on this machine or your network. Nothing leaves.' },
  { value: 'open', title: 'Unveiled', text: 'Cloud vessels may read conversations freely.' },
];

export async function startOnboarding() {
  let step = 0;
  const answers = {
    name: state.settings?.user_name || '', address: state.settings?.persona?.address_as || '',
    intensity: state.settings?.persona?.intensity ?? 2, verbosity: state.settings?.persona?.verbosity || 'balanced',
    veil: state.settings?.privacy?.default_veil || 'ask', theme: state.settings?.ui?.theme || 'clocktower', notes: state.settings?.vault?.folders?.[0]?.path || '', notesAccess: state.settings?.vault?.folders?.[0]?.access || 'read',
    model: state.settings?.active_model || '',
  };
  const art = h('div', { class: 'ob-art', html: skyline({ seed: 5, width: 1200, height: 300, stars: true }) + cameo(110) });
  const body = h('div', { class: 'ob-body' });
  const dots = h('div', { class: 'ob-steps' });
  const back = button('Back', () => go(step - 1), { kind: 'ghost' });
  const skip = button('Skip the guide', () => finish(true), { kind: 'ghost' });
  const next = button('Onward', () => go(step + 1), { kind: 'primary', iconName: 'chevronRight' });
  // The picture and the buttons stay put; the middle scrolls on a short screen. Clicking outside (or Esc) closes the
  // guide and keeps what was chosen so far; Skip keeps only what was already saved.
  let finished = false;
  const box = modal({
    className: 'onboard', onClose: () => { if (!finished) finish(false); },
    body: h('div', { class: 'ob-frame' }, art, dots, body, h('div', { class: 'modal-actions' }, skip, h('span', { class: 'spacer' }), back, next)),
  });

  const steps = [welcome, vessel, veil, mannerStep, archive, look];
  function go(n) {
    if (n < 0) return;
    if (n >= steps.length) { finish(false); return; }
    step = n;
    dots.replaceChildren(...steps.map((_, i) => h('i', { class: i <= step ? 'on' : '' })));
    back.hidden = step === 0;
    next.lastChild.textContent = step === steps.length - 1 ? 'Begin' : 'Onward';
    body.replaceChildren();
    body.scrollTop = 0;
    steps[step](body);
  }

  function welcome(el) {
    const name = h('input', { class: 'input', placeholder: 'Your name', value: answers.name, autofocus: true });
    name.addEventListener('input', () => { answers.name = name.value; });
    const address = h('input', { class: 'input', placeholder: 'hunter', value: answers.address });
    address.addEventListener('input', () => { answers.address = address.value; });
    el.append(h('h3', {}, 'A light in the clocktower'),
      h('p', { class: 'ob-lead' }, 'Good evening. I am Maria. I keep watch here: I will answer you, remember what matters, and guard what you tell me. First, a few small matters.'),
      h('div', { class: 'grid-2' }, field('What is your name?', name), field('How shall I address you?', address, 'Leave it blank and I shall use your name, or “hunter”.')));
  }

  async function vessel(el) {
    el.append(h('h3', {}, 'A vessel for her thoughts'),
      h('p', { class: 'ob-lead' }, 'I think through a model of your choosing. One on this machine keeps every word here; a cloud one needs only a free key.'));
    const local = h('div', { class: 'choice-grid' }, h('div', { class: 'row' }, h('span', { class: 'spinner' }), 'Seeking vessels on this machine…'));
    const readyTitle = h('div', { class: 'section-title' }, 'ON THIS MACHINE');
    const find = h('input', { class: 'input', type: 'search', placeholder: 'Find a vessel…', autocomplete: 'off', spellcheck: false, hidden: true, style: { marginBottom: '.6rem' } });
    find.addEventListener('input', () => paintLocal());
    el.append(readyTitle, find, local);
    const providers = (state.settings?.providers || []).filter((p) => p.locality_effective === 'cloud' && p.preset?.signup_url);
    let chosenProvider = providers.find((p) => p.id === 'openrouter') || providers[0];
    const key = h('input', { class: 'input code', type: 'password', placeholder: 'paste a free API key', autocomplete: 'off' });
    const link = h('a', { target: '_blank', rel: 'noopener noreferrer', class: 'small' }, 'Get a free key');
    const updateLink = () => { if (chosenProvider) { link.href = chosenProvider.preset.signup_url; link.textContent = `Get a free key from ${chosenProvider.name}`; } };
    updateLink();
    const cloudPicker = segmented(providers.slice(0, 5).map((p) => ({ value: p.id, label: p.name.replace(/ \(.*\)$/, '') })), chosenProvider?.id, (id) => { chosenProvider = providers.find((p) => p.id === id); updateLink(); });
    el.append(h('div', { class: 'section-title', style: { marginTop: '1rem' } }, 'OR IN THE CLOUD, FREE'),
      providers.length ? h('div', { class: 'stack' }, cloudPicker, h('div', { class: 'row' }, h('div', { class: 'grow' }, key),
        button('Bind', async () => {
          if (!key.value.trim() || !chosenProvider) return;
          try {
            await put(`/api/providers/${chosenProvider.id}/key`, { key: key.value.trim() });
            try { await post(`/api/providers/${chosenProvider.id}/refresh`); } catch { /* suggested models remain */ }
            await refreshModels();
            const first = state.models.find((m) => m.provider === chosenProvider.id && m.available);
            if (first) { answers.model = first.ref; await saveSetting('active_model', first.ref); }
            toast(`${chosenProvider.name} is bound${first ? `; I shall speak through ${first.model}` : ''}.`, { kind: 'ok' });
            key.value = '';
            paintLocal();
          } catch (error) { toastError(error, 'The key was refused'); }
        }, { kind: 'primary', iconName: 'lock' })), link) : h('div', { class: 'faint' }, 'No cloud presets.'));
    const paintLocal = () => {
      // Every vessel that is ready, those on this machine first; a search box when there are many (OpenRouter has hundreds).
      const ready = state.models.filter((m) => m.available && m.provider !== 'demo')
        .sort((a, b) => (a.locality === 'local' ? 0 : 1) - (b.locality === 'local' ? 0 : 1));
      const cloud = ready.some((m) => m.locality !== 'local');
      readyTitle.textContent = cloud ? (ready.some((m) => m.locality === 'local') ? 'READY: ON THIS MACHINE AND IN THE CLOUD' : 'READY IN THE CLOUD') : 'ON THIS MACHINE';
      find.hidden = ready.length <= 12;
      const words = find.value.toLowerCase().split(/\s+/).filter(Boolean);
      const matching = ready.filter((m) => words.every((w) => `${m.model} ${m.provider_name}`.toLowerCase().includes(w)));
      const models = matching.slice(0, words.length ? 30 : 12);
      const more = matching.length - models.length;
      local.replaceChildren(...(ready.length ? [...models.map((m) => h('button', {
        type: 'button', class: ['choice', answers.model === m.ref && 'on'],
        onclick: async () => { answers.model = m.ref; await saveSetting('active_model', m.ref); paintLocal(); },
      }, h('b', {}, m.model), h('span', {}, `${m.provider_name} · ${m.locality}${m.context ? ` · ${Math.round(m.context / 1024)}k context` : ''}`))),
      ...(more > 0 ? [h('div', { class: 'small faint', style: { gridColumn: '1 / -1' } }, `${more} more: type in the search box above to find them.`)] : []),
      ...(words.length && !matching.length ? [h('div', { class: 'small faint', style: { gridColumn: '1 / -1' } }, 'No vessel matches.')] : [])]
        : [h('div', { class: 'notice' }, iconEl('info'), h('div', {}, 'No local vessel answered. Install ', h('a', { href: 'https://ollama.com/download', target: '_blank', rel: 'noopener noreferrer' }, 'Ollama'),
          ' (then run “ollama pull llama3.2”) or LM Studio, or bind a free cloud key below. Until then I can only rehearse through the demo vessel.'))]));
    };
    try { await post('/api/providers/discover'); } catch { /* none found */ }
    await refreshModels();
    paintLocal();
  }

  function veil(el) {
    el.append(h('h3', {}, 'The veil'),
      h('p', { class: 'ob-lead' }, 'Who may read our conversations? You can change this for any single conversation, with the veil at the top.'),
      choices(VEILS, answers.veil, (v) => { answers.veil = v; saveSetting('privacy.default_veil', v); }));
  }

  function mannerStep(el) {
    el.append(h('h3', {}, 'My manner'),
      h('p', { class: 'ob-lead' }, 'How strongly shall my nature colour my words? Facts and code stay exact whatever you choose.'),
      choices(MANNERS.map((m, i) => ({ value: i, title: m.title, text: m.text })), answers.intensity, (v) => { answers.intensity = v; }),
      h('div', { style: { marginTop: '.8rem' } }, fieldRow('Length of my answers', null, segmented([{ value: 'concise', label: 'Concise' }, { value: 'balanced', label: 'Balanced' }, { value: 'detailed', label: 'Detailed' }],
        answers.verbosity, (v) => { answers.verbosity = v; }))));
  }

  function archive(el) {
    const input = h('input', { class: 'input code', placeholder: '/home/you/Notes (optional)', value: answers.notes });
    input.addEventListener('input', () => { answers.notes = input.value; });
    el.append(h('h3', {}, 'Your archive'),
      h('p', { class: 'ob-lead' }, 'If you keep notes in Markdown (an Obsidian vault will do), show me the folder. I touch nothing else on your computer, and I change nothing without your leave.'),
      field('Notes folder', input, 'Optional. You can grant it, and others, later in the Archive.'),
      fieldRow('What may I do there?', 'Read only: I read, search and quote, and never change a word. Read & write: I may also propose changes, and each waits for your approval.',
        segmented([{ value: 'read', label: 'Read only' }, { value: 'write', label: 'Read & write' }], answers.notesAccess, (value) => { answers.notesAccess = value; })));
  }

  function look(el) {
    el.append(h('h3', {}, 'My world'),
      h('p', { class: 'ob-lead' }, 'Choose the night we keep. Every theme can be changed in the Workshop.'),
      h('div', { class: 'theme-cards' }, THEMES.map((t) => h('button', {
        type: 'button', class: ['theme-card', answers.theme === t.id && 'on'],
        onclick: async (event) => {
          answers.theme = t.id;
          event.currentTarget.parentElement.querySelectorAll('.theme-card').forEach((c) => c.classList.remove('on'));
          event.currentTarget.classList.add('on');
          await saveSetting('ui.theme', t.id);
        },
      }, h('span', { class: 'swatch', style: { background: `linear-gradient(to bottom, ${t.swatch[0]}, ${t.swatch[1]})` } },
        h('i', { style: { right: '18%', top: '18%', width: '22px', height: '22px', background: t.swatch[3], boxShadow: `0 0 16px ${t.swatch[3]}` } })),
      h('span', { class: 'label' }, t.name, h('small', {}, t.blurb))))),
      h('div', { style: { marginTop: '.6rem' } },
        fieldRow('Bells and quills', 'Soft sounds when you send and when I answer.', toggle(state.settings?.ui?.sounds, (v) => saveSetting('ui.sounds', v))),
        fieldRow('Drifting particles', null, toggle(state.settings?.ui?.particles !== false, (v) => saveSetting('ui.particles', v)))));
  }

  function choices(items, value, onPick) {
    const wrap = h('div', { class: 'choice-grid' });
    const paint = (current) => wrap.replaceChildren(...items.map((item) => h('button', {
      type: 'button', class: ['choice', item.value === current && 'on'], 'aria-pressed': String(item.value === current),
      onclick: () => { onPick(item.value); paint(item.value); },
    }, h('b', {}, item.title), h('span', {}, item.text))));
    paint(value);
    return wrap;
  }

  async function finish(skipped) {
    if (finished) return;
    finished = true;
    const update = { onboarded: true };
    if (!skipped) {
      update.user_name = answers.name.trim().slice(0, 80);
      update.persona = { address_as: answers.address.trim().slice(0, 60), intensity: answers.intensity, verbosity: answers.verbosity };
      update.privacy = { default_veil: answers.veil };
      update.ui = { theme: answers.theme };
      if (answers.notes.trim()) {
        const others = (state.settings?.vault?.folders || []).slice(1);
        update.vault = { folders: [{ path: answers.notes.trim(), access: answers.notesAccess }, ...others] };
      }
    }
    try {
      state.settings = await patch('/api/settings', update);
      emit('settings', state.settings);
    } catch (error) {
      toastError(error, 'Some choices were not kept');
      try { state.settings = await patch('/api/settings', { onboarded: true }); emit('settings', state.settings); } catch { /* ignore */ }
    }
    box.close();
    toast('Need help at any time? The ? at the top right (or F1) opens How to use Maria, step by step.', { timeout: 9000, iconName: 'help' });
    try { state.greeting = (await get('/api/greeting')).text; } catch { /* keep */ }
    emit('onboarded');
    if (!skipped) toast(`${answers.name.trim() ? `Welcome, ${answers.address.trim() || answers.name.trim()}. ` : ''}The clocktower is yours. ${state.settings?.active_model?.startsWith('demo/') ? 'Bind a vessel in the Workshop when you can.' : `I speak through ${modelLabel(state.settings.active_model)}.`}`,
      { kind: 'ok', iconName: 'sigil', timeout: 7000 });
  }

  go(0);
}
