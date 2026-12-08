// The client's 7 Dec 2026 request "print to PDF, print to Excel and print directly, everywhere it is needed", in a real browser:
// every Export International list has PDF / Excel / Print (the rows of the search, or only the ticked rows), the cash book and online
// screens print today's book, and the order request, customer ledger and day book can be printed directly. Downloads are opened and
// read back; "Print" must open the browser's print window on the right page. Synthetic DEMO codes.
module.exports = {
  name: '40 Dec 7: PDF, Excel and Print on every list and report',
  async run(ctx, browser) {
    const { Session } = require('../lib');
    const fs = require('fs');
    const stamp = String(Date.now()).slice(-6), k = stamp.slice(-3);
    const admin = await new Session(ctx, browser, 'admin', 'admin').start();
    await admin.rpc('ei.approval.policy', 'set_all', [false]);
    const batch = await admin.rpc('ei.import.batch', 'create', [{ name: `DEMO print ${stamp}` }]);
    const code = async (c, sheet, name) => {
      const id = await admin.rpc('ei.legacy.code', 'create', [{ legacy_code: c, source_sheet: sheet, source_sheet_key: sheet, source_row: 0, original_name: name, batch_id: batch }]);
      await admin.rpc('ei.legacy.code', 'write', [[id], { verification_status: 'approved' }], { context: { ei_system_write: true } }).catch(() => null);
      return id;
    };
    const cust = await code(`C${k}.24`, 'CUSTOMER', `DEMO PRINT PARTY ${stamp}`), safe = await code(`S${k}.01`, 'BANK', `DEMO PRINT SAFE ${stamp}`);

    const s = await new Session(ctx, browser, 'demo.trainer', 'demo', [1364, 612], { timeout: 30000 }).start();
    const p = s.page; const m0 = s.mark();
    const today = await p.evaluate(() => { const n = new Date(), z = (x) => String(x).padStart(2, '0'); return `${n.getFullYear()}-${z(n.getMonth() + 1)}-${z(n.getDate())}`; });
    for (const [amt, narr] of [[45000, `PRINT IN ${stamp}`], [1800, `PRINT OUT ${stamp}`]]) {
      await s.rpc('ei.daybook.desk', 'desk_save', ['cash', false, { date: today, amount: amt, credit_code_id: cust, debit_code_id: safe, credit_narration: narr }, true]);
    }
    const download = async (click) => {
      const [dl] = await Promise.all([p.waitForEvent('download', { timeout: 60000 }), click()]);
      const file = await dl.path(); return { name: dl.suggestedFilename(), buf: fs.readFileSync(file) };
    };
    const xlsxText = (buf) => { const z = require('zlib'); let out = ''; let i = 0;   // the sheet XML inside the zip (stored or deflated)
      while ((i = buf.indexOf(Buffer.from([0x50, 0x4b, 0x03, 0x04]), i)) >= 0) {
        const method = buf.readUInt16LE(i + 8), csize = buf.readUInt32LE(i + 18), nlen = buf.readUInt16LE(i + 26), xlen = buf.readUInt16LE(i + 28);
        const name = buf.slice(i + 30, i + 30 + nlen).toString(); const data = buf.slice(i + 30 + nlen + xlen, i + 30 + nlen + xlen + csize);
        if (name.startsWith('xl/')) { try { out += method === 8 ? z.inflateRawSync(data).toString() : data.toString(); } catch { /* not text */ } }
        i += 30 + nlen + xlen + csize; }
      return out; };
    const printed = async () => { await p.waitForTimeout(2500); return p.evaluate(() => window.eiLastPrint || ''); };

    // ================================================================== a list: Cash book entries
    await p.goto(`${ctx.base}/odoo/action-ei_daybook.ei_daybook_cash_action`); await p.waitForSelector('.o_list_view', { timeout: 30000 }); await p.waitForTimeout(1200);
    ctx.check(await p.locator('.ei-listprint .ei-lp-pdf').count() === 1 && await p.locator('.ei-listprint .ei-lp-xlsx').count() === 1 && await p.locator('.ei-listprint .ei-lp-print').count() === 1,
      'P01 the cash book list has PDF, Excel and Print buttons');
    await ctx.shot(p, '40_list_buttons');
    const cell = (await p.locator('.o_data_row td[name="date"]').first().innerText().catch(() => '')).trim();
    ctx.check(/^\d\d\/\d\d\/\d{4}$/.test(cell), 'P01b dates in the list read DD/MM/YYYY (not "Dec 8")', cell);
    const pdf = await download(() => p.locator('.ei-lp-pdf').click());
    ctx.check(pdf.buf.slice(0, 5).toString() === '%PDF-' && pdf.buf.length > 3000, 'P02 PDF downloads a real PDF of the list', `${pdf.name} ${pdf.buf.length} bytes`);
    const xl = await download(() => p.locator('.ei-lp-xlsx').click());
    const xt = xlsxText(xl.buf);
    ctx.check(xl.buf.slice(0, 2).toString() === 'PK' && xt.includes(`DEMO PRINT PARTY ${stamp}`) && /<v>45000(\.0)?<\/v>/.test(xt) && /<v>1800(\.0)?<\/v>/.test(xt), 'P03 Excel downloads the list\'s rows (both entries inside, the columns shown on screen)', `${xl.name} ${xl.buf.length}`);
    await p.evaluate(() => { window.eiLastPrint = ''; });
    await p.locator('.ei-lp-print').click();
    const url = await printed();
    const frameText = await p.frameLocator('iframe.ei-print-frame').locator('body').innerText().catch(() => '');
    ctx.check(/report_ei_list/.test(url) && frameText.includes(`DEMO PRINT PARTY ${stamp}`) && /45,000\.00/.test(frameText) && /\d\d\/\d\d\/\d{4}/.test(frameText), 'P04 Print opens the print window on the list (dates DD/MM/YYYY), the screen stays', frameText.slice(0, 120));
    // only the ticked row
    await p.locator('.o_data_row', { hasText: '1,800.00' }).locator('.o_list_record_selector input').check(); await p.waitForTimeout(600);
    if (await p.locator('.ei-lp-xlsx').count()) {
      const one = xlsxText((await download(() => p.locator('.ei-lp-xlsx').click())).buf);
      ctx.check(/<v>1800(\.0)?<\/v>/.test(one) && !/<v>45000(\.0)?<\/v>/.test(one), 'P05 with a row ticked, only that row is in the file');
    } else { ctx.check(false, 'P05 the buttons stay when a row is ticked'); }

    // ================================================================== other lists: Due Payments, ledger by code, feeding entries
    for (const [act, label] of [['ei_daybook.ei_due_payment_action', 'Due Payments'], ['ei_daybook.ei_daybook_all_action', 'Online and cash entries'],
      ['ei_da_feeding.ei_feeding_history_action', 'Feeding entries'], ['ei_contract_da.ei_da_action', 'Delivery advices']]) {
      await p.goto(`${ctx.base}/odoo/action-${act}`); await p.waitForTimeout(2500);
      const n = await p.locator('.ei-listprint button').count();
      ctx.check(n === 3 || !(await p.locator('.o_list_view').count()), `P06 ${label}: PDF, Excel and Print on the list`, String(n));
    }

    // ================================================================== the cash book screen: today's book
    await p.goto(`${ctx.base}/odoo/action-ei_daybook.ei_daybook_desk_cash`); await p.waitForSelector('.ei-db-form', { timeout: 30000 }); await p.waitForTimeout(800);
    const tpdf = await download(() => p.locator('.ei-db-todaypdf').click());
    ctx.check(tpdf.buf.slice(0, 5).toString() === '%PDF-', 'P07 Cash Book: today\'s book as PDF', tpdf.name);
    const txl = xlsxText((await download(() => p.locator('.ei-db-todayxlsx').click())).buf);
    ctx.check(txl.includes(`PRINT IN ${stamp}`) && /Code balances|DEMO PRINT SAFE/.test(txl), 'P08 Cash Book: today\'s book as Excel (entries and code balances)');
    await p.evaluate(() => { window.eiLastPrint = ''; }); await p.locator('.ei-db-todayprint').click();
    ctx.check(/report_daybook\/\d+/.test(await printed()) && await p.locator('.ei-db-form').count() === 1, 'P09 Cash Book: Print opens the print window on today\'s book; the entry screen stays');

    // ================================================================== report screens: Print directly
    const fin = await new Session(ctx, browser, 'admin', 'admin', [1364, 612], { timeout: 30000 }).start();
    const q = fin.page;
    for (const [act, label, rx] of [['ei_daybook.ei_customer_ledger_action', 'Customer ledger', /report_customer_ledger\/\d+/], ['ei_daybook.ei_daybook_print_action', 'Day book', /report_daybook\/\d+/]]) {
      await q.goto(`${ctx.base}/odoo/action-${act}`); await q.waitForSelector('.modal .o_form_view, .o_form_view', { timeout: 30000 }); await q.waitForTimeout(900);
      if (label === 'Customer ledger') {
        await q.locator('div[name="code_id"] input').click(); await q.keyboard.type(`C${k}.24`, { delay: 30 }); await q.waitForTimeout(1500); await q.keyboard.press('Enter'); await q.waitForTimeout(800);
      }
      ctx.check(await q.getByRole('button', { name: 'Print directly' }).count() === 1 && await q.getByRole('button', { name: /^Excel$/ }).count() === 1,
        `P10 ${label}: View, PDF, Excel and Print directly`);
      await q.evaluate(() => { window.eiLastPrint = ''; });
      await q.getByRole('button', { name: 'Print directly' }).click(); await q.waitForTimeout(3000);
      ctx.check(rx.test(await q.evaluate(() => window.eiLastPrint || '')), `P11 ${label}: Print directly opens the print window on the report`, await q.evaluate(() => window.eiLastPrint || ''));
    }
    await fin.clean('P12 the report screens: no console, page or server errors');

    // ================================================================== a phone: the list buttons fit
    const ph = await new Session(ctx, browser, 'demo.trainer', 'demo', [390, 844], { timeout: 30000 }).start();
    await ph.page.goto(`${ctx.base}/odoo/action-ei_daybook.ei_daybook_cash_action`); await ph.page.waitForTimeout(2500);
    const fit = await ph.page.evaluate(() => { const g = document.querySelector('.ei-listprint'); if (!g) return null; const r = g.getBoundingClientRect();
      return { right: r.right, w: innerWidth, side: document.scrollingElement.scrollWidth > document.documentElement.clientWidth + 2 }; });
    ctx.check(fit && fit.right <= fit.w + 1 && !fit.side, 'P13 on a phone the three buttons fit (icons), nothing scrolls sideways', JSON.stringify(fit));
    await ctx.shot(ph.page, '40_phone_list_buttons');
    await s.clean('P14 lists and cash book printing: no console, page or server errors', m0);
    await ph.close(); await fin.close(); await s.close();
    await admin.rpc('ei.approval.policy', 'set_all', [true]);
    await admin.close();
  },
};
