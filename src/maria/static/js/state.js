// Shared state and a tiny event bus that lets the modules talk without importing one another in circles.

export const state = {
  version: document.querySelector('meta[name="maria-version"]')?.content || '',
  settings: null,          // public settings (providers carry key status, never keys)
  status: null,
  models: [],              // [{ref, provider, provider_name, model, locality, available, reason, context, ...}]
  conversations: [],
  dreams: [],              // this session's dreams (they live only in Maria's memory, not in her archive)
  conversation: null,      // the open conversation, or null for a fresh page
  messages: [],            // its active path
  pending: { veil: null, model: '', dream: false },   // choices made before the first message
  mode: 'normal',          // normal | ask | notes | web
  run: null,               // the live answer: {id, conversationId, controller}
  approvals: new Map(),    // id -> record, for questions waiting on the human
  prompts: [],
  rituals: [],
  catalog: [],
  memoryKinds: [],
  intensityNames: [],
  greeting: '',
  online: true,
  memoryStats: null,
};

const listeners = new Map();
export function on(event, fn) {
  if (!listeners.has(event)) listeners.set(event, new Set());
  listeners.get(event).add(fn);
  return () => listeners.get(event)?.delete(fn);
}
export function emit(event, data) {
  for (const fn of [...(listeners.get(event) || [])]) {
    try { fn(data); } catch (error) { console.error(`[maria] ${event} handler failed`, error); }
  }
}

export const ui = () => state.settings?.ui || {};
export const isDream = (id) => typeof id === 'string' && id.startsWith('dream-');
export const currentId = () => state.conversation?.id || null;
export const busy = () => Boolean(state.run);

export function modelInfo(ref) {
  return state.models.find((m) => m.ref === ref) || null;
}

export function modelLabel(ref) {
  if (!ref) return 'No vessel';
  const info = modelInfo(ref);
  if (info) return info.model.length > 34 ? `${info.model.slice(0, 32)}…` : info.model;
  const short = ref.split('/').slice(1).join('/') || ref;
  return short.length > 34 ? `${short.slice(0, 32)}…` : short;
}

export function effectiveModel() {
  return state.conversation?.model || state.pending.model || state.settings?.active_model || '';
}

export function effectiveVeil() {
  return state.conversation?.veil || state.pending.veil || state.settings?.privacy?.default_veil || 'ask';
}

export function localityOf(ref) {
  const info = modelInfo(ref);
  if (info) return info.locality;
  const provider = state.settings?.providers?.find((p) => ref?.startsWith(`${p.id}/`));
  return provider?.locality_effective || 'local';
}

export function isDemo(ref) {
  return !ref || ref.startsWith('demo/');
}

export function saveLocal(key, value) {
  try { localStorage.setItem(`maria:${key}`, JSON.stringify(value)); } catch { /* private mode */ }
}
export function loadLocal(key, fallback = null) {
  try {
    const raw = localStorage.getItem(`maria:${key}`);
    return raw === null ? fallback : JSON.parse(raw);
  } catch { return fallback; }
}
