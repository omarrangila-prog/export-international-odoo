// Client screenshots of 16 Dec 2026 (Method and rates, Codes): the feeding form should look as clean as Online Feeding. Measured, not
// eyeballed: the two method cards are the same size, every rate box in the row starts and ends at the same height (a long label such as
// LESS/ON no longer pushes its box down), the +/- button is as tall as its box, the "type the sale rate" tick is not in the label row,
// the three code selectors share one row and one size, switching Commission / Direct does not move the Codes, and nothing scrolls sideways.
// Sizes: 1024x768, 1280x720, 1366x768, 1440x900, 1920x1080, 1366x768 at 80 / 90 / 110 / 125 % zoom, and a phone. DEMO data only.
module.exports = {
  name: '42 Dec 16: feeding form alignment (method cards, rate row, +/-, codes) at laptop sizes and zooms',
  async run(ctx, browser) {
    const { Session } = require('../lib');
    const stamp = String(Date.now()).slice(-6);
    const sizes = [[1024, 768, '1024x768'], [1280, 720, '1280x720'], [1366, 768, '1366x768'], [1440, 900, '1440x900'], [1920, 1080, '1920x1080']];
    for (const z of [0.8, 0.9, 1.1, 1.25]) sizes.push([Math.floor(1366 / z), Math.floor(768 / z), `1366x768 at ${Math.round(z * 100)}%`]);
    sizes.push([390, 844, 'phone 390x844']);
    const s = await new Session(ctx, browser, 'demo.contracts', 'demo', [1366, 768], { timeout: 30000 }).start();
    const p = s.page; const m = s.mark();
    const typeEnter = async (text) => { await p.keyboard.type(text, { delay: 30 }); await p.waitForTimeout(700); await p.keyboard.press('Enter'); await p.waitForTimeout(1200); };
    await p.goto(`${ctx.base}/odoo/action-ei_da_feeding.action_ei_new_feeding`); await p.waitForSelector('#ei-fd-daname', { timeout: 30000 }); await p.waitForTimeout(600);
    await p.locator('#ei-fd-daname').click(); await typeEnter(`DA-ALIGN-${stamp}`);
    if (await p.locator('.ei-fd-supplier .ei-fd-picked').count()) await p.locator('.ei-fd-supplier .ei-fd-picked button').click();
    await p.locator('#ei-fd-supplier').click(); await typeEnter('DEMO Parent Steel');
    if (await p.locator('.ei-fd-pin .ei-fd-picked').count()) { await p.locator('.ei-fd-pin .ei-fd-picked button').click(); await p.waitForTimeout(300); }
    await p.locator('#ei-fd-pin').click(); await typeEnter('DEMO Buying'); await typeEnter('Rehman');
    await p.waitForSelector('#ei-fd-item, #ei-fd-coil', { timeout: 20000 }); await p.waitForTimeout(500);
    if (await p.locator('#ei-fd-item').count()) await typeEnter('DEMO HR Coil 2mm');
    await p.locator('#ei-fd-qty').fill('4.574');
    const commission = p.getByRole('radio', { name: /Commission based/ });
    const hasFormula = !(await commission.isDisabled());
    ctx.check(hasFormula, 'A00 the DEMO mill has an approved formula, so Commission based can be chosen (as in the client screenshot)');
    await commission.click(); await p.waitForTimeout(500);

    // every measure in one place; px rounded to whole pixels, 1 px tolerance
    const measure = () => p.evaluate(() => {
      const box = (e) => { const r = e.getBoundingClientRect(); return { x: Math.round(r.left), y: Math.round(r.top), w: Math.round(r.width), h: Math.round(r.height), b: Math.round(r.bottom) }; };
      const ed = document.querySelector('.ei-fd-editor') || document;
      const cards = [...ed.querySelectorAll('.ei-fd-mpick')].map(box);
      const row = ed.querySelector('.ei-fd-fields.ei-fd-ratefields') || [...ed.querySelectorAll('.ei-fd-fields')].find((f) => f.querySelector('.ei-fd-rate'));
      const inputs = row ? [...row.querySelectorAll('.ei-fd-in')].filter((i) => i.offsetParent !== null).map(box) : [];
      const flip = ed.querySelector('.ei-fd-flip'); const off = ed.querySelector('.ei-fd-offset-in');
      const tick = ed.querySelector('.ei-fd-saletyped input') || [...ed.querySelectorAll('.ei-fd-check input')].find((i) => /sale rate instead/.test(i.closest('label').textContent)); const tickLabel = tick && tick.closest('label');
      const firstLabel = row && row.querySelector('.ei-fd-field > span');
      const picks = [...ed.querySelectorAll('.ei-fd-pick')].map((e) => ({ f: e.dataset.f, ...box(e.querySelector('button, .ei-fd-picked') || e) }));
      const codes = [...ed.querySelectorAll('.ei-fd-step')].find((h) => /^Codes/.test(h.textContent.trim()));
      return { cards, inputs, flip: flip && box(flip), off: off && box(off), tick: tick && box(tick), tickLabel: tickLabel && box(tickLabel),
        label: firstLabel && box(firstLabel), tickInRow: !!(tick && row && row.contains(tick)), picks, codesTop: codes ? Math.round(codes.getBoundingClientRect().top + scrollY) : null,
        side: document.scrollingElement.scrollWidth > document.documentElement.clientWidth + 2, vw: innerWidth };
    });
    const same = (a, k) => a.length > 1 && Math.max(...a.map((x) => x[k])) - Math.min(...a.map((x) => x[k])) <= 1;
    for (const [w, h, tag] of sizes) {
      await p.setViewportSize({ width: w, height: h }); await p.waitForTimeout(700);
      await commission.click(); await p.waitForTimeout(400);
      const a = await measure();
      await p.locator('.ei-fd-mpick').first().scrollIntoViewIfNeeded(); await p.waitForTimeout(200);
      await ctx.shot(p, `42_method_${tag.replace(/\W+/g, '_')}`);
      const wide = w >= 760;
      ctx.check(a.cards.length === 2 && same(a.cards, 'h') && same(a.cards, 'w') && same(a.cards, 'y'),
        `A01 ${tag}: the two method cards are the same width and height, side by side`, JSON.stringify(a.cards));
      const rowTops = wide ? a.inputs : [];
      ctx.check(!wide || (a.inputs.length >= 3 && same(a.inputs, 'h') && (same(a.inputs, 'y') || new Set(a.inputs.map((i) => i.y)).size <= 2)),
        `A02 ${tag}: the rate boxes (Basic rate, LESS/ON, Credit note) are one height; boxes in one line start at one height`, JSON.stringify(a.inputs));
      const lines = {}; for (const i of rowTops) (lines[i.y] = lines[i.y] || []).push(i);
      ctx.check(!wide || Object.keys(lines).length === 1, `A03 ${tag}: the long LESS/ON label does not push its box below the others (one line of boxes)`, JSON.stringify(a.inputs.map((i) => i.y)));
      ctx.check(a.flip && a.off && Math.abs(a.flip.y - a.off.y) <= 1 && Math.abs(a.flip.h - a.off.h) <= 1,
        `A04 ${tag}: the +/- button is attached at the same height as its box`, JSON.stringify([a.off, a.flip]));
      ctx.check(a.tick && !a.tickInRow && (a.tick.b <= a.label.y || a.tick.y >= a.label.b), `A05 ${tag}: "Type the sale rate instead" is not in the row of box labels (it is an option of the method)`, JSON.stringify([a.label, a.tick]));
      const pk = a.picks.filter((x) => ['customer_code', 'trade_code', 'pl_code'].includes(x.f));
      ctx.check(pk.length === 3 && same(pk, 'h') && (!(w >= 1100) || (same(pk, 'y') && same(pk, 'w'))),
        `A06 ${tag}: the three code selectors (sales, purchase, P&L) are one size${w >= 1100 ? ', in one row' : ''}`, JSON.stringify(pk));
      ctx.check(!a.side, `A07 ${tag}: nothing scrolls sideways`);
      if (wide) {
        await p.getByRole('radio', { name: /Direct \(no commission\)/ }).click(); await p.waitForTimeout(400);
        const d = await measure();
        ctx.check(Math.abs((d.codesTop || 0) - (a.codesTop || 0)) <= 1, `A08 ${tag}: switching Commission -> Direct does not move the Codes`, `${a.codesTop} -> ${d.codesTop}`);
        await commission.click(); await p.waitForTimeout(300);
        ctx.check(!(await commission.isDisabled()), `A09 ${tag}: Commission based is still offered after switching back`);
      }
    }
    // keyboard: Enter from the basic rate goes on to the LESS/ON rate, then to the credit note (the order is unchanged)
    await p.setViewportSize({ width: 1366, height: 768 }); await p.waitForTimeout(400);
    await p.locator('.ei-fd-editor .ei-fd-rate input').click(); await p.keyboard.type('229500', { delay: 20 }); await p.keyboard.press('Enter'); await p.waitForTimeout(300);
    const f1 = await p.evaluate(() => document.activeElement && document.activeElement.className);
    ctx.check(/ei-fd-offset-in/.test(f1), 'A10 Enter after the basic rate goes to the LESS/ON rate', f1);
    await p.keyboard.type('-1000', { delay: 20 }); await p.keyboard.press('Enter'); await p.waitForTimeout(300);
    const f2 = await p.evaluate(() => document.activeElement && document.activeElement.className);
    ctx.check(/ei-fd-cn|ei-fd-pick|ei-fd-btn/.test(f2), 'A11 Enter after the LESS/ON rate goes on (credit note or the codes), nothing is saved', f2);
    await p.waitForSelector('.ei-fd-answer', { timeout: 30000 }).catch(() => {});
    const ans = await p.locator('.ei-fd-answer').innerText().catch(() => '');
    ctx.check(/268,051\.41/.test(ans) && /270,080\.81/.test(ans), 'A12 the calculation is unchanged: 229,500 basic, -1,000 gives purchase 268,051.41 and sale 270,080.81', ans.replace(/\s+/g, ' ').slice(0, 200));
    await s.clean('A13 no console, page or server errors', m);
    await s.close();
  },
};
