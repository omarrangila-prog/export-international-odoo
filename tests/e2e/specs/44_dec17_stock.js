// Stock (reports 8-9; built the old system's way on 17 Dec 2026) in a real browser, DEMO codes only: a coil fed with a STOCK code as its
// Sales code goes into stock; on a DA whose Purchase code is that stock code the Coil No box says "from stock" and offers the coils still
// in it; the sale (a whole coil) links itself to the stock coil; Reports > Daily reports (old format) > Stock is the old stock sheet of
// the coils left, on screen, PDF, Excel and Print directly.
module.exports = {
  name: '44 Dec 17: stock in and out on the feeding screen, and the Stock report',
  async run(ctx, browser) {
    const { Session } = require('../lib');
    const fs = require('fs');
    const stamp = String(Date.now()).slice(-6), k = stamp.slice(-3), G = `6${k}`;
    const admin = await new Session(ctx, browser, 'admin', 'admin', [1366, 768], { timeout: 30000 }).start();
    await admin.rpc('ei.approval.policy', 'set_all', [false]);
    const batch = await admin.rpc('ei.import.batch', 'create', [{ name: `DEMO stock ${stamp}` }]);
    const code = async (c, sheet, name, more = {}) => admin.rpc('ei.legacy.code', 'create', [{ legacy_code: c, source_sheet: sheet, source_sheet_key: sheet,
      source_row: 0, original_name: name, batch_id: batch, verification_status: 'approved', ...more }]);
    const ids = {
      stock: await code(`${G}.05`, 'FOR PURCHASE', `DEMO STOCK ${stamp}`, { is_stock: true }), cust: await code(`${G}.09`, 'CUSTOMER', `DEMO ALPHA ${stamp}`),
      t: await code(`${G}.12`, 'FOR PURCHASE', `DEMO MILL PUR & SLS ${stamp}`), p: await code(`${G}.84`, 'PROFIT & LOSS', `DEMO P&L ${stamp}`),
    };
    const mill = await admin.rpc('res.partner', 'create', [{ name: `DEMO STOCK MILL ${stamp}`, is_company: true, ei_is_supplier_mill: true }]);
    const buyer = await admin.rpc('res.partner', 'create', [{ name: `DEMO STOCK BUYER ${stamp}`, is_company: true, ei_is_purchase_in: true }]);
    await admin.rpc('ei.legacy.code', 'write', [[ids.t, ids.stock], { mill_partner_id: mill, buyer_partner_id: buyer }]);
    const ton = (await admin.rpc('ir.model.data', 'search_read', [[['module', '=', 'uom'], ['name', '=', 'product_uom_ton']], ['res_id']]))[0].res_id;
    const item = await admin.rpc('product.product', 'create', [{ name: `DEMO GP 0.50X1219 ${stamp}`, uom_id: ton }]);
    const today = await admin.page.evaluate(() => { const n = new Date(), z = (x) => String(x).padStart(2, '0'); return `${n.getFullYear()}-${z(n.getMonth() + 1)}-${z(n.getDate())}`; });
    const coilNo = `DEMO-C${stamp}`;
    const coilNo2 = `DEMO-D${stamp}`;
    const line = (cust, trade, kg, buy, sell, no = coilNo) => ({ product_id: item, weight_kg: kg, method: 'direct_no_commission', purchase_rate: buy, sale_rate: sell,
      customer_code_id: cust, trade_code_id: trade, pl_code_id: ids.p, grade: 'PRIME', thickness: '', width: '', coil_no: no, sales_date: today, basic_rate: '' });
    const daIn = await admin.rpc('ei.feeding.desk', 'da_create', [{ name: `DEMO-STKIN-${stamp}`, date: today }]);
    await admin.rpc('ei.feeding.desk', 'save_line', [daIn, false, line(ids.stock, ids.t, '5000', '200000', '205000')]);
    await admin.rpc('ei.feeding.desk', 'save_line', [daIn, false, line(ids.stock, ids.t, '3000', '200000', '205000', coilNo2)]);
    await admin.rpc('ei.feeding.desk', 'submit', [daIn]);
    const inState = (await admin.rpc('ei.da', 'read', [[daIn], ['state']]))[0].state;
    ctx.check(inState === 'approved', 'S00 a coil with the stock code as its Sales code is approved without a customer (into stock)', inState);
    const offered = await admin.rpc('ei.feeding.desk', 'code_search', ['customer', `${G}.05`]);
    ctx.check(offered.some((c) => c.id === ids.stock && c.stock), 'S01 the Sales code list offers the stock code', JSON.stringify(offered.map((c) => c.code)));
    const daOut = await admin.rpc('ei.feeding.desk', 'da_create', [{ name: `DEMO-STKOUT-${stamp}`, date: today }]);
    await admin.rpc('ei.feeding.desk', 'save_line', [daOut, false, line(ids.cust, ids.stock, '5000', '205000', '215000')]);   // a coil is sold whole

    // the feeding screen: the sale's Coil No box says where the coil comes from and offers the coils in that stock
    const p = admin.page; const m0 = admin.mark();
    await p.goto(`${ctx.base}/odoo/action-ei_da_feeding.action_ei_da_feeding`); await p.waitForSelector('.ei-fd-darow', { timeout: 30000 });
    await p.locator('.ei-fd-darow', { hasText: `DEMO-STKOUT-${stamp}` }).first().click(); await p.waitForSelector('.ei-fd-table', { timeout: 30000 });
    await p.locator('.ei-fd-table').getByRole('button', { name: 'Edit', exact: true }).first().click();
    await p.waitForSelector('#ei-fd-coil', { timeout: 20000 }); await p.waitForTimeout(1500);
    const box = await p.evaluate(() => {
      const inp = document.querySelector('#ei-fd-coil'), lab = inp.closest('label'), dl = document.getElementById(inp.getAttribute('list') || '-');
      return { label: lab.querySelector('span').innerText, list: inp.getAttribute('list'), options: dl ? [...dl.options].map((o) => [o.value, o.textContent]) : [],
        hint: (lab.querySelector('.ei-fd-stockhint') || {}).innerText || '' };
    });
    ctx.check(box.label.includes(`(from stock ${G}.05)`), 'S02 Coil No says the coil comes from the stock code', box.label);
    ctx.check(box.list === 'ei-fd-stocklist' && box.options.some(([v, t]) => v === coilNo && t.includes('5.000 MTL left')),
      'S03 the Coil No box offers the coils in that stock, with what is left', JSON.stringify(box.options));
    ctx.check(/2 coil\(s\) in stock/.test(box.hint), 'S04 a short line says how many coils are in that stock', box.hint);
    await ctx.shot(p, '44_feeding_from_stock');
    await p.keyboard.press('Escape');
    await admin.rpc('ei.feeding.desk', 'submit', [daOut]);
    const out = await admin.rpc('ei.da.line', 'search_read', [[['da_id', '=', daOut]], ['from_stock_line_id', 'customer_id']]);
    const src = await admin.rpc('ei.da.line', 'search', [[['da_id', '=', daIn], ['coil_no', '=', coilNo]]]);
    ctx.check(out.length === 1 && out[0].from_stock_line_id && out[0].from_stock_line_id[0] === src[0], 'S05 the sale links itself to the stock coil by its number', JSON.stringify(out));

    // the report
    const download = async (name) => {
      const [dl] = await Promise.all([p.waitForEvent('download', { timeout: 90000 }), p.locator('.modal-footer').getByRole('button', { name, exact: true }).click()]);
      return { name: dl.suggestedFilename(), buf: fs.readFileSync(await dl.path()) };
    };
    const menu = await admin.rpc('ir.ui.menu', 'search_read', [[['parent_id.name', '=', 'Daily reports (old format)'], ['name', '=', 'Stock']], ['name']]);
    ctx.check(menu.length === 1, 'S06 Reports > Daily reports (old format) lists Stock');
    await p.goto(`${ctx.base}/odoo/action-ei_daybook.ei_stock_report_action`); await p.waitForSelector('.modal .o_form_view', { timeout: 30000 }); await p.waitForTimeout(800);
    await p.locator('.modal div[name="stock_code_id"] label', { hasText: `DEMO STOCK ${stamp}` }).first().click(); await p.waitForTimeout(600);
    const btns = await p.locator('.modal-footer button').allInnerTexts();
    ctx.check(['View on screen', 'Print (PDF)', 'Excel', 'Print directly'].every((b) => btns.some((x) => x.trim() === b)), 'S07 Stock: View on screen, Print (PDF), Excel, Print directly', btns.join('|'));
    const pdf = await download('Print (PDF)');
    ctx.check(/\.pdf$/i.test(pdf.name) && pdf.buf.slice(0, 5).toString() === '%PDF-' && pdf.buf.length > 3000, 'S08 Stock: the PDF downloads', `${pdf.name} ${pdf.buf.length}`);
    fs.writeFileSync(`${ctx.outDir}/44_report_stock.pdf`, pdf.buf);
    const x = await download('Excel');
    ctx.check(/\.xlsx$/i.test(x.name) && x.buf.length > 3000, 'S09 Stock: the Excel file downloads', `${x.name} ${x.buf.length}`);
    await p.evaluate(() => { window.eiLastPrint = ''; });
    await p.locator('.modal-footer').getByRole('button', { name: 'Print directly', exact: true }).click(); await p.waitForTimeout(3000);
    const pr = await p.evaluate(() => window.eiLastPrint || '');
    ctx.check(/report_stock\/\d+/.test(pr), 'S10 Stock: Print directly opens the print window on the report', pr);
    await p.locator('.modal-footer').getByRole('button', { name: 'View on screen', exact: true }).click();
    await p.waitForSelector('iframe, .o_report_iframe, .o_action', { timeout: 30000 }); await p.waitForTimeout(2500);
    let text = '';
    for (const f of p.frames()) { try { text += await f.locator('body').innerText(); } catch { /* detached */ } }
    const want = [`DEMO STOCK ${stamp}`, `${G}.05`, coilNo2, '3.000', '615000', 'PAYMENT DUE', 'M/DAYS', 'LIFTING DT'];
    ctx.check(want.every((t) => text.includes(t)) && !text.includes(coilNo), 'S11 on screen, as the old stock sheet: the coil still in stock (3.000 MTL, 615000); the sold coil has left it',
      want.filter((t) => !text.includes(t)).join(' | ') + (text.includes(coilNo) ? ' | sold coil still listed' : ''));
    await ctx.shot(p, '44_report_stock');
    // single-entry cash book (client, 19 Dec 2026): one party code, the empty side is the SAFE
    const safe = await code(`${G}.01`, 'BANK', `DEMO SAFE ${stamp}`);
    const before = await admin.rpc('ir.config_parameter', 'get_str', ['ei_daybook.cash_in_hand_code']);
    await admin.rpc('ir.config_parameter', 'set_str', ['ei_daybook.cash_in_hand_code', `${G}.01`]);
    await p.goto(`${ctx.base}/odoo/action-ei_daybook.ei_daybook_desk_cash`); await p.waitForSelector('.ei-db-form', { timeout: 30000 }); await p.waitForTimeout(800);
    const hint = await p.locator('.ei-db-safehint').first().innerText().catch(() => '');
    ctx.check(hint.includes(`empty = ${G}.01 DEMO SAFE ${stamp}`), 'S13 Cash Book says the code box left empty is the SAFE', hint);
    await ctx.shot(p, '44_cashbook_single_entry');
    const r = await admin.rpc('ei.daybook.desk', 'desk_save', ['cash', false, { date: today, amount: 1000, credit_code_id: ids.cust, credit_narration: `DEMO ONE SIDE ${stamp}` }, false]);
    const e = (await admin.rpc('ei.daybook.entry', 'read', [[r.entry.id], ['debit_code_id']]))[0];
    ctx.check(e.debit_code_id && e.debit_code_id[0] === safe, 'S14 a cash entry with one party code gets the SAFE on its other side', JSON.stringify(e));
    await admin.rpc('ei.daybook.entry', 'unlink', [[r.entry.id]]);
    await admin.rpc('ir.config_parameter', 'set_str', ['ei_daybook.cash_in_hand_code', before || '']);
    await admin.clean('S12 stock: no console, page or server errors', m0);
    await admin.close();
  },
};
