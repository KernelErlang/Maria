// Atmosphere: the sky and skyline, drifting particles per theme, the true moon, the blood hour,
// and sounds synthesised on the spot (no audio files): a bell, a quill, a night wind.

import { skyline, moonPhase, setClock, setSigilTime } from './art.js';

export const THEMES = [
  { id: 'clocktower', name: 'Astral Clocktower', blurb: 'Moonlight on old gold', particles: 'motes', swatch: ['#05050b', '#1a1b39', '#d8c48a', '#e9e4d4'] },
  { id: 'bloodmoon', name: 'Blood Moon', blurb: 'The night the moon ran red', particles: 'ash', swatch: ['#080203', '#5b0d12', '#dfa37a', '#f0a690'] },
  { id: 'nightmare', name: 'Fishing Hamlet', blurb: 'Brine, mist and dread', particles: 'rain', swatch: ['#030706', '#183a34', '#b8c98d', '#dbeadb'] },
  { id: 'dream', name: "Hunter's Dream", blurb: 'Pale flowers, gentle dusk', particles: 'petals', swatch: ['#0c0a14', '#5a4a72', '#e5d6ad', '#f6f3ff'] },
  { id: 'cainhurst', name: 'Cainhurst', blurb: 'Frost upon silver', particles: 'snow', swatch: ['#04060a', '#24384f', '#c9d5e4', '#eaf1ff'] },
  { id: 'parchment', name: 'Parchment', blurb: 'Ink by daylight', particles: 'dust', swatch: ['#efe5cf', '#d6bf95', '#8a6420', '#2a2016'] },
];
export const themeInfo = (id) => THEMES.find((t) => t.id === id) || THEMES[0];

const prefersReducedMotion = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;

// -- appearance ---------------------------------------------------------------------------------------------
let current = {};
export function applyAppearance(ui = {}) {
  const body = document.body;
  const theme = themeInfo(ui.theme).id;
  const changedTheme = theme !== current.theme || ui.lunar_theme !== current.lunar_theme;
  document.documentElement.dataset.theme = theme;
  try { localStorage.setItem('maria:theme', theme); } catch { /* private mode: early.js falls back to the default */ }
  body.classList.toggle('reduce-motion', !!ui.reduce_motion);
  body.classList.toggle('readable', !!ui.readable_font);
  body.classList.toggle('density-compact', ui.density === 'compact');
  body.style.setProperty('--scale', String(ui.font_scale || 1));
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.content = getComputedStyle(body).getPropertyValue('--bg-0').trim() || '#07070b';
  current = { ...ui, theme };
  if (changedTheme) renderSky(ui);
  particles.configure({ mode: themeInfo(theme).particles, enabled: ui.particles !== false && !ui.reduce_motion && !prefersReducedMotion() });
  sound.enabled = !!ui.sounds;
  sound.ambience(!!ui.ambience);
}

export function bloodHour(date = new Date()) {
  const { phase } = moonPhase(date);
  const nearFull = Math.abs(phase - 0.5) < 0.034;   // within about a day of the full moon
  return nearFull && date.getHours() < 3;
}

export function renderSky(ui = current) {
  const wrap = document.getElementById('skyline');
  if (!wrap) return;
  const phase = ui.lunar_theme === false ? 0.5 : null;
  const seed = 11 + [...(ui.theme || 'clocktower')].reduce((a, c) => a + c.charCodeAt(0), 0) % 5;
  wrap.innerHTML = skyline({ seed, phase, width: 1600, height: 700 });
  document.body.classList.toggle('blood-hour', ui.lunar_theme !== false && bloodHour());
}

// -- the ticking of clocks ---------------------------------------------------------------------------------
const tickers = new Set();
export function onTick(fn) { tickers.add(fn); return () => tickers.delete(fn); }
export function startClock() {
  const tick = () => {
    const now = new Date();
    document.querySelectorAll('.clocktower').forEach((svg) => setClock(svg, now));
    setSigilTime(document, now);
    tickers.forEach((fn) => { try { fn(now); } catch { /* ignore */ } });
  };
  tick();
  setInterval(tick, 1000);
  setInterval(() => document.body.classList.toggle('blood-hour', current.lunar_theme !== false && bloodHour()), 60000);
}

// -- particles ---------------------------------------------------------------------------------------------------
class Particles {
  constructor() {
    this.canvas = null;
    this.ctx = null;
    this.items = [];
    this.mode = 'motes';
    this.enabled = false;
    this.frame = 0;
    this.last = 0;
    this.loop = this.loop.bind(this);
    document.addEventListener('visibilitychange', () => this.kick());
    window.addEventListener('resize', () => this.resize());
  }

  attach(canvas) {
    this.canvas = canvas;
    this.ctx = canvas.getContext('2d');
    this.resize();
  }

  configure({ mode, enabled }) {
    const changed = mode !== this.mode;
    this.mode = mode;
    this.enabled = enabled;
    const style = getComputedStyle(document.body);
    const c1 = style.getPropertyValue('--particle').trim() || '236,222,178';
    this.colors = [c1, style.getPropertyValue('--particle-2').trim() || c1];
    if (changed || !this.items.length) this.seed();
    if (!enabled && this.ctx) this.ctx.clearRect(0, 0, this.canvas.width, this.canvas.height);
    this.kick();
  }

  resize() {
    if (!this.canvas) return;
    const ratio = Math.min(window.devicePixelRatio || 1, 1.5);
    this.w = window.innerWidth;
    this.h = window.innerHeight;
    this.canvas.width = Math.round(this.w * ratio);
    this.canvas.height = Math.round(this.h * ratio);
    this.ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    this.seed();
  }

  count() {
    const area = (this.w * this.h) / (1280 * 800);
    const base = { motes: 46, ash: 60, rain: 90, petals: 26, snow: 80, dust: 30 }[this.mode] || 40;
    return Math.round(Math.max(12, Math.min(base * 1.6, base * area)));
  }

  seed() {
    if (!this.w) return;
    this.items = Array.from({ length: this.count() }, () => this.spawn(true));
  }

  spawn(anywhere = false) {
    const w = this.w;
    const h = this.h;
    const r = Math.random;
    const p = { x: r() * w, y: anywhere ? r() * h : -20, life: r() * 1000, size: 1, vx: 0, vy: 0, a: 0.5, spin: r() * Math.PI * 2, vs: (r() - 0.5) * 0.02 };
    switch (this.mode) {
      case 'ash': Object.assign(p, { size: 0.8 + r() * 2.2, vx: (r() - 0.3) * 0.25, vy: 0.15 + r() * 0.45, a: 0.25 + r() * 0.6, ember: r() < 0.25 }); break;
      case 'rain': Object.assign(p, { size: 8 + r() * 14, vx: -0.6, vy: 6 + r() * 5, a: 0.06 + r() * 0.12 }); break;
      case 'petals': Object.assign(p, { size: 3 + r() * 4, vx: 0.2 + r() * 0.4, vy: 0.25 + r() * 0.45, a: 0.35 + r() * 0.4 }); break;
      case 'snow': Object.assign(p, { size: 0.8 + r() * 2.4, vx: (r() - 0.5) * 0.3, vy: 0.25 + r() * 0.7, a: 0.35 + r() * 0.5 }); break;
      case 'dust': Object.assign(p, { size: 0.6 + r() * 1.4, vx: (r() - 0.5) * 0.12, vy: (r() - 0.5) * 0.12, a: 0.08 + r() * 0.2 }); if (!anywhere) p.y = r() * h; break;
      default: Object.assign(p, { size: 0.6 + r() * 1.8, vx: (r() - 0.5) * 0.12, vy: -0.05 - r() * 0.22, a: 0.15 + r() * 0.55, warm: r() < 0.7 }); if (!anywhere) p.y = h + 10; break;
    }
    return p;
  }

  kick() {
    if (this.enabled && !document.hidden && !this.frame && this.ctx) this.frame = requestAnimationFrame(this.loop);
  }

  loop(now) {
    this.frame = 0;
    if (!this.enabled || document.hidden || !this.ctx) return;
    const dt = Math.min(3, (now - (this.last || now)) / 16.7);
    this.last = now;
    const { ctx, w, h } = this;
    ctx.clearRect(0, 0, w, h);
    const [c1, c2] = this.colors || ['236,222,178', '201,210,255'];
    for (let i = 0; i < this.items.length; i++) {
      const p = this.items[i];
      p.life += dt;
      const sway = Math.sin(p.life * 0.02 + i) * (this.mode === 'petals' ? 0.6 : this.mode === 'snow' ? 0.35 : 0.15);
      p.x += (p.vx + sway) * dt;
      p.y += p.vy * dt;
      p.spin += p.vs * dt;
      if (p.y > h + 30 || p.y < -40 || p.x < -40 || p.x > w + 40) { this.items[i] = this.spawn(false); continue; }
      const flicker = this.mode === 'motes' ? 0.6 + 0.4 * Math.sin(p.life * 0.05 + i) : 1;
      ctx.globalAlpha = Math.max(0, p.a * flicker);
      if (this.mode === 'rain') {
        ctx.strokeStyle = `rgb(${c1})`;
        ctx.lineWidth = 1;
        ctx.beginPath();
        ctx.moveTo(p.x, p.y);
        ctx.lineTo(p.x + p.vx * 2, p.y + p.size);
        ctx.stroke();
      } else if (this.mode === 'petals') {
        ctx.save();
        ctx.translate(p.x, p.y);
        ctx.rotate(p.spin);
        ctx.fillStyle = `rgb(${i % 3 ? c1 : c2})`;
        ctx.beginPath();
        ctx.ellipse(0, 0, p.size, p.size * 0.45, 0, 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();
      } else {
        const color = this.mode === 'ash' ? (p.ember ? c1 : c2) : this.mode === 'motes' ? (p.warm ? c1 : c2) : c1;
        ctx.fillStyle = `rgb(${color})`;
        if (p.size > 1.6 && (this.mode === 'motes' || p.ember)) {
          ctx.shadowColor = `rgb(${color})`;
          ctx.shadowBlur = 8;
        }
        ctx.beginPath();
        ctx.arc(p.x, p.y, p.size, 0, Math.PI * 2);
        ctx.fill();
        ctx.shadowBlur = 0;
      }
    }
    ctx.globalAlpha = 1;
    this.frame = requestAnimationFrame(this.loop);
  }
}
export const particles = new Particles();

// -- sound ------------------------------------------------------------------------------------------------------------
class Sound {
  constructor() {
    this.enabled = false;
    this.ctx = null;
    this.ambient = null;
    this.wantAmbience = false;
    const unlock = () => {
      if (this.ctx?.state === 'suspended') this.ctx.resume();
      if (this.wantAmbience && !this.ambient) this.ambience(true);
    };
    window.addEventListener('pointerdown', unlock, { passive: true });
    window.addEventListener('keydown', unlock);
  }

  context() {
    if (!this.ctx) {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return null;
      this.ctx = new AC();
    }
    if (this.ctx.state === 'suspended') this.ctx.resume().catch(() => {});
    return this.ctx;
  }

  /** A small tower bell: inharmonic partials with long decays. */
  chime(base = 523.25) {
    if (!this.enabled) return;
    const ctx = this.context();
    if (!ctx || ctx.state !== 'running') return;
    const now = ctx.currentTime;
    const master = ctx.createGain();
    master.gain.value = 0.12;
    master.connect(ctx.destination);
    [[1, 1, 2.6], [2.0, 0.55, 1.9], [2.76, 0.4, 1.4], [5.4, 0.22, 0.9], [8.93, 0.12, 0.6]].forEach(([ratio, level, decay]) => {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = 'sine';
      osc.frequency.value = base * ratio;
      gain.gain.setValueAtTime(0.0001, now);
      gain.gain.exponentialRampToValueAtTime(level, now + 0.008);
      gain.gain.exponentialRampToValueAtTime(0.0001, now + decay);
      osc.connect(gain).connect(master);
      osc.start(now);
      osc.stop(now + decay + 0.1);
    });
  }

  /** The scratch of a quill: a short burst of filtered noise. */
  quill() {
    if (!this.enabled) return;
    const ctx = this.context();
    if (!ctx || ctx.state !== 'running') return;
    const now = ctx.currentTime;
    const buffer = ctx.createBuffer(1, Math.round(ctx.sampleRate * 0.12), ctx.sampleRate);
    const data = buffer.getChannelData(0);
    for (let i = 0; i < data.length; i++) data[i] = (Math.random() * 2 - 1) * (1 - i / data.length) ** 2;
    const source = ctx.createBufferSource();
    source.buffer = buffer;
    const filter = ctx.createBiquadFilter();
    filter.type = 'bandpass';
    filter.frequency.value = 3200;
    filter.Q.value = 1.4;
    const gain = ctx.createGain();
    gain.gain.value = 0.08;
    source.connect(filter).connect(gain).connect(ctx.destination);
    source.start(now);
  }

  /** Night wind and a low organ drone, very quiet. */
  ambience(on) {
    this.wantAmbience = on;
    if (!on) {
      if (this.ambient) {
        const { gain, nodes } = this.ambient;
        const ctx = this.ctx;
        gain.gain.setTargetAtTime(0.0001, ctx.currentTime, 0.6);
        setTimeout(() => nodes.forEach((n) => { try { n.stop(); } catch { /* stopped */ } }), 2500);
        this.ambient = null;
      }
      return;
    }
    if (this.ambient) return;
    const ctx = this.context();
    if (!ctx || ctx.state !== 'running') return;   // waits for a user gesture
    const gain = ctx.createGain();
    gain.gain.value = 0.0001;
    gain.connect(ctx.destination);
    const nodes = [];
    const length = ctx.sampleRate * 4;
    const buffer = ctx.createBuffer(1, length, ctx.sampleRate);
    const data = buffer.getChannelData(0);
    let last = 0;
    for (let i = 0; i < length; i++) { last = (last + 0.02 * (Math.random() * 2 - 1)) / 1.02; data[i] = last * 3.5; }
    const noise = ctx.createBufferSource();
    noise.buffer = buffer;
    noise.loop = true;
    const wind = ctx.createBiquadFilter();
    wind.type = 'lowpass';
    wind.frequency.value = 420;
    const lfo = ctx.createOscillator();
    const lfoGain = ctx.createGain();
    lfo.frequency.value = 0.07;
    lfoGain.gain.value = 260;
    lfo.connect(lfoGain).connect(wind.frequency);
    noise.connect(wind).connect(gain);
    nodes.push(noise, lfo);
    [55, 82.41, 110.3].forEach((f, i) => {
      const osc = ctx.createOscillator();
      osc.type = i === 1 ? 'triangle' : 'sine';
      osc.frequency.value = f;
      osc.detune.value = (i - 1) * 4;
      const g = ctx.createGain();
      g.gain.value = 0.05 / (i + 1);
      osc.connect(g).connect(gain);
      nodes.push(osc);
    });
    nodes.forEach((n) => n.start());
    gain.gain.setTargetAtTime(0.18, ctx.currentTime, 2.5);
    this.ambient = { gain, nodes };
  }
}
export const sound = new Sound();
