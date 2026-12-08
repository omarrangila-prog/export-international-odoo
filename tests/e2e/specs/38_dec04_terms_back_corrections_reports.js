// The client's 2-4 Dec 2026 requests in a real browser at the client's laptop window (1360x612, 100%) and on a phone:
// due terms 5/10/20/30/40/60 with the full date readable; the purchase value 1.274 x 202,379.164944 = 257,831.06; a DA taken back
// from approval and corrected after approval (amendment); a clear Back button (from a list, from a record opened on its own, from
// the feeding desk and the cash book); a cash book entry taken back and corrected after approval (reversal + new draft); the order
// request and the customer ledger shown on screen. Synthetic DEMO names and codes; results read back from the database.
module.exports = {
  name: '38 Dec 4: terms 30/40/60, Back, corrections (draft, waiting, approved), order request and customer ledger',
  async run(ctx, browser) {
    const { Session } = require('../lib');
    const stamp = String(Date.now()).slice(-6), W = `ZETA${stamp}`, DA = `DEMO-D4${stamp}`;
    const admin = await new Session(ctx, browser, 'admin', 'admin').start();
    await admin.rpc('ei.approval.policy', 'set_all', [true]);
    const one = async (model, domain, fields) => (await admin.rpc(model, 'search_read', [domain, fields], { limit: 1, order: 'id desc' }))[0];
    await admin.rpc('ir.config_parameter', 'set_str', ['ei_da_feeding.purchase_code_words',
      JSON.stringify({ mills: [[`\\b${W}\\b`, [`DEMO ${W} STEEL`]]], buyers: [['\\bHOMECO\\b', ['@company']]] })]);
    const formula = await one('ei.formula.definition', [['code', '=', 'ISL_ASML_DEALER_NET'], ['state', '=', 'approved']], ['id']);
    await admin.rpc('res.partner', 'create', [{ name: `DEMO ${W} STEEL MILLS LTD`, is_company: true, ei_is_supplier_mill: true, ei_feeding_formula_id: formula.id }]);
    const batch = await admin.rpc('ei.import.batch', 'create', [{ name: `DEMO 4 Dec ${stamp}` }]);
    const code = async (c, sheet, name) => {
      const id = await admin.rpc('ei.legacy.code', 'create', [{ legacy_code: c, source_sheet: sheet, source_sheet_key: sheet, source_row: 0, original_name: name, batch_id: batch }]);
      await admin.rpc('ei.legacy.code', 'write', [[id], { verification_status: 'approved' }], { context: { ei_system_write: true } }).catch(() => null);
      return id;
    };
    const k = stamp.slice(-3);
    const C = { t: `D9${k}.01`, p: `D6${k}.84`, safe: `S${k}.01`, cust: `C${k}.24` };
    await code(C.t, 'FOR PURCHASE', `DEMO ${W} HOMECO PUR & SLS`); await code(C.p, 'PROFIT & LOSS', `DEMO ${W} HOMECO P&L`);
    await code(C.safe, 'BANK', `DEMO SAFE ${stamp}`); await code(C.cust, 'CUSTOMER', `DEMO CASH PARTY ${stamp}`);
    const ton = (await one('ir.model.data', [['module', '=', 'uom'], ['name', '=', 'product_uom_ton']], ['res_id'])).res_id;
    await admin.rpc('product.product', 'create', [{ name: `DEMO CR 2.00X1219 ${stamp}`, uom_id: ton }]);

    const s = await new Session(ctx, browser, 'demo.contracts', 'demo', [1360, 612], { timeout: 30000, fdMore: false }).start();
    const p = s.page; const m0 = s.mark();
    const txt = async (sel) => (await p.locator(sel).allInnerTexts().catch(() => [])).join(' | ').replace(/\s+/g, ' ');
    const typeEnter = async (text) => { await p.keyboard.type(text, { delay: 20 }); await p.waitForTimeout(900); await p.keyboard.press('Enter'); await p.waitForTimeout(1300); };
    const pick = async (f, term) => {
      const b = p.locator(`.ei-fd-pick[data-f="${f}"] > button`);
      if (await b.count()) await b.click(); else await p.locator(`.ei-fd-pick[data-f="${f}"] .ei-fd-picked`).getByRole('button', { name: /^Change$/ }).first().click();
      await p.waitForSelector('#ei-fd-look'); await p.locator('#ei-fd-look').pressSequentially(term, { delay: 15 }); await p.keyboard.press('Enter'); await p.waitForTimeout(1500);
    };
    const daRec = (name) => one('ei.da', [['name', '=', name]], ['id', 'state', 'amendment_no', 'previous_id']);

    // ------------------------------------------------------------------ terms and the full-precision value
    await p.goto(`${ctx.base}/odoo/action-ei_da_feeding.action_ei_new_feeding`); await p.waitForSelector('#ei-fd-daname', { timeout: 30000 }); await p.waitForTimeout(600);
    await p.locator('.ei-fd-newhead .ei-dmy-in').first().fill('01/12/2026'); await p.locator('.ei-fd-newhead .ei-dmy-in').first().press('Tab');
    await p.locator('#ei-fd-daname').click(); await typeEnter(DA);
    await p.waitForSelector('#ei-fd-item', { timeout: 20000 });
    await p.locator('#ei-fd-item').click(); await typeEnter(`DEMO CR 2.00X1219 ${stamp}`); await p.keyboard.press('Enter'); await p.waitForTimeout(1300);   // 2nd Enter adds the new item (D07-01)
    await p.locator('#ei-fd-qty').fill('1.274');
    await p.getByRole('radio', { name: /Commission based/ }).click(); await p.waitForTimeout(300);
    await p.locator('.ei-fd-editor .ei-fd-rate input').first().fill('173272.80');
    await pick('customer_code', 'D.01'); await pick('trade_code', C.t); await pick('pl_code', C.p);
    await p.locator('.ei-fd-salesdate').fill('01/12/2026'); await p.locator('.ei-fd-salesdate').press('Tab'); await p.waitForTimeout(200);
    const terms = (await p.locator('.ei-fd-term').allInnerTexts()).map((x) => x.trim());
    ctx.check(JSON.stringify(terms) === JSON.stringify(['5 days', '10 days', '20 days', '30 days', '40 days', '60 days']), 'EXI2-029..034 six term buttons: 5, 10, 20, 30, 40, 60 days', terms.join(', '));
    const term = async (t) => { await p.locator('.ei-fd-term', { hasText: new RegExp(`^${t} days$`) }).click(); await p.waitForTimeout(250);
      return [await p.locator('.ei-fd-duedate').inputValue(), await txt('.ei-fd-duelong')]; };
    const t30 = await term(30), t40 = await term(40), t60 = await term(60);
    ctx.check(t30[0] === '31/12/2026' && t40[0] === '10/01/2027' && t60[0] === '30/01/2027', 'EXI2-032..034 30 / 40 / 60 days from the sales date 01/12/2026: 31/12/2026, 10/01/2027, 30/01/2027', `${t30[0]} ${t40[0]} ${t60[0]}`);
    ctx.check(/30 January 2027/.test(t60[1]) && /from .*01 December 2026/.test(t60[1]), 'EXI2-047 the chosen due date is written out in full (day, month, year)', t60[1]);
    const fs = await p.evaluate(() => parseFloat(getComputedStyle(document.querySelector('.ei-fd-duedate')).fontSize));
    ctx.check(fs >= 15, 'EXI2-047 the due date box is readable (font 15 px or more)', String(fs));
    await ctx.shot(p, '38_terms_30_40_60');
    await p.getByRole('button', { name: 'Save Entry' }).click(); await p.waitForTimeout(2200);
    const l1 = await one('ei.da.line', [['da_id.name', '=', DA]], ['purchase_rate', 'purchase_amount', 'mtl', 'due_date', 'pay_term_days']);
    ctx.check(l1 && l1.purchase_rate === 202379.16 && l1.purchase_amount === 257831.06 && l1.due_date === '2027-01-30' && l1.pay_term_days === 60,
      'EXI2-018/019 rate without commission 202,379.16; value 257,831.06 (full precision, not 257,831.05); due 30/01/2027 saved', JSON.stringify(l1));

    // ------------------------------------------------------------------ waiting for approval: taken back by its maker
    await p.getByRole('button', { name: /Submit for Approval/ }).click(); await p.waitForTimeout(2500);
    ctx.check((await daRec(DA)).state === 'under_review' && await p.locator('.ei-fd-withdraw').count() === 1, 'EXI2-110 submitted: "Take back to correct" is offered to its maker');
    await p.locator('.ei-fd-withdraw').click(); await p.waitForTimeout(2000);
    ctx.check((await daRec(DA)).state === 'draft' && await p.locator('.ei-fd-rename').count() === 1, 'EXI2-110 taken back: a draft again, editable', (await daRec(DA)).state);
    await p.getByRole('button', { name: /Submit for Approval/ }).click(); await p.waitForTimeout(2500);
    const rec = await daRec(DA);
    const req = await one('ei.approval.request', [['res_model', '=', 'ei.da'], ['res_id', '=', rec.id], ['state', '=', 'pending']], ['id']);
    let self = false; try { await s.rpc('ei.approval.request', 'decide', [req.id, 'approve', '']); } catch (e) { self = true; }
    const chk = await new Session(ctx, browser, 'demo.contractapprover', 'demo').start();
    await chk.rpc('ei.approval.request', 'decide', [req.id, 'approve', 'Checked']);
    ctx.check(self && (await daRec(DA)).state === 'approved', 'EXI2-111 the maker cannot approve the resubmitted DA; a different person does');

    // ------------------------------------------------------------------ approved: corrected by an amendment
    await p.goto(`${ctx.base}/odoo/action-ei_da_feeding.action_ei_da_feeding`); await p.waitForSelector('.ei-fd-darow', { timeout: 30000 });
    await p.locator('.ei-fd-darow', { hasText: DA }).first().click(); await p.waitForSelector('h2.ei-fd-daname');
    ctx.check(await p.locator('.ei-fd-correctbtn').count() === 1 && await p.locator('.ei-fd-howfix').count() === 1, 'EXI2-112 an approved DA offers "Correct this DA…" and says how to correct a mistake');
    p.once('dialog', (d) => d.accept('TEST: wrong basic rate').catch(() => {}));
    await p.locator('.ei-fd-correctbtn').click(); await p.waitForTimeout(2500);
    const am = await one('ei.da', [['name', '=', DA], ['amendment_no', '=', 1]], ['id', 'state', 'previous_id']);
    ctx.check(am && am.state === 'draft' && /amendment 1/.test(await txt('h2.ei-fd-daname')) && /correction of DA/.test(await txt('.ei-fd-amends')),
      'EXI2-112/116 the correction opens as a draft amendment with its coils; the approved DA is unchanged until it is approved', await txt('h2.ei-fd-daname'));
    await ctx.shot(p, '38_amendment_opened');
    await p.locator('.ei-fd-back').click(); await p.waitForTimeout(800);
    ctx.check(!(await p.locator('h2.ei-fd-daname').count()) && await p.locator('.ei-fd-darow').count() > 0, 'EXI2-122 "Back to entries" closes the DA and shows the list of entries');

    // ------------------------------------------------------------------ Back from a record (from its list, and opened on its own)
    const toList = async () => { await p.waitForSelector('.o_list_view, .o_kanban_view', { timeout: 30000 });
      if (!(await p.locator('.o_list_view').count())) { await p.locator('.o_switch_view.o_list').first().click(); }
      await p.waitForSelector('.o_list_view .o_data_row', { timeout: 30000 }); };
    await p.goto(`${ctx.base}/odoo/action-ei_contract_da.ei_da_action`); await toList();
    await p.locator('.o_data_row', { hasText: DA }).first().locator('.o_data_cell').first().click(); await p.waitForSelector('.o_form_view', { timeout: 20000 });
    const back1 = await txt('.ei-back-btn');
    ctx.check(/Back/.test(back1), 'EXI2-122 a record opened from its list shows a Back button in words', back1);
    await p.locator('.ei-back-btn').click(); await p.waitForSelector('.o_list_view, .o_kanban_view', { timeout: 20000 });
    ctx.check(await p.locator('.o_list_view .o_data_row, .o_kanban_record').count() > 0 && !(await p.locator('.o_form_view').count()), 'EXI2-122 Back returns to the list');
    await p.goto(`${ctx.base}/odoo/action-ei_contract_da.ei_da_action/${rec.id}`); await p.waitForSelector('.o_form_view', { timeout: 30000 }); await p.waitForTimeout(800);
    ctx.check(await p.locator('.ei-back-btn').count() === 1, 'EXI2-130 a record opened from a link also has Back', await txt('.o_control_panel_breadcrumbs'));
    await p.locator('.ei-back-btn').click(); await p.waitForSelector('.o_list_view, .o_kanban_view', { timeout: 20000 });
    ctx.check(await p.locator('.o_list_view, .o_kanban_view').count() === 1, 'EXI2-130 Back from a record opened on its own goes to its list, safely');
    await ctx.shot(p, '38_back_list');

    // ------------------------------------------------------------------ order request and customer ledger on screen
    await p.goto(`${ctx.base}/odoo/action-ei_daybook.ei_order_request_action`); await p.waitForSelector('.modal .o_form_view', { timeout: 30000 });
    await p.locator('.modal .o_field_widget[name="date"] input').fill('01/12/2026'); await p.keyboard.press('Tab');
    await p.waitForTimeout(400);
    await p.locator('.modal').getByRole('button', { name: 'View on screen' }).click();
    await p.waitForSelector('iframe', { timeout: 30000 }); await p.waitForTimeout(2500);
    const frame = p.frames().find((f) => /report\/html/.test(f.url()));
    const orq = frame ? (await frame.locator('body').innerText()).replace(/\s+/g, ' ') : '';
    ctx.check(/257,831\.06/.test(orq) && /202,379\.16/.test(orq) && new RegExp(`DEMO ${W} STEEL MILLS LTD`).test(orq) && /VALUE/.test(orq),
      'EXI2-001..019 order request on screen: the supplier sheet, rate without commission 202,379.16, value 257,831.06', orq.slice(0, 200));
    await ctx.shot(p, '38_order_request');
    await p.goto(`${ctx.base}/odoo/action-ei_daybook.ei_customer_ledger_action`); await p.waitForSelector('.modal .o_form_view', { timeout: 30000 });
    const cf = p.locator('.modal .o_field_widget[name="code_id"] input');
    await cf.fill('D.01'); await p.waitForSelector('.o-autocomplete--dropdown-item', { timeout: 15000 }); await p.waitForTimeout(500); await p.locator('.o-autocomplete--dropdown-item').first().click(); await p.waitForTimeout(600);
    await ctx.shot(p, '38_ledger_dialog');
    for (const [f, v] of [['date_from', '01/11/2026'], ['date_to', '31/12/2026']]) {
      const w = p.locator(`.modal .o_field_widget[name="${f}"]`); await w.click(); await p.waitForTimeout(300);
      await w.locator('input').first().fill(v); await p.keyboard.press('Tab'); await p.waitForTimeout(300); }
    await p.keyboard.press('Tab'); await p.waitForTimeout(300);
    await p.locator('.modal').getByRole('button', { name: 'View on screen' }).click();
    await p.waitForSelector('iframe', { timeout: 30000 }); await p.waitForTimeout(2500);
    const lf = p.frames().find((f) => /report\/html/.test(f.url()));
    const led = lf ? (await lf.locator('body').innerText()).replace(/\s+/g, ' ') : '';
    ctx.check(/Opening Bal\./.test(led) && /BAL\.AMOUNT/.test(led) && /PAYMENT DUE/.test(led) && /LIFTING DT/.test(led),
      'EXI2-050..080 customer ledger on screen with the old columns (DATE ... BAL.AMOUNT, DUE DATE, LIFTING DT) and PAYMENT DUE / NOT DUE', led.slice(0, 200));
    await ctx.shot(p, '38_customer_ledger');
    await s.clean('EXI2 the new screens are clean (no console, page or server errors)', m0);

    // ------------------------------------------------------------------ cash book: taken back, corrected after approval, Back
    const t = await new Session(ctx, browser, 'demo.trainer', 'demo', [1360, 612], { timeout: 30000 }).start();
    const q = t.page;
    const type = async (x) => { await q.keyboard.type(x, { delay: 15 }); await q.waitForTimeout(700); await q.keyboard.press('Enter'); await q.waitForTimeout(700); };
    await q.goto(`${ctx.base}/odoo/action-ei_daybook.ei_daybook_desk_cash`); await q.waitForSelector('.ei-db-form', { timeout: 30000 }); await q.waitForTimeout(800);
    await q.locator('#ei-db-date').fill('01/12/2026'); await q.locator('#ei-db-date').press('Enter'); await q.waitForTimeout(200);
    await type('45000'); await type(C.cust); await type(`CASH RECEIVED ${stamp}`); await type(C.safe); await type('');
    await q.locator('.ei-db-submit').click(); await q.waitForTimeout(2000);
    const ent = () => one('ei.daybook.entry', [['credit_narration', '=', `CASH RECEIVED ${stamp}`]], ['id', 'state', 'reversal_id', 'name']);
    let e1 = await ent();
    ctx.check(e1 && e1.state === 'submitted' && await q.locator('.ei-db-table tbody tr', { hasText: e1.name }).locator('.ei-db-withdraw').count() === 1,
      'EXI2-110 cash book: an entry waiting for approval offers "Take back"', JSON.stringify(e1));
    await q.locator('.ei-db-table tbody tr', { hasText: e1.name }).locator('.ei-db-withdraw').click(); await q.waitForTimeout(1800);
    e1 = await ent();
    ctx.check(e1.state === 'draft' && await q.locator('#ei-db-amount').isEnabled(), 'EXI2-110 taken back: a draft again, open to correct', e1.state);
    await q.locator('#ei-db-amount').fill('46000'); await q.locator('.ei-db-submit').click(); await q.waitForTimeout(2000);
    const rq = await one('ei.approval.request', [['res_model', '=', 'ei.daybook.entry'], ['res_id', '=', e1.id], ['state', '=', 'pending']], ['id', 'approver_id']);
    const login = { 'DEMO Bankapprover': 'demo.bankapprover', 'DEMO Finance': 'demo.finance' }[rq.approver_id && rq.approver_id[1]] || 'demo.cashapprover';
    const ap = await new Session(ctx, browser, login, 'demo').start();
    await ap.rpc('ei.approval.request', 'decide', [rq.id, 'approve', 'Checked']).catch(async () => admin.rpc('ei.approval.request', 'decide', [rq.id, 'approve', 'Checked']));
    e1 = await ent();
    ctx.check(e1.state === 'approved', 'EXI2-153 a different person approves the corrected entry', e1.state);
    // correcting an approved entry is a checker's reversal: done here by the approver on the same screen
    const aq = ap.page;
    await aq.goto(`${ctx.base}/odoo/action-ei_daybook.ei_daybook_desk_cash`); await aq.waitForSelector('.ei-db-table', { timeout: 30000 }); await aq.waitForTimeout(800);
    aq.once('dialog', (d) => d.accept('TEST: wrong amount, it was 47,000').catch(() => {}));
    await aq.locator('.ei-db-table tbody tr', { hasText: e1.name }).locator('.ei-db-correct').click(); await aq.waitForTimeout(2500);
    const after = await one('ei.daybook.entry', [['id', '=', e1.id]], ['id', 'state', 'reversal_id', 'name']);
    const nd = await one('ei.daybook.entry', [['corrects_id', '=', e1.id]], ['id', 'state', 'amount']);
    ctx.check(after.state === 'reversed' && after.reversal_id && nd && nd.state === 'draft' && nd.amount === 46000 && /This draft corrects/.test((await aq.locator('.ei-db-form').innerText())),
      'EXI2-113 an approved entry: Correct… reverses it (both kept) and opens a new draft with the same details to fix', JSON.stringify({ after, nd }));
    await ctx.shot(aq, '38_cash_corrected');
    ctx.check(await q.locator('.ei-db-back').count() === 1, 'EXI2-124/125 the cash book has a Back button');
    await q.locator('#ei-db-amount').fill('999'); q.once('dialog', (d) => d.dismiss().catch(() => {}));
    await q.locator('.ei-db-back').click(); await q.waitForTimeout(800);
    ctx.check(await q.locator('.ei-db-form').count() === 1 && (await q.locator('#ei-db-amount').inputValue()) === '999', 'EXI2-124 Back with typed work asks first; Cancel keeps the typed amount');

    // ------------------------------------------------------------------ phone: Back and the terms fit
    const ph = await new Session(ctx, browser, 'demo.contracts', 'demo', [390, 844], { timeout: 30000 }).start();
    await ph.page.goto(`${ctx.base}/odoo/action-ei_contract_da.ei_da_action/${rec.id}`); await ph.page.waitForSelector('.o_form_view', { timeout: 30000 }); await ph.page.waitForTimeout(900);
    const pb = await ph.page.evaluate(() => { const b = document.querySelector('.ei-back-btn'); if (!b) return null; const r = b.getBoundingClientRect();
      return { left: r.left, right: r.right, w: innerWidth, side: document.scrollingElement.scrollWidth > document.documentElement.clientWidth + 2 }; });
    ctx.check(pb && pb.left >= 0 && pb.right <= pb.w && !pb.side, 'EXI2-132 on a phone the Back button is on the screen; nothing scrolls sideways', JSON.stringify(pb));
    await ctx.shot(ph.page, '38_phone_back');
    await ph.close(); await ap.close(); await t.close(); await chk.close(); await s.close(); await admin.close();
  },
};
