// The client's 29 Nov 2026 brief: Online Feeding and Cash Book as short as the FoxPro screens. The four FoxPro examples typed with the
// keyboard only (Enter moves on; a code shows its name): cash received from a customer, a cash expense (8.03-like), a payment to the
// parent company with cheque and slip, an online bank receipt with a particular date. Save keeps a draft, Edit and Delete work on a draft,
// Save & Submit sends it to a different person, the approved entry is in the ledgers by code, a bank reference cannot be fed twice and a
// customer code is never taken as the bank. Synthetic DEMO codes; results read from the database.
module.exports = {
  name: '36 Nov 29: Online Feeding and Cash Book short screens, keyboard only, the four FoxPro examples, approval and ledgers',
  async run(ctx, browser) {
    const { Session } = require('../lib');
    const stamp = String(Date.now()).slice(-6);
    const admin = await new Session(ctx, browser, 'admin', 'admin').start();
    await admin.rpc('ei.approval.policy', 'set_all', [true]);
    const one = async (model, domain, fields) => (await admin.rpc(model, 'search_read', [domain, fields], { limit: 1, order: 'id desc' }))[0];
    const batch = await admin.rpc('ei.import.batch', 'create', [{ name: `DEMO cash ${stamp}` }]);
    const code = async (c, sheet, name) => {
      const id = await admin.rpc('ei.legacy.code', 'create', [{ legacy_code: c, source_sheet: sheet, source_sheet_key: sheet, source_row: 0, original_name: name, batch_id: batch }]);
      await admin.rpc('ei.legacy.code', 'write', [[id], { verification_status: 'approved' }], { context: { ei_system_write: true } }).catch(() => null);
      return id;
    };
    const k = stamp.slice(-3);
    const C = { cust: `C${k}.62`, cash: `C${k}.24`, safe: `S${k}.01`, bank: `S${k}.50`, home: `E${k}.03`, parent: `P${k}.01` };
    await code(C.cust, 'CUSTOMER', `DEMO CUSTOMER ALPHA ${stamp}`); await code(C.cash, 'CUSTOMER', `DEMO CASH CUSTOMER ${stamp}`);
    await code(C.safe, 'BANK', `DEMO SAFE ${stamp}`); await code(C.bank, 'BANK', `DEMO BANK NO.2 ${stamp}`);
    await code(C.home, 'EXPENSES', `DEMO HOME EXPENSES ${stamp}`); await code(C.parent, 'FOR PURCHASE', `DEMO PARENT EXPORT PUR & SLS ${stamp}`);

    const s = await new Session(ctx, browser, 'demo.trainer', 'demo', [1360, 612], { timeout: 30000 }).start();
    const p = s.page; const m0 = s.mark();
    const txt = async (sel) => (await p.locator(sel).allInnerTexts().catch(() => [])).join(' | ').replace(/\s+/g, ' ');
    const type = async (t) => { await p.keyboard.type(t, { delay: 15 }); await p.waitForTimeout(700); await p.keyboard.press('Enter'); await p.waitForTimeout(700); };
    // one entry typed like FoxPro: date, Enter, amount, Enter, credit code, Enter, credit narration, Enter, debit code, Enter, debit narration...
    const feed = async (e) => {
      await p.locator('#ei-db-date').fill(e.date || '26/11/2026'); await p.locator('#ei-db-date').press('Enter'); await p.waitForTimeout(200);
      await type(e.amount); await type(e.cr); await type(e.crn || ''); await type(e.dr); await type(e.drn || '');
      // cheque and slip only when they are on screen (the cash book folds them under More details since 7 Dec 2026)
      if (await p.locator('.ei-db-chq').count()) { await type(e.chq || ''); await type(e.slip || ''); }
    };
    const entry = (narr) => one('ei.daybook.entry', [['credit_narration', '=', narr]], ['id', 'name', 'state', 'kind', 'amount', 'credit_code_id', 'debit_code_id',
      'chq_no', 'slip_no', 'particular_date', 'debit_narration']);

    // EXI-062 / 063 / 064: the cash book: the short form only
    await p.goto(`${ctx.base}/odoo/action-ei_daybook.ei_daybook_desk_cash`); await p.waitForSelector('.ei-db-form', { timeout: 30000 }); await p.waitForTimeout(800);
    const boxes = await p.locator('.ei-db-form input').count();
    ctx.check(boxes <= 10 && /Cash Book/.test(await txt('.ei-db-title')), `EXI-062/066 Cash Book is the short form: date, amount, two codes, two narrations, CHQ, SLIP, particular date (${boxes} boxes)`, String(boxes));
    // A. cash received from a customer: credit the customer, debit the safe
    await feed({ amount: '1000000', cr: C.cash, crn: `RECEIVED CASH ${stamp}`, dr: C.safe });
    const focus = await p.evaluate(() => document.activeElement && document.activeElement.className);
    ctx.check(/ei-db-savenext/.test(focus), 'EXI-008/091 D07-08/09 Enter took every box in order, codes by typing them (the name appears), and stopped on Save & Next Entry', focus);
    await ctx.shot(p, '36_EXI062_cash_book_short_form_typed');
    await p.locator('.ei-db-save').click(); await p.waitForTimeout(1500);
    let a = await entry(`RECEIVED CASH ${stamp}`);
    ctx.check(a && a.state === 'draft' && a.kind === 'cash' && a.amount === 1000000 && /CASH CUSTOMER/.test(a.credit_code_id[1]) && /SAFE/.test(a.debit_code_id[1]),
      'EXI-062 cash received from a customer saved as a draft: credit the customer, debit the safe', JSON.stringify(a));
    // edit the draft (EXI-070): the amount was wrong
    await p.locator('.ei-db-table tbody tr', { hasText: a.name }).getByRole('button', { name: 'Edit' }).click(); await p.waitForTimeout(400);
    await p.locator('#ei-db-amount').fill('1000500'); await p.locator('.ei-db-save').click(); await p.waitForTimeout(1500);
    a = await entry(`RECEIVED CASH ${stamp}`);
    ctx.check(a.amount === 1000500, 'EXI-070 a draft is edited and saved again', String(a.amount));
    // B. a cash expense, 1,800 to home expenses (the cash box is the other side)
    await p.getByRole('button', { name: 'New entry' }).click().catch(() => {}); await p.waitForTimeout(300);
    await feed({ amount: '1800', cr: C.safe, crn: `CASH PAID ${stamp}`, dr: C.home, drn: 'HOME EXP' });
    await p.locator('.ei-db-save').click(); await p.waitForTimeout(1500);
    const b = await entry(`CASH PAID ${stamp}`);
    ctx.check(b && b.amount === 1800 && /HOME EXPENSES/.test(b.debit_code_id[1]), 'EXI-063 a cash expense of 1,800 to the expense code, the safe on the other side', JSON.stringify(b));
    // C. payment to the parent company from the bank, with cheque and slip
    await p.getByRole('button', { name: 'New entry' }).click(); await p.waitForTimeout(300);
    await p.locator('.ei-db-moretoggle').click(); await p.waitForTimeout(300);          // D07-10: cheque and slip are under More details
    await feed({ amount: '1500000', cr: C.bank, crn: `TO PARENT ${stamp}`, dr: C.parent, drn: 'PARENT EXP', chq: '0123456789', slip: '12345678' });
    await p.locator('.ei-db-save').click(); await p.waitForTimeout(1500);
    const c = await entry(`TO PARENT ${stamp}`);
    ctx.check(c && c.chq_no === '0123456789' && c.slip_no === '12345678' && /PARENT EXPORT/.test(c.debit_code_id[1]), 'EXI-064 payment to the parent company with CHQ # and SLIP #', JSON.stringify(c));
    await ctx.shot(p, '36_EXI063_064_cash_book_entries');
    // delete a draft (EXI-070): the expense was typed twice by mistake
    await p.locator('.ei-db-table tbody tr', { hasText: b.name }).getByRole('button', { name: 'Delete' }).click(); await p.waitForTimeout(1500);
    ctx.check(!(await entry(`CASH PAID ${stamp}`)), 'EXI-070 a draft is deleted (recorded); nothing was posted');

    // D. online: a customer's bank receipt with a particular date and a bank reference
    await p.goto(`${ctx.base}/odoo/action-ei_daybook.ei_daybook_desk_online`); await p.waitForSelector('.ei-db-form', { timeout: 30000 }); await p.waitForTimeout(800);
    await feed({ amount: '1000000', cr: C.cust, crn: `BANK RECEIPT ${stamp}`, dr: C.bank, drn: 'DEMO DEPOSITOR' });
    await p.locator('.ei-db-pdate').fill('10/10/2026'); await p.locator('.ei-db-ref').fill(`SMS-${stamp}`);
    await p.locator('.ei-db-submit').click(); await p.waitForTimeout(2500);
    const d = await entry(`BANK RECEIPT ${stamp}`);
    ctx.check(d && d.kind === 'online' && d.state === 'submitted' && d.particular_date === '2026-10-10' && /DEMO BANK/.test(d.debit_code_id[1]),
      'EXI-052/053/067 online receipt: customer on the credit side, bank on the debit side, particular date kept; Save & Submit sends it to the checker', JSON.stringify(d));
    await ctx.shot(p, '36_EXI052_online_feeding_submitted');
    // EXI-054: the same bank reference again is refused; EXI-059: a customer code as the bank is refused
    const before = s.mark();
    await feed({ amount: '5', cr: C.cust, crn: `DUP ${stamp}`, dr: C.bank });
    await p.locator('.ei-db-ref').fill(`sms-${stamp}`); await p.locator('.ei-db-save').click(); await p.waitForTimeout(1500);
    const dupErr = await txt('.ei-db-error');
    await p.goto(`${ctx.base}/odoo/action-ei_daybook.ei_daybook_desk_online`); await p.waitForSelector('.ei-db-form', { timeout: 30000 }); await p.waitForTimeout(800);
    await feed({ amount: '6', cr: C.bank, crn: `WRONG ${stamp}`, dr: C.cust });
    await p.locator('.ei-db-save').click(); await p.waitForTimeout(1500);
    const sideErr = await txt('.ei-db-error');
    s.discard(before);
    ctx.check(/already on/.test(dupErr) && /not a BANK code/.test(sideErr) && !(await entry(`DUP ${stamp}`)) && !(await entry(`WRONG ${stamp}`)),
      'EXI-054 / 059 a bank reference cannot be fed twice; a customer code is never taken as the bank (plain words, nothing saved)', `${dupErr} || ${sideErr}`);
    await s.clean('EXI-052..070 the short screens are clean (refusals provoked on purpose excluded)', m0);

    // EXI-071 / 072: submitted by the maker; a different person approves; the ledgers by code then show it
    let self = false; const req = await one('ei.approval.request', [['res_model', '=', 'ei.daybook.entry'], ['res_id', '=', d.id], ['state', '=', 'pending']], ['id', 'approver_id']);
    try { await s.rpc('ei.approval.request', 'decide', [req.id, 'approve', '']); } catch (e) { self = true; }
    const login = { 'DEMO Bankapprover': 'demo.bankapprover', 'DEMO Finance': 'demo.finance' }[req.approver_id && req.approver_id[1]] || 'demo.bankapprover';
    const chk = await new Session(ctx, browser, login, 'demo').start();
    await chk.rpc('ei.approval.request', 'decide', [req.id, 'approve', 'Checked']);
    const dA = await one('ei.daybook.entry', [['id', '=', d.id]], ['state', 'approved_by']);
    const legs = await admin.rpc('ei.daybook.leg', 'search_read', [[['entry_id', '=', d.id]], ['side', 'debit', 'credit', 'code_id']]);
    ctx.check(self && dA.state === 'approved' && legs.length === 2 && legs.some((x) => x.side === 'debit' && x.debit === 1000000 && /DEMO BANK/.test(x.code_id[1]))
      && legs.some((x) => x.side === 'credit' && x.credit === 1000000 && /CUSTOMER ALPHA/.test(x.code_id[1])),
      'EXI-071/072/056 the maker cannot approve it; a different person does; the bank ledger has 1,000,000 Dr and the customer 1,000,000 Cr', JSON.stringify({ self, dA, legs }));
    await chk.close(); await s.close();
    // 1 Dec 2026: on a phone (and at a high zoom) the recent entries are cards: Edit / Submit / Delete / Full form in view, nothing sideways
    for (const [w, h] of [[390, 844], [683, 384]]) {
      const ph = await new Session(ctx, browser, 'demo.trainer', 'demo', [w, h], { timeout: 30000 }).start();
      await ph.page.goto(`${ctx.base}/odoo/action-ei_daybook.ei_daybook_desk_cash`); await ph.page.waitForSelector('.ei-db-table', { timeout: 30000 }); await ph.page.waitForTimeout(900);
      const fit = await ph.page.evaluate(() => { const w = document.querySelector('.ei-db-tablewrap'), b = [...document.querySelectorAll('.ei-db-acts .ei-db-link')];
        return { side: w.scrollWidth > w.clientWidth + 2 || document.scrollingElement.scrollWidth > document.documentElement.clientWidth + 2,
          off: b.filter((x) => { const r = x.getBoundingClientRect(); return r.right > w.getBoundingClientRect().right + 1; }).length, rows: document.querySelectorAll('.ei-db-table tbody tr').length }; });
      ctx.check(!fit.side && !fit.off && fit.rows > 0, `EXI-090 ${w}x${h}: the recent cash book entries fit (cards), every button in view`, JSON.stringify(fit));
      await ph.close();
    }
    await admin.close();
  },
};
