"""Stock (16 Dec 2026, reports 8-9; built the old system's way on 17 Dec 2026), replayed on synthetic codes (no client code or name):
  * into stock: a coil fed with a STOCK code as its Sales code is approved without a customer, is owed by nobody (not in Due
    Payments, not in Receivables) and debits the stock code in the shared dataset;
  * out of stock: a coil fed with the stock code as its Purchase code names the stock coil by its number; it is linked by itself;
    a coil is sold whole and once (client, 19 Dec 2026), never a coil that is not in that stock; it is not ordered from the mill;
  * history: correcting the selling DA puts the coil back (nothing deleted); a stock coil already sold from cannot be replaced;
  * the report: the old stock sheet (one line per coil still in stock, running balance, PAYMENT DUE); screen, Excel; empty says so.
"""
import io
import json
import zipfile
from datetime import date

from odoo import Command
from odoo.exceptions import UserError, ValidationError
from odoo.tests import TransactionCase, tagged


@tagged('post_install', '-at_install', 'ei')
class TestStock(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env
        env['ei.approval.policy'].sudo().set_all(False)
        pkr = env.ref('base.PKR'); pkr.active = True
        if env.company.currency_id != pkr:
            env['res.currency.rate'].create({'currency_id': pkr.id, 'name': '2020-01-01', 'rate': 280.0, 'company_id': env.company.id})
        cls.maker = env['res.users'].with_context(no_reset_password=True).create({
            'name': 'stk_maker', 'login': 'stk_maker', 'tz': 'Asia/Karachi',
            'group_ids': [Command.set([env.ref(g).id for g in ('ei_contract_da.group_ei_contract_staff', 'ei_bank_operations.group_ei_bank_officer',
                                                                'ei_cashbook.group_ei_cash_clerk', 'ei_legacy_master.group_ei_user')])]})
        env['ir.config_parameter'].sudo().set_str('ei_da_feeding.purchase_code_words', json.dumps({'mills': [], 'buyers': []}))
        cls.mill = env['res.partner'].create({'name': 'SYN SIGMA STEEL', 'is_company': True, 'ei_is_supplier_mill': True})
        cls.buyer = env['res.partner'].create({'name': 'SYN OMEGA BUYING', 'is_company': True, 'ei_is_purchase_in': True})
        batch = env['ei.import.batch'].sudo().create({'name': 'synthetic stock'})
        code = lambda c, sheet, name: env['ei.legacy.code'].sudo().create({
            'legacy_code': c, 'source_sheet': sheet, 'source_sheet_key': sheet, 'source_row': 3, 'original_name': name, 'batch_id': batch.id,
            'verification_status': 'approved'})
        cls.c_a = code('81.10', 'CUSTOMER', 'SYN ALPHA TRADERS')
        cls.c_trade = code('86.12', 'FOR PURCHASE', 'SYN SIGMA OMEGA PUR & SLS')
        cls.c_stock = code('86.05', 'FOR PURCHASE', 'SYN SIGMA STOCK')
        cls.c_stock2 = code('86.09', 'FOR PURCHASE', 'SYN OTHER STOCK')
        cls.c_pl = code('87.84', 'PROFIT & LOSS', 'SYN SIGMA OMEGA P&L')
        for c in (cls.c_trade, cls.c_stock, cls.c_stock2):
            c.write({'mill_partner_id': cls.mill.id, 'buyer_partner_id': cls.buyer.id})
        (cls.c_stock | cls.c_stock2).write({'is_stock': True})
        ton = env.ref('uom.product_uom_ton')
        cls.item = env['product.product'].create({'name': 'SYN GP 0.50X1219 PRIME', 'uom_id': ton.id})
        cls.desk = env['ei.feeding.desk'].with_user(cls.maker)

    # ------------------------------------------------------------------ helpers
    def da(self, name, day):
        return self.env['ei.da'].browse(self.desk.da_create({'name': name, 'date': day}))

    def coil(self, d, kg, buy, sell, cust, trade, coil_no='', **kw):
        vals = {'product_id': self.item.id, 'weight_kg': kg, 'method': 'direct_no_commission', 'purchase_rate': buy, 'sale_rate': sell,
                'basic_rate': '', 'customer_code_id': cust.id, 'trade_code_id': trade.id, 'pl_code_id': self.c_pl.id, 'grade': 'PRIME',
                'thickness': '', 'width': '', 'coil_no': coil_no, 'sales_date': d.date}
        vals.update(kw)
        return self.env['ei.da.line'].browse(self.desk.save_line(d.id, False, vals)['line_id'])

    def into_stock(self):
        d = self.da('SYN-IN-1', '2026-12-01')
        l = self.coil(d, '5000', '200000', '205000', self.c_stock, self.c_trade, 'SYN-C1')
        self.desk.submit(d.id)
        self.assertEqual(d.state, 'approved')
        return l

    def sell(self, name, day, kg, coil_no='SYN-C1', submit=True):
        d = self.da(name, day)
        l = self.coil(d, kg, '205000', '215000', self.c_a, self.c_stock, coil_no)
        if submit:
            self.desk.submit(d.id)
            self.assertEqual(d.state, 'approved')
        return l

    def report(self, as_of='2026-12-31', **kw):
        return self.env['ei.stock.report'].with_user(self.maker).create(dict({'stock_code_id': self.c_stock.id, 'as_of': as_of}, **kw))

    # ------------------------------------------------------------------ tests
    def into_stock2(self):
        d = self.da('SYN-IN-2', '2026-12-02')
        l = self.coil(d, '3000', '200000', '206000', self.c_stock, self.c_trade, 'SYN-C2')
        self.desk.submit(d.id)
        return l

    def test_01_into_stock_is_owed_by_nobody(self):
        l = self.into_stock()
        self.assertFalse(l.customer_id, "a coil put into stock has no customer")
        self.assertEqual(l.customer_code_id, self.c_stock)
        self.assertFalse(self.env['ei.due.payment'].search([('line_id', '=', l.id)]), "stock is owed by nobody: not in Due Payments")
        rec = self.env['ei.receivables.report'].with_user(self.maker).create({'date_to': '2026-12-31'}).report_data()
        self.assertNotIn('86.05', [r['code'] for r in rec['rows']])
        ms = [m for m in self.env['ei.code.book'].movements(date(2026, 12, 31)) if m.get('line') == l]
        self.assertEqual([(m['code'], m['dr'], m['cr']) for m in ms if m['src'] == 'sale'], [(self.c_stock, 1025000, 0)])
        self.assertEqual(sum(m['dr'] for m in ms), sum(m['cr'] for m in ms))
        d = self.report().report_data()
        self.assertEqual([(r['coil'], r['qty'], r['rate'], r['days'], r['debit'], r['balance']) for r in d['rows']],
                         [('SYN-C1', 5.0, 205000.0, 30, 1025000, 1025000)])

    def test_02_sold_whole_from_stock(self):
        src = self.into_stock()
        self.into_stock2()
        self.assertEqual([(o['ref'], o['left']) for o in self.desk.stock_open(self.c_stock.id)], [('SYN-C1', 5.0), ('SYN-C2', 3.0)])
        out = self.sell('SYN-OUT-1', '2026-12-05', '5000')
        self.assertEqual(out.from_stock_line_id, src, "linked by itself from the coil number")
        self.assertEqual(out.customer_id.name, 'SYN ALPHA TRADERS')
        self.assertEqual(out._requestable_mtl(), 0, "a coil sold from stock is not ordered from the mill")
        req = self.env['ei.order.request'].with_user(self.maker).create({'date': '2026-12-05'})
        self.assertNotIn(out, req._lines())
        # the sold coil leaves the sheet; the other stays (as the old sheet the next day)
        d = self.report().report_data()
        self.assertEqual([(r['coil'], r['balance']) for r in d['rows']], [('SYN-C2', 618000)])
        self.assertEqual((d['coils'], d['qty'], d['balance']), (1, 3.0, 618000))
        # as of a day before the sale, both coils are on the sheet
        self.assertEqual([r['coil'] for r in self.report(as_of='2026-12-04').report_data()['rows']], ['SYN-C1', 'SYN-C2'])
        self.assertEqual([o['ref'] for o in self.desk.stock_open(self.c_stock.id)], ['SYN-C2'])
        # with the sold coils: the coil and its sale (credit) net to nothing
        full = self.report(show_sold=True).report_data()
        self.assertEqual([(r['coil'], r['debit'], r['credit']) for r in full['rows'][:2]], [('SYN-C1', 1025000, 0), ('SYN-C1', 0, 1025000)])
        self.assertEqual(full['balance'], 618000)

    def test_03_whole_once_and_only_a_coil_in_stock(self):
        self.into_stock()
        with self.assertRaisesRegex(UserError, 'sold whole'):
            self.sell('SYN-OUT-0', '2026-12-05', '2000')
        self.sell('SYN-OUT-1', '2026-12-05', '5000')
        with self.assertRaisesRegex(UserError, 'has no coil left'):
            self.sell('SYN-OUT-2', '2026-12-06', '5000')                          # sold once
        self.into_stock2()
        with self.assertRaisesRegex(UserError, 'Coils in stock: SYN-C2'):
            self.sell('SYN-OUT-3', '2026-12-06', '500', coil_no='SYN-NOPE')
        with self.assertRaisesRegex(UserError, 'type the coil number'):
            self.sell('SYN-OUT-4', '2026-12-06', '500', coil_no='')
        with self.assertRaisesRegex(UserError, 'has no coil left'):
            d = self.da('SYN-OUT-5', '2026-12-06')
            self.coil(d, '3000', '205000', '215000', self.c_a, self.c_stock2, 'SYN-C2')    # another stock has no such coil

    def test_04_correcting_the_sale_puts_it_back(self):
        src = self.into_stock()
        out = self.sell('SYN-OUT-1', '2026-12-05', '5000')
        # the coil in stock cannot be replaced by a correction while a sale from it stands
        fix_in = self.env['ei.da'].browse(self.desk.da_correct(src.da_id.id, 'SYN wrong weight')['id'])
        with self.assertRaisesRegex(UserError, 'already sold from it'):
            self.desk.submit(fix_in.id)
        # the sale is corrected to another customer: the old sale stays (superseded), the coil is sold once, by the correction
        fix = self.env['ei.da'].browse(self.desk.da_correct(out.da_id.id, 'SYN wrong customer')['id'])
        self.desk.submit(fix.id)
        self.assertEqual(fix.state, 'approved')
        self.assertEqual(out.da_id.state, 'amended')
        self.assertTrue(out.exists(), "nothing is deleted")
        self.assertEqual(fix.line_ids.from_stock_line_id, src)
        self.assertFalse(self.report().report_data()['rows'])
        # the correction is cancelled: the coil is back on the sheet
        fix.with_context(ei_system=True).write({'state': 'cancelled'})
        self.assertEqual([r['coil'] for r in self.report().report_data()['rows']], ['SYN-C1'])

    def test_05_report_on_screen_and_in_excel(self):
        with self.assertRaisesRegex(UserError, 'No coil in stock 86.05'):
            self.report().action_preview()
        self.into_stock()
        self.into_stock2()
        self.sell('SYN-OUT-1', '2026-12-05', '5000')
        w = self.report()
        html = self.env['ir.actions.report']._render_qweb_html('ei_daybook.action_report_stock_html', w.ids)[0].decode()
        for text in ('SYN SIGMA STOCK', '86.05', 'SYN-IN-2', 'SYN-C2', '618000', 'PAYMENT DUE', 'M/DAYS', 'LIFTING DT'):
            self.assertIn(text, html)
        self.assertNotIn('SYN-C1', html)
        act = w.action_excel()
        att = self.env['ir.attachment'].browse(int(act['url'].split('/web/content/')[1].split('?')[0]))
        z = zipfile.ZipFile(io.BytesIO(att.raw.content))
        xml = ''.join(z.read(n).decode() for n in z.namelist() if n.startswith('xl/'))
        self.assertIn('BAL.AMOUNT', xml)
        self.assertEqual(w.action_print()['report_name'], 'ei_daybook.report_stock')

    def test_06_only_purchase_codes_are_stock_codes(self):
        with self.assertRaises((UserError, ValidationError)):
            self.c_a.write({'is_stock': True})
        self.assertFalse(self.env['ei.legacy.code']._mark_stock_codes() - self.env['ei.legacy.code'], "no list shipped in the source")
        self.assertEqual(self.env['ei.da.line']._stock_open_coils(self.c_stock, self.env['res.company'].create({'name': 'SYN OTHER CO'})), [])

    def test_07_single_entry_cash_book_and_party_transfer(self):
        """Cash book as the old system (client, 19 Dec 2026): one party code, the other side is the SAFE by itself; two parties with no
        SAFE or bank (an E/T transfer) are allowed and move both parties' ledgers."""
        batch = self.env['ei.import.batch'].sudo().create({'name': 'synthetic cash'})
        safe = self.env['ei.legacy.code'].sudo().create({'legacy_code': '85.01', 'source_sheet': 'BANK', 'source_sheet_key': 'BANK',
                                                          'source_row': 3, 'original_name': 'SYN SAFE', 'batch_id': batch.id,
                                                          'verification_status': 'approved'})
        c_b = self.env['ei.legacy.code'].sudo().create({'legacy_code': '81.11', 'source_sheet': 'CUSTOMER', 'source_sheet_key': 'CUSTOMER',
                                                         'source_row': 4, 'original_name': 'SYN BETA', 'batch_id': batch.id,
                                                         'verification_status': 'approved'})
        self.env['ir.config_parameter'].sudo().set_str('ei_daybook.cash_in_hand_code', '85.01')
        book = self.env['ei.daybook.desk'].with_user(self.maker)
        self.assertEqual(book.desk_list('cash')['safe']['code'], '85.01')
        r = book.desk_save('cash', False, {'date': '2026-12-09', 'amount': 150000, 'credit_code_id': self.c_a.id, 'credit_narration': 'SYN RECEIVED'}, True)
        e = self.env['ei.daybook.entry'].browse(r['entry']['id'])
        self.assertEqual((e.credit_code_id, e.debit_code_id, e.state), (self.c_a, safe, 'approved'), "received cash: the SAFE is debited")
        r = book.desk_save('cash', False, {'date': '2026-12-09', 'amount': 2600, 'debit_code_id': c_b.id, 'debit_narration': 'SYN PAID'}, True)
        e2 = self.env['ei.daybook.entry'].browse(r['entry']['id'])
        self.assertEqual((e2.credit_code_id, e2.debit_code_id), (safe, c_b), "paid cash: the SAFE is credited")
        r = book.desk_save('cash', False, {'date': '2026-12-09', 'amount': 500000, 'credit_code_id': self.c_a.id, 'debit_code_id': c_b.id,
                                           'credit_narration': 'SYN E/T'}, True)
        e3 = self.env['ei.daybook.entry'].browse(r['entry']['id'])
        self.assertEqual((e3.credit_code_id, e3.debit_code_id, e3.state), (self.c_a, c_b, 'approved'), "E/T between two parties, no SAFE")
        bal = self.env['ei.code.book'].balances(date(2026, 12, 9), code_ids=[self.c_a.id, c_b.id, safe.id])
        self.assertEqual({k: v[1] - v[2] for k, v in bal.items()}, {self.c_a.id: -650000, c_b.id: 502600, safe.id: 147400})
        # no SAFE code set: nothing is guessed, both codes are needed
        self.env['ir.config_parameter'].sudo().set_str('ei_daybook.cash_in_hand_code', '')
        with self.assertRaisesRegex(UserError, 'DEBIT code'):
            book.desk_save('cash', False, {'date': '2026-12-09', 'amount': 1000, 'credit_code_id': self.c_a.id}, True)

    def test_08_post_invoice_after_approval(self):
        """Post Invoice (client, 19 Dec 2026): invoice number and date of a coil, also after the DA is approved; nothing else changes."""
        l = self.into_stock()
        before = (l.mtl, l.sale_amount, l.purchase_amount)
        da = self.desk.post_invoice(l.da_id.id, l.id, ' SYN-INV-77 ', '2026-12-03')
        self.assertTrue(da['can_post_invoice'])
        self.assertEqual((l.inv_number, str(l.inv_date)), ('SYN-INV-77', '2026-12-03'))
        self.assertEqual((l.mtl, l.sale_amount, l.purchase_amount), before)
        self.assertIn('SYN-INV-77', l.da_id.message_ids[:1].body)
        with self.assertRaises(UserError):
            self.desk.post_invoice(l.da_id.id, 0, 'X', '')

    def test_09_recovery_of_transport_line(self):
        """8.09 Recovery of Transport (client, 19 Dec 2026), replayed on the figures of the client's DO 166810NOV of 09/12/2026 (synthetic
        codes): 7.312 MTL, sale 263,809.04, purchase 234,763.98, transport 10,500 per MTL. Four lines, each rounded on its own as the old
        print: sale DE 1,928,972; purchase CR 1,716,594; P&L CR 135,601 (PU 18,545.06); transport CR 76,776; DIFF 1."""
        P = self.env['ir.config_parameter'].sudo()
        batch = self.env['ei.import.batch'].sudo().create({'name': 'synthetic transport'})
        c_tr = self.env['ei.legacy.code'].sudo().create({'legacy_code': '88.09', 'source_sheet': 'EXPENSES', 'source_sheet_key': 'EXPENSES',
                                                          'source_row': 10, 'original_name': 'SYN RECOVERY OF TRANSPORT', 'batch_id': batch.id,
                                                          'verification_status': 'approved'})
        d = self.da('SYN-DO-T', '2026-12-09')
        P.set_str('ei_da_feeding.transport_code', '')
        with self.assertRaisesRegex(UserError, 'Recovery of Transport code'):
            self.coil(d, '7312', '234763.98', '263809.04', self.c_a, self.c_trade, 'SYN-T1', transport_rate='10500')
        P.set_str('ei_da_feeding.transport_code', '88.09')
        with self.assertRaisesRegex(UserError, 'below zero'):
            self.coil(d, '7312', '234763.98', '263809.04', self.c_a, self.c_trade, 'SYN-T1', transport_rate='-5')
        with self.assertRaisesRegex(UserError, 'After transport'):
            self.coil(d, '7312', '234763.98', '263809.04', self.c_a, self.c_trade, 'SYN-T1', transport_rate='30000')
        l = self.coil(d, '7312', '234763.98', '263809.04', self.c_a, self.c_trade, 'SYN-T1', transport_rate='10,500')
        self.assertEqual((l.transport_rate, l.transport_code_id), (10500.0, c_tr))
        load = self.desk.da_load(d.id)
        self.assertEqual(load['transport_code']['code'], '88.09')
        self.assertEqual(load['lines'][0]['transport_rate'], 10500.0)
        self.desk.submit(d.id)
        self.assertEqual(d.state, 'approved')
        ms = [m for m in self.env['ei.code.book'].movements(date(2026, 12, 9)) if m.get('line') == l]
        self.assertEqual([(m['src'], m['code'], m['dr'], m['cr']) for m in ms],
                         [('sale', self.c_a, 1928972, 0), ('purchase', self.c_trade, 0, 1716594), ('pl', self.c_pl, 0, 135601),
                          ('transport', c_tr, 0, 76776)])
        self.assertAlmostEqual([m for m in ms if m['src'] == 'pl'][0]['rate'], 18545.06, places=2)
        seg = self.env['ei.segment.report'].with_user(self.maker).create({'date_from': '2026-12-09', 'date_to': '2026-12-09'}).report_data()
        b = seg['groups'][0]['blocks'][0]
        self.assertEqual([(r['code'], round(r['pu'], 2), r['de'], r['cr']) for r in b['rows']],
                         [('81.10', 263809.04, 1928972, 0), ('86.12', 234763.98, 0, 1716594), ('87.84', 18545.06, 0, 135601),
                          ('88.09', 10500.0, 0, 76776)])
        self.assertEqual((b['credit'], b['debit'], b['diff'], b['invoice']), (1928971, 1928972, 1, 1716594))
        # a later DA of the same purchase copies nothing by itself: a coil without transport has three lines, the P&L as before
        d2 = self.da('SYN-DO-T2', '2026-12-09')
        l2 = self.coil(d2, '4660', '239150.19', '259950.19', self.c_a, self.c_trade, 'SYN-T2')
        self.assertFalse(l2.transport_code_id)
        self.desk.submit(d2.id)
        ms2 = [(m['src'], m['dr'], m['cr']) for m in self.env['ei.code.book'].movements(date(2026, 12, 9)) if m.get('line') == l2]
        self.assertEqual(ms2, [('sale', 1211368, 0), ('purchase', 0, 1114440), ('pl', 0, 96928)])
