// The client's daily reports of 16 Dec 2026 in a real browser: Reports > Daily reports (old format) holds the six new reports, and
// each one opens, shows on screen, downloads its PDF and Excel and opens the print window, with the figures of a small synthetic day
// (DEMO codes, no client data): one sold coil, a cash receipt into the SAFE, a cash payment out of it and an online receipt.
module.exports = {
  name: '43 Dec 16: the six daily reports (old format) on screen, PDF, Excel and Print directly',
  async run(ctx, browser) {
    const { Session } = require('../lib');
    const fs = require('fs');
    const stamp = String(Date.now()).slice(-6), k = stamp.slice(-3), G = `7${k}`;       // one code group of our own: 7xxx
    const admin = await new Session(ctx, browser, 'admin', 'admin', [1366, 768], { timeout: 30000 }).start();
    await admin.rpc('ei.approval.policy', 'set_all', [false]);
    const batch = await admin.rpc('ei.import.batch', 'create', [{ name: `DEMO daily reports ${stamp}` }]);
    const code = async (c, sheet, name) => admin.rpc('ei.legacy.code', 'create', [{ legacy_code: c, source_sheet: sheet, source_sheet_key: sheet,
      source_row: 0, original_name: name, batch_id: batch, verification_status: 'approved' }]);
    const ids = {
      safe: await code(`${G}.01`, 'BANK', `DEMO SAFE ${stamp}`), bank: await code(`${G}.02`, 'BANK', `DEMO BANK ${stamp}`),
      cust: await code(`${G}.09`, 'CUSTOMER', `DEMO ALPHA ${stamp}`), cust2: await code(`${G}.10`, 'CUSTOMER', `DEMO BRAVO ${stamp}`),
      t: await code(`${G}.12`, 'FOR PURCHASE', `DEMO MILL PUR & SLS ${stamp}`), p: await code(`${G}.84`, 'PROFIT & LOSS', `DEMO P&L ${stamp}`),
      exp: await code(`${G}.30`, 'EXPENSES', `DEMO EXPENSES ${stamp}`),
    };
    const mill = await admin.rpc('res.partner', 'create', [{ name: `DEMO REPORT MILL ${stamp}`, is_company: true, ei_is_supplier_mill: true }]);
    const buyer = await admin.rpc('res.partner', 'create', [{ name: `DEMO REPORT BUYER ${stamp}`, is_company: true, ei_is_purchase_in: true }]);
    await admin.rpc('ei.legacy.code', 'write', [[ids.t], { mill_partner_id: mill, buyer_partner_id: buyer }]);
    const ton = (await admin.rpc('ir.model.data', 'search_read', [[['module', '=', 'uom'], ['name', '=', 'product_uom_ton']], ['res_id']]))[0].res_id;
    const item = await admin.rpc('product.product', 'create', [{ name: `DEMO GP 0.50X1219 ${stamp}`, uom_id: ton }]);
    const today = await admin.page.evaluate(() => { const n = new Date(), z = (x) => String(x).padStart(2, '0'); return `${n.getFullYear()}-${z(n.getMonth() + 1)}-${z(n.getDate())}`; });
    const da = await admin.rpc('ei.feeding.desk', 'da_create', [{ name: `DEMO-SEG-${stamp}`, date: today }]);
    await admin.rpc('ei.feeding.desk', 'save_line', [da, false, { product_id: item, weight_kg: '1000', method: 'direct_no_commission', purchase_rate: '200000',
      sale_rate: '210000', customer_code_id: ids.cust, trade_code_id: ids.t, pl_code_id: ids.p, grade: 'PRIME', thickness: '', width: '', segment: `S${k}`,
      sales_date: today, basic_rate: '' }]);
    await admin.rpc('ei.feeding.desk', 'submit', [da]);
    const book = (kind, vals) => admin.rpc('ei.daybook.desk', 'desk_save', [kind, false, { date: today, ...vals }, true]);
    await book('cash', { amount: 150000, credit_code_id: ids.cust, debit_code_id: ids.safe, credit_narration: `RECEIVED ${stamp}`, chq_no: '0000000807' });
    await book('cash', { amount: 2600, credit_code_id: ids.safe, debit_code_id: ids.exp, credit_narration: `PAID SPICES ${stamp}` });
    await book('online', { amount: 40000, credit_code_id: ids.cust2, debit_code_id: ids.bank, credit_narration: `RAAST ${stamp}` });

    const p = admin.page; const m0 = admin.mark();
    const download = async (name) => {
      const [dl] = await Promise.all([p.waitForEvent('download', { timeout: 90000 }), p.locator('.modal-footer').getByRole('button', { name, exact: true }).click()]);
      return { name: dl.suggestedFilename(), buf: fs.readFileSync(await dl.path()) };
    };
    const xlsxText = (buf) => { const z = require('zlib'); let out = ''; let i = 0;
      while ((i = buf.indexOf(Buffer.from([0x50, 0x4b, 0x03, 0x04]), i)) >= 0) {
        const method = buf.readUInt16LE(i + 8), csize = buf.readUInt32LE(i + 18), nlen = buf.readUInt16LE(i + 26), xlen = buf.readUInt16LE(i + 28);
        const nm = buf.slice(i + 30, i + 30 + nlen).toString(); const data = buf.slice(i + 30 + nlen + xlen, i + 30 + nlen + xlen + csize);
        if (nm.startsWith('xl/')) { try { out += method === 8 ? z.inflateRawSync(data).toString() : data.toString(); } catch { /* not text */ } }
        i += 30 + nlen + xlen + csize; }
      return out; };
    const pick = async (field, text) => {
      const inp = p.locator(`.modal div[name="${field}"] input`); await inp.click(); await inp.fill(''); await p.keyboard.type(text, { delay: 25 });
      await p.waitForTimeout(1500); await p.locator('.o-autocomplete--dropdown-item').filter({ hasText: text }).first().click(); await p.waitForTimeout(500);
    };
    const setText = async (field, text) => { const inp = p.locator(`.modal div[name="${field}"] input`); await inp.click(); await inp.fill(String(text)); await inp.press('Tab'); };

    // the menu
    await p.goto(`${ctx.base}/odoo/action-ei_daybook.ei_daily_cashbook_action`); await p.waitForSelector('.modal .o_form_view', { timeout: 30000 });
    const menu = await admin.rpc('ir.ui.menu', 'search_read', [[['parent_id.name', '=', 'Daily reports (old format)']], ['name']]);
    const names = menu.map((x) => x.name);
    const want = ['Order request', 'DA / contract (DO wise, segment wise)', 'Daily cashbook', 'Receivables', 'Final balances of code groups',
      'Final balances of code 5', 'Customer ledger', 'Customer number of days', 'Daily level report summary'];
    ctx.check(want.every((n) => names.includes(n)),
    'R00 Reports > Daily reports (old format) lists the order request, DA segment, cashbook, receivables, code balances, ledger, days and level summary', names.join(' | '));

    const reports = [
      ['ei_daily_cashbook_action', 'Daily cashbook', 'report_daily_cashbook', async () => { await p.locator('.modal div[name="book"] input[data-value="combine"]').check().catch(() => p.getByText('Combine (Cashbook first, then Online)').click()); await pick('safe_code_id', `${G}.01`); },
        [`RECEIVED ${stamp}`, '0000000807', 'BALANCE CARRIED FORWARD', `RAAST ${stamp}`], ['RECEIVED', 'RAAST']],
      ['ei_receivables_action', 'Receivables', 'report_receivables', async () => { await p.locator('.modal div[name="order"] input[data-value="code"]').check().catch(() => null); },
        [`DEMO ALPHA ${stamp}`, `DEMO BRAVO ${stamp}`], [`DEMO ALPHA ${stamp}`]],
      ['ei_group_balances_action', 'Final balances of code groups', 'report_group_balances', async () => { await setText('groups', G); },
        [`${G}.01`, 'GROUP TOTAL', '147400'], [`${G}.01`]],
      ['ei_level_summary_action', 'Daily level summary', 'report_level_summary', async () => { await setText('level_start', G); await setText('level_end', G); await pick('safe_code_id', `${G}.01`); },
        [`${G}.30`, '2,600', `${G}.09`], [`${G}.30`]],
      ['ei_customer_days_action', 'Customer number of days', 'report_customer_days', async () => { await pick('code_id', `${G}.09`); },
        ['60,000'], [`${G}.09`]],
      ['ei_segment_action', 'DA segment report', 'report_segment', async () => { await setText('segment', `S${k}`); },
        [`DEMO-SEG-${stamp}`, '210000.00', '200000.00', '10000.00', 'DIFF. 0'], [`DEMO-SEG-${stamp}`]],
    ];
    for (const [act, label, rep, fill, onScreen, inXlsx] of reports) {
      await p.goto(`${ctx.base}/odoo/action-ei_daybook.${act}`); await p.waitForSelector('.modal .o_form_view', { timeout: 30000 }); await p.waitForTimeout(800);
      await fill(); await p.waitForTimeout(600);
      const btns = await p.locator('.modal-footer button').allInnerTexts();
      ctx.check(['View on screen', 'Print (PDF)', 'Excel', 'Print directly'].every((b) => btns.some((x) => x.trim() === b)), `R01 ${label}: View on screen, Print (PDF), Excel, Print directly`, btns.join('|'));
      const pdf = await download('Print (PDF)');
      ctx.check(/\.pdf$/i.test(pdf.name) && pdf.buf.slice(0, 5).toString() === '%PDF-' && pdf.buf.length > 3000, `R02 ${label}: the PDF downloads`, `${pdf.name} ${pdf.buf.length}`);
      fs.writeFileSync(`${ctx.outDir}/43_${rep}.pdf`, pdf.buf);
      const x = await download('Excel');
      const xt = xlsxText(x.buf);
      ctx.check(/\.xlsx$/i.test(x.name) && inXlsx.every((t) => xt.includes(t.replace(/&/g, '&amp;'))), `R03 ${label}: the Excel file downloads and holds the rows`, `${x.name} ${inXlsx.filter((t) => !xt.includes(t))}`);
      await p.evaluate(() => { window.eiLastPrint = ''; });
      await p.locator('.modal-footer').getByRole('button', { name: 'Print directly', exact: true }).click(); await p.waitForTimeout(3000);
      const pr = await p.evaluate(() => window.eiLastPrint || '');
      ctx.check(new RegExp(`${rep}/\\d+`).test(pr), `R04 ${label}: Print directly opens the print window on the report`, pr);
      await p.locator('.modal-footer').getByRole('button', { name: 'View on screen', exact: true }).click();
      await p.waitForSelector('iframe, .o_report_iframe, .o_action', { timeout: 30000 }); await p.waitForTimeout(2500);
      let text = '';
      for (const f of p.frames()) { try { text += await f.locator('body').innerText(); } catch { /* detached */ } }
      ctx.check(onScreen.every((t) => text.includes(t)), `R05 ${label}: on screen shows the day's figures`, onScreen.filter((t) => !text.includes(t)).join(' | '));
      await ctx.shot(p, `43_${rep}`);
    }
    await admin.clean('R06 the six reports: no console, page or server errors', m0);
    await admin.close();
  },
};
