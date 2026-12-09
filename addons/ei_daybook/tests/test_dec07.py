"""The client's 7 Dec 2026 requests, replayed through the real screens' methods (synthetic codes and parties; the client's figures
are used only as arithmetic fixtures):
  * seven coils of one item at basic 210,000 (ISL dealer-net formula): 28.209 MTL, net rate 245,275.80, VALUE rounded per coil
    and added up = 6,918,985.05 (not the 6,918,985.04 of rounding once), THICK and WIDTH on every row, also when not typed;
  * an APPROVED day-book payment to the sheet's purchase code is the sheet's PAYMENT, once; a draft, a payment of another day,
    a receipt from a customer and a reversed payment are not. Paid more than the sheet and no balance brought forward: the
    balance is PENDING, never a made-up negative (15,000,000 paid against 6,918,985.05);
  * the printed day book: approved entries in the totals, drafts apart; each code's opening, Dr, Cr and closing;
  * an item typed twice (spaces, capitals) is one item; an item typed by mistake is deleted, or archived when a coil uses it;
  * DD/MM/YYYY on every language; Save & Next Entry on the full form; Delete draft never leads back to the deleted entry.
"""
import io
import json
import zipfile

from odoo import Command, fields
from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, tagged

SEVEN = ['5220', '5060', '5060', '5024', '6250', '545', '1050']
VALUES = [1280339.68, 1241095.55, 1241095.55, 1232265.62, 1532973.75, 133675.31, 257539.59]


@tagged('post_install', '-at_install', 'ei')
class TestDec07(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env
        env['ei.approval.policy'].sudo().set_all(False)                 # the client's live setting: confirmed when submitted
        pkr = env.ref('base.PKR'); pkr.active = True
        if env.company.currency_id != pkr:
            env['res.currency.rate'].create({'currency_id': pkr.id, 'name': '2020-01-01', 'rate': 280.0, 'company_id': env.company.id})
        mk = lambda login, *gs: env['res.users'].with_context(no_reset_password=True).create({
            'name': login, 'login': login, 'tz': 'Asia/Karachi',
            'group_ids': [Command.set([env.ref(g).id for g in gs] + [env.ref('ei_legacy_master.group_ei_user').id])]})
        cls.maker = mk('d7_maker', 'ei_contract_da.group_ei_contract_staff', 'ei_bank_operations.group_ei_bank_officer', 'ei_cashbook.group_ei_cash_clerk')
        cls.checker = mk('d7_checker', 'ei_contract_da.group_ei_contract_approver', 'ei_contract_da.group_ei_contract_staff',
                         'ei_bank_operations.group_ei_bank_officer', 'ei_bank_operations.group_ei_bank_approver',
                         'ei_cashbook.group_ei_cash_clerk', 'ei_cashbook.group_ei_cash_approver')
        acct = mk('d7_acct', 'ei_contract_da.group_ei_formula_approver')
        f = env.ref('ei_contract_da.formula_isl_asml_dealer_net')
        if f.state == 'draft':
            f.with_user(acct).action_approve()
        env['ir.config_parameter'].sudo().set_str('ei_da_feeding.purchase_code_words', json.dumps({
            'mills': [[r'\bZETA\b', ['ZETA STEEL']]], 'buyers': [[r'\bHOMECO\b', ['@company']]]}))
        cls.mill = env['res.partner'].create({'name': 'ZETA STEEL MILLS LTD', 'is_company': True, 'ei_is_supplier_mill': True,
                                              'ei_feeding_formula_id': f.id})
        batch = env['ei.import.batch'].sudo().create({'name': 'synthetic 7 dec'})
        code = lambda c, sheet, name: env['ei.legacy.code'].sudo().create({
            'legacy_code': c, 'source_sheet': sheet, 'source_sheet_key': sheet, 'source_row': 3, 'original_name': name, 'batch_id': batch.id,
            'verification_status': 'approved'})
        cls.c_trade = code('96.12', 'FOR PURCHASE', 'ZETA HOMECO NEW PUR & SLS')
        cls.c_pl = code('97.84', 'PROFIT & LOSS', 'ZETA HOMECO P&L')
        cls.c_cust = code('92.24', 'CUSTOMER', 'SYNTHETIC MARKET PARTY')
        cls.c_bank = code('96.52', 'BANK', 'SYNTHETIC BANK NO.2')
        cls.ton = env.ref('uom.product_uom_ton')
        cls.item = env['product.product'].create({'name': 'SYN GP 2.00X1219 PRIME', 'uom_id': cls.ton.id})
        cls.desk = env['ei.feeding.desk'].with_user(cls.maker)
        cls.book = env['ei.daybook.desk'].with_user(cls.maker)

    def da(self, name, day):
        return self.env['ei.da'].browse(self.desk.da_create({'name': name, 'date': day}))

    def coil(self, d, **kw):
        vals = {'product_id': self.item.id, 'weight_kg': '1000', 'method': 'commission', 'basic_rate': '210000', 'sale_offset': '0',
                'customer_code_id': self.c_cust.id, 'trade_code_id': self.c_trade.id, 'pl_code_id': self.c_pl.id, 'grade': 'PRIME',
                'thickness': '', 'width': ''}
        vals.update(kw)
        return self.env['ei.da.line'].browse(self.desk.save_line(d.id, False, vals)['line_id'])

    def seven(self, day, name='SYN-D7-1'):
        d = self.da(name, day)
        lines = [self.coil(d, weight_kg=kg) for kg in SEVEN]
        self.desk.submit(d.id)
        self.assertEqual(d.state, 'approved')
        return lines

    def pay(self, day, amount=15000000, submit=True, debit=None, credit=None, kind='cash'):
        r = self.book.desk_save(kind, False, {'date': day, 'amount': amount, 'credit_code_id': (credit or self.c_bank).id,
                                              'debit_code_id': (debit or self.c_trade).id, 'credit_narration': 'PAID'}, submit)
        return self.env['ei.daybook.entry'].browse(r['entry']['id'])

    def sheet(self, day, opening=0):
        s = self.env['ei.order.request'].with_user(self.maker).create({'date': day, 'opening': opening}).sheets()
        self.assertEqual(len(s), 1)
        return s[0]

    # ------------------------------------------------------------------ D07-06 + golden fixture
    def test_01_seven_coils_golden_values_and_sizes(self):
        lines = self.seven('2026-12-07')
        self.assertEqual({l.purchase_rate for l in lines}, {245275.8})
        self.assertEqual([l.purchase_amount for l in lines], VALUES)
        # not typed: the size printed in the item name is kept on every coil (the client's sheet had THICK / WIDTH empty)
        self.assertEqual({(l.coil_thickness, l.coil_width) for l in lines}, {('2.00', '1219')})
        s = self.sheet('2026-12-07')
        self.assertEqual(len(s['rows']), 7)
        self.assertEqual(round(s['total_weight'], 3), 28.209)
        self.assertEqual(s['total_value'], 6918985.05)
        self.assertEqual({(r['thick'], r['width']) for r in s['rows']}, {('2.00', '1219')})
        self.assertEqual(s['rows'][-1]['balance'], 6918985.05)
        self.assertEqual((s['payments'], s['total_paid'], s['balance_known']), ([], 0.0, True))

    def test_02_old_coil_without_size_gets_it_from_the_name_on_the_report(self):
        l = self.seven('2026-12-08', 'SYN-D7-OLD')[0]
        l.write({'coil_thickness': False, 'coil_width': False})              # a coil saved before 7 Dec
        r = self.sheet('2026-12-08')['rows'][0]
        self.assertEqual((r['thick'], r['width']), ('2.00', '1219'))

    # ------------------------------------------------------------------ D07-12: the 15,000,000 payment
    def test_03_approved_payment_once_pending_without_brought_forward(self):
        self.seven('2026-12-07')
        draft = self.pay('2026-12-07', 999, submit=False)                    # a draft: never counted
        self.pay('2026-12-08')                                               # another day: not on the 7th
        self.pay('2026-12-07', 123456, debit=self.c_bank, credit=self.c_cust, kind='online')   # a customer's receipt: not a payment
        p = self.pay('2026-12-07')
        self.assertEqual((draft.state, p.state), ('draft', 'approved'))
        s = self.sheet('2026-12-07')
        self.assertEqual([(x['entry'], x['amount']) for x in s['payments']], [(p.name, 15000000.0)])
        self.assertEqual(s['total_paid'], 15000000.0)
        # 15,000,000 paid, 6,918,985.05 bought, nothing brought forward: no balance is claimed, the gap is shown
        self.assertEqual((s['balance_known'], s['unexplained']), (False, 8081014.95))
        w = self.env['ei.order.request'].with_user(self.maker).create({'date': '2026-12-07'})
        html, _t = self.env['ir.actions.report']._render_qweb_html('ei_daybook.action_report_order_request_html', w.ids)
        self.assertIn(b'BALANCE PENDING', html)
        self.assertIn(p.name.encode(), html)
        self.assertNotIn(b'-8,081,014.95', html)
        # with the balance brought forward from the last sheet, the balance is known: 10,000,000 + 6,918,985.05 - 15,000,000
        s2 = self.sheet('2026-12-07', opening=10000000)
        self.assertEqual((s2['balance_known'], s2['closing'], s2['payments'][0]['balance']), (True, 1918985.05, 1918985.05))
        act = w.action_excel()
        att = self.env['ir.attachment'].browse(int(act['url'].split('/web/content/')[1].split('?')[0]))
        z = zipfile.ZipFile(io.BytesIO(att.raw.content))
        text = ''.join(z.read(n).decode() for n in z.namelist() if n.startswith('xl/'))
        self.assertIn('PENDING', text)
        self.assertIn(p.name, text)

    def test_04_reversed_payment_is_taken_out(self):
        today = fields.Date.to_string(fields.Date.context_today(self.env['ei.daybook.entry'].with_user(self.checker)))
        self.seven(today, 'SYN-D7-REV')
        p = self.pay(today, 2000000)
        part = self.sheet(today)
        self.assertEqual((part['total_paid'], part['closing'], part['balance_known'], part['unexplained']), (2000000.0, 4918985.05, True, 0.0))
        p.with_user(self.checker).action_reverse('TEST: paid to the wrong code')
        s = self.sheet(today)
        self.assertEqual(sorted(x['amount'] for x in s['payments']), [-2000000.0, 2000000.0])
        self.assertEqual((s['total_paid'], s['closing'], s['balance_known']), (0.0, 6918985.05, True))

    # ------------------------------------------------------------------ D07-11: the day's cash book
    def test_05_day_book_approved_apart_from_drafts_with_code_balances(self):
        self.pay('2026-12-06', 500000)                                       # before the day: the codes' opening
        self.pay('2026-12-07', 15000000)
        self.pay('2026-12-07', 777, submit=False)
        w = self.env['ei.daybook.print'].with_user(self.maker).create({'date_from': '2026-12-07', 'date_to': '2026-12-07', 'kind': 'cash',
                                                                          'include_waiting': True})
        d = w.report_data()
        self.assertEqual((len(d['moves']), len(d['waiting']), d['debit_total'], d['credit_total']), (1, 1, 15000000, 15000000))
        by = {c['code']: c for c in d['codes']}
        self.assertEqual((by['96.12']['opening'], by['96.12']['opening_dc'], by['96.12']['debit'], by['96.12']['closing'], by['96.12']['closing_dc']),
                         (500000, 'Dr', 15000000, 15500000, 'Dr'))
        self.assertEqual((by['96.52']['opening_dc'], by['96.52']['credit'], by['96.52']['closing']), ('Cr', 15000000, 15500000))
        html, _t = self.env['ir.actions.report']._render_qweb_html('ei_daybook.action_report_daybook_html', w.ids)
        self.assertIn(b'Not approved yet', html)
        self.assertIn(b'07/12/2026', html)
        act = self.env['ei.daybook.print'].with_user(self.maker).ei_today('cash')
        self.assertEqual((act['type'], act['report_name']), ('ir.actions.report', 'ei_daybook.report_daybook'))
        w2 = self.env['ei.daybook.print'].browse(self.env['ei.daybook.print'].with_user(self.maker).ei_today('cash', 'view', '2026-12-07')['context']['active_ids'])
        self.assertEqual((str(w2.date_from), str(w2.date_to)), ('2026-12-07', '2026-12-07'))   # the book of the date on the entry screen

    # ------------------------------------------------------------------ D07-01 / D07-04: items
    def test_06_item_typed_twice_is_one_item_and_mistakes_can_be_removed(self):
        a = self.desk.product_take('SYN GP 2.50X1219-10000 CASH (P)')
        self.assertEqual(self.desk.product_take('  syn gp 2.50X1219-10000   CASH (P) '), a)
        rows = self.desk.product_search('SYN GP 2.50X1219-10000 CASH')
        self.assertTrue(any(r.get('kind') == 'new' for r in rows), 'a partial name offers to add exactly what is typed')
        self.assertEqual(self.env['product.product'].search_count([('name', '=ilike', 'SYN GP 2.50X1219-10000 CASH')]), 0,
                         'searching never creates an item')
        self.assertEqual(self.desk.product_remove(a), 'deleted')
        self.assertFalse(self.env['product.product'].browse(a).exists())
        used = self.seven('2026-12-09', 'SYN-D7-ITEM')[0].product_id
        self.assertEqual(self.desk.product_remove(used.id), 'archived')
        self.assertFalse(used.active)
        self.assertEqual(self.env['ei.da.line'].search_count([('product_id', '=', used.id)]), 7, 'the coils keep their item')

    # ------------------------------------------------------------------ D07-03, D07-09, D07-16
    def test_07_dates_save_next_and_delete(self):
        langs = self.env['res.lang'].search([])
        self.assertEqual(set(langs.mapped('date_format')), {'%d/%m/%Y'})
        e = self.pay('2026-12-07', 1000, submit=False)
        act = e.with_user(self.maker).action_save_next()
        self.assertEqual((act['res_model'], act['context']['default_kind'], act['context']['default_date']), ('ei.daybook.entry', 'cash', '2026-12-07'))
        back = e.with_user(self.maker).action_delete_draft()
        self.assertEqual(back['target'], 'main')
        self.assertFalse(e.exists())

    # ------------------------------------------------------------------ DEC07-008 / 014 / 033 / 042
    def test_08_rights_old_gst_size_override_and_description_on_the_sheet(self):
        viewer = self.env['res.users'].with_context(no_reset_password=True).create({
            'name': 'd7_viewer', 'login': 'd7_viewer', 'group_ids': [Command.set([self.env.ref('ei_legacy_master.group_ei_user').id])]})
        with self.assertRaises(AccessError):
            self.env['ei.feeding.desk'].with_user(viewer).product_take('SYN NOT ALLOWED 1.00X1000')
        self.assertFalse(self.env['product.product'].search_count([('name', '=', 'SYN NOT ALLOWED 1.00X1000')]))
        d = self.da('SYN-D7-MIX', '2026-12-10')
        old = self.coil(d, gst_code='0.00')                                   # a coil fed before 7 Dec kept its GST code
        self.assertEqual(old.gst_code, '0.00', 'the old value is kept; only the box is gone')
        own = self.coil(d, thickness='1.98', width='1219', size_note='MILL CERT 1.98', material_desc='SYN GP 2.00X1219 PRIME - DESC C')
        self.desk.submit(d.id)
        rows = {r['line_id']: r for r in self.sheet('2026-12-10')['rows']}
        self.assertEqual((rows[own.id]['thick'], rows[own.id]['width']), ('1.98', '1219'), 'the coil\'s own size, not the item\'s')
        self.assertEqual(rows[own.id]['item'], 'SYN GP 2.00X1219 PRIME - DESC C', 'the edited description is the ITEM on the sheet')

    # ------------------------------------------------------------------ 7 Dec (later): PDF, Excel and Print everywhere needed
    def test_09_pdf_excel_and_print_on_lists_and_reports(self):
        from odoo.exceptions import UserError
        self.pay('2026-12-07', 15000000)
        self.pay('2026-12-07', 777, submit=False)
        P = self.env['ei.list.print'].with_user(self.maker)
        payload = {'model': 'ei.daybook.entry', 'domain': [('date', '=', '2026-12-07')], 'fields': ['date', 'name', 'amount', 'state', 'credit_code_id'],
                   'order': [{'name': 'amount', 'asc': False}], 'title': 'Cash book entries'}
        d = P.report_values(P._clean(payload))
        self.assertEqual([c['label'] for c in d['cols']][:3], ['Entry date', 'Entry no.', 'Amount'])
        self.assertEqual((d['count'], d['rows'][0][0], d['rows'][0][2], d['totals'][2]), (2, '07/12/2026', '15,000,000.00', '15,000,777.00'))
        self.assertEqual(P.pdf(payload)['report_name'], 'ei_ui_theme.report_ei_list')
        html, _t = self.env['ir.actions.report']._render_qweb_html('ei_ui_theme.action_report_ei_list', None, data=P._clean(payload))
        self.assertIn(b'15,000,000.00', html)
        self.assertIn(b'Cash book entries', html)
        self.assertTrue(P.direct(payload)['params']['url'].startswith('/report/html/ei_ui_theme.report_ei_list?options='))
        act = P.excel(dict(payload, ids=[self.env['ei.daybook.entry'].search([('amount', '=', 777)]).id]))
        att = self.env['ir.attachment'].browse(int(act['url'].split('/web/content/')[1].split('?')[0]))
        text = ''.join(zipfile.ZipFile(io.BytesIO(att.raw.content)).read(n).decode() for n in zipfile.ZipFile(io.BytesIO(att.raw.content)).namelist() if n.startswith('xl/'))
        self.assertIn('777', text, 'only the ticked row')
        self.assertNotIn('15000000', text)
        with self.assertRaises(UserError):
            P.excel(dict(payload, model='res.users'))                       # only the Export International lists
        # the day book, the order request and the customer ledger: Print opens the print window on the on-screen page; day book Excel
        w = self.env['ei.daybook.print'].with_user(self.maker).create({'date_from': '2026-12-07', 'date_to': '2026-12-07', 'kind': 'cash', 'include_waiting': True})
        self.assertEqual(w.action_direct()['params']['url'], '/report/html/ei_daybook.report_daybook/%s' % w.id)
        act = w.action_excel()
        att = self.env['ir.attachment'].browse(int(act['url'].split('/web/content/')[1].split('?')[0]))
        z = zipfile.ZipFile(io.BytesIO(att.raw.content))
        text = ''.join(z.read(n).decode() for n in z.namelist() if n.startswith('xl/'))
        self.assertIn('Not approved yet', text)
        self.assertIn('96.12', text)
        for mode, kind in (('pdf', 'ir.actions.report'), ('excel', 'ir.actions.act_url'), ('print', 'ir.actions.client'), ('view', 'ir.actions.report')):
            self.assertEqual(self.env['ei.daybook.print'].with_user(self.maker).ei_today('cash', mode)['type'], kind, mode)
        self.seven('2026-12-07')
        o = self.env['ei.order.request'].with_user(self.maker).create({'date': '2026-12-07'})
        self.assertEqual(o.action_direct()['params']['url'], '/report/html/ei_daybook.report_order_request/%s' % o.id)

    # ------------------------------------------------------------------ D07-12: the brief's other payment cases
    def test_10_payment_cases_prior_day_expense_duplicate_other_supplier_shared_code(self):
        self.seven('2026-12-07', 'SYN-D7-CASES')
        self.pay('2026-12-06', 700000)                                       # paid the day before: not on the 7th's sheet
        self.pay('2026-12-07', 5000, debit=self.c_pl)                        # an expense to the P&L code: not a payment to the supplier
        a = self.pay('2026-12-07', 1000000)
        with self.assertRaises(UserError), self.env.cr.savepoint():         # the same payment typed twice is stopped
            self.pay('2026-12-07', 1000000)
        r = self.book.desk_save('cash', False, {'date': '2026-12-07', 'amount': 1000000, 'credit_code_id': self.c_bank.id, 'debit_code_id': self.c_trade.id,
                                                 'credit_narration': 'PAID', 'duplicate_ok_reason': 'TEST: two cheques'}, True)
        b = self.env['ei.daybook.entry'].browse(r['entry']['id'])           # both real (reason written): two entries, each listed once
        s = self.sheet('2026-12-07')
        self.assertEqual((a.state, b.state), ('approved', 'approved'))
        self.assertEqual(sorted(x['entry'] for x in s['payments']), sorted([a.name, b.name]))
        self.assertEqual((s['total_paid'], s['closing'], s['balance_known']), (2000000.0, 4918985.05, True))
        # rerun: the same figures (nothing is written by printing)
        self.assertEqual(self.sheet('2026-12-07')['closing'], 4918985.05)
        # the purchase code is linked to another mill: the payments are not put on this sheet and the balance is not touched
        other = self.env['res.partner'].create({'name': 'SYN OTHER MILLS', 'is_company': True, 'ei_is_supplier_mill': True})
        self.c_trade.sudo().mill_partner_id = other
        s = self.sheet('2026-12-07')
        self.assertEqual((s['payments'], s['total_paid'], s['closing']), ([], 0.0, 6918985.05))
        self.assertEqual(sorted(x['entry'] for x in s['loose']), sorted([a.name, b.name]))
        self.assertTrue(all('linked to SYN OTHER MILLS' in x['reason'] for x in s['loose']))
