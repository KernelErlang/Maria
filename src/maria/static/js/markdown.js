// A small, safe Markdown renderer for streamed answers. Every character of input is escaped;
// only the markup produced here reaches the page. Unclosed code fences render as code while streaming.

import { icon } from './icons.js';

const ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
export const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ESC[c]);

const LIST_RE = /^(\s*)([-*+]|\d{1,9}[.)])\s+(.*)$/;
const FENCE_RE = /^\s{0,3}(`{3,}|~{3,})\s*([^\s`]*)?[^`]*$/;
const HR_RE = /^\s{0,3}([-*_])(\s*\1){2,}\s*$/;
const HEADING_RE = /^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$/;
const TABLE_SEP_RE = /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/;

export function safeUrl(raw) {
  const url = String(raw || '').trim().replace(/&amp;/g, '&');
  if (/^(https?:|mailto:)/i.test(url)) return url;
  if (/^(\/api\/attachments\/|#)/.test(url)) return url;
  return null;
}

// -- inline ------------------------------------------------------------------------------------------
function inline(text) {
  const slots = [];
  const keep = (html) => `\u0000${slots.push(html) - 1}\u0000`;
  let s = String(text);
  // code spans first: nothing inside them is formatted
  s = s.replace(/(`+)([\s\S]*?[^`])\1(?!`)/g, (_, ticks, code) => keep(`<code>${esc(code.replace(/^ (.*) $/, '$1'))}</code>`));
  s = s.replace(/\\([\\`*_{}\[\]()#+\-.!|~>])/g, (_, c) => keep(esc(c)));
  s = esc(s);
  // images become links: the page only loads images from Maria herself
  s = s.replace(/!\[([^\]]*)\]\(\s*([^)\s]+)(?:\s+&quot;[^&]*&quot;)?\s*\)/g, (m, alt, src) => {
    const url = safeUrl(src);
    if (!url) return m;
    if (url.startsWith('/api/attachments/')) return keep(`<img src="${esc(url)}" alt="${alt}" loading="lazy">`);
    return keep(`<a href="${esc(url)}" target="_blank" rel="noopener noreferrer">${icon('external')} ${alt || 'image'}</a>`);
  });
  s = s.replace(/\[([^\]]+)\]\(\s*([^)\s]+)(?:\s+&quot;([^&]*)&quot;)?\s*\)/g, (m, label, href, title) => {
    const url = safeUrl(href);
    if (!url) return m;
    const external = !url.startsWith('#');
    return keep(`<a href="${esc(url)}"${title ? ` title="${title}"` : ''}${external ? ' target="_blank" rel="noopener noreferrer"' : ''}>${emphasis(label)}</a>`);
  });
  s = s.replace(/&lt;((?:https?|mailto):[^\s&]+)&gt;/g, (_, url) => keep(`<a href="${url}" target="_blank" rel="noopener noreferrer">${url}</a>`));
  s = s.replace(/(^|[\s(（\[])((?:https?:\/\/)[^\s<]+[^\s<.,;:!?)\]'"’”])/g,
    (_, lead, url) => lead + keep(`<a href="${url}" target="_blank" rel="noopener noreferrer">${url}</a>`));
  s = emphasis(s);
  return s.replace(/\u0000(\d+)\u0000/g, (_, i) => slots[+i]).replace(/\u0000(\d+)\u0000/g, (_, i) => slots[+i]);
}

function emphasis(s) {
  return s
    .replace(/\*\*\*(?=\S)([\s\S]*?\S)\*\*\*/g, '<strong><em>$1</em></strong>')
    .replace(/\*\*(?=\S)([\s\S]*?\S)\*\*/g, '<strong>$1</strong>')
    .replace(/(^|[^\w])__(?=\S)([\s\S]*?\S)__(?!\w)/g, '$1<strong>$2</strong>')
    .replace(/(^|[^*\w])\*(?=[^\s*])([\s\S]*?[^\s*])\*(?!\*)/g, '$1<em>$2</em>')
    .replace(/(^|[^\w])_(?=[^\s_])([\s\S]*?[^\s_])_(?!\w)/g, '$1<em>$2</em>')
    .replace(/~~(?=\S)([\s\S]*?\S)~~/g, '<del>$1</del>')
    .replace(/==(?=\S)([^=]*?\S)==/g, '<mark>$1</mark>');
}

// -- blocks -------------------------------------------------------------------------------------------
const indentOf = (line) => line.match(/^\s*/)[0].replace(/\t/g, '    ').length;
const blank = (line) => /^\s*$/.test(line);

function startsBlock(line) {
  return FENCE_RE.test(line) || HEADING_RE.test(line) || HR_RE.test(line) || /^\s{0,3}>/.test(line) || LIST_RE.test(line);
}

function blocks(lines, ctx) {
  const out = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (blank(line)) { i++; continue; }
    let m = FENCE_RE.exec(line);
    if (m) {
      const fence = m[1];
      const lang = (m[2] || '').toLowerCase();
      const body = [];
      let closed = false;
      const pad = indentOf(line);
      i++;
      while (i < lines.length) {
        if (new RegExp(`^\\s{0,3}${fence[0] === '`' ? '`' : '~'}{${fence.length},}\\s*$`).test(lines[i])) { closed = true; i++; break; }
        body.push(pad ? lines[i].replace(new RegExp(`^\\s{0,${pad}}`), '') : lines[i]);
        i++;
      }
      out.push(codeBlock(body.join('\n'), lang, !closed && ctx.streaming));
      continue;
    }
    if ((m = HEADING_RE.exec(line))) {
      const level = m[1].length;
      const text = m[2];
      const id = 'h-' + text.toLowerCase().replace(/[^\w]+/g, '-').replace(/^-|-$/g, '').slice(0, 60);
      out.push(`<h${level} id="${esc(id)}">${inline(text)}</h${level}>`);
      i++;
      continue;
    }
    if (HR_RE.test(line)) { out.push('<hr>'); i++; continue; }
    if (/^\s{0,3}>/.test(line)) {
      const inner = [];
      while (i < lines.length && !blank(lines[i]) && (/^\s{0,3}>/.test(lines[i]) || (inner.length && !startsBlock(lines[i])))) {
        inner.push(lines[i].replace(/^\s{0,3}> ?/, ''));
        i++;
      }
      out.push(`<blockquote>${blocks(inner, ctx)}</blockquote>`);
      continue;
    }
    if (line.includes('|') && i + 1 < lines.length && TABLE_SEP_RE.test(lines[i + 1])) {
      const [html, next] = table(lines, i);
      out.push(html);
      i = next;
      continue;
    }
    if (LIST_RE.test(line)) {
      const [html, next] = list(lines, i, ctx);
      out.push(html);
      i = next;
      continue;
    }
    const para = [];
    while (i < lines.length && !blank(lines[i]) && !(para.length && startsBlock(lines[i]))
      && !(lines[i].includes('|') && i + 1 < lines.length && TABLE_SEP_RE.test(lines[i + 1]))) {
      para.push(lines[i].trim());
      i++;
    }
    if (!para.length) { para.push(line.trim()); i++; }
    out.push(`<p>${para.map(inline).join('<br>')}</p>`);
  }
  return out.join('');
}

function list(lines, start, ctx) {
  const first = LIST_RE.exec(lines[start]);
  const base = indentOf(lines[start]);
  const ordered = /\d/.test(first[2]);
  const startAt = ordered ? parseInt(first[2], 10) : 1;
  const items = [];
  let i = start;
  let loose = false;
  while (i < lines.length) {
    const m = LIST_RE.exec(lines[i]);
    if (!m || indentOf(lines[i]) !== base && !(indentOf(lines[i]) < base + 2 && indentOf(lines[i]) >= base) || /\d/.test(m[2]) !== ordered) break;
    const contentIndent = m[1].length + m[2].length + 1;
    const body = [m[3]];
    i++;
    while (i < lines.length) {
      const line = lines[i];
      if (blank(line)) {
        let j = i + 1;
        while (j < lines.length && blank(lines[j])) j++;
        if (j < lines.length && indentOf(lines[j]) > base) { body.push(''); i++; loose = loose || !LIST_RE.test(lines[j]); continue; }
        if (j < lines.length && LIST_RE.test(lines[j]) && indentOf(lines[j]) === base) loose = true;
        break;
      }
      const ind = indentOf(line);
      if (ind > base) { body.push(line.replace(/\t/g, '    ').slice(Math.min(ind, contentIndent))); i++; continue; }
      if (LIST_RE.test(line) || startsBlock(line)) break;
      body.push(line.trim());
      i++;
    }
    items.push(body);
  }
  const html = items.map((body) => {
    let task = '';
    const t = /^\[([ xX])\]\s+/.exec(body[0]);
    if (t) {
      task = `<input type="checkbox" disabled${t[1] !== ' ' ? ' checked' : ''}>`;
      body = [body[0].slice(t[0].length), ...body.slice(1)];
    }
    let inner = blocks(body, ctx);
    if (!loose) inner = inner.replace(/^<p>([\s\S]*?)<\/p>/, '$1');
    return `<li${task ? ' class="task"' : ''}>${task}${inner}</li>`;
  }).join('');
  const tag = ordered ? 'ol' : 'ul';
  return [`<${tag}${ordered && startAt !== 1 ? ` start="${startAt}"` : ''}>${html}</${tag}>`, i];
}

function splitRow(line) {
  let s = line.trim();
  if (s.startsWith('|')) s = s.slice(1);
  if (s.endsWith('|') && !s.endsWith('\\|')) s = s.slice(0, -1);
  const cells = [];
  let cur = '';
  let code = false;
  for (let k = 0; k < s.length; k++) {
    const c = s[k];
    if (c === '`') code = !code;
    if (c === '\\' && s[k + 1] === '|') { cur += '|'; k++; continue; }
    if (c === '|' && !code) { cells.push(cur.trim()); cur = ''; continue; }
    cur += c;
  }
  cells.push(cur.trim());
  return cells;
}

function table(lines, start) {
  const head = splitRow(lines[start]);
  const aligns = splitRow(lines[start + 1]).map((c) => (c.startsWith(':') && c.endsWith(':') ? 'center' : c.endsWith(':') ? 'right' : c.startsWith(':') ? 'left' : ''));
  let i = start + 2;
  const rows = [];
  while (i < lines.length && !blank(lines[i]) && lines[i].includes('|')) rows.push(splitRow(lines[i++]));
  const cell = (tag, text, k) => `<${tag}${aligns[k] ? ` style="text-align:${aligns[k]}"` : ''}>${inline(text ?? '')}</${tag}>`;
  const html = `<div class="table-wrap"><table><thead><tr>${head.map((c, k) => cell('th', c, k)).join('')}</tr></thead>`
    + `<tbody>${rows.map((r) => `<tr>${head.map((_, k) => cell('td', r[k], k)).join('')}</tr>`).join('')}</tbody></table></div>`;
  return [html, i];
}

function codeBlock(code, lang, open) {
  const label = LANG_NAMES[lang] || lang || 'text';
  return `<div class="codeblock${open ? ' open' : ''}" data-lang="${esc(lang)}"><div class="code-head"><span>${esc(label)}</span><span class="spacer"></span>`
    + `<button type="button" data-act="wrap-code" title="Wrap long lines">${icon('wrap')}<span>Wrap</span></button>`
    + `<button type="button" data-act="copy-code" title="Copy code">${icon('copy')}<span>Copy</span></button></div>`
    + `<pre><code>${highlight(code, lang)}</code></pre></div>`;
}

export function renderMarkdown(source, { streaming = false } = {}) {
  const text = String(source ?? '').replace(/\r\n?/g, '\n');
  if (!text.trim()) return '';
  return blocks(text.split('\n'), { streaming });
}

// -- syntax highlighting ------------------------------------------------------------------------------------
const LANG_NAMES = { js: 'JavaScript', javascript: 'JavaScript', ts: 'TypeScript', typescript: 'TypeScript', py: 'Python', python: 'Python',
  sh: 'Shell', bash: 'Bash', zsh: 'Zsh', shell: 'Shell', console: 'Console', json: 'JSON', html: 'HTML', xml: 'XML', css: 'CSS', sql: 'SQL',
  rust: 'Rust', rs: 'Rust', go: 'Go', java: 'Java', c: 'C', cpp: 'C++', 'c++': 'C++', cs: 'C#', csharp: 'C#', rb: 'Ruby', ruby: 'Ruby',
  php: 'PHP', kotlin: 'Kotlin', swift: 'Swift', yaml: 'YAML', yml: 'YAML', toml: 'TOML', ini: 'INI', md: 'Markdown', markdown: 'Markdown',
  diff: 'Diff', patch: 'Diff', dockerfile: 'Dockerfile', lua: 'Lua', jsx: 'JSX', tsx: 'TSX', ps1: 'PowerShell', powershell: 'PowerShell' };

const words = (s) => new Set(s.split(/\s+/));
const KW = {
  c: words('if else for while do switch case default break continue return goto struct union enum typedef sizeof static const volatile extern '
    + 'class public private protected new delete this virtual override template typename namespace using try catch throw final abstract interface '
    + 'implements extends package import fn let mut impl trait pub use mod crate self Self match where async await move ref dyn loop as in '
    + 'func go defer chan select type var range map interface fallthrough val fun when object companion data sealed is init guard '
    + 'internal open lazy weak unowned foreach yield readonly sealed partial operator inline noexcept constexpr auto'),
  js: words('break case catch class const continue debugger default delete do else export extends finally for function if import in instanceof '
    + 'let new return super switch this throw try typeof var void while with yield async await of static get set from as interface type enum '
    + 'implements private public protected readonly declare namespace abstract satisfies keyof infer'),
  py: words('and as assert async await break class continue def del elif else except finally for from global if import in is lambda nonlocal '
    + 'not or pass raise return try while with yield match case print'),
  sh: words('if then else elif fi for while until do done case esac in function return export local readonly declare cd echo exit set unset '
    + 'source alias sudo printf read shift trap eval exec test cat grep sed awk curl git npm pip python uv'),
  sql: words('select from where and or not insert into values update set delete create table index view drop alter add column primary key '
    + 'foreign references join left right inner outer full on as group by order having limit offset union all distinct case when then else '
    + 'end is null like in between exists with returning default unique check begin commit rollback transaction asc desc count sum avg min max'),
  ruby: words('def end class module if elsif else unless while until for in do return yield begin rescue ensure raise then case when self nil '
    + 'true false and or not require include extend attr_accessor puts lambda proc'),
};
const LIT = words('true false null undefined None True False nil NaN Infinity NULL TRUE FALSE');

const FAMILY = { js: 'js', javascript: 'js', jsx: 'js', ts: 'js', typescript: 'js', tsx: 'js', mjs: 'js', cjs: 'js',
  py: 'py', python: 'py', sh: 'sh', bash: 'sh', zsh: 'sh', shell: 'sh', console: 'sh', ps1: 'sh', powershell: 'sh', dockerfile: 'sh',
  sql: 'sql', rb: 'ruby', ruby: 'ruby', yaml: 'yaml', yml: 'yaml', toml: 'yaml', ini: 'yaml',
  json: 'json', jsonc: 'json', html: 'html', xml: 'html', svg: 'html', vue: 'html', css: 'css', scss: 'css', less: 'css',
  diff: 'diff', patch: 'diff' };

function wrap(cls, text) { return `<span class="tk-${cls}">${esc(text)}</span>`; }

export function highlight(code, lang) {
  if (code.length > 80000) return esc(code);
  const family = FAMILY[lang] || (lang ? 'c' : 'plain');
  if (family === 'plain') return esc(code);
  if (family === 'diff') {
    return code.split('\n').map((l) => (l.startsWith('+') ? wrap('add', l) : l.startsWith('-') ? wrap('del', l)
      : l.startsWith('@@') ? wrap('head', l) : esc(l))).join('\n');
  }
  if (family === 'html') {
    return code.replace(/(<!--[\s\S]*?(?:-->|$))|(<\/?[\w:-]+)|([\w:-]+)(=)("[^"]*"?|'[^']*'?)|(\/?>)|([^]?)/g,
      (m, com, tag, attr, eq, val, close, text) => {
        if (com) return wrap('com', com);
        if (tag) return wrap('tag', tag);
        if (attr) return wrap('attr', attr) + esc(eq) + wrap('str', val);
        if (close) return wrap('tag', close);
        return esc(m);
      });
  }
  if (family === 'css') {
    return code.replace(/(\/\*[\s\S]*?(?:\*\/|$))|("(?:\\.|[^"\\])*"?|'(?:\\.|[^'\\])*'?)|(@[\w-]+)|(#[\da-fA-F]{3,8}\b|-?\d*\.?\d+(?:px|em|rem|%|vh|vw|s|ms|deg|fr)?)|([\w-]+)(?=\s*:)|([^]?)/g,
      (m, com, str, at, num, prop) => (com ? wrap('com', com) : str ? wrap('str', str) : at ? wrap('kw', at) : num ? wrap('num', num)
        : prop ? wrap('attr', prop) : esc(m)));
  }
  if (family === 'json') {
    return code.replace(/("(?:\\.|[^"\\])*"?)(\s*:)?|(-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)|\b(true|false|null)\b|(\/\/[^\n]*)|([^]?)/g,
      (m, str, colon, num, lit, com) => (str ? (colon ? wrap('attr', str) + esc(colon) : wrap('str', str)) : num ? wrap('num', num)
        : lit ? wrap('lit', lit) : com ? wrap('com', com) : esc(m)));
  }
  if (family === 'yaml') {
    return code.split('\n').map((line) => {
      const c = /^(\s*)(#.*)$/.exec(line);
      if (c) return esc(c[1]) + wrap('com', c[2]);
      const k = /^(\s*-?\s*)([\w."'\[\]-]+)(\s*[:=])(.*)$/.exec(line);
      if (k) return esc(k[1]) + wrap('attr', k[2]) + esc(k[3]) + valueTokens(k[4]);
      return valueTokens(line);
    }).join('\n');
  }
  const comment = family === 'py' || family === 'sh' || family === 'ruby' ? '#[^\\n]*' : family === 'sql' ? '--[^\\n]*' : '\\/\\/[^\\n]*|\\/\\*[\\s\\S]*?(?:\\*\\/|$)';
  const strings = family === 'py' ? `"""[\\s\\S]*?(?:"""|$)|'''[\\s\\S]*?(?:'''|$)|[rbfu]{0,2}"(?:\\\\.|[^"\\\\\\n])*"?|[rbfu]{0,2}'(?:\\\\.|[^'\\\\\\n])*'?`
    : `"(?:\\\\.|[^"\\\\\\n])*"?|'(?:\\\\.|[^'\\\\\\n])*'?${family === 'js' || family === 'c' || family === 'sh' ? '|`(?:\\\\.|[^`\\\\])*`?' : ''}`;
  const re = new RegExp(`(${comment})|(${strings})|(\\b(?:0[xX][\\da-fA-F_]+|\\d[\\d_]*(?:\\.\\d+)?(?:[eE][+-]?\\d+)?)[a-zA-Z]*\\b)|`
    + `(${family === 'sh' ? '\\$\\{?[\\w@#?$!*-]+\\}?|' : ''}[A-Za-z_$@][\\w$]*)(\\s*\\()?|([^]?)`, 'g');
  const kws = KW[family] || KW.c;
  return code.replace(re, (m, com, str, num, word, call) => {
    if (com) return wrap('com', com);
    if (str) return wrap('str', str);
    if (num) return wrap('num', num);
    if (word) {
      const lower = family === 'sql' ? word.toLowerCase() : word;
      const tail = call ? esc(call) : '';
      if (kws.has(lower)) return wrap('kw', word) + tail;
      if (LIT.has(word)) return wrap('lit', word) + tail;
      if (word.startsWith('$')) return wrap('attr', word) + tail;
      if (call) return wrap('fn', word) + tail;
      if (/^[A-Z][a-z]\w*$/.test(word) && family !== 'sql') return wrap('type', word);
      return esc(word);
    }
    return esc(m);
  });
}

function valueTokens(text) {
  return text.replace(/("(?:\\.|[^"\\])*"?|'[^']*'?)|(-?\b\d+(?:\.\d+)?\b)|\b(true|false|null|yes|no|on|off)\b|(\s#.*$)|([^]?)/g,
    (m, str, num, lit, com) => (str ? wrap('str', str) : num ? wrap('num', num) : lit ? wrap('lit', lit) : com ? wrap('com', com) : esc(m)));
}

// -- plain text (for speech, notifications, titles) --------------------------------------------------------------
export function stripMarkdown(source, { keepCode = false } = {}) {
  return String(source ?? '')
    .replace(/```[\s\S]*?(```|$)/g, keepCode ? (m) => m.replace(/```\w*/g, '') : ' (code omitted) ')
    .replace(/`([^`]+)`/g, '$1')
    .replace(/!\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
    .replace(/^\s{0,3}#{1,6}\s+/gm, '')
    .replace(/^\s{0,3}>\s?/gm, '')
    .replace(/^\s*[-*+]\s+(\[[ xX]\]\s+)?/gm, '')
    .replace(/^\s*\|?\s*:?-{2,}.*$/gm, '')
    .replace(/\|/g, ' ')
    .replace(/(\*\*|__|\*|_|~~|==)(?=\S)([\s\S]*?\S)\1/g, '$2')
    .replace(/https?:\/\/\S+/g, (url) => { try { return new URL(url).hostname; } catch { return url; } })
    .replace(/\n{3,}/g, '\n\n')
    .trim();
}
