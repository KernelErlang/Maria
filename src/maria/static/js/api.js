// Talking to Maria's local server: JSON calls, streamed runs (SSE over fetch, so headers can carry the token),
// the app-wide event stream with automatic reconnection, uploads and downloads.

const meta = document.querySelector('meta[name="maria-token"]');
const TOKEN = meta && !meta.content.startsWith('{{') ? meta.content : '';

export class ApiError extends Error {
  constructor(status, detail) {
    super(detail || `Request failed (${status})`);
    this.status = status;
  }
}

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function headers(extra = {}) {
  const h = { 'X-Maria': '1', ...extra };
  if (TOKEN) h['X-Maria-Token'] = TOKEN;
  return h;
}

export async function api(path, { method = 'GET', body, query, raw = false, signal, contentType } = {}) {
  const extra = {};
  let payload = body;
  if (body !== undefined && !(body instanceof Blob) && !(body instanceof ArrayBuffer) && typeof body !== 'string') {
    extra['Content-Type'] = 'application/json';
    payload = JSON.stringify(body);
  } else if (contentType) {
    extra['Content-Type'] = contentType;
  }
  const params = query ? Object.entries(query).filter(([, v]) => v !== undefined && v !== null && v !== '') : [];
  const url = params.length ? `${path}?${new URLSearchParams(params)}` : path;
  let response;
  try {
    response = await fetch(url, { method, headers: headers(extra), body: payload, signal, credentials: 'same-origin', cache: 'no-store' });
  } catch (error) {
    if (error.name === 'AbortError') throw error;
    throw new ApiError(0, 'Maria cannot be reached. Is the maria server still running?');
  }
  if (raw) {
    if (!response.ok) throw await asError(response);
    return response;
  }
  const text = await response.text();
  let data = null;
  try { data = text ? JSON.parse(text) : null; } catch { data = text; }
  if (!response.ok) throw new ApiError(response.status, detailOf(data) || response.statusText);
  return data;
}

function detailOf(data) {
  if (!data) return '';
  if (typeof data === 'string') return data.slice(0, 300);
  if (typeof data.detail === 'string') return data.detail;
  if (Array.isArray(data.detail)) return data.detail.map((d) => d.msg || String(d)).join('; ');
  return '';
}

async function asError(response) {
  let detail = '';
  try { detail = detailOf(JSON.parse(await response.text())); } catch { /* not JSON */ }
  return new ApiError(response.status, detail || response.statusText);
}

export const get = (path, query, options = {}) => api(path, { query, ...options });
export const post = (path, body, options = {}) => api(path, { method: 'POST', body: body ?? {}, ...options });
export const put = (path, body, options = {}) => api(path, { method: 'PUT', body: body ?? {}, ...options });
export const patch = (path, body, options = {}) => api(path, { method: 'PATCH', body: body ?? {}, ...options });
export const del = (path, query, options = {}) => api(path, { method: 'DELETE', query, ...options });

// -- server-sent events over fetch ---------------------------------------------------------------------
async function readEvents(response, onData, signal) {
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  try {
    for (;;) {
      const { value, done } = await reader.read();
      if (done) return false;
      buffer += decoder.decode(value, { stream: true }).replace(/\r\n?/g, '\n');
      let cut;
      while ((cut = buffer.indexOf('\n\n')) >= 0) {
        const chunk = buffer.slice(0, cut);
        buffer = buffer.slice(cut + 2);
        const data = chunk.split('\n').filter((l) => l.startsWith('data:')).map((l) => l.slice(5).replace(/^ /, '')).join('\n');
        if (!data) continue;
        let event;
        try { event = JSON.parse(data); } catch { continue; }
        if (onData(event) === true) return true;
      }
      if (signal?.aborted) return true;
    }
  } finally {
    reader.cancel().catch(() => { /* the stream already ended or broke */ });
  }
}

/** Follow a run until it ends, reconnecting (from the last event seen) if the stream drops. */
export async function followRun(runId, { onEvent, signal, after = 0 } = {}) {
  let next = after;
  let failures = 0;
  let final = null;
  while (!signal?.aborted) {
    try {
      const response = await api(`/api/runs/${encodeURIComponent(runId)}/events`, { raw: true, query: { after: next }, signal });
      failures = 0;
      const ended = await readEvents(response, (event) => {
        if (event.type === 'done') { final = event; onEvent?.(event); return true; }
        if (typeof event.seq === 'number') next = event.seq + 1;
        onEvent?.(event);
        return false;
      }, signal);
      if (ended || final) return final;
    } catch (error) {
      if (signal?.aborted || error.name === 'AbortError') return null;
      if (error.status === 404 || error.status === 401) throw error;
      failures += 1;
      if (failures > 10) throw error;
      await sleep(Math.min(8000, 400 * 2 ** failures));
    }
  }
  return final;
}

/** The app-wide event stream. Reconnects forever; reports connection changes. */
export function connectEvents({ onEvent, onStatus }) {
  const controller = new AbortController();
  let connected = null;
  const report = (state) => {
    if (state !== connected) {
      connected = state;
      onStatus?.(state);
    }
  };
  (async () => {
    let failures = 0;
    while (!controller.signal.aborted) {
      try {
        const response = await api('/api/events', { raw: true, signal: controller.signal });
        report(true);
        failures = 0;
        await readEvents(response, (message) => { onEvent?.(message); return false; }, controller.signal);
      } catch (error) {
        if (controller.signal.aborted) return;
        if (error.status === 401) { report('locked'); return; }
      }
      if (controller.signal.aborted) return;
      report(false);
      failures += 1;
      await sleep(Math.min(10000, 500 * 2 ** Math.min(failures, 5)));
    }
  })();
  return () => controller.abort();
}

// -- files ------------------------------------------------------------------------------------------------
export async function upload(file, conversationId) {
  const type = file.type || 'application/octet-stream';
  return api('/api/attachments', { method: 'POST', body: file, contentType: type, query: { name: file.name || 'pasted', conversation_id: conversationId } });
}

export async function download(path, fallbackName = 'download', query) {
  const response = await api(path, { raw: true, query });
  const blob = await response.blob();
  const disposition = response.headers.get('content-disposition') || '';
  const match = /filename="?([^";]+)"?/.exec(disposition);
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = match ? match[1] : fallbackName;
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 4000);
}

export function readFileText(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ''));
    reader.onerror = () => reject(reader.error);
    reader.readAsText(file);
  });
}

export function pickFile(accept = '', multiple = false) {
  return new Promise((resolve) => {
    const input = document.createElement('input');
    input.type = 'file';
    input.accept = accept;
    input.multiple = multiple;
    input.addEventListener('change', () => resolve(multiple ? [...input.files] : input.files[0] || null), { once: true });
    input.click();
  });
}
