"""The client's daily reports of 16 Dec 2026 ("Daily Reporting Requirements" 2-12), replayed on synthetic codes and parties (no client
name, no client figure as data). Each report is checked against figures worked out by hand from the entries made in the test, and
against the other reports that must agree with it (the customer ledger, the old prints' own rules):
  * one shared dataset: every movement of a sold coil adds up to nothing (sale = purchase + P&L), every entry has one Dr and one Cr;
  * daily cashbook: credit line then debit line of each entry, the SAFE's own lines replaced by BALANCE BROUGHT / CARRIED FORWARD,
    credit total = debit total, Combine = Cashbook then Online, cheque numbers kept as typed (leading zeros), drafts never printed;
  * receivables: name wise and code wise are the same rows in another order (1.09 before 1.10), T.AMOUNT = RECE. + N.RECE.,
    N.RECE. = the customer ledger's not due, TOTAL AMOUNT = RECEIVABLE + N.RECEIVABLE - PAYABLE;
  * group balances: group = the text before the dot, zero balances left out, GROUP TOTAL = debits - credits;
  * daily level summary: the day's Dr / Cr per code of the groups, SAFE as brought / carried forward;
  * customer number of days: the days add up to the balance; money received beyond it is a credit, never spread;
  * DA segment report: three lines per coil, DIFF 0, quantity once per coil, invoice value = purchase value;
  * order request: a purchase code paid on a day without coils gets a payment-only sheet;
  * customer ledger: a credit balance is never a negative PAYMENT DUE.
"""
import io
import json
import zipfile
from datetime import date

from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged

from odoo.addons.ei_daybook.models.old_reports import code_key
from odoo.addons.ei_daybook.models.reports import rupees


@tagged('post_install', '-at_install', 'ei')
class TestDec16(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env
        env['ei.approval.policy'].sudo().set_all(False)
        pkr = env.ref('base.PKR'); pkr.active = True
        if env.company.currency_id != pkr:
            env['res.currency.rate'].create({'currency_id': pkr.id, 'name': '2020-01-01', 'rate': 280.0, 'company_id': env.company.id})
        mk = lambda login, *gs: env['res.users'].with_context(no_reset_password=True).create({
            'name': login, 'login': login, 'tz': 'Asia/Karachi',
            'group_ids': [Command.set([env.ref(g).id for g in gs] + [env.ref('ei_legacy_master.group_ei_user').id])]})
        cls.maker = mk('d16_maker', 'ei_contract_da.group_ei_contract_staff', 'ei_bank_operations.group_ei_bank_officer', 'ei_cashbook.group_ei_cash_clerk')
        env['ir.config_parameter'].sudo().set_str('ei_da_feeding.purchase_code_words', json.dumps({'mills': [], 'buyers': []}))
        cls.mill = env['res.partner'].create({'name': 'SYN SIGMA STEEL', 'is_company': True, 'ei_is_supplier_mill': True})
        cls.buyer = env['res.partner'].create({'name': 'SYN OMEGA BUYING', 'is_company': True, 'ei_is_purchase_in': True})
        batch = env['ei.import.batch'].sudo().create({'name': 'synthetic 16 dec'})
        code = lambda c, sheet, name: env['ei.legacy.code'].sudo().create({
            'legacy_code': c, 'source_sheet': sheet, 'source_sheet_key': sheet, 'source_row': 3, 'original_name': name, 'batch_id': batch.id,
            'verification_status': 'approved'})
        cls.c_a = code('81.10', 'CUSTOMER', 'SYN ALPHA TRADERS')
        cls.c_b = code('81.09', 'CUSTOMER', 'SYN ZULU STEEL')
        cls.c_c = code('82.01', 'CUSTOMER', 'SYN BRAVO MARKET')
        cls.c_trade = code('86.12', 'FOR PURCHASE', 'SYN SIGMA OMEGA PUR & SLS')
        cls.c_trade2 = code('86.03', 'FOR PURCHASE', 'SYN SIGMA SECOND PUR & SLS')
        cls.c_pl = code('87.84', 'PROFIT & LOSS', 'SYN SIGMA OMEGA P&L')
        cls.c_safe = code('85.01', 'BANK', 'SYN SAFE')
        cls.c_bank = code('85.78', 'BANK', 'SYN BANK AMEEN')
        cls.c_exp = code('88.01', 'EXPENSES', 'SYN MISC EXPENSES')
        cls.c_trade.write({'mill_partner_id': cls.mill.id, 'buyer_partner_id': cls.buyer.id})
        cls.ton = env.ref('uom.product_uom_ton')
        cls.item = env['product.product'].create({'name': 'SYN GP 0.50X1219 PRIME', 'uom_id': cls.ton.id})
        cls.desk = env['ei.feeding.desk'].with_user(cls.maker)
        cls.book = env['ei.daybook.desk'].with_user(cls.maker)

    # ------------------------------------------------------------------ helpers
    def da(self, name, day):
        return self.env['ei.da'].browse(self.desk.da_create({'name': name, 'date': day}))

    def coil(self, d, kg, buy, sell, cust=None, **kw):
        vals = {'product_id': self.item.id, 'weight_kg': kg, 'method': 'direct_no_commission', 'purchase_rate': buy, 'sale_rate': sell,
                'basic_rate': '', 'customer_code_id': (cust or self.c_a).id if cust is not False else False,
                'trade_code_id': self.c_trade.id, 'pl_code_id': self.c_pl.id, 'grade': 'PRIME', 'thickness': '', 'width': ''}
        vals.update(kw)
        return self.env['ei.da.line'].browse(self.desk.save_line(d.id, False, vals)['line_id'])

    def confirm(self, d):
        self.desk.submit(d.id)
        self.assertEqual(d.state, 'approved')
        return d

    def entry(self, kind, day, amount, credit, debit, submit=True, **kw):
        r = self.book.desk_save(kind, False, dict({'date': day, 'amount': amount, 'credit_code_id': credit.id, 'debit_code_id': debit.id,
                                                   'credit_narration': kw.pop('narr', 'SYN')}, **kw), submit)
        e = self.env['ei.daybook.entry'].browse(r['entry']['id'])
        if submit:
            self.assertEqual(e.state, 'approved')
        return e

    def opening(self, code, day, amount, side='debit'):
        E = self.env['ei.daybook.entry'].with_user(self.maker)
        e = E.create({'kind': 'opening', 'date': day, 'amount': amount, '%s_code_id' % side: code.id,
                      '%s_narration' % side: 'BALANCE BROUGHT FORWARD'})
        e.action_submit()
        self.assertEqual(e.state, 'approved')
        return e

    def xlsx_text(self, action):
        att = self.env['ir.attachment'].browse(int(action['url'].split('/web/content/')[1].split('?')[0]))
        z = zipfile.ZipFile(io.BytesIO(att.raw.content))
        return ''.join(z.read(n).decode() for n in z.namelist() if n.startswith('xl/'))

    def html(self, xmlid, rec):
        return self.env['ir.actions.report']._render_qweb_html(xmlid, rec.ids)[0].decode()

    def sales_day(self):
        """Two sold coils on 09/12/2026 (DA SYN-DO-1, segment SEG 1), one sold coil of DA SYN-DO-2 (SEG A), and a coil without a sales code
        on a DA that stays a draft."""
        d1 = self.da('SYN-DO-1', '2026-12-09')
        l1 = self.coil(d1, '5446', '218987.90', '228500', segment='SEG 1', sales_date='2026-12-09')        # 1,244,411 / 1,192,608
        l2 = self.coil(d1, '3638', '258941.17', '262773.51', cust=self.c_b, segment='SEG 1', sales_date='2026-12-09', pay_term_days=30)
        self.confirm(d1)
        # a coil without a sales code cannot be submitted (the DA stays a draft): only approved DAs reach the reports
        d3 = self.da('SYN-DO-DRAFT', '2026-12-09')
        l3 = self.coil(d3, '1000', '200000', '210000', cust=False, segment='SEG 1')
        with self.assertRaises(UserError):
            self.desk.submit(d3.id)
        d2 = self.da('SYN-DO-2', '2026-12-09')
        l4 = self.coil(d2, '2000', '250000', '240000', cust=self.c_c, segment='SEG A', sales_date='2026-12-09', loss_reason='SYN loss')
        self.confirm(d2)
        return l1, l2, l3, l4

    # ------------------------------------------------------------------ the shared dataset
    def test_01_every_movement_balances(self):
        l1, l2, l3, l4 = self.sales_day()
        self.entry('cash', '2026-12-09', 2600, self.c_safe, self.c_exp)
        ms = self.env['ei.code.book'].movements(date(2026, 12, 9))
        self.assertEqual(sum(m['dr'] for m in ms), sum(m['cr'] for m in ms))
        a = [m for m in ms if m.get('line') == l1]
        self.assertEqual([(m['src'], m['code'], m['dr'], m['cr']) for m in a],
                         [('sale', self.c_a, 1244411, 0), ('purchase', self.c_trade, 0, 1192608), ('pl', self.c_pl, 0, 51803)])
        loss = [m for m in ms if m.get('line') == l4]
        self.assertEqual([(m['src'], m['dr'], m['cr']) for m in loss], [('sale', 480000, 0), ('purchase', 0, 500000), ('pl', 20000, 0)])
        self.assertFalse([m for m in ms if m.get('line') == l3], "a draft DA moves no code")
        self.assertEqual(self.env['ei.code.book'].unsold(date(2026, 12, 9)), {'count': 0, 'value': 0})

    # ------------------------------------------------------------------ 3 daily cashbook
    def test_02_daily_cashbook_safe_lines_combine_and_totals(self):
        self.opening(self.c_safe, '2026-12-01', 4812317)
        self.entry('cash', '2026-12-09', 12000000, self.c_bank, self.c_trade, narr='SYN EXP NEW', chq_no='70415528')
        self.entry('cash', '2026-12-09', 2600, self.c_safe, self.c_exp, narr='PAID CASH')
        self.entry('cash', '2026-12-09', 48260, self.c_safe, self.c_exp, narr='PAID FOR OFFICE')
        self.entry('cash', '2026-12-09', 1800000, self.c_bank, self.c_c, narr='SYN PAID', chq_no='0000004417', slip_no='052914')
        self.entry('online', '2026-12-09', 65000, self.c_a, self.c_bank, narr='SYN BANK 09/12/2026')
        self.entry('cash', '2026-12-09', 999, self.c_safe, self.c_exp, submit=False)              # a draft: never printed
        self.entry('cash', '2026-12-08', 777, self.c_safe, self.c_exp)                            # the day before: in the brought forward
        W = self.env['ei.daily.cashbook'].with_user(self.maker)
        cash = W.create({'date_from': '2026-12-09', 'date_to': '2026-12-09', 'book': 'cash', 'safe_code_id': self.c_safe.id})
        d = cash.report_data()
        self.assertEqual(len(d['days']), 1)
        rows = d['days'][0]['rows']
        self.assertEqual((rows[0]['desc'], rows[0]['credit'], rows[0]['code']), ('BALANCE BROUGHT FORWARD', 4812317 - 777, '85.01'))
        self.assertEqual((rows[-1]['desc'], rows[-1]['debit']), ('BALANCE CARRIED FORWARD', 4812317 - 777 - 2600 - 48260))
        self.assertEqual([(r['code'], r['credit'], r['debit']) for r in rows[1:-1]],
                         [('85.78', 12000000, 0), ('86.12', 0, 12000000), ('88.01', 0, 2600), ('88.01', 0, 48260),
                          ('85.78', 1800000, 0), ('82.01', 0, 1800000)], "credit line, then debit line; the SAFE's own lines not printed")
        self.assertEqual(rows[1]['desc'], 'SYN EXP NEW CHQ#70415528')
        self.assertIn('CHQ#0000004417', rows[5]['desc'])
        self.assertEqual((rows[6]['more'], rows[5]['more']), ('SLIP#052914', ''), "the slip under the debit line, as the old print")
        self.assertEqual(d['days'][0]['credit'], d['days'][0]['debit'])
        self.assertEqual(d['days'][0]['waiting'], 1)
        online = W.create({'date_from': '2026-12-09', 'date_to': '2026-12-09', 'book': 'online'}).report_data()
        comb = W.create({'date_from': '2026-12-09', 'date_to': '2026-12-09', 'book': 'combine', 'safe_code_id': self.c_safe.id}).report_data()
        crows = comb['days'][0]['rows']
        self.assertEqual(crows[:len(rows)], rows, "Combine: the cash book first, unchanged")
        self.assertEqual(crows[len(rows):], online['days'][0]['rows'], "then the online entries")
        self.assertEqual(comb['days'][0]['credit'], d['days'][0]['credit'] + online['days'][0]['credit'])
        self.assertEqual(comb['days'][0]['debit'], comb['days'][0]['credit'])
        html = self.html('ei_daybook.report_daily_cashbook', cash)
        for t in ('CASH BOOK OF', 'BALANCE BROUGHT FORWARD', '4811540.00', 'CHQ#0000004417', '12000000.00'):
            self.assertIn(t, html)
        self.assertIn('0000004417', self.xlsx_text(cash.action_excel()))
        with self.assertRaises(UserError):
            W.create({'date_from': '2026-12-20', 'date_to': '2026-12-20', 'book': 'cash'}).action_preview()

    # ------------------------------------------------------------------ 4-5 receivables
    def test_03_receivables_name_and_code_wise_and_the_ledger_agree(self):
        l1, l2, l3, l4 = self.sales_day()
        self.entry('online', '2026-12-09', 1000000, self.c_b, self.c_bank)                 # part of SYN ZULU's 30-day sale paid
        self.opening(self.c_c, '2026-12-01', 1000000, side='credit')                        # SYN BRAVO is owed money: payable
        R = self.env['ei.receivables.report'].with_user(self.maker)
        by_name = R.create({'date_to': '2026-12-09', 'order': 'name'}).report_data()
        by_code = R.create({'date_to': '2026-12-09', 'order': 'code'})
        dc = by_code.report_data()
        self.assertEqual([r['code'] for r in dc['rows']], ['81.09', '81.10', '82.01'], "code wise: 81.09 before 81.10 (never as a float)")
        self.assertEqual([r['name'] for r in by_name['rows']], ['SYN ALPHA TRADERS', 'SYN BRAVO MARKET', 'SYN ZULU STEEL'])
        self.assertEqual(sorted(map(str, by_name['rows'])), sorted(map(str, dc['rows'])), "the same rows, another order")
        rows = {r['code']: r for r in dc['rows']}
        zulu_sale = rupees(l2.sale_amount)                                                   # 3.638 x 262,773.51 = 955,970
        self.assertEqual(zulu_sale, 955970)
        self.assertEqual(rows['81.09'], {'code': '81.09', 'name': 'SYN ZULU STEEL', 'total': 0, 'rece': 0, 'nrece': 0, 'payable': 1000000 - zulu_sale})
        self.assertEqual(rows['81.10'], {'code': '81.10', 'name': 'SYN ALPHA TRADERS', 'total': 1244411, 'rece': 1244411, 'nrece': 0, 'payable': 0})
        self.assertEqual(rows['82.01']['payable'], 1000000 - 480000)
        for r in dc['rows']:
            self.assertEqual(r['total'], r['rece'] + r['nrece'])
        self.assertEqual(dc['total'], dc['rece'] + dc['nrece'] - dc['payable'])
        # each row agrees with the customer ledger of the same code (closing, not due)
        for c in (self.c_a, self.c_b, self.c_c):
            L = self.env['ei.customer.ledger'].create({'code_id': c.id, 'date_from': '2026-12-01', 'date_to': '2026-12-09'}).ledger()
            r = rows[c.legacy_code]
            self.assertEqual(r['total'] - r['payable'], L['closing'], c.legacy_code)
            self.assertEqual(r['nrece'], L['not_due'] if L['closing'] > 0 else 0, c.legacy_code)
        html = self.html('ei_daybook.report_receivables', by_code)
        self.assertIn('RECEIVABLE TILL 09/12/2026', html)
        self.assertIn('1244411', self.xlsx_text(by_code.action_excel()))

    def test_04_receivables_not_due_part(self):
        d = self.da('SYN-ND', '2026-12-09')
        self.coil(d, '1000', '200000', '210000', cust=self.c_a, sales_date='2026-12-09', pay_term_days=30)      # due 08/01/2027
        self.coil(d, '1000', '200000', '220000', cust=self.c_a, sales_date='2026-12-09')                        # no due date: due
        self.confirm(d)
        self.entry('online', '2026-12-09', 100000, self.c_a, self.c_bank)
        r = self.env['ei.receivables.report'].create({'date_to': '2026-12-09', 'order': 'code'}).report_data()['rows'][0]
        # 430,000 owed; 100,000 received pays the due sale first (the ledger's rule): RECE. 120,000, N.RECE. 210,000
        self.assertEqual((r['total'], r['rece'], r['nrece'], r['payable']), (330000, 120000, 210000, 0))

    # ------------------------------------------------------------------ 6-7 group balances
    def test_05_group_balances(self):
        self.sales_day()
        self.entry('cash', '2026-12-09', 2000000, self.c_bank, self.c_trade)                # paid to the purchase code
        self.entry('cash', '2026-12-01', 13492, self.c_trade2, self.c_bank)                   # 86.03 ends with a credit balance
        W = self.env['ei.group.balance.report'].with_user(self.maker)
        w = W.create({'date_to': '2026-12-09', 'groups': '86, 87,85'})
        d = w.report_data()
        self.assertEqual([g['group'] for g in d['groups']], ['86', '87', '85'])
        g86 = d['groups'][0]
        rows = {r['code']: r for r in g86['rows']}
        self.assertEqual([r['code'] for r in g86['rows']], ['86.03', '86.12'])
        self.assertEqual(rows['86.03'], {'code': '86.03', 'name': 'SYN SIGMA SECOND PUR & SLS', 'debit': 0, 'credit': 13492})
        # 86.12: Cr the purchase values of the three SOLD coils, Dr the 2,000,000 paid
        self.assertEqual(rows['86.12']['credit'] - rows['86.12']['debit'], 1192608 + 942028 + 500000 - 2000000)
        self.assertEqual(g86['total'], sum(r['debit'] - r['credit'] for r in g86['rows']))
        self.assertEqual(d['unsold'], {'count': 0, 'value': 0})
        self.assertFalse(W.create({'date_to': '2026-12-09', 'groups': '8'}).report_data()['groups'][0]['rows'],
                         "group 8 is not 86 or 87: the text before the dot")
        html = self.html('ei_daybook.report_group_balances', w)
        self.assertIn('GROUP TOTAL 86.00', html)
        self.assertIn('13492', self.xlsx_text(w.action_excel()))
        self.assertEqual(W.with_context(default_groups='5').create({'date_to': '2026-12-09'}).groups, '5')

    # ------------------------------------------------------------------ 12 level summary
    def test_06_level_summary(self):
        self.sales_day()
        self.opening(self.c_safe, '2026-12-01', 4812317)
        self.entry('cash', '2026-12-09', 61240, self.c_safe, self.c_exp)
        self.entry('cash', '2026-12-08', 1000, self.c_safe, self.c_exp)                     # another day: not in the summary
        W = self.env['ei.level.summary.report'].with_user(self.maker)
        d = W.create({'date': '2026-12-09', 'level_start': 85, 'level_end': 88, 'safe_code_id': self.c_safe.id}).report_data()
        rows = {r['code']: r for r in d['rows']}
        self.assertEqual([r['code'] for r in d['rows']], sorted(rows, key=code_key))
        self.assertEqual((rows['85.01']['debit'], rows['85.01']['credit'], rows['85.01']['balance']), (4751077 - 1000, 4812317 - 1000, -61240))
        self.assertEqual((rows['88.01']['debit'], rows['88.01']['credit']), (61240, 0))
        self.assertNotIn('81.10', rows, "customers (group 81) are outside 85-88")
        for r in d['rows']:
            self.assertEqual(r['balance'], r['debit'] - r['credit'])
        self.assertEqual((d['debit'], d['credit'], d['balance']), (sum(r['debit'] for r in d['rows']), sum(r['credit'] for r in d['rows']),
                                                                    sum(r['balance'] for r in d['rows'])))
        plain = W.create({'date': '2026-12-09', 'level_start': 85, 'level_end': 85}).report_data()
        self.assertEqual([(r['code'], r['debit'], r['credit']) for r in plain['rows']], [('85.01', 0, 61240)], "no SAFE code chosen: the day's movement")
        with self.assertRaises(UserError):
            W.create({'date': '2026-12-09', 'level_start': 16, 'level_end': 4})

    # ------------------------------------------------------------------ 11 customer number of days
    def test_07_customer_days(self):
        for day, kg in (('2026-11-15', '1000'), ('2026-11-15', '2000'), ('2026-11-30', '1000'), ('2026-12-07', '500')):
            d = self.da('SYN-DAYS-%s-%s' % (day, kg), day)
            self.coil(d, kg, '200000', '210000', cust=self.c_a, sales_date=day)
            self.confirm(d)
        self.entry('online', '2026-12-01', 500000, self.c_a, self.c_bank)                    # pays the oldest coil (210,000) and part of the next
        W = self.env['ei.customer.days.report'].with_user(self.maker)
        w = W.create({'code_id': self.c_a.id, 'as_of': '2026-12-09'})
        d = w.report_data()
        # cash deals (no due date): all due; days from the feeding date as day 1
        self.assertEqual([(r['deal'], r['days'], r['amount']) for r in d['rows']], [('CASH', 25, 130000), ('CASH', 10, 210000), ('CASH', 3, 105000)])
        self.assertEqual((d['due'], d['not_due'], d['balance'], d['reconciled']), (445000, 0, 445000, True))
        self.assertIn('PAYMENT DUE', self.html('ei_daybook.report_customer_days', w))
        self.assertIn('130000', self.xlsx_text(w.action_excel()))
        # received more than owed: a credit, never spread over the days
        self.entry('online', '2026-12-09', 1000000, self.c_a, self.c_bank)
        d2 = W.create({'code_id': self.c_a.id, 'as_of': '2026-12-09'}).report_data()
        self.assertEqual((d2['rows'], d2['credit_left'], d2['total'], d2['reconciled']), ([], 555000, -555000, True))

    def test_07b_customer_days_40d_deal(self):
        """The client's example (SOHAIL GUJRANWALA, 19 Dec 2026), on synthetic figures: 40D coils; what is owed sits on the newest coils;
        those not due yet are PAYMENT NOT DUE; the due part is grouped by deal and days (day 1 = feeding date)."""
        for day, kg in (('2026-10-13', '2000'), ('2026-10-14', '1000'), ('2026-12-01', '1000')):
            d = self.da('SYN-40D-%s' % day, day)
            self.coil(d, kg, '200000', '210000', cust=self.c_c, sales_date=day, pay_term_days=40)
            self.confirm(d)
        self.entry('online', '2026-11-01', 100000, self.c_c, self.c_bank)          # pays part of the oldest coil (13/10, 420,000)
        d = self.env['ei.customer.days.report'].with_user(self.maker).create({'code_id': self.c_c.id, 'as_of': '2026-12-19'}).report_data()
        self.assertEqual([(r['deal'], r['days'], r['amount']) for r in d['rows']], [('40D', 68, 320000), ('40D', 67, 210000)])
        self.assertEqual((d['due'], d['not_due'], d['balance'], d['reconciled']), (530000, 210000, 740000, True))

    # ------------------------------------------------------------------ 2 DA segment report
    def test_08_segment_report(self):
        l1, l2, l3, l4 = self.sales_day()
        W = self.env['ei.segment.report'].with_user(self.maker)
        w = W.create({'date_from': '2026-12-09', 'date_to': '2026-12-09', 'group_by': 'segment'})
        d = w.report_data()
        self.assertEqual([g['group'] for g in d['groups']], ['SEG 1', 'SEG A'])
        b = d['groups'][0]['blocks'][0]
        self.assertEqual(b['do'], 'SYN-DO-1')
        self.assertEqual([(r['code'], r['de'], r['cr']) for r in b['rows'][:3]], [('81.10', 1244411, 0), ('86.12', 0, 1192608), ('87.84', 0, 51803)])
        self.assertEqual(round(b['qty'], 3), 9.084, "each coil once (5.446 + 3.638), never once per line; the draft DA is not in")
        self.assertEqual(b['invoice'], 1192608 + rupees(l2.purchase_amount))
        self.assertEqual((len(b['rows']), b['diff']), (6, 0))
        a = d['groups'][1]['blocks'][0]
        self.assertEqual(([(r['de'], r['cr']) for r in a['rows']], a['diff']), ([(480000, 0), (0, 500000), (20000, 0)], 0))
        by_code = W.create({'date_from': '2026-12-09', 'date_to': '2026-12-09', 'group_by': 'code'}).report_data()
        self.assertEqual([g['group'] for g in by_code['groups']], ['86.12'], "every operator's coils of 86.12 on one page")
        self.assertEqual(by_code['groups'][0]['qty'], d['groups'][0]['qty'] + d['groups'][1]['qty'])
        html = self.html('ei_daybook.report_segment', w)
        for t in ('TOTAL INVOICE VALUE IS RUPEES', 'CREDIT BALANCE', 'QUANTITY 9.084'):
            self.assertIn(t, html)
        self.assertIn('SYN-DO-1', self.xlsx_text(w.action_excel()))

    # ------------------------------------------------------------------ 1 order request: payment only
    def test_09_order_request_payment_only_sheet(self):
        self.entry('cash', '2026-12-13', 2800000, self.c_bank, self.c_trade, narr='CHQ# 63150472')
        self.entry('cash', '2026-12-13', 500000, self.c_bank, self.c_trade2)                  # code without a known mill: not on a sheet
        s = self.env['ei.order.request'].with_user(self.maker).create({'date': '2026-12-13'}).sheets()
        self.assertEqual(len(s), 1)
        self.assertEqual((s[0]['supplier'], s[0]['purchaser'], s[0]['rows'], s[0]['total_paid']), ('SYN SIGMA STEEL', 'SYN OMEGA BUYING', [], 2800000))
        self.assertIn('payment only', s[0]['method'])
        self.assertEqual([p['amount'] for p in s[0]['loose']], [500000])
        # a company with coils and no payment shows no payment
        d = self.da('SYN-NOPAY', '2026-12-14')
        self.coil(d, '1000', '200000', '210000')
        self.confirm(d)
        s2 = self.env['ei.order.request'].create({'date': '2026-12-14'}).sheets()
        self.assertEqual((len(s2), s2[0]['payments'], s2[0]['total_paid']), (1, [], 0))

    # ------------------------------------------------------------------ 10 customer ledger: credit balance
    def test_10_customer_ledger_credit_balance_is_not_a_negative_due(self):
        d = self.da('SYN-CR', '2026-12-02')
        self.coil(d, '1000', '200000', '210000', cust=self.c_a, sales_date='2026-12-02')
        self.confirm(d)
        self.entry('online', '2026-12-07', 1000000, self.c_a, self.c_bank)
        w = self.env['ei.customer.ledger'].create({'code_id': self.c_a.id, 'date_from': '2026-12-01', 'date_to': '2026-12-10'})
        L = w.ledger()
        self.assertEqual((L['closing'], L['closing_dc'], L['not_due'], L['due'], L['advance']), (-790000, 'CR', 0, 0, 790000))
        html = self.html('ei_daybook.report_customer_ledger', w)
        self.assertIn('CREDIT BALANCE (ADVANCE)', html)
        self.assertNotIn('-790,000', html)

    # ------------------------------------------------------------------ phase 4: bank receipt check
    def test_11_one_bank_statement_line_confirms_one_matching_receipt(self):
        """Bank-confirmed means the money is on the bank statement. One statement line is one receipt: it cannot confirm two entries,
        an entry of another amount, or a payment going out. Linking stays a person's decision at the bank desk (nothing is matched or
        confirmed automatically)."""
        journal = self.env['account.journal'].create({'name': 'SYN BANK D16', 'type': 'bank', 'code': 'SYD16'})
        data = ('Date,Description,Reference,Debit,Credit,Balance\n'
                '07/12/2026,RAAST FROM SYN ALPHA,T16A,,1000000,1000000\n'
                '07/12/2026,CHEQUE PAID 77,,250000,,750000\n').encode()
        st = self.env['ei.bank.import'].with_user(self.maker).import_file(journal, 'syn16.csv', data, 0, 750000)
        receipt, payment = st.line_ids.sorted('sequence')
        e1 = self.entry('online', '2026-12-07', 1000000, self.c_a, self.c_bank, proof_ref='T16A')
        e2 = self.entry('online', '2026-12-07', 1000000, self.c_b, self.c_bank, proof_ref='T16B')
        e3 = self.entry('online', '2026-12-07', 250000, self.c_c, self.c_bank)
        self.assertEqual(e1.bank_status, 'proof')
        e1.with_user(self.maker).bank_line_id = receipt
        self.assertEqual(e1.bank_status, 'confirmed')
        with self.assertRaisesRegex(UserError, 'already confirms'):
            e2.with_user(self.maker).bank_line_id = receipt
        with self.assertRaisesRegex(UserError, 'payment going out'):
            e3.with_user(self.maker).bank_line_id = payment
        e4 = self.entry('online', '2026-12-07', 999999, self.c_c, self.c_bank, proof_ref='T16C')
        with self.assertRaisesRegex(UserError, 'amount'):
            e4.with_user(self.maker).bank_line_id = receipt
        self.assertEqual((e2.bank_status, e3.bank_status, e4.bank_status), ('proof', 'entered', 'proof'))

    def test_12_reports_show_only_the_active_company(self):
        """D16-069: a second company's entries and DAs never reach this company's daily reports."""
        self.entry('cash', '2026-12-09', 2600, self.c_safe, self.c_exp, narr='OURS')
        other = self.env['res.company'].create({'name': 'SYN OTHER CO D16', 'currency_id': self.env.ref('base.PKR').id})
        env2 = self.env(context=dict(self.env.context, allowed_company_ids=[other.id]))
        batch = env2['ei.import.batch'].sudo().create({'name': 'syn other'})
        mk = lambda c, sheet: env2['ei.legacy.code'].sudo().create({'legacy_code': c, 'source_sheet': sheet, 'source_sheet_key': sheet, 'source_row': 3,
                                                                     'original_name': 'SYN OTHER ' + c, 'batch_id': batch.id, 'verification_status': 'approved',
                                                                     'company_id': other.id})
        s2, x2 = mk('85.01', 'BANK'), mk('88.01', 'EXPENSES')
        e = env2['ei.daybook.entry'].sudo().with_company(other).with_context(ei_system=True).create({
            'kind': 'cash', 'date': '2026-12-09', 'amount': 777777, 'credit_code_id': s2.id, 'debit_code_id': x2.id, 'credit_narration': 'THEIRS',
            'company_id': other.id})
        e.action_submit()
        self.assertEqual((e.state, e.company_id), ('approved', other))
        cash = self.env['ei.daily.cashbook'].with_user(self.maker).create({'date_from': '2026-12-09', 'date_to': '2026-12-09', 'book': 'cash',
                                                                           'safe_code_id': self.c_safe.id}).report_data()
        amounts = [r['credit'] or r['debit'] for d in cash['days'] for r in d['rows']]
        self.assertIn(2600, amounts)
        self.assertNotIn(777777, amounts)
        lvl = self.env['ei.level.summary.report'].with_user(self.maker).create({'date': '2026-12-09', 'level_start': 85, 'level_end': 88}).report_data()
        self.assertNotIn(777777, [r['debit'] for r in lvl['rows']] + [r['credit'] for r in lvl['rows']])
        grp = self.env['ei.group.balance.report'].with_user(self.maker).create({'date_to': '2026-12-09', 'groups': '88'}).report_data()
        self.assertEqual([(r['code'], r['debit']) for r in grp['groups'][0]['rows']], [('88.01', 2600)])
