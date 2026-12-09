// The brief of 7 Dec 2026 (gate 4): the new and changed screens at the client's laptop zooms 100 / 125 / 150 / 175 / 200 % on
// 1364x612, 1280x720 and 1024x768, and on a phone. Browser zoom is the same as a smaller CSS window, so each size is opened as
// width/zoom x height/zoom. On every screen the main button is found, scrolled to, on the screen and not covered, and the page does
// not scroll sideways. Screens: Cash Book and Online entry (Save & Next Entry, today's PDF / Excel / Print), New Feeding Entry
// (DA No, Save), the cash book list (PDF / Excel / Print).
module.exports = {
  name: '41 Dec 9: zoom 100-200 % at 1364x612, 1280x720, 1024x768 and a phone',
  async run(ctx, browser) {
    const { Session } = require('../lib');
    const sizes = [];
    for (const [w, h] of [[1364, 612], [1280, 720], [1024, 768]]) {
      for (const z of [1, 1.25, 1.5, 1.75, 2]) sizes.push([Math.floor(w / z), Math.floor(h / z), `${w}x${h} at ${Math.round(z * 100)}%`]);
    }
    sizes.push([390, 844, 'phone 390x844']);
    const screens = [
      ['/odoo/action-ei_daybook.ei_daybook_desk_cash', '.ei-db-form', ['.ei-db-savenext', '.ei-db-todaypdf', '.ei-db-todayprint'], 'Cash Book'],
      ['/odoo/action-ei_daybook.ei_daybook_desk_online', '.ei-db-form', ['.ei-db-savenext', '.ei-db-todayxlsx'], 'Online Feeding'],
      ['/odoo/action-ei_da_feeding.action_ei_new_feeding', '#ei-fd-daname', ['#ei-fd-daname'], 'New Feeding Entry'],
      ['/odoo/action-ei_daybook.ei_daybook_cash_action', '.o_list_view, .o_view_nocontent', ['.ei-lp-pdf', '.ei-lp-xlsx', '.ei-lp-print'], 'Cash book list'],
    ];
    for (const [w, h, tag] of sizes) {
      const s = await new Session(ctx, browser, 'demo.trainer', 'demo', [w, h], { timeout: 30000 }).start();
      const p = s.page; const m = s.mark(); const bad = [];
      for (const [url, wait, btns, name] of screens) {
        await p.goto(`${ctx.base}${url}`); await p.waitForSelector(wait, { timeout: 30000 }); await p.waitForTimeout(1000);
        for (const sel of btns) {
          // below 768 px Odoo folds the list's extra buttons into the ▾ beside New (its phone layout): open it, as a person would
          if (/ei-lp/.test(sel) && await p.locator('button.o-control-panel-adaptive-dropdown').count() && !(await p.locator('.dropdown-menu.o-control-panel-adaptive-dropdown').count())) {
            await p.locator('button.o-control-panel-adaptive-dropdown').first().click(); await p.waitForTimeout(500);
          }
          const r = await p.evaluate((q) => {
            const b = [...document.querySelectorAll(q)].find((e) => e.offsetParent !== null) || document.querySelector(q); if (!b) return { found: false };
            b.scrollIntoView({ block: 'center', inline: 'center' }); const x = b.getBoundingClientRect();
            const hit = document.elementFromPoint(x.left + x.width / 2, x.top + x.height / 2);
            return { found: true, onScreen: x.top >= 0 && x.bottom <= innerHeight + 1 && x.left >= 0 && x.right <= innerWidth + 1, clickable: !!hit && !!hit.closest(q),
              side: document.scrollingElement.scrollWidth > document.documentElement.clientWidth + 2 };
          }, sel);
          if (!(r.found && r.onScreen && r.clickable && !r.side)) bad.push(`${name} ${sel} ${JSON.stringify(r)}`);
        }
        await ctx.shot(p, `41_${name.replace(/\W+/g, '_')}_${w}x${h}`);
        if (await p.locator('.dropdown-menu.o-control-panel-adaptive-dropdown .ei-lp-pdf').count()) {   // the PDF in the ▾ really downloads
          const [dl] = await Promise.all([p.waitForEvent('download', { timeout: 60000 }), p.locator('.dropdown-menu.o-control-panel-adaptive-dropdown .ei-lp-pdf').click()]);
          if (!/\.pdf$/.test(dl.suggestedFilename())) bad.push(`${name} PDF from the ▾ menu: ${dl.suggestedFilename()}`);
        }
      }
      ctx.check(!bad.length, `Z ${tag} (${w}x${h} CSS): every button reachable and clickable on the 4 screens, nothing scrolls sideways`, bad.join(' | ').slice(0, 300));
      await s.clean(`Z ${tag}: no console, page or server errors`, m);
      await s.close();
    }
  },
};
