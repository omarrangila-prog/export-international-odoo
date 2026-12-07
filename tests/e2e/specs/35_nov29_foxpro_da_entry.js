// The client's 29 Nov 2026 brief, in a real browser at the client's laptop window (1360x612, 100%): a new DA starts with DATE and
// DA NO only (no Supplier / Purchased By / Sold To first); the coil is fed in the FoxPro order (item, Edit details, quantity, basic rate,
// LESS/ON, sales / purchase / P&L codes, sales date, due date, segment); Coil No may stay empty; the mill and the buyer come from the
// purchase code and Commission based stays available after the codes; Save, reopen, Edit DA No, Copy Previous, Submit, a different
// person approves, and the sale is in Due Payments only from its due date. Synthetic DEMO names and codes; results read from the database.
module.exports = {
  name: '35 Nov 29: DA with date and number only, FoxPro fields, optional coil no, codes give the mill, due date, approval',
  async run(ctx, browser) {
    const { Session } = require('../lib');
    const stamp = String(Date.now()).slice(-6), W = `ZETA${stamp}`, DA = `DEMO-4003${stamp}NO`;
    const admin = await new Session(ctx, browser, 'admin', 'admin').start();
    await admin.rpc('ei.approval.policy', 'set_all', [true]);
    const one = async (model, domain, fields) => (await admin.rpc(model, 'search_read', [domain, fields], { limit: 1, order: 'id desc' }))[0];
    // setup: which word of a purchase code means which mill (the client's real list ships in the private package only)
    await admin.rpc('ir.config_parameter', 'set_str', ['ei_da_feeding.purchase_code_words',
      JSON.stringify({ mills: [[`\\b${W}\\b`, [`DEMO ${W} STEEL`]]], buyers: [['\\bHOMECO\\b', ['@company']]] })]);
    const formula = await one('ei.formula.definition', [['code', '=', 'ISL_ASML_DEALER_NET'], ['state', '=', 'approved']], ['id']);
    const mill = await admin.rpc('res.partner', 'create', [{ name: `DEMO ${W} STEEL MILLS LIMITED`, is_company: true, ei_is_supplier_mill: true, ei_feeding_formula_id: formula.id }]);
    const batch = await admin.rpc('ei.import.batch', 'create', [{ name: `DEMO 29 Nov ${stamp}` }]);
    const code = async (c, sheet, name) => admin.rpc('ei.legacy.code', 'create', [{ legacy_code: c, source_sheet: sheet, source_sheet_key: sheet, source_row: 0, original_name: name, batch_id: batch }]);
    const C = { t: `D9${stamp.slice(-2)}.01`, p: `D6${stamp.slice(-2)}.84` };
    await code(C.t, 'FOR PURCHASE', `DEMO ${W} HOMECO PUR & SLS`); await code(C.p, 'PROFIT & LOSS', `DEMO ${W} HOMECO P&L`);
    const ton = (await one('ir.model.data', [['module', '=', 'uom'], ['name', '=', 'product_uom_ton']], ['res_id'])).res_id;
    await admin.rpc('product.product', 'create', [{ name: `DEMO LC 1.20X1219-2000 ${stamp} (P)`, uom_id: ton }]);

    const s = await new Session(ctx, browser, 'demo.contracts', 'demo', [1360, 612], { timeout: 30000, fdMore: false }).start();
    const p = s.page; const m0 = s.mark();
    const typeEnter = async (text) => { await p.keyboard.type(text, { delay: 20 }); await p.waitForTimeout(900); await p.keyboard.press('Enter'); await p.waitForTimeout(1300); };
    const txt = async (sel) => (await p.locator(sel).allInnerTexts().catch(() => [])).join(' | ').replace(/\s+/g, ' ');
    const pick = async (f, term) => {
      const b = p.locator(`.ei-fd-pick[data-f="${f}"] > button`);
      if (await b.count()) await b.click(); else await p.locator(`.ei-fd-pick[data-f="${f}"] .ei-fd-picked`).getByRole('button', { name: /Change/ }).first().click();
      await p.waitForSelector('#ei-fd-look'); await p.locator('#ei-fd-look').pressSequentially(term, { delay: 15 }); await p.keyboard.press('Enter'); await p.waitForTimeout(1500);
    };

    // EXI-001 / 002: New Feeding Entry asks DATE and DA NO only; Enter on the DA number opens the coil
    await p.goto(`${ctx.base}/odoo/action-ei_da_feeding.action_ei_new_feeding`); await p.waitForSelector('#ei-fd-daname', { timeout: 30000 }); await p.waitForTimeout(600);
    await ctx.shot(p, '35_EXI001_new_entry_date_and_da_no_only');
    const asked = await p.evaluate(() => ['#ei-fd-supplier', '#ei-fd-pin', '#ei-fd-sold'].filter((s) => { const e = document.querySelector(s); const dt = e && e.closest('details'); return e && e.offsetParent !== null && !(dt && !dt.open); }));
    await p.locator('.ei-fd-newhead .ei-dmy-in').first().fill('26/11/2026'); await p.locator('.ei-fd-newhead .ei-dmy-in').first().press('Tab');
    await p.locator('#ei-fd-daname').click(); await typeEnter(DA);
    await p.waitForSelector('#ei-fd-item', { timeout: 20000 });
    const da0 = await one('ei.da', [['name', '=', DA]], ['id', 'parent_partner_id', 'contract_id', 'date']);
    ctx.check(!asked.length && da0 && !da0.parent_partner_id && !da0.contract_id && da0.date === '2026-11-26',
      'EXI-001/002 New Feeding Entry: Date + DA No only (no Supplier, Purchased By or Sold To asked); Enter opens the coil at once', JSON.stringify({ asked, da0 }));
    ctx.check(!(await p.locator('.ei-fd-pick[data-f="customer"]').count()) && (await p.locator('.ei-fd-pick').count()) === 3,
      'EXI-003 the coil shows exactly three codes: Sales, Purchase and P&L (no separate Sold OUT)', String(await p.locator('.ei-fd-pick').count()));
    await ctx.shot(p, '35_EXI003_three_codes_only');

    // the item, then Edit details (EXI-014): the description, grade, size for this coil
    await p.locator('#ei-fd-item').click(); await typeEnter(`DEMO LC 1.20X1219-2000 ${stamp}`); await p.keyboard.press('Enter'); await p.waitForTimeout(1300);   // 2nd Enter adds it (D07-01)
    await p.locator('.ei-fd-editdet').click(); await p.waitForSelector('#ei-fd-desc');
    await p.locator('#ei-fd-desc').fill(`DEMO LC 1.20X1219 PRIME ${stamp}`); await p.locator('#ei-fd-grade').fill('PRIME');
    await p.locator('.ei-fd-d1').fill('5000'); await p.locator('.ei-fd-d2').fill('CN200');
    await p.locator('#ei-fd-qty').fill('5.670'); await p.waitForTimeout(400);
    ctx.check(/5,670 kg = 5\.67 MTL/.test(await txt('.ei-fd-qty .ei-fd-hint')), 'EXI-018 5.670 MTL reads 5,670 kg', await txt('.ei-fd-qty .ei-fd-hint'));
    // EXI-028: Commission based is available before and after the three codes
    const comm = p.getByRole('radio', { name: /Commission based/ });
    const before = !(await comm.isDisabled());
    await comm.click(); await p.waitForTimeout(300);
    await p.locator('.ei-fd-editor .ei-fd-rate input').first().fill('210000'); await p.locator('.ei-fd-offset-in').fill('-2000');
    await pick('customer_code', 'D.01'); await pick('trade_code', C.t); await pick('pl_code', C.p);
    await p.waitForTimeout(1200);
    const pp = await txt('.ei-fd-ppinfo');
    ctx.check(before && !(await comm.isDisabled()) && new RegExp(`Bought from DEMO ${W} STEEL MILLS LIMITED by`).test(pp),
      'EXI-028 Commission based stays available after the codes; the purchase code says the mill and the buyer', pp);
    // sales date (DD/MM/YYYY since 7 Dec 2026), 10 days, then a typed due date; segment. GST code is no longer asked (D07-02)
    ctx.check(await p.locator('.ei-fd-gst').count() === 0, 'D07-02 no GST code box on the coil (the value on older coils is kept, not shown)');
    await p.locator('.ei-fd-salesdate').fill('26/11/2026'); await p.locator('.ei-fd-salesdate').press('Tab'); await p.waitForTimeout(200);
    await p.locator('.ei-fd-term', { hasText: '10 days' }).click(); await p.waitForTimeout(200);
    const tenDays = await p.locator('.ei-fd-duedate').inputValue();
    await p.locator('.ei-fd-duedate').fill('15/12/2026'); await p.locator('.ei-fd-segment').fill('A');
    await p.waitForTimeout(1500);
    const hint = await txt('.ei-fd-adjhint');
    ctx.check(tenDays === '06/12/2026' && /Mill 248,047\.80 − 2,000\.00 = sale 246,047\.80/.test(hint),
      'EXI-042 / 037 due in 10 days = 06/12/2026 (a typed date replaces it); LESS/ON −2,000 on mill 248,047.80 = sale 246,047.80', `${tenDays} ${hint}`);
    await ctx.shot(p, '35_EXI028_042_commission_codes_due_date');
    // EXI-015 / 011: saved without a coil number; the mill, buyer and customer come from the codes
    await p.getByRole('button', { name: 'Save Entry' }).click(); await p.waitForTimeout(2200);
    const L = async () => admin.rpc('ei.da.line', 'search_read', [[['da_id.name', '=', DA]], ['coil_no', 'mtl', 'material_desc', 'coil_grade', 'd1', 'd2', 'gst_code',
      'sales_date', 'due_date', 'segment', 'sale_offset', 'sale_rate', 'purchase_rate', 'customer_id', 'line_ref', 'feeding_method']], { order: 'id' });
    let lines = await L();
    const da1 = await one('ei.da', [['name', '=', DA]], ['parent_partner_id', 'purchase_in_id', 'sold_out_id']);
    const l1 = lines[0] || {};
    ctx.check(lines.length === 1 && !l1.coil_no && l1.mtl === 5.67 && l1.material_desc === `DEMO LC 1.20X1219 PRIME ${stamp}` && l1.coil_grade === 'PRIME'
      && l1.d1 === '5000' && l1.d2 === 'CN200' && !l1.gst_code && l1.sales_date === '2026-11-26' && l1.due_date === '2026-12-15' && l1.segment === 'A'
      && l1.sale_offset === -2000 && l1.sale_rate === 246047.8 && l1.purchase_rate === 245275.8,
      'EXI-015 / 011 / 014 saved with no coil number, every FoxPro field kept (description, grade, D-1, D-2, sales and due date, segment, LESS/ON; no GST code since 7 Dec)', JSON.stringify(l1));
    ctx.check(da1.parent_partner_id && da1.parent_partner_id[0] === mill && da1.purchase_in_id && /Rehman/.test((da1.sold_out_id || [])[1] || ''),
      'EXI-027 the DA now knows its mill and buyer from the purchase code, and its customer from the sales code (nothing guessed)', JSON.stringify(da1));

    // EXI-012: Edit DA No keeps the coil
    p.once('dialog', (d) => d.accept(`${DA}V`).catch(() => {}));
    await p.locator('.ei-fd-rename').click(); await p.waitForTimeout(1800);
    lines = await admin.rpc('ei.da.line', 'search_read', [[['da_id.name', '=', `${DA}V`]], ['id']]);
    ctx.check(lines.length === 1 && /DA DEMO-4003\d+NOV/.test(await txt('h2.ei-fd-daname')), 'EXI-012 Edit DA No: corrected, the coil stays on it', await txt('h2.ei-fd-daname'));
    // EXI-017 / 021: Copy Previous, again without a coil number: two lines, no clash
    await p.getByRole('button', { name: 'Copy Previous' }).click(); await p.waitForSelector('#ei-fd-qty'); await p.locator('#ei-fd-qty').fill('4.574'); await p.waitForTimeout(800);
    await p.getByRole('button', { name: 'Save Entry' }).click(); await p.waitForTimeout(2200);
    lines = await admin.rpc('ei.da.line', 'search_read', [[['da_id.name', '=', `${DA}V`]], ['coil_no', 'mtl', 'line_ref', 'due_date', 'segment']], { order: 'id' });
    ctx.check(lines.length === 2 && lines.every((x) => !x.coil_no) && lines[0].line_ref !== lines[1].line_ref && lines[1].segment === 'A',
      'EXI-017 / 021 a second coil from Copy Previous, also without a coil number: its own line, the shared details copied', JSON.stringify(lines));
    // EXI-016 (reopen): the screen shows the saved values again
    await p.goto(`${ctx.base}/odoo/action-ei_da_feeding.action_ei_da_feeding`); await p.waitForSelector('.ei-fd-darow', { timeout: 30000 });
    await p.locator('.ei-fd-darow', { hasText: `${DA}V` }).first().click(); await p.waitForSelector('h2.ei-fd-daname');
    await p.locator('.ei-fd-table tbody tr').first().getByRole('button', { name: 'Edit' }).click(); await p.waitForSelector('#ei-fd-qty'); await p.waitForTimeout(800);
    const back = { desc: await p.locator('#ei-fd-desc').inputValue().catch(() => ''), due: await p.locator('.ei-fd-duedate').inputValue(), seg: await p.locator('.ei-fd-segment').inputValue(),
      off: await p.locator('.ei-fd-offset-in').inputValue() };
    ctx.check(back.desc === `DEMO LC 1.20X1219 PRIME ${stamp}` && back.due === '15/12/2026' && back.seg === 'A' && back.off === '-2000',
      'EXI-011 / 016 reopened: description, due date, segment and LESS/ON are as saved', JSON.stringify(back));
    await p.locator('.ei-fd-editor').getByRole('button', { name: 'Close', exact: true }).click(); await p.waitForTimeout(400);
    await s.clean('EXI-001..021 the feeding screens are clean (no console, page or server errors)', m0);

    // EXI-072 / 073: submitted by the maker, approved by a different person
    await p.getByRole('button', { name: /Submit for Approval/ }).click(); await p.waitForTimeout(2500);
    const daS = await one('ei.da', [['name', '=', `${DA}V`]], ['id', 'state']);
    const req = await one('ei.approval.request', [['res_model', '=', 'ei.da'], ['res_id', '=', daS.id], ['state', '=', 'pending']], ['id']);
    let self = false; try { await s.rpc('ei.approval.request', 'decide', [req.id, 'approve', '']); } catch (e) { self = true; }
    const chk = await new Session(ctx, browser, 'demo.contractapprover', 'demo').start();
    await chk.rpc('ei.approval.request', 'decide', [req.id, 'approve', 'Checked']).catch((e) => ctx.check(false, 'approver could approve', String(e)));
    const daA = await one('ei.da', [['id', '=', daS.id]], ['state', 'approved_by']);
    ctx.check(daS.state === 'under_review' && self && daA.state === 'approved', 'EXI-072 / 073 the maker cannot approve their own DA; a different person approves it', JSON.stringify({ daS, self, daA }));
    // EXI-043 / 044: in the customer's ledger now; in Due Payments only from 15/12/2026
    const due = await admin.rpc('ei.due.payment', 'search_read', [[['da_id', '=', daS.id]], ['status', 'outstanding', 'due_date']], { context: { tz: 'Asia/Karachi' } });
    const dueNow = await admin.rpc('ei.due.payment', 'search_count', [[['da_id', '=', daS.id], ['status', 'in', ['due_today', 'overdue']]]]);
    const ledger = await admin.rpc('ei.da.line', 'search_count', [[['da_id', '=', daS.id], ['state', '=', 'approved'], ['customer_id', '!=', false]]]);
    ctx.check(ledger === 2 && due.length === 2 && due.every((x) => x.status === 'not_due' && x.outstanding > 0) && dueNow === 0,
      'EXI-043 / 044 approved: both sales are in the customer ledger; neither is in Due Payments before 15/12/2026', JSON.stringify({ ledger, due, dueNow }));
    await p.goto(`${ctx.base}/odoo/action-ei_daybook.ei_due_payment_action`); await p.waitForSelector('.o_list_view, .o_view_nocontent, .o_action', { timeout: 30000 }); await p.waitForTimeout(1200);
    await ctx.shot(p, '35_EXI044_due_payments_from_due_date_only');

    // EXI-013: the same DA number again is offered, not copied
    await p.goto(`${ctx.base}/odoo/action-ei_da_feeding.action_ei_new_feeding`); await p.waitForSelector('#ei-fd-daname', { timeout: 30000 }); await p.waitForTimeout(500);
    await p.locator('#ei-fd-daname').click(); await typeEnter(`${DA}V`);
    ctx.check(/already in the system/.test(await txt('.ei-fd-warnbox')) && await admin.rpc('ei.da', 'search_count', [[['name', '=', `${DA}V`]]]) === 1,
      'EXI-013 the same DA number again: "already in the system", open it; nothing copied', await txt('.ei-fd-warnbox'));
    await chk.close(); await s.close(); await admin.close();
  },
};
