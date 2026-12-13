// Voice: dictation through the browser's speech recognition, and Maria reading her answers aloud.
// Both stay in the browser; whether recognition is processed on-device depends on the browser.

import { stripMarkdown } from './markdown.js';

const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition;
// Browsers allow the microphone only on secure pages: this computer's own address counts, a home-network link to a
// phone does not. There the button is hidden rather than failing when pressed.
export const canDictate = Boolean(Recognition) && window.isSecureContext !== false;
export const canSpeak = 'speechSynthesis' in window;

export class Dictation {
  constructor({ onText, onState } = {}) {
    this.onText = onText;
    this.onState = onState;
    this.rec = null;
    this.active = false;
  }

  start(lang = navigator.language || 'en-US') {
    if (!canDictate || this.active) return false;
    const rec = new Recognition();
    rec.lang = lang;
    rec.continuous = true;
    rec.interimResults = true;
    let committed = '';
    rec.onresult = (event) => {
      let interim = '';
      for (let i = event.resultIndex; i < event.results.length; i++) {
        const result = event.results[i];
        if (result.isFinal) committed += result[0].transcript;
        else interim += result[0].transcript;
      }
      this.onText?.(committed, interim);
    };
    rec.onerror = (event) => this.onState?.(false, event.error);
    rec.onend = () => { this.active = false; this.rec = null; this.onState?.(false); };
    try {
      rec.start();
    } catch {
      return false;
    }
    this.rec = rec;
    this.active = true;
    this.onState?.(true);
    return true;
  }

  stop() {
    try { this.rec?.stop(); } catch { /* already stopped */ }
  }

  toggle() {
    if (this.active) this.stop();
    else this.start();
  }
}

let voicesCache = [];
export function voices() {
  if (!canSpeak) return Promise.resolve([]);
  const list = speechSynthesis.getVoices();
  if (list.length) { voicesCache = list; return Promise.resolve(list); }
  return new Promise((resolve) => {
    const done = () => { voicesCache = speechSynthesis.getVoices(); resolve(voicesCache); };
    speechSynthesis.addEventListener('voiceschanged', done, { once: true });
    setTimeout(done, 1500);
  });
}

/** A voice that suits her: a British or otherwise English voice with a feminine name, if one exists. */
function pickVoice(name) {
  const list = voicesCache.length ? voicesCache : (canSpeak ? speechSynthesis.getVoices() : []);
  if (name) {
    const chosen = list.find((v) => v.name === name);
    if (chosen) return chosen;
  }
  const english = list.filter((v) => /^en/i.test(v.lang));
  const prefer = [/en-GB/i, /en-IE/i, /en-AU/i, /en/i];
  const feminine = /(female|woman|serena|kate|moira|fiona|tessa|karen|samantha|victoria|susan|hazel|libby|sonia|emma|amy|olivia|maisie)/i;
  for (const pattern of prefer) {
    const voice = english.find((v) => pattern.test(v.lang) && feminine.test(v.name)) || english.find((v) => pattern.test(v.lang));
    if (voice) return voice;
  }
  return list[0] || null;
}

let speakingId = null;
export const speakingNow = () => speakingId;

/** Speak text (Markdown stripped, code omitted) in sentence-sized pieces; returns when finished or stopped. */
export function speak(text, { voiceName = '', rate = 0.95, pitch = 0.9, id = 'speech', onEnd } = {}) {
  if (!canSpeak) return false;
  stopSpeaking();
  const plain = stripMarkdown(text).replace(/\s+/g, ' ').trim();
  if (!plain) return false;
  const pieces = plain.match(/[^.!?…]+[.!?…]+["'”’)]*\s*|[^.!?…]+$/g) || [plain];
  const chunks = [];
  let buffer = '';
  for (const piece of pieces) {
    if ((buffer + piece).length > 220 && buffer) { chunks.push(buffer); buffer = ''; }
    buffer += piece;
  }
  if (buffer.trim()) chunks.push(buffer);
  const voice = pickVoice(voiceName);
  speakingId = id;
  chunks.forEach((chunk, index) => {
    const utterance = new SpeechSynthesisUtterance(chunk.trim());
    if (voice) utterance.voice = voice;
    utterance.rate = rate;
    utterance.pitch = pitch;
    if (index === chunks.length - 1) {
      utterance.onend = () => { if (speakingId === id) speakingId = null; onEnd?.(); };
      utterance.onerror = utterance.onend;
    }
    speechSynthesis.speak(utterance);
  });
  return true;
}

export function stopSpeaking() {
  if (!canSpeak) return;
  speakingId = null;
  speechSynthesis.cancel();
}
