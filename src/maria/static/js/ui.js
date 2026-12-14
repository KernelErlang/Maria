// Small UI toolkit: a DOM builder, toasts, dialogs, menus, tooltips, sheets and an Escape-key stack.

import { icon } from './icons.js';
import { corner } from './art.js';

export const $ = (selector, root = document) => root.querySelector(selector);
export const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];

/** h('div', {class: 'x', onclick}, child, 'text', [more]) — strings become text nodes; `html` sets trusted markup. */
export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === undefined || value === null || value === false) continue;
    if (key === 'class') el.className = Array.isArray(value) ? value.filter(Boolean).join(' ') : value;
    else if (key === 'style' && typeof value === 'object') Object.assign(el.style, value);
    else if (key === 'dataset') Object.assign(el.dataset, value);
    else if (key === 'html') el.innerHTML = value;
    else if (key === 'text') el.textContent = value;
    else if (key.startsWith('on') && typeof value === 'function') el.addEventListener(key.slice(2), value);
    else if (key in el && typeof value !== 'string' && key !== 'list') el[key] = value;
    else el.setAttribute(key, value === true ? '' : value);
  }
  append(el, children);
  return el;
}

function append(el, children) {
  for (const child of children) {
    if (child === undefined || child === null || child === false) continue;
    if (Array.isArray(child)) append(el, child);
    else el.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
}

// replaceChildren, but skipping null/false/undefined (the DOM would print them as text).
export function fill(el, ...children) {
  el.replaceChildren();
  append(el, children);
  return el;
}

export const svg = (markup) => { const t = document.createElement('template'); t.innerHTML = markup.trim(); return t.content.firstChild; };
export const iconEl = (name, cls) => svg(icon(name, cls));

export function iconButton(name, label, onclick, { cls = '', disabled = false } = {}) {
  return h('button', { type: 'button', class: `icon-btn ${cls}`, 'aria-label': label, 'data-tip': label, onclick, disabled, html: icon(name) });
}

export function button(label, onclick, { kind = '', iconName, small = false, disabled = false, title, type = 'button' } = {}) {
  return h('button', { type, class: ['btn', kind && `btn-${kind}`, small && 'btn-sm'], onclick, disabled, title },
    iconName ? iconEl(iconName) : null, label);
}

// -- formatting ------------------------------------------------------------------------------------------
export function relTime(ts) {
  if (!ts) return '';
  const seconds = Math.round(Date.now() / 1000 - ts);
  if (seconds < 45) return 'just now';
  const minutes = Math.round(seconds / 60);
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.round(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  const days = Math.round(hours / 24);
  if (days < 7) return `${days} d ago`;
  return new Date(ts * 1000).toLocaleDateString(undefined, { day: 'numeric', month: 'short', year: days > 300 ? 'numeric' : undefined });
}
export const clockTime = (ts) => new Date(ts * 1000).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' });
export const fullTime = (ts) => new Date(ts * 1000).toLocaleString();
export function fmtBytes(n) {
  if (!n && n !== 0) return '';
  const units = ['B', 'KB', 'MB', 'GB'];
  let i = 0;
  while (n >= 1024 && i < units.length - 1) { n /= 1024; i++; }
  return `${n < 10 && i ? n.toFixed(1) : Math.round(n)} ${units[i]}`;
}
export const fmtNum = (n) => (n ?? 0).toLocaleString();
export const fmtTokens = (n) => (n >= 1e6 ? `${(n / 1e6).toFixed(1)}M` : n >= 1000 ? `${Math.round(n / 100) / 10}k` : String(n ?? 0));
export const clamp = (v, lo, hi) => Math.min(hi, Math.max(lo, v));
export function debounce(fn, ms = 250) {
  let timer;
  const wrapped = (...args) => { clearTimeout(timer); timer = setTimeout(() => fn(...args), ms); };
  wrapped.flush = (...args) => { clearTimeout(timer); fn(...args); };
  wrapped.cancel = () => clearTimeout(timer);
  return wrapped;
}

export async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    const area = h('textarea', { style: { position: 'fixed', opacity: '0' } });
    area.value = text;
    document.body.append(area);
    area.select();
    let ok = false;
    try { ok = document.execCommand('copy'); } catch { ok = false; }
    area.remove();
    return ok;
  }
}

// -- the Escape stack: the most recent overlay closes first -------------------------------------------------------
const escapeStack = [];
export function onEscape(fn) {
  escapeStack.push(fn);
  return () => { const i = escapeStack.lastIndexOf(fn); if (i >= 0) escapeStack.splice(i, 1); };
}
export function handleEscape() {
  const fn = escapeStack.pop();
  if (fn) { fn(); return true; }
  return false;
}
export const overlayOpen = () => escapeStack.length > 0;

// -- toasts ---------------------------------------------------------------------------------------------------------
const ICONS = { ok: 'check', warn: 'warn', error: 'warn', info: 'info' };
export function toast(message, { kind = 'info', title, timeout, actions = [], iconName, id } = {}) {
  const root = document.getElementById('toasts');
  if (!root) return { close() {} };
  if (id) root.querySelector(`[data-toast-id="${CSS.escape(id)}"]`)?.remove();
  const el = h('div', { class: `toast ${kind}`, role: kind === 'error' ? 'alert' : 'status', dataset: id ? { toastId: id } : {} },
    iconEl(iconName || ICONS[kind] || 'info'),
    h('div', { class: 'toast-body' }, title ? h('b', {}, title) : null, h('div', {}, message),
      actions.length ? h('div', { class: 'toast-actions' }, actions.map((a) => button(a.label, () => { if (a.onClick() !== false) close(); },
        { small: true, kind: a.kind || 'ghost' }))) : null),
    iconButton('x', 'Dismiss', () => close()));
  let timer;
  const close = () => {
    clearTimeout(timer);
    if (!el.isConnected) return;
    el.classList.add('out');
    setTimeout(() => el.remove(), 260);
  };
  const ms = timeout ?? (kind === 'error' ? 9000 : actions.length ? 12000 : 4200);
  if (ms) {
    timer = setTimeout(close, ms);
    el.addEventListener('mouseenter', () => clearTimeout(timer));
    el.addEventListener('mouseleave', () => { timer = setTimeout(close, 2500); });
  }
  root.append(el);
  while (root.children.length > 5) root.firstChild.remove();
  return { close, el };
}
export const toastError = (error, title = 'Something went amiss') => toast(error?.message || String(error), { kind: 'error', title });

// -- modals ----------------------------------------------------------------------------------------------------------
export function modal({ title, iconName, body, actions = [], wide = false, onClose, className = '', dismissable = true } = {}) {
  const root = document.getElementById('modals');
  const previous = document.activeElement;
  const overlay = h('div', { class: 'overlay', onclick: () => dismissable && close() });
  const box = h('div', { class: ['modal', wide && 'wide', className], role: 'dialog', 'aria-modal': 'true', 'aria-label': title || 'Dialog' },
    svg(corner('tl')), svg(corner('tr')), svg(corner('bl')), svg(corner('br')),
    title ? h('h3', {}, iconName ? iconEl(iconName) : null, title) : null,
    body,
    actions.length ? h('div', { class: 'modal-actions' }, actions.map((a) => button(a.label, async (event) => {
      const result = await a.onClick?.(event);
      if (result !== false && a.close !== false) close();
    }, { kind: a.kind, iconName: a.icon, disabled: a.disabled }))) : null);
  root.append(overlay, box);
  let closed = false;
  let unregister = null;
  const onEsc = () => { if (dismissable) close(); else unregister = onEscape(onEsc); };
  unregister = onEscape(onEsc);
  function close() {
    if (closed) return;
    closed = true;
    unregister?.();
    overlay.remove();
    box.remove();
    onClose?.();
    if (previous && previous.isConnected) previous.focus?.({ preventScroll: true });
  }
  requestAnimationFrame(() => {
    const focusable = box.querySelector('[autofocus], input, textarea, select, button.btn-primary, button.btn-blood, button');
    focusable?.focus?.();
  });
  box.addEventListener('keydown', (event) => trapFocus(event, box));
  return { close, el: box };
}

function trapFocus(event, box) {
  if (event.key !== 'Tab') return;
  const items = $$('button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])', box).filter((el) => !el.disabled && el.offsetParent !== null);
  if (!items.length) return;
  const first = items[0];
  const last = items[items.length - 1];
  if (event.shiftKey && document.activeElement === first) { last.focus(); event.preventDefault(); }
  else if (!event.shiftKey && document.activeElement === last) { first.focus(); event.preventDefault(); }
}

export function confirmDialog(message, { title = 'Are you certain?', ok = 'Proceed', cancel = 'Stay my hand', danger = false, iconName = 'warn' } = {}) {
  return new Promise((resolve) => {
    let answered = false;
    const m = modal({
      title, iconName, body: h('p', {}, message),
      actions: [
        { label: cancel, kind: 'ghost', onClick: () => { answered = true; resolve(false); } },
        { label: ok, kind: danger ? 'blood' : 'primary', onClick: () => { answered = true; resolve(true); } },
      ],
      onClose: () => { if (!answered) resolve(false); },
    });
    requestAnimationFrame(() => m.el.querySelector(danger ? '.btn-ghost' : '.btn-primary')?.focus());
  });
}

export function promptDialog(title, { value = '', placeholder = '', label = '', multiline = false, ok = 'Save', help = '', iconName = 'feather' } = {}) {
  return new Promise((resolve) => {
    let answered = false;
    const input = multiline
      ? h('textarea', { class: 'textarea', placeholder, rows: 5 })
      : h('input', { class: 'input', placeholder, type: 'text' });
    input.value = value;
    const submit = () => { answered = true; resolve(input.value); m.close(); };
    input.addEventListener('keydown', (event) => {
      if (event.key === 'Enter' && (!multiline || event.ctrlKey || event.metaKey)) { event.preventDefault(); submit(); }
    });
    const m = modal({
      title, iconName,
      body: h('div', { class: 'field' }, label ? h('label', {}, label) : null, input, help ? h('div', { class: 'help' }, help) : null),
      actions: [
        { label: 'Cancel', kind: 'ghost', onClick: () => { answered = true; resolve(null); } },
        { label: ok, kind: 'primary', onClick: () => { answered = true; resolve(input.value); } },
      ],
      onClose: () => { if (!answered) resolve(null); },
    });
    requestAnimationFrame(() => { input.focus(); input.select?.(); });
  });
}

// -- menus & popovers ----------------------------------------------------------------------------------------------------
let openMenu = null;
export function closeMenu() { openMenu?.close(); }

/** items: [{label, icon, onClick, hint, danger, checked, disabled, title, keep}] | {sep: true} | {heading: '...'} | {node}
 *  filter: a placeholder; adds a search box at the top that narrows the items (for long lists, such as models). */
export function menu(anchor, items, { align = 'start', width, filter } = {}) {
  closeMenu();
  const layer = document.getElementById('layer');
  const el = h('div', { class: ['menu', filter && 'filterable'], role: 'menu', style: width ? { minWidth: width } : null });
  const buttons = [];
  const entries = [];               // every element in order, with what it is, for filtering
  let search = null;
  if (filter) {
    search = h('input', { class: 'input menu-search', type: 'search', placeholder: filter, 'aria-label': filter, autocomplete: 'off', spellcheck: false });
    el.append(h('div', { class: 'menu-search-wrap' }, search));
  }
  for (const item of items) {
    if (!item) continue;
    if (item.sep) { const sep = h('div', { class: 'menu-sep' }); entries.push({ kind: 'sep', el: sep }); el.append(sep); continue; }
    if (item.heading) { const head = h('div', { class: 'menu-title' }, item.heading); entries.push({ kind: 'heading', el: head }); el.append(head); continue; }
    if (item.node) { entries.push({ kind: 'node', el: item.node }); el.append(item.node); continue; }
    const b = h('button', {
      type: 'button', role: 'menuitem', class: ['menu-item', item.danger && 'danger', item.checked && 'checked'], disabled: item.disabled,
      title: item.title, onclick: (event) => { event.stopPropagation(); close(); item.onClick?.(event); },
    }, item.icon ? iconEl(item.icon) : null, h('span', { class: 'grow ellipsis' }, item.label), item.hint ? h('span', { class: 'hint' }, item.hint) : null);
    entries.push({ kind: 'item', el: b, text: `${item.label} ${item.title || ''}`.toLowerCase(), keep: item.keep });
    buttons.push(b);
    el.append(b);
  }
  const empty = filter ? h('div', { class: 'menu-empty', hidden: true }, 'Nothing matches.') : null;
  if (empty) el.append(empty);
  const visible = () => buttons.filter((b) => !b.hidden && !b.disabled);
  const narrow = () => {
    const words = search.value.toLowerCase().split(/\s+/).filter(Boolean);
    let shown = 0;
    for (const entry of entries) {
      if (entry.kind === 'item') {
        entry.el.hidden = Boolean(words.length) && !entry.keep && !words.every((w) => entry.text.includes(w));
        if (!entry.el.hidden && !entry.keep) shown += 1;
      }
    }
    // A heading shows only when an item under it does; separators only when not searching.
    let heading = null;
    let any = false;
    const settle = () => { if (heading) heading.hidden = !any; };
    for (const entry of entries) {
      if (entry.kind === 'heading') { settle(); heading = entry.el; any = false; }
      else if (entry.kind === 'item' && !entry.el.hidden) any = true;
      else if (entry.kind === 'sep') { settle(); heading = null; entry.el.hidden = Boolean(words.length); }
    }
    settle();
    empty.hidden = !words.length || shown > 0;
    el.scrollTop = 0;
  };
  layer.append(el);
  position(el, anchor, align);
  const unregister = onEscape(() => close());
  // pointerdown outside closes it; a press that starts inside (on its scrollbar too) never does.
  const outside = (event) => { if (!el.contains(event.target) && !(anchor instanceof Element && anchor.contains(event.target))) close(); };
  const onKey = (event) => {
    const list = visible();
    const i = list.indexOf(document.activeElement);
    if (event.key === 'ArrowDown') { event.preventDefault(); list[(i + 1) % list.length]?.focus(); }
    if (event.key === 'ArrowUp') { event.preventDefault(); (i <= 0 ? search || list[list.length - 1] : list[i - 1])?.focus(); }
    if (event.key === 'Enter' && document.activeElement === search) { event.preventDefault(); list[0]?.click(); }
  };
  if (search) search.addEventListener('input', narrow);
  setTimeout(() => document.addEventListener('pointerdown', outside, true), 0);
  el.addEventListener('keydown', onKey);
  // A window that changes size (or a phone's keyboard opening for the search box) moves the menu; it does not close it.
  const onResize = () => { if (el.isConnected) position(el, anchor, align); };
  window.addEventListener('resize', onResize);
  function close() {
    if (!el.isConnected) return;
    unregister();
    document.removeEventListener('pointerdown', outside, true);
    window.removeEventListener('resize', onResize);
    el.remove();
    if (openMenu?.el === el) openMenu = null;
  }
  openMenu = { el, close };
  requestAnimationFrame(() => {
    const checked = el.querySelector('.menu-item.checked');
    if (checked) el.scrollTop = Math.max(0, checked.offsetTop - el.clientHeight / 3);   // in sight, below the search box
    (search || checked || buttons[0])?.focus({ preventScroll: true });
  });
  return openMenu;
}

export function position(el, anchor, align = 'start') {
  const margin = 8;
  let rect;
  if (anchor instanceof Element) rect = anchor.getBoundingClientRect();
  else rect = { left: anchor.x, right: anchor.x, top: anchor.y, bottom: anchor.y, width: 0, height: 0 };
  const box = el.getBoundingClientRect();
  let left = align === 'end' ? rect.right - box.width : rect.left;
  let top = rect.bottom + 6;
  if (top + box.height > innerHeight - margin) top = Math.max(margin, rect.top - box.height - 6);
  left = clamp(left, margin, innerWidth - box.width - margin);
  el.style.left = `${Math.round(left)}px`;
  el.style.top = `${Math.round(top)}px`;
}

// -- tooltips (any element with data-tip) -----------------------------------------------------------------------------
export function installTooltips() {
  let tip = null;
  let timer = null;
  let target = null;
  const hide = () => { clearTimeout(timer); tip?.remove(); tip = null; target = null; };
  const show = (el) => {
    const text = el.getAttribute('data-tip');
    if (!text || !el.isConnected) return;
    tip = h('div', { class: 'tooltip', role: 'tooltip' }, text);
    document.body.append(tip);
    const r = el.getBoundingClientRect();
    const b = tip.getBoundingClientRect();
    let top = r.top - b.height - 8;
    if (top < 6) top = r.bottom + 8;
    tip.style.top = `${Math.round(top)}px`;
    tip.style.left = `${Math.round(clamp(r.left + r.width / 2 - b.width / 2, 6, innerWidth - b.width - 6))}px`;
  };
  const noHover = matchMedia('(hover: none)');
  document.addEventListener('pointerover', (event) => {
    if (event.pointerType === 'touch' || noHover.matches) return;
    const el = event.target.closest?.('[data-tip]');
    if (el === target) return;
    hide();
    if (!el) return;
    target = el;
    timer = setTimeout(() => show(el), 450);
  });
  document.addEventListener('pointerdown', hide, true);
  document.addEventListener('scroll', hide, true);
  document.addEventListener('keydown', hide, true);
  document.addEventListener('focusin', (event) => {
    const el = event.target.closest?.('[data-tip]');
    if (!el || !event.target.matches(':focus-visible')) return;
    hide();
    target = el;
    timer = setTimeout(() => show(el), 300);
  });
  document.addEventListener('focusout', hide);
}

// -- sheets (side panels) --------------------------------------------------------------------------------------------------
let currentSheet = null;
export const activeSheet = () => currentSheet;

/** A right-hand panel with tabs. render(tab, body, sheet) fills the body; returns {close, setTab, refresh}. */
export function sheet({ name, title, sub, iconName, tabs = [], tab, render, onClose }) {
  if (currentSheet?.name === name) {
    if (tab) currentSheet.setTab(tab);
    return currentSheet;
  }
  currentSheet?.close(true);
  const root = document.getElementById('modals');
  const overlay = h('div', { class: 'overlay', onclick: () => api.close() });
  const body = h('div', { class: 'sheet-body' });
  const tabBar = tabs.length ? h('div', { class: 'sheet-tabs', role: 'tablist' }) : null;
  const el = h('section', { class: 'sheet', role: 'dialog', 'aria-modal': 'true', 'aria-label': title },
    h('header', { class: 'sheet-head' },
      h('div', { class: 'sheet-icon', html: icon(iconName || 'sigil') }),
      h('div', { class: 'grow' }, h('h2', {}, title), sub ? h('div', { class: 'sheet-sub' }, sub) : null),
      iconButton('x', 'Close (Esc)', () => api.close())),
    tabBar, body);
  let active = tab || tabs[0]?.id || null;
  let unregister = null;
  let generation = 0;
  const api = {
    name, el, body,
    get tab() { return active; },
    setTab(id) {
      active = id;
      if (tabBar) {
        tabBar.replaceChildren(...tabs.map((t) => h('button', {
          type: 'button', role: 'tab', class: ['tab', t.id === active && 'on'], 'aria-selected': String(t.id === active),
          onclick: () => api.setTab(t.id),
        }, t.label)));
      }
      api.refresh({ swap: true });
    },
    // A new tab is shown at once, and whatever is slow in it fills in where it stands. A refresh of the same tab
    // (after a setting changed) is built aside and swapped in whole, so the page does not jump.
    async refresh({ swap = false } = {}) {
      const mine = ++generation;
      const scroll = body.scrollTop;
      const fresh = h('div', { class: 'sheet-content' });
      if (swap) {
        body.replaceChildren(fresh);
        body.scrollTop = 0;
      }
      try {
        await render(active, fresh, api);
      } catch (error) {
        fresh.replaceChildren(h('div', { class: 'notice error' }, iconEl('warn'), h('div', {}, error.message || String(error))));
      }
      if (swap || mine !== generation) return;
      body.replaceChildren(fresh);
      body.scrollTop = scroll;
    },
    close(immediate = false) {
      if (!el.isConnected) return;
      unregister?.();
      if (currentSheet === api) currentSheet = null;
      onClose?.();
      overlay.remove();
      if (immediate) { el.remove(); return; }
      el.classList.add('closing');
      setTimeout(() => el.remove(), 220);
    },
  };
  root.append(overlay, el);
  unregister = onEscape(() => api.close());
  currentSheet = api;
  api.setTab(active);
  el.addEventListener('keydown', (event) => trapFocus(event, el));
  requestAnimationFrame(() => el.querySelector('.sheet-head .icon-btn')?.focus({ preventScroll: true }));
  return api;
}

// -- form helpers -----------------------------------------------------------------------------------------------------------
export function toggle(checked, onchange, label) {
  const input = h('input', { type: 'checkbox', checked: !!checked, 'aria-label': label || 'Toggle', onchange: () => onchange(input.checked) });
  return h('label', { class: 'toggle' }, input, h('span'));
}

export function select(options, value, onchange, { cls = 'select' } = {}) {
  const el = h('select', { class: cls, onchange: () => onchange(el.value) },
    options.map((o) => (Array.isArray(o.options)
      ? h('optgroup', { label: o.label }, o.options.map((x) => h('option', { value: x.value, disabled: x.disabled }, x.label)))
      : h('option', { value: o.value, disabled: o.disabled }, o.label))));
  el.value = value ?? '';
  return el;
}

export function segmented(options, value, onchange) {
  const el = h('div', { class: 'seg', role: 'radiogroup' });
  const paint = (v) => el.replaceChildren(...options.map((o) => h('button', {
    type: 'button', role: 'radio', 'aria-checked': String(o.value === v), class: o.value === v ? 'on' : '', title: o.title,
    onclick: () => { paint(o.value); onchange(o.value); },
  }, o.icon ? iconEl(o.icon) : null, o.label)));
  paint(value);
  return el;
}

export function fieldRow(title, description, control) {
  return h('div', { class: 'field-row' }, h('div', { class: 'text' }, h('b', {}, title), description ? h('span', {}, description) : null),
    h('div', { class: 'control' }, control));
}

export function field(label, control, help) {
  return h('div', { class: 'field' }, h('label', {}, label), control, help ? h('div', { class: 'help' }, help) : null);
}

export function section(title, ...children) {
  return h('section', { class: 'section' }, h('h3', {}, title), ...children);
}

export function lightbox(src, alt = '') {
  const el = h('div', { class: 'lightbox', onclick: () => close() }, h('img', { src, alt }));
  document.body.append(el);
  const unregister = onEscape(() => close());
  function close() { unregister(); el.remove(); }
}
