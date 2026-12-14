// Checks that Maria's windows scroll, can be clicked, and close with a click outside, with hundreds of models.
//
//   MARIA_STAGE_MANY=1 MARIA_STAGE_SLOW_DOCTOR=3 .venv/bin/python dev/stage.py /tmp/maria-stage 7796 &
//   node dev/windows_check.js 7796 1366 768 desk /tmp/shots     (also try 1280 600 short, and 390 844 phone)
//
// Needs Playwright (require('playwright')). Prints one line per check, then "no problems" or the problems.
const { chromium } = require('playwright');
const [port, W, H, tag] = [process.argv[2] || 7796, Number(process.argv[3] || 1366), Number(process.argv[4] || 768), process.argv[5] || 'desk'];
const base = `http://127.0.0.1:${port}`, T = 's'.repeat(43);
const D = process.argv[6] || '.';
const wait = (ms) => new Promise((r) => setTimeout(r, ms));
(async () => {
  const browser = await chromium.launch();
  const phone = W < 600;
  const page = await browser.newPage({ viewport: { width: W, height: H }, hasTouch: phone, isMobile: phone });
  const logs = [], bad = [];
  page.on('pageerror', (e) => bad.push(`[pageerror] ${e.message}`));
  page.on('console', (m) => { if (m.type() === 'error') bad.push(`[console] ${m.text()}`); });
  await page.goto(`${base}/?token=${T}`);
  await page.waitForSelector('body.ready'); await wait(600);
  const info = (sel) => page.evaluate((s) => {
    const el = [...document.querySelectorAll(s)].find((e) => e.offsetParent !== null || getComputedStyle(e).position === 'fixed'); if (!el) return null;
    const r = el.getBoundingClientRect();
    return { top: Math.round(r.top), bottom: Math.round(r.bottom), h: el.clientHeight, sh: el.scrollHeight, st: el.scrollTop, vh: innerHeight };
  }, sel);
  const check = (ok, text) => { logs.push(`${ok ? 'ok  ' : 'FAIL'} ${text}`); if (!ok) bad.push(text); };
  const wheel = async (sel, name) => {
    const b = await info(sel);
    if (!b) return check(false, `${name}: not found`);
    if (b.sh <= b.h + 2) return check(b.bottom <= b.vh + 1, `${name}: fits without scrolling (box ${b.top}..${b.bottom} of ${b.vh})`);
    const box = await page.locator(sel).first().boundingBox();
    await page.mouse.move(box.x + box.width / 2, box.y + Math.min(box.height / 2, 120));
    await page.mouse.wheel(0, 500); await wait(350);
    const a = await info(sel);
    check(a.st > b.st && b.bottom <= b.vh + 1, `${name}: scrolls (${b.h}/${b.sh}px, moved ${a.st - b.st}px, box ${b.top}..${b.bottom} of ${b.vh})`);
  };
  const visible = async (sel) => (await page.locator(sel).count()) > 0 && await page.locator(sel).first().isVisible();
  const outside = async () => { await page.mouse.click(8, H - 8); await wait(450); };

  // Header model menu: search, choose a model deep in the list, close from outside.
  await page.click('#model-chip'); await wait(400);
  if (!(await page.locator('.menu-search').count())) {
    console.log('The model menu has no search box: start the staging Maria with MARIA_STAGE_MANY=1 (see the top of this file).');
    await browser.close(); process.exit(2);
  }
  await wheel('.layer .menu', 'Model menu');
  const total = await page.locator('.layer .menu .menu-item').count();
  check(total > 360, `Model menu lists every model (${total} items)`);
  await page.locator('.menu-search').fill('stage-model-317'); await wait(250);
  const shown = await page.locator('.layer .menu .menu-item:visible').count();
  check(shown >= 1 && shown <= 4, `Search narrows the menu (${shown} items visible for "stage-model-317")`);
  await page.locator('.layer .menu .menu-item:visible', { hasText: 'stage-model-317' }).first().click(); await wait(500);
  const chip = (await page.locator('#model-chip').innerText()).replace(/\s+/g, ' ');
  check(!(await visible('.layer .menu')) && chip.includes('stage-model-317'), `Choosing it closes the menu and sets the vessel (chip: "${chip}")`);
  await page.click('#model-chip'); await wait(300);
  await page.keyboard.type('nothing-like-this'); await wait(200);
  check(await page.locator('.menu-empty').isVisible(), 'Typing straight away searches, and says when nothing matches');
  await outside();
  check(!(await visible('.layer .menu')), 'A click outside closes the model menu');

  // Workshop → Vessels: the sheet scrolls; OpenRouter's models are all there, filterable, clickable.
  await page.evaluate(async () => (await import('/static/js/workshop.js')).openWorkshop('vessels')); await wait(1200);
  await wheel('.sheet-body', 'Workshop sheet');
  const card = page.locator('.sheet .card', { hasText: 'OpenRouter' }).first();
  await card.scrollIntoViewIfNeeded();
  const pills = await card.locator('.model-pill').count();
  check(pills === 320, `OpenRouter card holds all its models (${pills})`);
  const list = card.locator('.model-list.scroll');
  const lb = await list.boundingBox();
  await page.mouse.move(lb.x + lb.width / 2, lb.y + lb.height / 2);
  const st0 = await list.evaluate((e) => e.scrollTop);
  await page.mouse.wheel(0, 300); await wait(300);
  check((await list.evaluate((e) => e.scrollTop)) > st0, 'Its model box scrolls with the wheel');
  await card.locator('.model-filter').fill('model-299'); await wait(200);
  check((await card.locator('.model-pill:visible').count()) === 1, 'Its filter finds one model');
  await card.locator('.model-pill:visible').first().click(); await wait(900);
  const def = await page.evaluate(async () => (await (await fetch('/api/settings', { headers: { 'X-Maria-Token': 's'.repeat(43), 'X-Maria': '1' } })).json()).active_model);
  check(def.endsWith('stage-model-299:free'), `Clicking it makes it the default (${def})`);
  const kept = await page.locator('.sheet .card', { hasText: 'OpenRouter' }).first().locator('.model-filter').inputValue();
  check(kept === 'model-299', `The filter survives the Workshop redrawing ("${kept}")`);
  await page.screenshot({ path: `${D}/${tag}-vessels.png` });
  // Every tab shows its page at once, whatever it waits for (start the staging Maria with MARIA_STAGE_SLOW_DOCTOR=3
  // to make the System tab's examination slow, as probing absent model servers can be).
  for (const label of ['Manner & voice', 'Memory', 'Privacy', 'Context', 'Tools', 'Appearance', 'System', 'Vessels']) {
    const ms = await page.evaluate(async (label) => {
      const tab = [...document.querySelectorAll('.sheet-tabs .tab')].find((t) => t.textContent.trim().toLowerCase() === label.toLowerCase());
      const body = document.querySelector('.sheet-body');
      const before = body.firstElementChild;
      const t0 = performance.now();
      tab.click();
      while (body.firstElementChild === before || !body.firstElementChild.querySelector('.section h3')) {
        await new Promise((r) => setTimeout(r, 5));
        if (performance.now() - t0 > 10000) return 10000;
      }
      return Math.round(performance.now() - t0);
    }, label);
    check(ms < 300, `Workshop tab "${label}" shows its page in ${ms} ms`);
  }
  await outside();
  check(!(await visible('.sheet')), 'A click outside closes the Workshop');

  // The guide and the palette.
  await page.keyboard.press('F1'); await wait(700);
  await wheel('.sheet-body', 'Guide');
  await outside();
  check(!(await visible('.sheet')), 'A click outside closes the guide');
  await page.keyboard.press('Control+k'); await wait(500);
  await wheel('.palette-list', 'Command palette');
  await outside();
  check(!(await visible('.palette')), 'A click outside closes the palette');

  // The welcome guide, at its tallest step.
  await page.evaluate(async () => (await import('/static/js/state.js')).emit('onboarding')); await wait(800);
  await page.locator('.onboard button', { hasText: 'Onward' }).click(); await wait(1800);
  await wheel('.onboard .ob-body', 'Welcome guide, vessel step');
  const onward = page.locator('.onboard button', { hasText: 'Onward' });
  const ob = await onward.boundingBox();
  check(ob && ob.y + ob.height <= H, `Its buttons stay on screen (Onward at ${ob && Math.round(ob.y)} of ${H})`);
  const find = page.locator('.onboard input[type=search]');
  check(await find.isVisible(), 'The welcome guide offers a search among many vessels');
  await find.fill('stage-model-250'); await wait(250);
  const found = page.locator('.onboard .choice', { hasText: 'stage-model-250' });
  check((await page.locator('.onboard .choice').count()) === 1 && await found.isVisible(), 'and finds one far down the list');
  await found.click(); await wait(600);
  const chosen = await page.evaluate(async () => (await (await fetch('/api/settings', { headers: { 'X-Maria-Token': 's'.repeat(43), 'X-Maria': '1' } })).json()).active_model);
  check(chosen.endsWith('stage-model-250:free'), `Clicking it chooses it (${chosen})`);
  check((await page.locator('.onboard .section-title').first().innerText()).includes('CLOUD'), 'The heading no longer calls cloud models "on this machine"');
  const bind = page.locator('.onboard button', { hasText: 'Bind' });
  await bind.scrollIntoViewIfNeeded();
  check(await bind.isVisible(), 'The free-key Bind button can be reached');
  await page.screenshot({ path: `${D}/${tag}-onboard.png` });
  await onward.click(); await wait(500);
  check((await page.locator('.onboard h3').innerText()).includes('veil'), 'Onward still works');
  await outside();
  check(!(await visible('.onboard')), 'A click outside closes the welcome guide');
  const onboarded = await page.evaluate(async () => (await (await fetch('/api/settings', { headers: { 'X-Maria-Token': 's'.repeat(43), 'X-Maria': '1' } })).json()).onboarded);
  check(onboarded === true, 'and it is remembered as done');

  // A small dialog: Set key on OpenRouter, closed from outside.
  await page.evaluate(async () => (await import('/static/js/workshop.js')).openWorkshop('vessels')); await wait(1200);
  const or = page.locator('.sheet .card', { hasText: 'OpenRouter' }).first();
  await or.scrollIntoViewIfNeeded();
  await or.locator('button', { hasText: /key/i }).first().click(); await wait(400);
  check(await visible('.modal'), 'The key dialog opens');
  await page.mouse.click(phone ? 4 : 20, phone ? 60 : 20); await wait(400);
  check(!(await visible('.modal')), 'A click outside closes the key dialog');
  check(await visible('.sheet'), 'and leaves the Workshop open beneath it');

  console.log(`[${tag} ${W}x${H}]\n` + logs.join('\n') + (bad.length ? '\nPROBLEMS:\n' + bad.join('\n') : '\nno problems'));
  await browser.close();
})().catch((e) => { console.error(e); process.exit(1); });
