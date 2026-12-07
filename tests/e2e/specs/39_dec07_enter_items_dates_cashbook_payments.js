// The client's 7 Dec 2026 requests in a real browser at the client's laptop window (1364x612) and at 150% / 200% zoom and on a phone:
// Enter adds the exact new item (never a near match), no GST code, DD/MM/YYYY dates typed fast (31/02 refused), Save & Add Next
// Coil keeps the item and its size, the edited description is shown at once, THICK / WIDTH on the order request, the Cash Book
// short form (Enter to "Save & Next Entry", details folded, today's book on screen), the full cash book form's Enter, and an
// approved 15,000,000 payment on the order request: once, never as a made-up negative balance. Synthetic DEMO names and codes;
// every result is read back from the database or from the page the person sees.
module.exports = {
  name: '39 Dec 7: Enter and items, GST, DD/MM/YYYY, multiple coils, narration, cash book, order request payment',
  async run(ctx, browser) {
    const { Session } = require('../lib');
    const stamp = String(Date.now()).slice(-6), W = `ZETA${stamp}`, DA = `DEMO-D7${stamp}`, GOLD = `DEMO-D7G${stamp}`;
    const admin = await new Session(ctx, browser, 'admin', 'admin').start();
    await admin.rpc('ei.approval.policy', 'set_all', [false]);                 // the client's live setting: confirmed when submitted
    const one = async (model, domain, fields) => (await admin.rpc(model, 'search_read', [domain, fields], { limit: 1, order: 'id desc' }))[0];
    const count = (model, domain) => admin.rpc(model, 'search_count', [domain], { context: { active_test: false } });
    await admin.rpc('ir.config_parameter', 'set_str', ['ei_da_feeding.purchase_code_words',
      JSON.stringify({ mills: [[`\\b${W}\\b`, [`DEMO ${W} STEEL`]]], buyers: [['\\bHOMECO\\b', ['@company']]] })]);
    const formula = await one('ei.formula.definition', [['code', '=', 'ISL_ASML_DEALER_NET'], ['state', '=', 'approved']], ['id']);
    await admin.rpc('res.partner', 'create', [{ name: `DEMO ${W} STEEL MILLS LTD`, is_company: true, ei_is_supplier_mill: true, ei_feeding_formula_id: formula.id }]);
    const batch = await admin.rpc('ei.import.batch', 'create', [{ name: `DEMO 7 Dec ${stamp}` }]);
    const code = async (c, sheet, name) => {
      const id = await admin.rpc('ei.legacy.code', 'create', [{ legacy_code: c, source_sheet: sheet, source_sheet_key: sheet, source_row: 0, original_name: name, batch_id: batch }]);
      await admin.rpc('ei.legacy.code', 'write', [[id], { verification_status: 'approved' }], { context: { ei_system_write: true } }).catch(() => null);
      return id;
    };
    const k = stamp.slice(-3);
    const C = { t: `D9${k}.12`, p: `D6${k}.84`, bank: `S${k}.52`, cust: `C${k}.24`, safe: `S${k}.01` };
    const ids = {};
    ids.t = await code(C.t, 'FOR PURCHASE', `DEMO ${W} HOMECO NEW PUR & SLS`); ids.p = await code(C.p, 'PROFIT & LOSS', `DEMO ${W} HOMECO P&L`);
    ids.bank = await code(C.bank, 'BANK', `DEMO BANK NO.2 ${stamp}`); ids.cust = await code(C.cust, 'CUSTOMER', `DEMO MARKET PARTY ${stamp}`);
    ids.safe = await code(C.safe, 'BANK', `DEMO SAFE ${stamp}`);
    const ton = (await one('ir.model.data', [['module', '=', 'uom'], ['name', '=', 'product_uom_ton']], ['res_id'])).res_id;
    const ITEM = `DEMO GP 2.00X1219 PRIME ${stamp}`, NEW = `DEMO GP 2.00X1219-10000 CASH (P) ${stamp}`;
    const itemId = await admin.rpc('product.product', 'create', [{ name: ITEM, uom_id: ton }]);

    // ================================================================== A. the feeding desk at the client's window
    const s = await new Session(ctx, browser, 'demo.contracts', 'demo', [1364, 612], { timeout: 30000, fdMore: false }).start();
    const p = s.page; const m0 = s.mark();
    const txt = async (sel) => (await p.locator(sel).allInnerTexts().catch(() => [])).join(' | ').replace(/\s+/g, ' ');
    const focused = () => p.evaluate(() => { const a = document.activeElement; return a ? `${a.id} ${a.className}` : ''; });
    const typeEnter = async (text) => { await p.keyboard.type(text, { delay: 15 }); await p.waitForTimeout(900); await p.keyboard.press('Enter'); await p.waitForTimeout(1300); };
    const pick = async (f, term) => {
      const b = p.locator(`.ei-fd-pick[data-f="${f}"] > button`);
      if (await b.count()) await b.click(); else await p.locator(`.ei-fd-pick[data-f="${f}"] .ei-fd-picked`).getByRole('button', { name: /^Change$/ }).first().click();
      await p.waitForSelector('#ei-fd-look'); await p.locator('#ei-fd-look').pressSequentially(term, { delay: 15 }); await p.keyboard.press('Enter'); await p.waitForTimeout(1500);
    };
    await p.goto(`${ctx.base}/odoo/action-ei_da_feeding.action_ei_new_feeding`); await p.waitForSelector('#ei-fd-daname', { timeout: 30000 }); await p.waitForTimeout(600);
    const dateBox = p.locator('.ei-fd-newhead .ei-dmy-in').first();
    await dateBox.fill('31/02/2027'); await dateBox.press('Tab'); await p.waitForTimeout(300);
    const bad = await txt('.ei-fd-newhead .ei-dmy-err');
    ctx.check(/is not a date/.test(bad) && await dateBox.getAttribute('aria-invalid') === 'true', 'DEC07-019 31/02/2027 is refused in plain words, nothing rolls over to March', bad);
    await dateBox.fill('7/12'); await dateBox.press('Tab'); await p.waitForTimeout(300);
    ctx.check(await dateBox.inputValue() === '07/12/2026', 'DEC07-020 7/12 typed is 07/12/2026 (the year is not clicked through month by month)', await dateBox.inputValue());
    await dateBox.fill('08/12/2026'); await dateBox.press('Tab'); await p.waitForTimeout(300);
    await p.locator('#ei-fd-daname').click(); await typeEnter(DA);
    await p.waitForSelector('#ei-fd-item', { timeout: 20000 });
    const da = await one('ei.da', [['name', '=', DA]], ['id', 'date', 'state']);
    ctx.check(da && da.date === '2026-12-08', 'DEC07-016 08/12/2026 typed is kept as 8 December (day first, never 12 August)', JSON.stringify(da));

    // D07-01: a part of a name + Enter takes nothing; Enter stops on "+ Add new item"; a second Enter adds exactly what is typed, once
    const prods0 = await count('product.product', []);
    await p.locator('#ei-fd-item').click(); await typeEnter(`DEMO GP 2.00X1219`);
    ctx.check(/ei-fd-additem/.test(await focused()) && !(await txt('.ei-fd-item .ei-fd-picked')) && await count('product.product', []) === prods0,
      'DEC07-003/005 a partial name + Enter: no near match is taken, no item is made, the cursor waits on "+ Add new item"', await focused());
    await p.locator('#ei-fd-item').fill(''); await p.locator('#ei-fd-item').click(); await typeEnter(NEW);
    ctx.check(/ei-fd-additem/.test(await focused()) && /is not in the item list/.test(await txt('.ei-fd-item')), 'DEC07-009 the new name + Enter: the cursor is on "+ Add new item" with the exact name', await focused());
    await p.keyboard.press('Enter'); await p.keyboard.press('Enter'); await p.waitForTimeout(2200);   // Enter twice, quickly
    const made = await count('product.product', [['name', '=', NEW]]);
    ctx.check(made === 1 && (await txt('.ei-fd-item .ei-fd-picked')).includes(NEW), 'DEC07-002/004 the exact typed item is added once (Enter twice still makes one) and chosen', `${made} | ${await txt('.ei-fd-item')}`);
    // the coil: GST code is gone; the size comes from the item name
    ctx.check(await p.locator('.ei-fd-gst').count() === 0 && !/GST code/i.test(await txt('.ei-fd-editor')), 'DEC07-012/013 no GST code box on the coil, nor in the Enter order');
    ctx.check(await p.locator('#ei-fd-thick').inputValue() === '2.00' && await p.locator('#ei-fd-width').inputValue() === '1219', 'DEC07-031/032 thickness 2.00 and width 1219 from the item name');
    await p.locator('#ei-fd-grade').fill('PRIME'); await p.locator('#ei-fd-qty').fill('5.220');
    await p.getByRole('radio', { name: /Commission based/ }).click(); await p.waitForTimeout(300);
    await p.locator('.ei-fd-editor .ei-fd-rate input').first().fill('210000');
    await pick('customer_code', C.cust); await pick('trade_code', C.t); await pick('pl_code', C.p);
    await p.locator('.ei-fd-salesdate').fill('08/12/2026'); await p.locator('.ei-fd-salesdate').press('Tab'); await p.waitForTimeout(300);
    await p.locator('.ei-fd-segment').click(); await p.keyboard.press('Enter'); await p.waitForTimeout(400);
    ctx.check(/ei-fd-addnext/.test(await focused()) && await count('ei.da.line', [['da_id', '=', da.id]]) === 0, 'D07-15 Enter in the last box stops on "Save & Add Next Coil"; nothing saved yet', await focused());
    await ctx.shot(p, '39_D07_enter_on_save_add_next');
    await p.keyboard.press('Enter'); await p.waitForTimeout(2500);
    const l1 = await one('ei.da.line', [['da_id', '=', da.id]], ['product_id', 'coil_thickness', 'coil_width', 'sales_date', 'gst_code', 'purchase_rate']);
    ctx.check(l1 && l1.product_id[1].includes(NEW) && l1.coil_thickness === '2.00' && l1.coil_width === '1219' && l1.sales_date === '2026-12-08' && !l1.gst_code && l1.purchase_rate === 245275.8,
      'DEC07-016/013 saved by Enter: item, 2.00 x 1219, sales date 08/12/2026, no GST code, net rate 245,275.80', JSON.stringify(l1));
    // the next coil keeps item, grade, size and codes; weight and coil number are empty
    const next = { item: await txt('.ei-fd-item .ei-fd-picked'), grade: await p.locator('#ei-fd-grade').inputValue(), thick: await p.locator('#ei-fd-thick').inputValue(),
      width: await p.locator('#ei-fd-width').inputValue(), qty: await p.locator('#ei-fd-qty').inputValue(), coil: await p.locator('#ei-fd-coil').inputValue(), codes: await txt('.ei-fd-picks') };
    ctx.check(next.item.includes(NEW) && next.grade === 'PRIME' && next.thick === '2.00' && next.width === '1219', 'DEC07-024 Save & Add Next keeps the same item, grade and size', JSON.stringify(next));
    ctx.check(next.codes.includes(C.cust) && next.codes.includes(C.t) && next.codes.includes(C.p), 'DEC07-025 the sales, purchase and P&L codes are kept', next.codes);
    ctx.check(next.qty === '' && next.coil === '', 'DEC07-026 the weight and the coil number start empty (never a copied weight)', JSON.stringify(next));
    await p.locator('#ei-fd-qty').fill('5.060'); await p.waitForTimeout(1200);
    await p.locator('.ei-fd-addnext').dblclick(); await p.waitForTimeout(3000);
    ctx.check(await count('ei.da.line', [['da_id', '=', da.id]]) === 2, 'DEC07-028 a double click on Save & Add Next saves one coil, not two', String(await count('ei.da.line', [['da_id', '=', da.id]])));
    ctx.check(await count('ei.da.line', [['da_id', '=', da.id], ['coil_no', '=', false]]) === 2, 'DEC07-027 two coils without a coil number: two lines, no clash');
    // DEC07-001: an existing item typed exactly + Enter is chosen at once (Change item on the open coil)
    await p.locator('.ei-fd-chgitem').click(); await p.waitForSelector('#ei-fd-item'); await p.locator('#ei-fd-item').click(); await typeEnter(ITEM);
    ctx.check((await txt('.ei-fd-item .ei-fd-picked')).includes(ITEM) && (await focused()).startsWith('ei-fd-coil') && await count('product.product', [['name', '=', ITEM]]) === 1,
      'DEC07-001/006 the exact name of an existing item + Enter: chosen at once, no copy made, cursor on Coil No', await focused());
    await p.locator('.ei-fd-editor').getByRole('button', { name: 'Close', exact: true }).click(); await p.waitForTimeout(500);
    const l2 = (await admin.rpc('ei.da.line', 'search_read', [[['da_id', '=', da.id]], ['product_id']], { order: 'id' }))[1];
    ctx.check(l2 && l2.product_id[1].includes(NEW), 'DEC07-029 changing the item on an open coil does not rewrite the saved coils', JSON.stringify(l2));

    // D07-07: the edited description (narration) is shown at once, after each edit (A, B, C)
    const editDesc = async (v) => {
      await p.locator('.ei-fd-table tbody tr').first().getByRole('button', { name: 'Edit' }).click(); await p.waitForSelector('#ei-fd-qty'); await p.waitForTimeout(700);
      if (!(await p.locator('#ei-fd-desc').count())) { await p.locator('.ei-fd-editdet').click(); await p.waitForSelector('#ei-fd-desc'); }
      await p.locator('#ei-fd-desc').fill(v); await p.waitForTimeout(900);
      await p.getByRole('button', { name: 'Save Entry' }).click(); await p.waitForTimeout(2200);
      return txt('.ei-fd-table tbody tr:first-child th');
    };
    const shownA = await editDesc(`DESC A ${stamp}`);
    ctx.check(shownA.includes(`DESC A ${stamp}`), 'DEC07-041 the first view after saving shows the edited description', shownA);
    await editDesc(`DESC B ${stamp}`); const shownC = await editDesc(`DESC C ${stamp}`);
    const dbDesc = (await admin.rpc('ei.da.line', 'search_read', [[['da_id', '=', da.id]], ['material_desc']], { order: 'id' }))[0].material_desc;
    ctx.check(shownC.includes(`DESC C ${stamp}`) && !shownC.includes('DESC B') && dbDesc === `DESC C ${stamp}`, 'DEC07-043 edits A, B, C: C on the screen and in the database, nothing stale', `${shownC} | ${dbDesc}`);
    await ctx.shot(p, '39_D07_narration_after_edit');
    // remove the second coil: the item stays in the list
    await p.locator('.ei-fd-table tbody tr').nth(1).getByRole('button', { name: 'Edit' }).click(); await p.waitForSelector('#ei-fd-qty'); await p.waitForTimeout(600);
    await p.getByRole('button', { name: 'Remove coil' }).click(); await p.waitForTimeout(2000);
    ctx.check(await count('ei.da.line', [['da_id', '=', da.id]]) === 1 && await count('product.product', [['name', '=', NEW]]) === 1, 'DEC07-030 a draft coil removed; the item stays in the item list');
    // a second user sees the newest description (no private cache)
    const other = await new Session(ctx, browser, 'demo.contractapprover', 'demo').start();
    const seen = (await other.rpc('ei.feeding.desk', 'da_load', [da.id]).catch(() => ({ lines: [] }))).lines.map((x) => x.material_desc);
    ctx.check(seen.includes(`DESC C ${stamp}`), 'DEC07-044 another person reading the DA gets the newest description', JSON.stringify(seen));
    await other.close();
    await s.clean('D07 feeding desk: no console, page or server errors', m0);

    // ================================================================== B. the golden 7 coils and the 15,000,000 payment
    const desk = (m, a) => s.rpc('ei.feeding.desk', m, a);
    const g = await desk('da_create', [{ name: GOLD, date: '2026-12-07' }]);
    for (const kg of ['5220', '5060', '5060', '5024', '6250', '545', '1050']) {
      await desk('save_line', [g, false, { product_id: itemId, weight_kg: kg, method: 'commission', basic_rate: '210000', sale_offset: '0', customer_code_id: ids.cust,
        trade_code_id: ids.t, pl_code_id: ids.p, grade: 'PRIME', thickness: '', width: '' }]);
    }
    await desk('submit', [g]);
    const cash = await new Session(ctx, browser, 'demo.trainer', 'demo', [1364, 612], { timeout: 30000 }).start();
    const book = (kind, vals, submit) => cash.rpc('ei.daybook.desk', 'desk_save', [kind, false, vals, submit]);
    await book('cash', { date: '2026-12-07', amount: 999, credit_code_id: ids.bank, debit_code_id: ids.t, credit_narration: `DRAFT ${stamp}` }, false);
    await book('cash', { date: '2026-12-08', amount: 50000, credit_code_id: ids.bank, debit_code_id: ids.t, credit_narration: `NEXT DAY ${stamp}` }, true);
    const pay = (await book('cash', { date: '2026-12-07', amount: 15000000, credit_code_id: ids.bank, debit_code_id: ids.t, credit_narration: 'PAID', chq_no: '0000000809' }, true)).entry;
    const sheetHtml = async (opening) => {
      const w = await admin.rpc('ei.order.request', 'create', [{ date: '2026-12-07', opening }]);
      await admin.page.goto(`${ctx.base}/report/html/ei_daybook.report_order_request/${w}`); await admin.page.waitForTimeout(1200);
      return admin.page.locator('body').innerText();
    };
    const ap = admin.page;
    const sh = await sheetHtml(0);
    const rows = await ap.locator('.ei-sheet tbody tr:not(.pay):not(.tot)').evaluateAll((trs) => trs.map((tr) => [...tr.children].map((td) => td.innerText.trim())));
    const coilRows = rows.filter((r) => r.length === 17);
    ctx.check(coilRows.length === 7 && coilRows.every((r) => r[7] === '2.00' && r[8] === '1219'), 'DEC07-031/032 THICK 2.00 and WIDTH 1219 on all seven rows', JSON.stringify(coilRows.map((r) => [r[7], r[8]])));
    ctx.check(/28\.209/.test(sh) && /6,918,985\.05/.test(sh) && !/6,918,985\.04/.test(sh), 'DEC07-035/037 28.209 MTL; VALUE rounded per coil and added up: 6,918,985.05', (sh.match(/TOTAL.{0,120}/) || [''])[0]);
    ctx.check(coilRows.every((r) => r[13] === '245,275.80') && coilRows.map((r) => r[14]).join(' ') === '1,280,339.68 1,241,095.55 1,241,095.55 1,232,265.62 1,532,973.75 133,675.31 257,539.59',
      'DEC07-036/038 net purchase rate 245,275.80 and the purchase value of each coil (never the sale)', JSON.stringify(coilRows.map((r) => r[14])));
    ctx.check((sh.match(new RegExp(pay.name.replace(/\//g, '\\/'), 'g')) || []).length === 1 && /15,000,000\.00/.test(sh) && !/DRAFT/.test(sh) && !/50,000\.00/.test(sh),
      'DEC07-057/058/060/065 the approved 15,000,000 to the sheet\'s purchase code is on it once; the draft and the next day\'s payment are not', pay.name);
    ctx.check(/BALANCE PENDING/.test(sh) && /8,081,014\.95/.test(sh) && !/-8,081,014\.95/.test(sh) && !/-\s*8,081,014/.test(sh),
      'DEC07-061/062/063 no balance brought forward: BALANCE PENDING with the unexplained 8,081,014.95 shown, no negative balance made up', (sh.match(/BALANCE PENDING.{0,200}/) || [''])[0]);
    await ctx.shot(ap, '39_D07_order_request_pending');
    const sh2 = await sheetHtml(10000000);
    ctx.check(/1,918,985\.05/.test(sh2) && !/BALANCE PENDING/.test(sh2), 'DEC07-061 with the balance brought forward 10,000,000: 10,000,000 + 6,918,985.05 - 15,000,000 = 1,918,985.05', (sh2.match(/TOTAL.{0,160}/) || [''])[0]);
    await ctx.shot(ap, '39_D07_order_request_with_bf');

    // ================================================================== C. the Cash Book short form
    const q = cash.page; const m1 = cash.mark();
    const qf = () => q.evaluate(() => { const a = document.activeElement; return a ? `${a.id} ${a.className}` : ''; });
    const qtype = async (t) => { await q.keyboard.type(t, { delay: 15 }); await q.waitForTimeout(700); await q.keyboard.press('Enter'); await q.waitForTimeout(700); };
    await q.goto(`${ctx.base}/odoo`); await q.waitForTimeout(1500);
    await cash.menu('Cash Book'); await q.waitForSelector('.ei-db-form', { timeout: 30000 }); await q.waitForTimeout(800);
    ctx.check(/Cash Book/.test(await q.locator('.ei-db-title').innerText()), 'D07-13 Cash Book in the top bar opens the short entry screen (like Online Feeding)');
    ctx.check(await q.locator('.ei-db-chq').count() === 0 && await q.locator('.ei-db-moretoggle').count() === 1, 'DEC07-052 cheque, slip and particular date are folded under More details');
    await q.locator('#ei-db-date').fill('07/12/2026'); await q.locator('#ei-db-date').press('Enter'); await q.waitForTimeout(300);
    ctx.check((await qf()).startsWith('ei-db-amount'), 'DEC07-045 Enter on the date goes to the amount', await qf());
    const n0 = await count('ei.daybook.entry', [['credit_narration', '=', `CASH IN ${stamp}`]]);
    await qtype('45000'); await qtype(C.cust);
    const crShown = await q.locator('.ei-db-side').first().innerText();
    ctx.check(crShown.includes(C.cust) && crShown.includes('DEMO MARKET PARTY'), 'DEC07-046 a code typed + Enter is taken with its name and the cursor moves on', crShown.replace(/\s+/g, ' ').slice(0, 120));
    await qtype(`CASH IN ${stamp}`); await qtype(C.safe); await qtype('');
    ctx.check(/ei-db-savenext/.test(await qf()), 'DEC07-047/048 Enter in the last box stops on "Save & Next Entry", under the boxes', await qf());
    await ctx.shot(q, '39_D07_cash_save_next_focused');
    await q.keyboard.press('Enter'); await q.waitForTimeout(2500);
    const ce = await one('ei.daybook.entry', [['credit_narration', '=', `CASH IN ${stamp}`]], ['date', 'amount', 'state', 'kind']);
    ctx.check(await count('ei.daybook.entry', [['credit_narration', '=', `CASH IN ${stamp}`]]) === n0 + 1 && ce.date === '2026-12-07' && ce.amount === 45000 && ce.kind === 'cash',
      'DEC07-016/049 Enter on Save & Next Entry saves one entry (07/12/2026 kept as 7 December)', JSON.stringify(ce));
    const fresh = { amount: await q.locator('#ei-db-amount').inputValue(), date: await q.locator('#ei-db-date').inputValue(), codes: await q.locator('.ei-db-picked').count(), f: await qf() };
    ctx.check(fresh.amount === '' && fresh.codes === 0 && fresh.date === '07/12/2026' && fresh.f.startsWith('ei-db-amount'), 'DEC07-050 a fresh entry opens: same date, no amount or codes carried, cursor on the amount', JSON.stringify(fresh));
    // Save alone stays on the entry
    await qtype('1200'); await qtype(C.safe); await qtype(`CASH OUT ${stamp}`); await qtype(C.cust);
    await q.locator('.ei-db-save').click(); await q.waitForTimeout(2000);
    ctx.check(/DB\//.test(await q.locator('.ei-db-form h2').innerText()) && await q.locator('#ei-db-amount').inputValue() === '1200', 'DEC07-051 Save alone keeps the saved entry on screen (no next entry forced)', await q.locator('.ei-db-form h2').innerText());
    // the day's cash book on screen
    await q.locator('.ei-db-today').click(); await q.waitForTimeout(2500);
    const day = (await q.locator('.o_content, .o_report_iframe, body').first().innerText().catch(() => '')) + (await q.frames().slice(1).reduce(async (a, f) => (await a) + await f.locator('body').innerText().catch(() => ''), Promise.resolve('')));
    ctx.check(/Approved entries/.test(day) && /Not approved yet/.test(day) && /Balance of each code/.test(day) && /07\/12\/2026/.test(day),
      'DEC07-053/055 Today\'s cash book: approved entries with totals, each code\'s opening / Dr / Cr / closing, drafts apart', day.replace(/\s+/g, ' ').slice(0, 200));
    ctx.check(/15,000,000\.00/.test(day) && /45,000\.00/.test(day), 'DEC07-054/056 the day\'s approved payment 15,000,000 and receipt 45,000 are in the book', '');
    await ctx.shot(q, '39_D07_todays_cash_book');
    // the online screen: Enter in the last box stops on Save & Next Entry too
    await q.goto(`${ctx.base}/odoo/action-ei_daybook.ei_daybook_desk_online`); await q.waitForSelector('.ei-db-form', { timeout: 30000 }); await q.waitForTimeout(800);
    await q.locator('.ei-db-ref').click(); await q.keyboard.press('Enter'); await q.waitForTimeout(300);
    ctx.check(/ei-db-savenext/.test(await qf()) && /Online Feeding/.test(await q.locator('.ei-db-title').innerText()), 'DEC07-067/068 Online Feeding: same layout; Enter in the last box stops on Save & Next Entry', await qf());
    // the full cash book form: Enter moves on; the last box stops on Save & Next Entry; Delete draft never comes back to the deleted entry
    await q.goto(`${ctx.base}/odoo/action-ei_daybook.ei_daybook_cash_action/new`); await q.waitForSelector('.o_form_view.ei-db-entryform', { timeout: 30000 }); await q.waitForTimeout(1000);
    await q.locator('.ei-easy-amount input').click(); await q.keyboard.type('321'); await q.keyboard.press('Enter'); await q.waitForTimeout(300);
    const afterAmount = await qf();
    await q.locator('div[name="credit_narration"] input').click(); await q.keyboard.press('Enter'); await q.waitForTimeout(300);
    ctx.check(!/o_field_monetary|ei-easy-amount/.test(afterAmount) && afterAmount !== '' && /ei-db-formnext/.test(await qf()), 'DEC07-045/047 the full form: Enter moves to the next box, and from the last box to Save & Next Entry', `${afterAmount} -> ${await qf()}`);
    await q.goto(`${ctx.base}/odoo/action-ei_daybook.ei_daybook_cash_action`); await q.waitForTimeout(1500);
    const dr = (await book('cash', { date: '2026-12-07', amount: 7, credit_code_id: ids.safe, debit_code_id: ids.cust, credit_narration: `TO DELETE ${stamp}` }, false)).entry;
    await q.goto(`${ctx.base}/odoo/action-ei_daybook.ei_daybook_cash_action/${dr.id}`); await q.waitForSelector('.o_form_view', { timeout: 30000 }); await q.waitForTimeout(900);
    await q.getByRole('button', { name: 'Delete draft' }).click(); await q.waitForTimeout(800);
    if (await q.locator('.modal-footer .btn-primary').count()) { await q.locator('.modal-footer .btn-primary').first().click(); }
    await q.waitForTimeout(2000);
    const toast = await q.locator('.o_notification').allInnerTexts().catch(() => []);
    ctx.check(!(await count('ei.daybook.entry', [['id', '=', dr.id]])) && !toast.some((t) => /cannot be found/.test(t)) && await q.locator('.o_list_view, .o_view_nocontent').count() > 0,
      'DEC07-069 Delete draft: the list opens fresh (no way back to the deleted entry), no "records with IDs … cannot be found"', toast.join(' | '));
    await cash.clean('D07 cash book and online: no console, page or server errors', m1);

    // ================================================================== D. zoom 150% / 200% and a phone: Save buttons reachable
    const reach = async (vp, url, wait, btn, label) => {
      const z = await new Session(ctx, browser, vp.user, 'demo', vp.size, { timeout: 30000 }).start();
      await z.page.goto(`${ctx.base}${url}`); await z.page.waitForSelector(wait, { timeout: 30000 }); await z.page.waitForTimeout(1200);
      const r = await z.page.evaluate((sel) => {
        const b = document.querySelector(sel); if (!b) return { found: false };
        b.scrollIntoView({ block: 'center' }); const x = b.getBoundingClientRect(); const hit = document.elementFromPoint(x.left + x.width / 2, x.top + x.height / 2);
        return { found: true, onScreen: x.top >= 0 && x.bottom <= innerHeight && x.left >= 0 && x.right <= innerWidth, clickable: !!hit && !!hit.closest(sel),
          side: document.scrollingElement.scrollWidth > document.documentElement.clientWidth + 2 };
      }, btn);
      ctx.check(r.found && r.onScreen && r.clickable && !r.side, label, JSON.stringify(r));
      await ctx.shot(z.page, `39_${label.split(' ')[0]}_${vp.size.join('x')}`);
      await z.close();
    };
    for (const [size, tag] of [[[909, 408], 'DEC07-072 1364x612 at 150%'], [[512, 384], 'DEC07-073 1024x768 at 200%'], [[390, 844], 'DEC07-074 phone']]) {
      await reach({ user: 'demo.trainer', size }, '/odoo/action-ei_daybook.ei_daybook_desk_cash', '.ei-db-form', '.ei-db-savenext', `${tag}: Cash Book "Save & Next Entry" reachable, nothing sideways`);
    }
    await s.close(); await cash.close();
    await admin.rpc('ei.approval.policy', 'set_all', [true]);
    await admin.close();
  },
};
