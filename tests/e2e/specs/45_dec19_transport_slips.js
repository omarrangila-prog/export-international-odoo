// 19 Dec 2026 round in a real browser, DEMO codes only:
//  * 8.09 Recovery of Transport: the coil editor has Transport / MTL (with the code it is credited to) and shows the P&L per MTL after
//    transport; it saves; the coil list shows it; the DA segment report has the fourth line, each line rounded on its own (DIFF 1 on the
//    client's figures of DO 166810NOV);
//  * Payment slips: Daily Entries > Payment slips (WhatsApp) opens; a slip picture is uploaded on the form; Prepare the entry makes a draft
//    Online Feeding entry with the picture; Yes sends it (after a confirm).
module.exports = {
  name: '45 Dec 19: transport line on the DA, payment slip agent screen',
  async run(ctx, browser) {
    const { Session } = require('../lib');
    const stamp = String(Date.now()).slice(-6), k = stamp.slice(-3), G = `7${k}`;
    const admin = await new Session(ctx, browser, 'admin', 'admin', [1366, 768], { timeout: 30000 }).start();
    await admin.rpc('ei.approval.policy', 'set_all', [false]);
    const batch = await admin.rpc('ei.import.batch', 'create', [{ name: `DEMO transport ${stamp}` }]);
    const code = async (c, sheet, name, more = {}) => admin.rpc('ei.legacy.code', 'create', [{ legacy_code: c, source_sheet: sheet, source_sheet_key: sheet,
      source_row: 0, original_name: name, batch_id: batch, verification_status: 'approved', ...more }]);
    const ids = {
      cust: await code(`${G}.09`, 'CUSTOMER', `DEMO TUFAIL ${stamp}`), t: await code(`${G}.12`, 'FOR PURCHASE', `DEMO MILL PUR & SLS ${stamp}`),
      p: await code(`${G}.84`, 'PROFIT & LOSS', `DEMO P&L ${stamp}`), tr: await code(`${G}.88`, 'EXPENSES', `DEMO RECOVERY OF TRANSPORT ${stamp}`),
      bank: await code(`${G}.01`, 'BANK', `DEMO BANK 0102-${k}9 ${stamp}`),
    };
    const mill = await admin.rpc('res.partner', 'create', [{ name: `DEMO T MILL ${stamp}`, is_company: true, ei_is_supplier_mill: true }]);
    const buyer = await admin.rpc('res.partner', 'create', [{ name: `DEMO T BUYER ${stamp}`, is_company: true, ei_is_purchase_in: true }]);
    await admin.rpc('ei.legacy.code', 'write', [[ids.t], { mill_partner_id: mill, buyer_partner_id: buyer }]);
    const before = await admin.rpc('ir.config_parameter', 'get_str', ['ei_da_feeding.transport_code']);
    await admin.rpc('ir.config_parameter', 'set_str', ['ei_da_feeding.transport_code', `${G}.88`]);
    const ton = (await admin.rpc('ir.model.data', 'search_read', [[['module', '=', 'uom'], ['name', '=', 'product_uom_ton']], ['res_id']]))[0].res_id;
    const item = await admin.rpc('product.product', 'create', [{ name: `DEMO CR 0.30X1219 ${stamp}`, uom_id: ton }]);
    const today = await admin.page.evaluate(() => { const n = new Date(), z = (x) => String(x).padStart(2, '0'); return `${n.getFullYear()}-${z(n.getMonth() + 1)}-${z(n.getDate())}`; });
    const da = await admin.rpc('ei.feeding.desk', 'da_create', [{ name: `DEMO-TR-${stamp}`, date: today }]);
    await admin.rpc('ei.feeding.desk', 'save_line', [da, false, { product_id: item, weight_kg: '7312', method: 'direct_no_commission', purchase_rate: '234763.98',
      sale_rate: '263809.04', customer_code_id: ids.cust, trade_code_id: ids.t, pl_code_id: ids.p, grade: 'PRIME', thickness: '', width: '', coil_no: `DEMO-T${stamp}`,
      sales_date: today, basic_rate: '' }]);

    const p = admin.page; const m0 = admin.mark();
    await p.goto(`${ctx.base}/odoo/action-ei_da_feeding.action_ei_da_feeding`); await p.waitForSelector('.ei-fd-darow', { timeout: 30000 });
    await p.locator('.ei-fd-darow', { hasText: `DEMO-TR-${stamp}` }).first().click(); await p.waitForSelector('.ei-fd-table', { timeout: 30000 });
    await p.locator('.ei-fd-table').getByRole('button', { name: 'Edit', exact: true }).first().click();
    await p.waitForSelector('.ei-fd-transport', { timeout: 20000 }); await p.waitForTimeout(1200);
    const hint = await p.locator('.ei-fd-transporthint').first().innerText().catch(() => '');
    ctx.check(hint.includes(`${G}.88`) && hint.includes('RECOVERY OF TRANSPORT'), 'T01 Transport / MTL says which code it is credited to', hint);
    await p.locator('.ei-fd-transport').fill('10500'); await p.waitForTimeout(1500);
    const net = await p.locator('.ei-fd-plnet').first().innerText().catch(() => '');
    ctx.check(net.replace(/,/g, '').includes('18545.06'), 'T02 the answer shows the P&L per MTL after transport (18,545.06)', net);
    await ctx.shot(p, '45_transport_editor');
    await p.locator('.ei-fd-savebtn').click(); await p.waitForTimeout(2500);
    const l = (await admin.rpc('ei.da.line', 'search_read', [[['da_id', '=', da]], ['transport_rate', 'transport_code_id']]))[0];
    ctx.check(l.transport_rate === 10500 && l.transport_code_id && l.transport_code_id[0] === ids.tr, 'T03 the coil saves its transport and the transport code', JSON.stringify(l));
    await p.waitForSelector('.ei-fd-rowtransport', { timeout: 15000 }).catch(() => null);
    const row = await p.locator('.ei-fd-rowtransport').first().innerText().catch(() => '');
    ctx.check(row.includes('10,500.00'), 'T04 the coil list shows the transport', row);
    await admin.rpc('ei.feeding.desk', 'submit', [da]);
    const w = await admin.rpc('ei.segment.report', 'create', [{ date_from: today, date_to: today, trade_code_id: ids.t }]);
    const seg = await admin.rpc('ei.segment.report', 'report_data', [[w]]);
    const b = seg.groups[0].blocks[0];
    ctx.check(JSON.stringify(b.rows.map((r) => [r.code, r.de, r.cr])) === JSON.stringify([[`${G}.09`, 1928972, 0], [`${G}.12`, 0, 1716594], [`${G}.84`, 0, 135601], [`${G}.88`, 0, 76776]])
      && b.diff === 1, 'T05 the segment report: four lines, each rounded on its own, DIFF 1 (as the old print)', JSON.stringify(b.rows.map((r) => [r.code, r.de, r.cr])) + ` diff ${b.diff}`);
    await admin.rpc('ir.config_parameter', 'set_str', ['ei_da_feeding.transport_code', before || '']);

    // payment slips
    const menu = await admin.rpc('ir.ui.menu', 'search_read', [[['name', '=', 'Payment slips (WhatsApp)']], ['name']]);
    ctx.check(menu.length === 1, 'T06 Daily Entries lists Payment slips (WhatsApp)');
    await p.goto(`${ctx.base}/odoo/action-ei_slip_agent.ei_payment_slip_action`); await p.waitForSelector('.o_list_button_add, .o_view_nocontent', { timeout: 30000 });
    await p.locator('.o_list_button_add').first().click(); await p.waitForSelector('.o_form_view div[name="image"]', { timeout: 30000 });
    const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8DwHwAFBQIAX8jx0gAAAABJRU5ErkJggg==', 'base64');
    await p.locator('.o_form_view div[name="image"] input[type=file]').setInputFiles({ name: `slip-${stamp}.png`, mimeType: 'image/png', buffer: png });
    await p.waitForTimeout(1500);
    await p.locator('.o_form_view div[name="sender_phone"] input').fill(`0300${stamp}1`);
    await p.locator('.o_form_button_save').first().click(); await p.waitForTimeout(2000);
    const slip = (await admin.rpc('ei.payment.slip', 'search_read', [[['sender_phone', '=', `0300${stamp}1`]], ['id', 'name', 'image_sha256', 'state']]))[0];
    ctx.check(slip && slip.image_sha256 && slip.image_sha256.length === 64, 'T07 a slip picture uploaded on the form is kept', JSON.stringify(slip));
    await admin.rpc('ei.payment.slip', 'write', [[slip.id], { amount: 250000, slip_date: today, reference: `DEMO-TID-${stamp}`, credit_code_id: ids.cust, debit_code_id: ids.bank }]);
    await p.reload(); await p.waitForSelector('.o_form_view button[name="action_prepare"]', { timeout: 30000 });
    await p.locator('button[name="action_prepare"]').click(); await p.waitForSelector('button[name="action_yes"]', { timeout: 20000 });
    let s = (await admin.rpc('ei.payment.slip', 'read', [[slip.id], ['state', 'entry_id']]))[0];
    const e = s.entry_id && (await admin.rpc('ei.daybook.entry', 'read', [[s.entry_id[0]], ['state', 'amount', 'proof_ref', 'attachment_count']]))[0];
    ctx.check(s.state === 'prepared' && e && e.state === 'draft' && e.amount === 250000 && e.proof_ref === `DEMO-TID-${stamp}` && e.attachment_count === 1,
      'T08 Prepare the entry: a draft Online Feeding entry with the slip attached, nothing sent', JSON.stringify({ s, e }));
    await ctx.shot(p, '45_slip_prepared');
    await p.locator('button[name="action_yes"]').click(); await p.waitForSelector('.modal-footer .btn-primary', { timeout: 10000 });
    await p.locator('.modal-footer .btn-primary').first().click(); await p.waitForTimeout(2500);
    s = (await admin.rpc('ei.payment.slip', 'read', [[slip.id], ['state']]))[0];
    const e2 = (await admin.rpc('ei.daybook.entry', 'read', [[e.id], ['state']]))[0];
    ctx.check(s.state === 'sent' && ['submitted', 'approved'].includes(e2.state), 'T09 Yes (after the confirm) sends the entry', `${s.state} ${e2.state}`);
    await admin.clean('T10 transport and slips: no console, page or server errors', m0);
    await admin.close();
  },
};
