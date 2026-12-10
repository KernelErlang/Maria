// Original SVG art for Maria: a sigil, a moonlit gothic skyline, a working clocktower, a cameo and ornaments.
// Everything is drawn here in code; colours come from CSS custom properties so every theme recolours it.

const SYNODIC = 29.530588853;
const NEW_MOON = Date.UTC(2000, 0, 6, 18, 14) / 86400000;   // a known new moon, in days

export function moonPhase(date = new Date()) {
  const days = date.getTime() / 86400000 - NEW_MOON;
  const phase = ((days / SYNODIC) % 1 + 1) % 1;
  const illumination = (1 - Math.cos(phase * 2 * Math.PI)) / 2;
  const names = ['New Moon', 'Waxing Crescent', 'First Quarter', 'Waxing Gibbous', 'Full Moon', 'Waning Gibbous',
    'Last Quarter', 'Waning Crescent'];
  const name = names[Math.round(phase * 8) % 8];
  return { phase, illumination, name, age: phase * SYNODIC };
}

export function moonShadowPath(cx, cy, r, phase) {
  const rx = Math.abs(Math.cos(phase * 2 * Math.PI)) * r;
  const waxing = phase < 0.5;
  const first = waxing ? 0 : 1;
  const second = waxing ? (phase < 0.25 ? 0 : 1) : (phase < 0.75 ? 0 : 1);
  return `M${cx},${cy - r} A${r},${r} 0 0 ${first} ${cx},${cy + r} A${rx.toFixed(2)},${r} 0 0 ${second} ${cx},${cy - r} Z`;
}

function rng(seed) {
  let s = seed >>> 0;
  return () => {
    s = (Math.imul(s, 1664525) + 1013904223) >>> 0;
    return s / 4294967296;
  };
}

let uid = 0;
const nextId = (p) => `${p}${++uid}`;

// -- the sigil: crescent, clock and blade ---------------------------------------------------
export function sigil(size = 40, { animated = false } = {}) {
  const id = nextId('sg');
  const ticks = Array.from({ length: 12 }, (_, i) => {
    const a = (i / 12) * Math.PI * 2;
    const r1 = i % 3 === 0 ? 21.5 : 23;
    return `<line x1="${(32 + Math.sin(a) * r1).toFixed(2)}" y1="${(32 - Math.cos(a) * r1).toFixed(2)}" `
      + `x2="${(32 + Math.sin(a) * 25).toFixed(2)}" y2="${(32 - Math.cos(a) * 25).toFixed(2)}"/>`;
  }).join('');
  return `<svg class="sigil${animated ? ' sigil-live' : ''}" width="${size}" height="${size}" viewBox="0 0 64 64" aria-hidden="true">
  <defs>
    <radialGradient id="${id}m" cx="40%" cy="38%" r="70%"><stop offset="0" stop-color="var(--moon-hi)"/><stop offset="1" stop-color="var(--moon)"/></radialGradient>
    <mask id="${id}c"><rect width="64" height="64" fill="#fff"/><circle cx="37.5" cy="28.5" r="13.2" fill="#000"/></mask>
  </defs>
  <circle cx="32" cy="32" r="30" fill="var(--sigil-bg)" stroke="var(--gold)" stroke-width="1.4"/>
  <circle cx="32" cy="32" r="26.4" fill="none" stroke="var(--gold)" stroke-width=".5" opacity=".7"/>
  <g stroke="var(--gold)" stroke-width="1.1" stroke-linecap="round">${ticks}</g>
  <path d="M32 5.5 L33.6 30 L32 58.5 L30.4 30 Z" fill="var(--blood)" opacity=".85"/>
  <circle cx="31" cy="33" r="15" fill="url(#${id}m)" mask="url(#${id}c)"/>
  <g class="sigil-hands" stroke="var(--gold-hi)" stroke-width="1.6" stroke-linecap="round">
    <line x1="32" y1="32" x2="32" y2="17.5" class="hand-m"/><line x1="32" y1="32" x2="41" y2="35" class="hand-h"/>
  </g>
  <circle cx="32" cy="32" r="2.3" fill="var(--blood-hi)" stroke="var(--gold)" stroke-width=".6"/>
</svg>`;
}

// -- the skyline -----------------------------------------------------------------------------
function buildings(rand, { width, base, minH, maxH, minW, maxW, spireChance, windows, windowChance }) {
  let x = -40;
  const points = [`M-60,${base + 400}`, `L-60,${base}`];
  const lit = [];
  while (x < width + 40) {
    const w = minW + rand() * (maxW - minW);
    const h = minH + rand() * (maxH - minH);
    const top = base - h;
    const kind = rand();
    points.push(`L${x.toFixed(1)},${top.toFixed(1)}`);
    if (kind < spireChance) {
      const roof = w * (1.1 + rand() * 1.6);
      const mid = x + w / 2;
      if (rand() < 0.6) {                         // corner pinnacles
        points.push(`L${(x + 3).toFixed(1)},${(top - 12 - rand() * 10).toFixed(1)}`, `L${(x + 6).toFixed(1)},${top.toFixed(1)}`);
      }
      points.push(`L${(mid - 1.2).toFixed(1)},${(top - roof).toFixed(1)}`,
        `L${mid.toFixed(1)},${(top - roof - 10 - rand() * 18).toFixed(1)}`,
        `L${(mid + 1.2).toFixed(1)},${(top - roof).toFixed(1)}`);
      if (rand() < 0.6) {
        points.push(`L${(x + w - 6).toFixed(1)},${top.toFixed(1)}`, `L${(x + w - 3).toFixed(1)},${(top - 12 - rand() * 10).toFixed(1)}`);
      }
    } else if (kind < spireChance + 0.25) {       // gabled roof with a chimney
      const roof = w * (0.35 + rand() * 0.3);
      points.push(`L${(x + w / 2).toFixed(1)},${(top - roof).toFixed(1)}`);
      if (rand() < 0.5) {
        const cx = x + w * 0.72;
        points.push(`L${cx.toFixed(1)},${(top - roof * 0.44).toFixed(1)}`, `L${cx.toFixed(1)},${(top - roof - 8).toFixed(1)}`,
          `L${(cx + 5).toFixed(1)},${(top - roof - 8).toFixed(1)}`, `L${(cx + 5).toFixed(1)},${(top - roof * 0.3).toFixed(1)}`);
      }
    } else {                                      // battlements
      const teeth = Math.max(2, Math.round(w / 9));
      const step = w / teeth;
      for (let i = 0; i < teeth; i++) {
        const tx = x + i * step;
        points.push(`L${tx.toFixed(1)},${(top - 6).toFixed(1)}`, `L${(tx + step / 2).toFixed(1)},${(top - 6).toFixed(1)}`,
          `L${(tx + step / 2).toFixed(1)},${top.toFixed(1)}`, `L${(tx + step).toFixed(1)},${top.toFixed(1)}`);
      }
    }
    points.push(`L${(x + w).toFixed(1)},${top.toFixed(1)}`);
    if (windows) {
      const rows = Math.floor((h - 20) / 26);
      const cols = Math.max(1, Math.floor(w / 18));
      for (let r = 0; r < rows; r++) {
        for (let c = 0; c < cols; c++) {
          if (rand() < windowChance) {
            const wx = x + (c + 0.5) * (w / cols) - 3;
            const wy = top + 16 + r * 26;
            lit.push(`M${wx.toFixed(1)},${(wy + 12).toFixed(1)}V${(wy + 3).toFixed(1)}Q${(wx + 3).toFixed(1)},${(wy - 2).toFixed(1)} ${(wx + 6).toFixed(1)},${(wy + 3).toFixed(1)}V${(wy + 12).toFixed(1)}Z`);
          }
        }
      }
    }
    x += w + (rand() < 0.3 ? rand() * 14 : 0);
    points.push(`L${x.toFixed(1)},${base.toFixed(1)}`);
  }
  points.push(`L${width + 60},${base}`, `L${width + 60},${base + 400}`, 'Z');
  return { outline: points.join(''), windows: lit.join('') };
}

function cathedral(cx, base) {
  // Twin spires, a nave roof and a rose window: the centrepiece of the middle layer.
  const p = [];
  const tower = (x, w, h, spire) => {
    p.push(`M${x},${base}V${base - h}L${x + 4},${base - h - 18}L${x + 8},${base - h}`,
      `L${x + w / 2 - 2},${base - h - spire}L${x + w / 2},${base - h - spire - 26}L${x + w / 2 + 2},${base - h - spire}`,
      `L${x + w - 8},${base - h}L${x + w - 4},${base - h - 18}L${x + w},${base - h}V${base}Z`);
  };
  tower(cx - 120, 62, 230, 150);
  tower(cx + 58, 62, 230, 150);
  p.push(`M${cx - 58},${base}V${base - 190}L${cx},${base - 260}L${cx + 58},${base - 190}V${base}Z`);
  p.push(`M${cx - 4},${base - 262}L${cx},${base - 300}L${cx + 4},${base - 262}Z`);
  return p.join('');
}

export function skyline({ seed = 7, width = 1600, height = 640, moon = true, stars = true, phase = null } = {}) {
  const rand = rng(seed);
  const id = nextId('sky');
  const far = buildings(rng(seed + 1), { width, base: height - 150, minH: 60, maxH: 190, minW: 26, maxW: 70, spireChance: 0.55, windows: false });
  const mid = buildings(rng(seed + 2), { width, base: height - 90, minH: 70, maxH: 210, minW: 40, maxW: 96, spireChance: 0.45, windows: true, windowChance: 0.05 });
  const near = buildings(rng(seed + 3), { width, base: height - 20, minH: 40, maxH: 130, minW: 60, maxW: 150, spireChance: 0.25, windows: true, windowChance: 0.08 });
  const mx = width * 0.73;
  const my = height * 0.27;
  const mr = Math.min(width, height) * 0.13;
  const info = moonPhase();
  const shadow = moonShadowPath(mx, my, mr, phase ?? info.phase);
  // Her moon's face: soft dark seas (blurred, irregular) and a few small crisp craters, all clipped to the disc.
  const seas = Array.from({ length: 7 }, () => {
    const a = rand() * Math.PI * 2;
    const d = Math.sqrt(rand()) * mr * 0.62;
    const rx = mr * (0.12 + rand() * 0.2);
    const ry = rx * (0.55 + rand() * 0.4);
    const x = (mx + Math.cos(a) * d).toFixed(1);
    const y = (my + Math.sin(a) * d).toFixed(1);
    return `<ellipse cx="${x}" cy="${y}" rx="${rx.toFixed(1)}" ry="${ry.toFixed(1)}" transform="rotate(${Math.round(rand() * 180)} ${x} ${y})"/>`;
  }).join('');
  const pits = Array.from({ length: 6 }, () => {
    const a = rand() * Math.PI * 2;
    const d = Math.sqrt(rand()) * mr * 0.8;
    return `<circle cx="${(mx + Math.cos(a) * d).toFixed(1)}" cy="${(my + Math.sin(a) * d).toFixed(1)}" r="${(mr * (0.025 + rand() * 0.04)).toFixed(1)}"/>`;
  }).join('');
  const starField = stars ? Array.from({ length: 110 }, (_, i) => {
    const sx = rand() * width;
    const sy = rand() * height * 0.55;
    const r = rand() < 0.08 ? 1.5 : 0.5 + rand() * 0.7;
    return `<circle class="${i % 9 === 0 ? 'twinkle' : ''}" style="animation-delay:${(rand() * 6).toFixed(2)}s" cx="${sx.toFixed(1)}" cy="${sy.toFixed(1)}" r="${r.toFixed(2)}"/>`;
  }).join('') : '';
  return `<svg class="skyline" viewBox="0 0 ${width} ${height}" preserveAspectRatio="xMidYMax slice" aria-hidden="true">
  <defs>
    <radialGradient id="${id}g" cx="50%" cy="50%" r="50%"><stop offset="0" stop-color="var(--moon-glow)" stop-opacity=".55"/><stop offset=".35" stop-color="var(--moon-glow)" stop-opacity=".16"/><stop offset="1" stop-color="var(--moon-glow)" stop-opacity="0"/></radialGradient>
    <radialGradient id="${id}m" cx="42%" cy="40%" r="62%"><stop offset="0" stop-color="var(--moon-hi)"/><stop offset=".7" stop-color="var(--moon)"/><stop offset="1" stop-color="var(--moon-edge)"/></radialGradient>
    <linearGradient id="${id}f" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="var(--fog)" stop-opacity="0"/><stop offset=".6" stop-color="var(--fog)" stop-opacity=".5"/><stop offset="1" stop-color="var(--fog)" stop-opacity=".85"/></linearGradient>
    <filter id="${id}b" x="-20%" y="-50%" width="140%" height="200%"><feGaussianBlur stdDeviation="18"/></filter>
    <clipPath id="${id}c"><circle cx="${mx}" cy="${my}" r="${mr}"/></clipPath>
    <filter id="${id}s" x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur stdDeviation="${(mr * 0.07).toFixed(1)}"/></filter>
    <filter id="${id}w" x="-100%" y="-100%" width="300%" height="300%"><feGaussianBlur stdDeviation="2.4" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
  </defs>
  <g class="stars" fill="var(--star)">${starField}</g>
  ${moon ? `<g class="moon" data-phase="${info.name}">
    <circle cx="${mx}" cy="${my}" r="${mr * 3.2}" fill="url(#${id}g)"/>
    <circle cx="${mx}" cy="${my}" r="${mr}" fill="url(#${id}m)"/>
    <g clip-path="url(#${id}c)">
      <g fill="var(--moon-crater)" opacity=".3" filter="url(#${id}s)">${seas}</g>
      <g fill="var(--moon-crater)" opacity=".3" stroke="var(--moon-hi)" stroke-opacity=".55" stroke-width="1">${pits}</g>
    </g>
    <path d="${shadow}" fill="var(--moon-shadow)" opacity=".9"/>
  </g>` : ''}
  <path d="${far.outline}" fill="var(--far)"/>
  <ellipse class="fog fog-a" cx="${width * 0.3}" cy="${height - 140}" rx="${width * 0.45}" ry="46" fill="var(--fog)" opacity=".35" filter="url(#${id}b)"/>
  <path d="${cathedral(width * 0.42, height - 90)}" fill="var(--mid)"/>
  <path d="${mid.outline}" fill="var(--mid)"/>
  <g class="rose" opacity=".3" transform="translate(${width * 0.42} ${height - 90 - 168})"><circle r="17" fill="var(--window)" opacity=".5" filter="url(#${id}w)"/>
    <g stroke="var(--mid)" stroke-width="2">${Array.from({ length: 8 }, (_, i) => `<line x1="0" y1="0" x2="${(Math.cos(i * Math.PI / 4) * 17).toFixed(1)}" y2="${(Math.sin(i * Math.PI / 4) * 17).toFixed(1)}"/>`).join('')}<circle r="6" fill="none"/></g></g>
  <path d="${mid.windows}" fill="var(--window)" opacity=".75" filter="url(#${id}w)"/>
  <ellipse class="fog fog-b" cx="${width * 0.7}" cy="${height - 70}" rx="${width * 0.5}" ry="40" fill="var(--fog)" opacity=".3" filter="url(#${id}b)"/>
  <path d="${near.outline}" fill="var(--near)"/>
  <path d="${near.windows}" fill="var(--window)" opacity=".85" filter="url(#${id}w)"/>
  <rect x="0" y="${height - 120}" width="${width}" height="120" fill="url(#${id}f)"/>
</svg>`;
}

// -- the clocktower: its clock keeps real time --------------------------------------------------
export function clocktower() {
  const id = nextId('ct');
  const numerals = ['XII', 'I', 'II', 'III', 'IV', 'V', 'VI', 'VII', 'VIII', 'IX', 'X', 'XI'];
  const cx = 180, cy = 196, r = 56;
  const labels = numerals.map((n, i) => {
    const a = (i / 12) * Math.PI * 2;
    const x = (cx + Math.sin(a) * (r - 14)).toFixed(1);
    const y = (cy - Math.cos(a) * (r - 14)).toFixed(1);
    return `<text x="${x}" y="${y}" transform="rotate(${i * 30} ${x} ${y})">${n}</text>`;
  }).join('');
  const ticks = Array.from({ length: 60 }, (_, i) => {
    const a = (i / 60) * Math.PI * 2;
    const inner = i % 5 === 0 ? r - 6 : r - 3;
    return `<line x1="${(cx + Math.sin(a) * inner).toFixed(2)}" y1="${(cy - Math.cos(a) * inner).toFixed(2)}" x2="${(cx + Math.sin(a) * (r - 1)).toFixed(2)}" y2="${(cy - Math.cos(a) * (r - 1)).toFixed(2)}" stroke-width="${i % 5 === 0 ? 1.6 : 0.7}"/>`;
  }).join('');
  const lancet = (x, y, w, h) => `M${x},${y + h}V${y + w * 0.6}Q${x},${y} ${x + w / 2},${y - w * 0.2}Q${x + w},${y} ${x + w},${y + w * 0.6}V${y + h}Z`;
  return `<svg class="clocktower" viewBox="0 0 360 560" aria-label="A clocktower under the moon, showing the time">
  <defs>
    <radialGradient id="${id}f" cx="45%" cy="40%" r="70%"><stop offset="0" stop-color="var(--clock-hi)"/><stop offset="1" stop-color="var(--clock-face)"/></radialGradient>
    <radialGradient id="${id}g" cx="50%" cy="50%" r="50%"><stop offset="0" stop-color="var(--moon-glow)" stop-opacity=".5"/><stop offset="1" stop-color="var(--moon-glow)" stop-opacity="0"/></radialGradient>
    <linearGradient id="${id}t" x1="0" x2="1"><stop offset="0" stop-color="var(--tower-lit)"/><stop offset=".55" stop-color="var(--tower)"/><stop offset="1" stop-color="var(--tower-dark)"/></linearGradient>
    <filter id="${id}w" x="-100%" y="-100%" width="300%" height="300%"><feGaussianBlur stdDeviation="3" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>
  </defs>
  <circle cx="180" cy="196" r="170" fill="url(#${id}g)"/>
  <g fill="url(#${id}t)">
    <path d="M86,560 L96,330 L118,318 L118,262 L104,262 L104,124 L256,124 L256,262 L242,262 L242,318 L264,330 L274,560 Z"/>
    <path d="M96,124 L180,6 L264,124 Z"/>
    <path d="M96,124 L100,96 L104,124 Z M256,124 L260,96 L264,124 Z"/>
    <path d="M70,560 L84,410 L96,404 L92,560 Z M290,560 L276,410 L264,404 L268,560 Z"/>
    <path d="M178,8 L180,-14 L182,8 Z"/>
  </g>
  <g stroke="var(--tower-line)" stroke-width="1" fill="none" opacity=".55">
    <path d="M104,124 H256 M118,262 H242 M96,330 H264"/>
    <path d="M140,124 L180,40 L220,124"/>
  </g>
  <g class="tower-windows" fill="var(--window)" filter="url(#${id}w)">
    <path d="${lancet(130, 286, 14, 30)}" opacity=".7"/><path d="${lancet(216, 286, 14, 30)}" opacity=".45"/>
    <path d="${lancet(150, 360, 18, 52)}" opacity=".85"/><path d="${lancet(192, 360, 18, 52)}" opacity=".6"/>
    <path d="${lancet(170, 448, 20, 64)}" opacity=".9"/>
    <path d="${lancet(174, 72, 12, 26)}" opacity=".5"/>
  </g>
  <circle cx="${cx}" cy="${cy}" r="${r + 9}" fill="var(--tower-dark)" stroke="var(--gold)" stroke-width="2"/>
  <circle cx="${cx}" cy="${cy}" r="${r}" fill="url(#${id}f)" stroke="var(--gold-dim)" stroke-width="1"/>
  <g stroke="var(--clock-ink)">${ticks}</g>
  <g class="numerals" fill="var(--clock-ink)" font-family="Cinzel, 'Times New Roman', serif" font-size="8.6" font-weight="600" text-anchor="middle" dominant-baseline="central">${labels}</g>
  <g class="clock-hands" stroke-linecap="round">
    <line class="hand-hour" x1="${cx}" y1="${cy + 6}" x2="${cx}" y2="${cy - 26}" stroke="var(--clock-ink)" stroke-width="4"/>
    <line class="hand-minute" x1="${cx}" y1="${cy + 8}" x2="${cx}" y2="${cy - 42}" stroke="var(--clock-ink)" stroke-width="2.6"/>
    <line class="hand-second" x1="${cx}" y1="${cy + 12}" x2="${cx}" y2="${cy - 46}" stroke="var(--blood-hi)" stroke-width="1.2"/>
    <circle cx="${cx}" cy="${cy}" r="4" fill="var(--blood-hi)" stroke="var(--gold)" stroke-width="1"/>
  </g>
</svg>`;
}

export function setClock(root, date = new Date()) {
  if (!root) return;
  const s = date.getSeconds();
  const m = date.getMinutes() + s / 60;
  const h = (date.getHours() % 12) + m / 60;
  const turn = (selector, deg) => {
    const hand = root.querySelector(selector);
    if (hand) hand.setAttribute('transform', `rotate(${deg.toFixed(2)} 180 196)`);
  };
  turn('.hand-hour', h * 30);
  turn('.hand-minute', m * 6);
  turn('.hand-second', s * 6);
}

export function setSigilTime(root, date = new Date()) {
  root?.querySelectorAll('.sigil-live').forEach((svg) => {
    const m = date.getMinutes() + date.getSeconds() / 60;
    const h = (date.getHours() % 12) + m / 60;
    svg.querySelector('.hand-m')?.setAttribute('transform', `rotate(${(m * 6).toFixed(1)} 32 32)`);
    svg.querySelector('.hand-h')?.setAttribute('transform', `rotate(${(h * 30 - 108.4).toFixed(1)} 32 32)`);
  });
}

// -- a cameo: a huntress in profile (an original silhouette) ----------------------------------------
export function cameo(size = 180) {
  const id = nextId('cm');
  return `<svg class="cameo" width="${size}" height="${size * 1.2}" viewBox="0 0 200 240" aria-hidden="true">
  <defs>
    <radialGradient id="${id}b" cx="50%" cy="40%" r="65%"><stop offset="0" stop-color="var(--cameo-hi)"/><stop offset="1" stop-color="var(--cameo-bg)"/></radialGradient>
    <clipPath id="${id}c"><ellipse cx="100" cy="120" rx="78" ry="98"/></clipPath>
  </defs>
  <ellipse cx="100" cy="120" rx="88" ry="108" fill="none" stroke="var(--gold)" stroke-width="2"/>
  <ellipse cx="100" cy="120" rx="83" ry="103" fill="none" stroke="var(--gold-dim)" stroke-width="1" stroke-dasharray="2 4"/>
  <ellipse cx="100" cy="120" rx="78" ry="98" fill="url(#${id}b)"/>
  <g clip-path="url(#${id}c)" fill="var(--cameo-ink)">
    <path d="M118,48 C132,26 162,18 186,30 C190,32 191,36 188,38 C170,32 150,36 136,52 Z"/>
    <path d="M126,46 C142,34 162,34 178,44 C160,42 146,46 134,54 Z" opacity=".75"/>
    <path d="M68,84 C68,60 84,46 106,46 C126,46 138,58 140,74 L139,84 Z"/>
    <path d="M38,90 C56,80 88,79 110,77 C132,75 152,64 166,52 C165,66 152,80 134,86 C110,94 70,96 44,95 C40,95 37,93 38,90 Z"/>
    <path d="M77,95 C74,100 73,104 74,108 L67.5,119 C67,120.5 68,121.5 69.5,121.6 L73,122 C72.4,124.6 74,126 72.5,128.6 C73.6,130.6 74,132.6 76.5,136 C80,141 86,144.5 92,145.5 L94,160 L82,166 C70,172 54,184 46,198 C40,210 36,226 34,242 L170,242 C168,222 160,204 146,192 C136,184 126,178 120,172 L114,156 C120,150 126,142 128,132 C138,140 144,152 142,168 C150,150 146,132 134,120 C134,110 132,100 129,92 Z"/>
    <path d="M93,160 L100,176 L108,160 L104,153 L97,153 Z" fill="var(--cameo-hi)" opacity=".35"/>
  </g>
  <path d="M100,224 l4,8 -4,8 -4,-8 z" fill="var(--blood)"/>
</svg>`;
}

// -- ornaments ----------------------------------------------------------------------------------------
export function divider(cls = '') {
  return `<svg class="divider ${cls}" viewBox="0 0 240 18" preserveAspectRatio="none" aria-hidden="true">
  <g fill="none" stroke="var(--gold)" stroke-width="1" stroke-linecap="round">
    <path d="M0 9 H92" opacity=".55"/><path d="M148 9 H240" opacity=".55"/>
    <path d="M92 9 c4 0 6 -5 10 -5 c3 0 4 3 2 4.5"/><path d="M148 9 c-4 0 -6 5 -10 5 c-3 0 -4 -3 -2 -4.5"/>
  </g>
  <path d="M120 2.5 l4.5 6.5 -4.5 6.5 -4.5 -6.5 z" fill="var(--blood)" stroke="var(--gold)" stroke-width=".8"/>
  <circle cx="108" cy="9" r="1.4" fill="var(--gold)"/><circle cx="132" cy="9" r="1.4" fill="var(--gold)"/>
</svg>`;
}

export function corner(cls = '') {
  return `<svg class="corner ${cls}" viewBox="0 0 48 48" aria-hidden="true"><g fill="none" stroke="var(--gold)" stroke-width="1.1" stroke-linecap="round">
  <path d="M2 46 V10 Q2 2 10 2 H46"/><path d="M7 41 V14 Q7 7 14 7 H41" opacity=".5"/>
  <path d="M14 7 c0 6 -3 9 -7 9"/><path d="M10 2 c6 6 8 12 4 18 c-2 3 -6 3 -7 0"/></g>
  <circle cx="7" cy="7" r="2" fill="var(--blood)"/></svg>`;
}

export function candle() {
  return `<span class="candle" aria-hidden="true"><span class="flame"></span><span class="wax"></span></span>`;
}
