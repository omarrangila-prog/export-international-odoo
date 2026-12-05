"""The client's 2-4 Dec 2026 requests, replayed through the real screens' methods (synthetic codes and parties; the client's own
figures are used only as arithmetic fixtures):
  * payment terms 30 / 40 / 60 days, counted from the sales date (else the DA date), month ends and leap years;
  * the purchase value at full precision: 1.274 MTL x 202,379.164944 = 257,831.06 (the client's order request photo);
  * the order request: one sheet per supplier x purchasing company, the same DA on several lines never merged, VALUE = purchase;
  * the customer ledger of the client's one-page party ledger: opening 46,260,160 Dr, five sales, five receipts, every
    running balance, 14.822 MTL, 3,840,657 / 780,530, closing 49,320,287 Dr, PAYMENT DUE 49,320,287 / NOT DUE 0;
  * corrections: a draft is edited; a DA waiting for approval is taken back; an approved DA is corrected by an amendment that
    replaces it; an approved day-book entry is reversed and re-entered. Due Payments and the ledger stay right after each.
"""
import io
import json
import zipfile
from datetime import date

from odoo import Command, fields
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged

PARAMS = {'sales_tax_pct': '18', 'additional_pct': '0.1', 'commission_pct': '1.32', 'cn_amount': '0', 'cn_commission_pct': '1.32'}


@tagged('post_install', '-at_install', 'ei')
class TestDec04(TransactionCase):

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
        cls.maker = mk('d4_maker', 'ei_contract_da.group_ei_contract_staff', 'ei_bank_operations.group_ei_bank_officer', 'ei_cashbook.group_ei_cash_clerk')
        cls.checker = mk('d4_checker', 'ei_contract_da.group_ei_contract_approver', 'ei_contract_da.group_ei_contract_staff',
                         'ei_bank_operations.group_ei_bank_officer', 'ei_bank_operations.group_ei_bank_approver',
                         'ei_cashbook.group_ei_cash_clerk', 'ei_cashbook.group_ei_cash_approver')
        acct = mk('d4_acct', 'ei_contract_da.group_ei_formula_approver')
        f = env.ref('ei_contract_da.formula_isl_asml_dealer_net')
        if f.state == 'draft':
            f.with_user(acct).action_approve()
        env['ir.config_parameter'].sudo().set_str('ei_da_feeding.purchase_code_words', json.dumps({
            'mills': [[r'\bZETA\b', ['ZETA STEEL']], [r'\bKAPPA\b', ['KAPPA STEEL']]],
            'buyers': [[r'\bHOMECO\b', ['@company']], [r'\bVENTURA\b', ['VENTURA TRADING']]]}))
        cls.mill = env['res.partner'].create({'name': 'ZETA STEEL MILLS LTD', 'is_company': True, 'ei_is_supplier_mill': True,
                                              'ei_feeding_formula_id': f.id})
        env['res.partner'].create({'name': 'KAPPA STEEL LIMITED', 'is_company': True, 'ei_is_supplier_mill': True})
        cls.ventura = env['res.partner'].create({'name': 'VENTURA TRADING', 'is_company': True, 'ei_is_purchase_in': True})
        batch = env['ei.import.batch'].sudo().create({'name': 'synthetic 4 dec'})
        code = lambda c, sheet, name: env['ei.legacy.code'].sudo().create({
            'legacy_code': c, 'source_sheet': sheet, 'source_sheet_key': sheet, 'source_row': 3, 'original_name': name, 'batch_id': batch.id,
            'verification_status': 'approved'})
        cls.c_homeco = code('95.01', 'FOR PURCHASE', 'ZETA HOMECO PUR & SLS')
        cls.c_ventura = code('95.13', 'FOR PURCHASE', 'ZETA VENTURA PUR & SLS')
        cls.c_kappa = code('94.01', 'FOR PURCHASE', 'KAPPA HOMECO PUR & SLS')
        cls.c_pl = code('97.84', 'PROFIT & LOSS', 'ZETA HOMECO P&L')
        cls.c_cust = code('91.24', 'CUSTOMER', 'SYNTHETIC MARKET PARTY')
        cls.c_cust2 = code('91.62', 'CUSTOMER', 'SYNTHETIC SECOND PARTY')
        cls.c_bank1 = code('95.50', 'BANK', 'SYNTHETIC BANK ONE')
        cls.c_bank2 = code('95.51', 'BANK', 'SYNTHETIC BANK TWO')
        cls.ton = env.ref('uom.product_uom_ton')
        cls.item = env['product.product'].create({'name': 'SYN CR 2.00X1219 GRADE-B', 'uom_id': cls.ton.id})
        cls.desk = env['ei.feeding.desk'].with_user(cls.maker)
        cls.book = env['ei.daybook.desk'].with_user(cls.maker)

    # ------------------------------------------------------------------ helpers (the screens' own methods)
    def da(self, name, day='2026-11-30'):
        return self.env['ei.da'].browse(self.desk.da_create({'name': name, 'date': day}))

    def coil(self, d, **kw):
        vals = {'product_id': self.item.id, 'weight_kg': '1274', 'method': 'commission', 'basic_rate': '173272.80', 'sale_offset': '0',
                'customer_code_id': self.c_cust.id, 'trade_code_id': self.c_homeco.id, 'pl_code_id': self.c_pl.id, 'grade': 'GRADE-B',
                'thickness': '2.00', 'width': '1219'}
        vals.update(kw)
        return self.env['ei.da.line'].browse(self.desk.save_line(d.id, False, vals)['line_id'])

    def confirm(self, d):
        self.desk.submit(d.id)
        self.assertEqual(d.state, 'approved')
        return d

    def receipt(self, amount, credit, debit, day='2026-11-30', narr='RECEIPT', **kw):
        r = self.book.desk_save('online', False, dict({'date': day, 'amount': amount, 'credit_code_id': credit.id, 'debit_code_id': debit.id,
                                                       'credit_narration': narr}, **kw), True)
        e = self.env['ei.daybook.entry'].browse(r['entry']['id'])
        self.assertEqual(e.state, 'approved')
        return e

    def xlsx_text(self, action):
        """The sheets of a downloaded Excel file as text."""
        self.assertTrue(action['url'].startswith('/web/content/'))
        att = self.env['ir.attachment'].browse(int(action['url'].split('/web/content/')[1].split('?')[0]))
        data = att.raw.content
        self.assertEqual(data[:2], b'PK')
        z = zipfile.ZipFile(io.BytesIO(data))
        return ''.join(z.read(n).decode() for n in z.namelist() if n.startswith('xl/'))

    # ------------------------------------------------------------------ 30 / 40 / 60 days
    def test_01_terms_30_40_60_from_the_sales_date(self):
        d = self.da('SYN-TERMS-1', '2026-11-30')
        for term, sales, due in ((30, '2026-11-30', '2026-12-30'), (40, '2026-11-30', '2027-01-09'), (60, '2026-11-30', '2027-01-29'),
                                 (30, '2027-01-31', '2027-03-02'), (5, '2026-12-31', '2027-01-05'), (30, '2028-01-30', '2028-02-29')):
            l = self.coil(d, pay_term_days=term, sales_date=sales, due_date='')
            self.assertEqual((fields.Date.to_string(l.due_date), l.pay_term_days), (due, term), (term, sales))
        l = self.coil(d, pay_term_days=30, sales_date='', due_date='')            # no sales date: from the DA date, never from today
        self.assertEqual(fields.Date.to_string(l.due_date), '2026-12-30')
        l = self.coil(d, pay_term_days=0, due_date='2028-02-29')                   # a typed date is kept as typed
        self.assertEqual((fields.Date.to_string(l.due_date), l.pay_term_days), ('2028-02-29', 0))
        with self.assertRaisesRegex(UserError, '0 to 365'):
            self.coil(d, pay_term_days=400, sales_date='2026-11-30')

    # ------------------------------------------------------------------ the order request photo
    def test_02_purchase_value_at_full_precision_and_the_order_request(self):
        d = self.da('40039327', '2026-12-01')
        l = self.coil(d)
        self.assertEqual((l.basic_rate, l.purchase_rate, l.mtl), (173272.8, 202379.16, 1.274))
        self.assertAlmostEqual(l.purchase_rate_exact, 202379.164944, places=6)
        self.assertEqual(l.purchase_amount, 257831.06)                               # not 257,831.05 (rate rounded first)
        # the same DA, more coils: a sale rate in the party's narration never changes the purchase value
        l2 = self.coil(d, weight_kg='1440', customer_code_id=self.c_cust2.id, sale_offset='-2000')
        self.assertEqual(l2.purchase_amount, 291426.0)                               # 1.440 x 202,379.164944 = 291,426.00 (photo row 2)
        self.confirm(d)
        d2 = self.da('40039370', '2026-12-01')                                       # another purchasing company, same supplier
        self.coil(d2, trade_code_id=self.c_ventura.id, weight_kg='2580', basic_rate='195950')
        self.confirm(d2)
        draft = self.da('40039999', '2026-12-01')                                     # a draft is never on the order request
        self.coil(draft)
        other = self.da('40039500', '2026-12-01')                                     # another supplier: its own sheet, never on Zeta's
        self.coil(other, trade_code_id=self.c_kappa.id, method='direct_no_commission', purchase_rate='200000', sale_rate='201000', basic_rate='')
        self.confirm(other)
        w = self.env['ei.order.request'].with_user(self.maker).create({'date': '2026-12-01'})
        sheets = w.sheets()
        self.assertEqual(sorted((s['purchaser'], s['supplier']) for s in sheets),
                         sorted([(self.env.company.name, 'ZETA STEEL MILLS LTD'), ('VENTURA TRADING', 'ZETA STEEL MILLS LTD'),
                                 (self.env.company.name, 'KAPPA STEEL LIMITED')]))
        zeta = self.env['ei.order.request'].create({'date': '2026-12-01', 'supplier_id': self.mill.id}).sheets()
        self.assertEqual({x['supplier'] for x in zeta}, {'ZETA STEEL MILLS LTD'})      # a supplier's sheets only
        sheets = zeta
        s = next(x for x in sheets if x['purchaser'] == self.env.company.name)
        self.assertEqual([r['order'] for r in s['rows']], ['40039327', '40039327'])   # two coils of one DA: two rows
        self.assertEqual([(r['rate'], r['weight'], r['rate_wo_comm'], r['value']) for r in s['rows']],
                         [(173272.8, 1.274, 202379.16, 257831.06), (173272.8, 1.44, 202379.16, 291426.0)])
        self.assertEqual([r['balance'] for r in s['rows']], [257831.06, 549257.06])
        self.assertEqual([(r['thick'], r['width'], r['grade'], r['inv_no_date']) for r in s['rows']],
                         [('2.00', '1219', 'GRADE-B', ''), ('2.00', '1219', 'GRADE-B', '')])     # the invoice is not there yet
        # the supplier's invoice arrives later: written on the same coil, no second line, no second purchase
        l.write({'inv_number': 'INV-778', 'inv_date': '2026-12-03'})
        again = self.env['ei.order.request'].create({'date': '2026-12-01', 'supplier_id': self.mill.id}).sheets()
        s2 = next(x for x in again if x['purchaser'] == self.env.company.name)
        self.assertEqual((len(s2['rows']), s2['rows'][0]['inv_no_date'], s2['total_value']), (2, 'INV-778 03/12/2026', 549257.06))
        self.assertEqual((s['total_value'], s['opening_given']), (549257.06, False))
        self.assertIn('ISL_ASML_DEALER_NET', s['method'])
        v = next(x for x in sheets if x['purchaser'] == 'VENTURA TRADING')
        self.assertEqual((v['rows'][0]['rate_wo_comm'], v['rows'][0]['value']), (228865.68, 590473.46))   # 2.580 x 228,865.681 = 590,473.46 (photo)
        one = self.env['ei.order.request'].create({'date': '2026-12-01', 'purchaser_id': self.ventura.id, 'opening': 1000})
        self.assertEqual(len(one.sheets()), 1)
        self.assertEqual(one.sheets()[0]['rows'][0]['balance'], 591473.46)
        self.assertIn('590473.46', self.xlsx_text(one.action_excel()))          # the downloaded file has the figures, not 0 bytes
        pdf, _t = self.env['ir.actions.report']._render_qweb_html('ei_daybook.report_order_request', one.ids)
        self.assertIn(b'590,473.46', pdf)
        real, kind = self.env['ir.actions.report']._render_qweb_pdf('ei_daybook.action_report_order_request', one.ids)
        self.assertEqual(kind, 'html')          # under test Odoo renders the PDF action as HTML (wkhtmltopdf would wait on the test lock)

    # ------------------------------------------------------------------ the customer ledger of the client's page
    def test_03_customer_ledger_reproduces_the_clients_page(self):
        E = self.env['ei.daybook.entry']
        op = E.with_user(self.maker).create({'kind': 'opening', 'date': '2026-11-29', 'amount': 46260160, 'debit_code_id': self.c_cust.id,
                                             'debit_narration': 'BALANCE BROUGHT FORWARD'})
        op.with_user(self.maker).action_submit()
        self.assertEqual(op.state, 'approved')
        sales = [('4110', '264832.5'), ('1562', '264332.5'), ('1698', '264332.5'), ('3684', '253686.4'), ('3768', '253686.4')]
        d = self.da('167879NOV', '2026-11-30')
        for kg, rate in sales:
            self.coil(d, method='direct_no_commission', weight_kg=kg, purchase_rate='250000', sale_rate=rate, sales_date='2026-11-30',
                      basic_rate='')
        self.confirm(d)
        for n, (amount, bank) in enumerate(((150000, self.c_bank1), (400000, self.c_bank2), (150000, self.c_bank1), (10000, self.c_bank1),
                                            (70530, self.c_bank1)), 1):
            self.receipt(amount, self.c_cust, bank, proof_ref='SYN-SLIP-%s' % n)       # two deposits of 150,000: two references, two payments
        with self.assertRaisesRegex(UserError, 'same date, amount and codes'):
            self.receipt(10000, self.c_cust, self.c_bank1)                             # the same again without a reference: asked

        w = self.env['ei.customer.ledger'].with_user(self.maker).create({'code_id': self.c_cust.id, 'date_from': '2026-11-30',
                                                                          'date_to': '2026-12-02'})
        L = w.ledger()
        self.assertEqual((L['opening'], L['opening_dc']), (46260160, 'DR'))
        self.assertEqual([(r['debit'], r['credit'], r['balance']) for r in L['rows']], [
            (1088462, 0, 47348622), (412887, 0, 47761509), (448837, 0, 48210346), (934581, 0, 49144927), (955890, 0, 50100817),
            (0, 150000, 49950817), (0, 400000, 49550817), (0, 150000, 49400817), (0, 10000, 49390817), (0, 70530, 49320287)])
        self.assertEqual((L['total_qty'], L['total_debit'], L['total_credit'], L['closing'], L['closing_dc']),
                         (14.822, 3840657, 780530, 49320287, 'DR'))
        self.assertEqual((L['not_due'], L['due']), (0, 49320287))
        self.assertEqual([r['mdays'] for r in L['rows']], [2, 2, 2, 2, 2, 0, 0, 0, 0, 0])
        self.assertEqual({r['rate'] for r in L['rows'][:5]}, {264832.5, 264332.5, 253686.4})
        self.assertEqual(L['rows'][5]['description'], 'SYNTHETIC BANK ONE 30/11/2026')
        self.assertIn('49320287', self.xlsx_text(w.action_excel()))
        html, _t = self.env['ir.actions.report']._render_qweb_html('ei_daybook.report_customer_ledger', w.ids)
        for figure in (b'46,260,160', b'47,348,622', b'49,320,287', b'3,840,657', b'780,530', b'14.822', b'264832.5'):
            self.assertIn(figure, html)
        real, kind = self.env['ir.actions.report']._render_qweb_pdf('ei_daybook.action_report_customer_ledger', w.ids)
        self.assertEqual(kind, 'html')          # under test Odoo renders the PDF action as HTML (wkhtmltopdf would wait on the test lock)
        # a sale due later is "not due" on the as-of day; paid first in, first out
        d2 = self.da('SYN-LATER', '2026-12-01')
        self.coil(d2, method='direct_no_commission', weight_kg='1000', purchase_rate='250000', sale_rate='260000', sales_date='2026-12-01',
                  pay_term_days=30, basic_rate='')
        self.confirm(d2)
        L2 = self.env['ei.customer.ledger'].create({'code_id': self.c_cust.id, 'date_from': '2026-11-30', 'date_to': '2026-12-02'}).ledger()
        self.assertEqual((L2['closing'], L2['not_due'], L2['due']), (49580287, 260000, 49320287))

    # ------------------------------------------------------------------ corrections
    def test_04_draft_da_is_simply_edited(self):
        d = self.da('SYN-DRAFT-WRONG', '2026-11-30')
        l = self.coil(d, sales_date='2026-11-30', pay_term_days=10)
        self.desk.da_rename(d.id, 'SYN-DRAFT-RIGHT')
        self.desk.da_save_header(d.id, {'date': '2026-11-29'})                         # wrong DA date
        self.assertEqual(fields.Date.to_string(d.date), '2026-11-29')
        self.desk.save_line(d.id, l.id, {'product_id': self.item.id, 'weight_kg': '1300', 'method': 'commission', 'basic_rate': '175000',
                                         'sale_offset': '-1000', 'customer_code_id': self.c_cust2.id, 'trade_code_id': self.c_homeco.id,
                                         'pl_code_id': self.c_pl.id, 'sales_date': '2026-11-28', 'pay_term_days': 10, 'due_date': ''})
        self.assertEqual((d.name, len(d.line_ids), l.mtl, l.basic_rate, l.customer_code_id, fields.Date.to_string(l.due_date)),
                         ('SYN-DRAFT-RIGHT', 1, 1.3, 175000, self.c_cust2, '2026-12-08'))

    def test_05_waiting_for_approval_is_taken_back_by_its_maker_only(self):
        self.env['ei.approval.policy'].sudo().set_all(True)
        d = self.da('SYN-WAIT', '2026-11-30')
        self.coil(d)
        self.desk.submit(d.id)
        self.assertEqual(d.state, 'under_review')
        with self.assertRaises(Exception):
            self.env['ei.feeding.desk'].with_user(self.checker).da_withdraw(d.id)    # not the person who submitted it
        r = self.desk.da_withdraw(d.id)
        self.assertEqual((d.state, r['editable']), ('draft', True))

    def test_06_approved_da_is_corrected_by_an_amendment_that_replaces_it(self):
        d = self.da('SYN-APPROVED', '2026-11-30')
        l = self.coil(d, method='direct_no_commission', purchase_rate='250000', sale_rate='260000', basic_rate='', sales_date='2026-11-30')
        self.confirm(d)
        Due = self.env['ei.due.payment']
        self.assertEqual(sum(Due.search([('code_id', '=', self.c_cust.id)]).mapped('amount')), 331240.0)
        before = self.env['ei.da'].search_count([])
        with self.assertRaisesRegex(UserError, 'Write what is wrong'):
            self.desk.da_correct(d.id, ' ')
        self.assertEqual(self.env['ei.da'].search_count([]), before)                 # a refused correction writes nothing
        r = self.desk.da_correct(d.id, 'TEST: wrong sale rate')
        new = self.env['ei.da'].browse(r['id'])
        self.assertEqual((new.state, new.previous_id, new.amendment_no, len(new.line_ids), d.state), ('draft', d, 1, 1, 'approved'))
        with self.assertRaisesRegex(UserError, 'already has a correction'):
            self.desk.da_correct(d.id, 'TEST: again')
        nl = new.line_ids
        self.desk.save_line(new.id, nl.id, {'product_id': self.item.id, 'weight_kg': '1274', 'method': 'direct_no_commission',
                                             'purchase_rate': '250000', 'sale_rate': '262000', 'customer_code_id': self.c_cust.id,
                                             'trade_code_id': self.c_homeco.id, 'pl_code_id': self.c_pl.id, 'sales_date': '2026-11-30'})
        self.confirm(new)
        self.assertEqual(d.state, 'amended')                                          # kept, marked superseded
        for x in (d, new):                                                            # who, and why, on both
            self.assertTrue(any('TEST: wrong sale rate' in (m.body or '') and 'd4_maker' in (m.body or '') for m in x.message_ids))
        self.assertEqual(l.sale_rate, 260000)                                         # the original record is unchanged
        self.assertEqual(sum(Due.search([('code_id', '=', self.c_cust.id)]).mapped('amount')), 333788.0)   # only the correction counts
        L = self.env['ei.customer.ledger'].create({'code_id': self.c_cust.id, 'date_from': '2026-11-01', 'date_to': '2026-11-30'}).ledger()
        self.assertEqual([r['debit'] for r in L['rows']], [333788])

    def test_07_approved_daybook_entry_is_reversed_and_reentered(self):
        d = self.da('SYN-PAID', '2026-11-30')
        self.coil(d, method='direct_no_commission', purchase_rate='250000', sale_rate='260000', basic_rate='', sales_date='2026-11-30')
        self.confirm(d)
        e = self.receipt(100000, self.c_cust, self.c_bank1, narr='WRONG AMOUNT')
        Due = self.env['ei.due.payment']
        self.assertEqual(Due.search([('code_id', '=', self.c_cust.id)]).received, 100000)
        r = self.env['ei.daybook.desk'].with_user(self.checker).desk_correct('online', e.id, 'TEST: amount was 120,000')
        new = self.env['ei.daybook.entry'].browse(r['entry']['id'])
        self.assertEqual((e.state, e.reversal_id.state, new.state, new.corrects_id, new.amount), ('reversed', 'approved', 'draft', e, 100000))
        self.assertEqual(Due.search([('code_id', '=', self.c_cust.id)]).received, 0)   # reversed: nothing received (not -100,000)
        self.env['ei.daybook.desk'].with_user(self.checker).desk_save('online', new.id, {'amount': '120000'}, True)
        self.assertEqual(new.state, 'approved')
        self.assertEqual(Due.search([('code_id', '=', self.c_cust.id)]).received, 120000)
        L = self.env['ei.customer.ledger'].create({'code_id': self.c_cust.id, 'date_from': '2026-11-01', 'date_to': '2026-12-31'}).ledger()
        self.assertEqual([(r['debit'], r['credit']) for r in L['rows']], [(331240, 0), (0, 100000), (0, 120000), (100000, 0)])
        self.assertEqual(L['closing'], 211240)
        # a receipt fed to the wrong party: corrected to the right code; both parties' ledgers are right
        wrong = self.receipt(5000, self.c_cust, self.c_bank2, narr='WRONG PARTY', proof_ref='SYN-WP-1')
        r2 = self.env['ei.daybook.desk'].with_user(self.checker).desk_correct('online', wrong.id, 'TEST: paid by the second party')
        self.env['ei.daybook.desk'].with_user(self.checker).desk_save('online', r2['entry']['id'], {'credit_code_id': self.c_cust2.id, 'amount': '5000'}, True)
        L1 = self.env['ei.customer.ledger'].create({'code_id': self.c_cust.id, 'date_from': '2026-11-01', 'date_to': '2026-12-31'}).ledger()
        L2 = self.env['ei.customer.ledger'].create({'code_id': self.c_cust2.id, 'date_from': '2026-11-01', 'date_to': '2026-12-31'}).ledger()
        self.assertEqual((L1['closing'], L2['closing'], L2['closing_dc']), (211240, -5000, 'CR'))
        with self.assertRaisesRegex(UserError, 'Only an approved entry'):
            self.book.desk_correct('online', e.reversal_id.id, ' x ')      # a reversal itself is never corrected
