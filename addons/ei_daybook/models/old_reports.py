"""The client's daily reports (16 Dec 2026, "Daily Reporting Requirements" sections 2-12), rebuilt on the records already kept here.
Nothing in this file posts, stores or changes money: every report reads one shared dataset, the movements of each old code.

THE MOVEMENTS OF AN OLD CODE (EiCodeBook), the one source of every balance below:
  * every approved (or later reversed) online / cash entry: its debit code Dr, its credit code Cr (the reversal is an approved entry
    the other way round, so the pair nets to nothing); a "balance brought forward" entry is the code's carried balance;
  * every SOLD coil of an approved DA (the old DO: the customer line, the purchase line and the P&L line, as the old segment report
    prints them): the customer's sales code Dr the sale amount, the purchase code Cr the purchase value, the P&L code the difference
    (Cr a profit, Dr a loss). The three lines of a coil always add up to nothing. The date is the sales date (the DA date when none is
    typed), the same day the customer ledger uses.
  * a coil NOT SOLD YET moves no code: which stock code holds it is the client's to confirm (stock, sections 8-9). Its count and
    purchase value are shown on the reports that could miss it.
Amounts are counted in whole rupees per movement, as the customer ledger and the old reports do (the old reports print whole rupees).

What is the client's to confirm is said on each report, never guessed: a code's group is the text before its first dot (4.23 is in
group 4, 14.12 in group 14, read as text, never as a number); the cash-in-hand (SAFE) code is set by the user, not looked up by name.

No local variable here is named cr: Odoo's _() reads a local 'cr' as the database cursor (it broke the customer ledger, 16 Dec 2026).
"""
from collections import OrderedDict, defaultdict
from datetime import timedelta
from decimal import Decimal

from odoo import api, fields, models, _
from odoo.exceptions import UserError

from .reports import LIVE_DA, LIVE_ENTRY, _xlsx, dmy, rupees

SAFE_PARAM = 'ei_daybook.cash_in_hand_code'


def code_key(code):
    """The old code order: 1.09 before 1.10 before 2.01, 14.12 after 4.65; read part by part as whole numbers (never as a float, where
    1.1 and 1.10 would be the same). A part that is not a number sorts after the numbers, as text."""
    out = []
    for part in (code or '').split('.'):
        out.append((0, int(part), '') if part.isdigit() else (1, 0, part))
    return out


def code_group(code):
    return (code or '').split('.')[0]


class EiCodeBook(models.AbstractModel):
    _name = 'ei.code.book'
    _description = 'Movements of the old codes (one source for the daily reports)'

    def _company(self):
        return self.env.company.id

    @api.model
    def movements(self, date_to, date_from=None, code_ids=None, with_da=True):
        """[dict] every movement of the codes up to date_to (and from date_from): date, code (record), dr, cr (whole rupees), src
        ('entry', 'opening', 'sale', 'purchase', 'pl'), ref, desc, qty, rate, due_date, kind (entry kind), entry / line (records)."""
        env = self.sudo().env
        cid = self._company()
        out = []
        dom = [('state', 'in', LIVE_ENTRY), ('company_id', '=', cid), ('date', '<=', date_to)]
        if date_from:
            dom.append(('date', '>=', date_from))
        if code_ids is not None:
            dom.append(('code_id', 'in', list(code_ids)))
        for g in env['ei.daybook.leg'].search(dom, order='date, entry_id, side'):
            out.append({'date': g.date, 'code': g.code_id, 'dr': rupees(g.debit), 'cr': rupees(g.credit),
                        'src': 'opening' if g.is_opening else 'entry', 'ref': g.entry_id.name, 'kind': g.kind,
                        'desc': g.narration or g.other_code_id.original_name or '', 'other': g.other_code_id, 'entry': g.entry_id,
                        'qty': 0.0, 'rate': 0.0, 'due_date': False, 'order': (g.entry_id.id, g.side)})
        if with_da:
            for m in self._da_movements(date_to, date_from, code_ids):
                out.append(m)
        return out

    def _sold_lines(self, date_to, date_from=None):
        env = self.sudo().env
        dom = [('da_id.state', 'in', LIVE_DA), ('da_id.company_id', '=', self._company()), ('customer_code_id', '!=', False)]
        lines = env['ei.da.line'].search(dom)
        day = lambda l: l.sales_date or l.da_id.date
        return lines.filtered(lambda l: day(l) and day(l) <= date_to and (not date_from or day(l) >= date_from))

    def _da_movements(self, date_to, date_from=None, code_ids=None):
        want = set(code_ids) if code_ids is not None else None
        for l in self._sold_lines(date_to, date_from).sorted(lambda l: (l.sales_date or l.da_id.date, l.da_id.name or '', l.id)):
            day = l.sales_date or l.da_id.date
            sale, purchase = rupees(l.sale_amount), rupees(l.purchase_amount)
            pl = sale - purchase
            base = {'date': day, 'ref': l.da_id.name, 'kind': 'da', 'line': l, 'qty': float(l.mtl or 0), 'entry': False,
                    'desc': ' '.join(filter(None, [l.da_id.name, l.material_desc or l.product_id.display_name])), 'order': (l.id, 0)}
            legs = [(l.customer_code_id, sale, 0, 'sale', float(l.sale_rate or 0), l.due_date)]
            if l.trade_code_id:
                legs.append((l.trade_code_id, 0, purchase, 'purchase', float(l.purchase_rate or 0), False))
            if l.pl_code_id and pl:
                legs.append((l.pl_code_id, max(-pl, 0), max(pl, 0), 'pl', float(l.sale_rate or 0) - float(l.purchase_rate or 0), False))
            for n, (code, ldr, lcr, src, rate, due) in enumerate(legs):
                if want is not None and code.id not in want:
                    continue
                if src == 'sale' and (l.sale_amount or 0) <= 0:
                    continue
                yield dict(base, code=code, dr=ldr, cr=lcr, src=src, rate=rate, due_date=due, other=False, order=(l.id, n))

    @api.model
    def unsold(self, date_to, date_from=None):
        """Coils of approved DAs not sold yet: no code moves for them (see the module note)."""
        env = self.sudo().env
        dom = [('da_id.state', 'in', LIVE_DA), ('da_id.company_id', '=', self._company()), ('customer_code_id', '=', False),
               ('feeding_method', '!=', False), ('da_id.date', '<=', date_to)]
        if date_from:
            dom.append(('da_id.date', '>=', date_from))
        lines = env['ei.da.line'].search(dom)
        return {'count': len(lines), 'value': sum(rupees(l.purchase_amount) for l in lines)}

    @api.model
    def balances(self, date_to, code_ids=None):
        """{code id: (code, dr total, cr total)} up to and including date_to."""
        out = {}
        for m in self.movements(date_to, code_ids=code_ids):
            c, tdr, tcr = out.get(m['code'].id, (m['code'], 0, 0))
            out[m['code'].id] = (c, tdr + m['dr'], tcr + m['cr'])
        return out

    @api.model
    def not_due(self, moves, as_of):
        """What of a customer's balance is not due yet on the as-of day: the same rule as the customer ledger (money received pays the
        brought-forward balance first, then the sales by due date; an unpaid sale whose due date is after the as-of day is not due; a
        sale without a due date is due)."""
        paid = sum(m['cr'] - m['dr'] for m in moves if m['src'] == 'entry' and m['date'] <= as_of)
        owed_first = sum(m['dr'] - m['cr'] for m in moves if m['src'] == 'opening' and m['date'] <= as_of)
        sales = sorted([m for m in moves if m['src'] == 'sale' and m['date'] <= as_of],
                       key=lambda m: (m['due_date'] or m['date'], m['line'].id))
        left, nd = paid - owed_first, 0
        for m in sales:
            take = min(m['dr'], max(left, 0))
            left -= take
            if m['due_date'] and m['due_date'] > as_of:
                nd += m['dr'] - take
        return nd


class EiOldReportMixin(models.AbstractModel):
    """View on screen, Print (PDF), Excel and Print directly, the same four buttons as the order request (7 Dec 2026)."""
    _name = 'ei.old.report.mixin'
    _description = 'Old-format report: screen, PDF, Excel, print'
    _report = ''                 # xml id of the PDF report; the screen one is the same + '_html'

    def fmt(self, x, d=0):
        return ('{:,.%df}' % d).format(float(x or 0))

    def plain(self, x, d=0):
        """Figures without thousands separators, as the old DOS prints (4812317.00)."""
        return ('{:.%df}' % d).format(float(x or 0))

    def _check(self):
        return True

    def action_preview(self):
        self.ensure_one()
        self._check()
        return self.env.ref(self._report + '_html').report_action(self)

    def action_print(self):
        self.ensure_one()
        self._check()
        return self.env.ref(self._report).report_action(self)

    def action_direct(self):
        self.ensure_one()
        self._check()
        return self.env['ei.list.print'].direct_report(self._report + '_html', self.ids)

    def _download(self, sheets, name):
        return self.env['ei.report.download']._download(_xlsx(sheets), name.replace('/', '-'))

    def _safe_default(self):
        code = self.env['ir.config_parameter'].sudo().get_str(SAFE_PARAM)
        if not code:
            return False
        return self.env['ei.legacy.code'].search([('legacy_code', '=', code), ('company_id', '=', self.env.company.id)], limit=1)


# ---------------------------------------------------------------------------------------------------------------- 3 Daily cashbook
class EiDailyCashbook(models.TransientModel):
    _name = 'ei.daily.cashbook'
    _inherit = 'ei.old.report.mixin'
    _description = 'Daily cashbook (Cashbook, Online or Combine), as the old CASH BOOK OF print'
    _report = 'ei_daybook.action_report_daily_cashbook'

    date_from = fields.Date('From', required=True, default=fields.Date.context_today)
    date_to = fields.Date('To', required=True, default=fields.Date.context_today)
    book = fields.Selection([('cash', 'Cashbook'), ('online', 'Online'), ('combine', 'Combine (Cashbook first, then Online)')],
                            required=True, default='cash')
    safe_code_id = fields.Many2one('ei.legacy.code', 'Cash in hand (SAFE) code', default=lambda s: s._safe_default(),
                                   help="As the old cash book: this code's own lines are not printed; its balance is printed once at the "
                                        "top (BALANCE BROUGHT FORWARD, credit column) and once at the end (BALANCE CARRIED FORWARD, debit "
                                        "column). Empty: every line of every entry is printed and no balance lines are added.")

    @api.constrains('date_from', 'date_to')
    def _check_dates(self):
        for w in self:
            if w.date_to < w.date_from:
                raise UserError(_("The To date is before the From date."))

    def _lines(self, entries, skip_safe=False):
        safe = self.safe_code_id if skip_safe else self.env['ei.legacy.code']
        rows = []
        for e in entries:
            for side in ('credit', 'debit'):
                code = e.credit_code_id if side == 'credit' else e.debit_code_id
                if not code or (safe and code == safe):
                    continue
                other = e.debit_code_id if side == 'credit' else e.credit_code_id
                narr = (e.credit_narration if side == 'credit' else e.debit_narration) or other.original_name or ''
                if e.chq_no and e.chq_no not in narr:
                    narr = '%s CHQ#%s' % (narr, e.chq_no)
                more = 'SLIP#%s' % e.slip_no if (side == 'debit' and e.slip_no and e.slip_no not in narr) else ''
                rows.append({'date': dmy(e.date), 'name': code.original_name or '', 'desc': narr.strip(), 'more': more,
                             'code': code.legacy_code or '', 'credit': float(e.amount) if side == 'credit' else 0.0,
                             'debit': float(e.amount) if side == 'debit' else 0.0, 'entry': e.name, 'entry_id': e.id})
        return rows

    def report_data(self):
        """One block per day: (Cashbook: SAFE brought forward, the day's entries, SAFE carried forward), then (Combine) the day's Online
        entries; credit and debit totals. Approved entries only; drafts and entries waiting for approval are counted apart."""
        self.ensure_one()
        E = self.env['ei.daybook.entry'].sudo()
        book = self.env['ei.code.book']
        cid = self.env.company.id
        days, grand = [], [0.0, 0.0]
        d = self.date_from
        while d <= self.date_to:
            base = [('date', '=', d), ('company_id', '=', cid), ('state', 'in', LIVE_ENTRY)]
            cash = E.search(base + [('kind', '=', 'cash')], order='id') if self.book in ('cash', 'combine') else E.browse()
            online = E.search(base + [('kind', '=', 'online')], order='id') if self.book in ('online', 'combine') else E.browse()
            rows = []
            bf = cf = None
            if self.book in ('cash', 'combine') and self.safe_code_id:
                before = book.movements(d - timedelta(days=1), code_ids=[self.safe_code_id.id], with_da=False)
                today = book.movements(d, date_from=d, code_ids=[self.safe_code_id.id], with_da=False)
                bf = sum(m['dr'] - m['cr'] for m in before) + sum(m['dr'] - m['cr'] for m in today if m['src'] == 'opening')
                cf = bf + sum(m['dr'] - m['cr'] for m in today if m['src'] == 'entry' and m['kind'] == 'cash')
            if bf is not None and (cash or bf):
                rows.append({'date': dmy(d), 'name': self.safe_code_id.original_name, 'desc': 'BALANCE BROUGHT FORWARD', 'more': '',
                             'code': self.safe_code_id.legacy_code, 'credit': float(bf), 'debit': 0.0, 'entry': '', 'entry_id': False,
                             'safe': True})
            rows += self._lines(cash, skip_safe=True)
            if bf is not None and (cash or bf):
                rows.append({'date': dmy(d), 'name': self.safe_code_id.original_name, 'desc': 'BALANCE CARRIED FORWARD', 'more': '',
                             'code': self.safe_code_id.legacy_code, 'credit': 0.0, 'debit': float(cf), 'entry': '', 'entry_id': False,
                             'safe': True})
            rows += self._lines(online)
            waiting = E.search_count([('date', '=', d), ('company_id', '=', cid), ('state', 'in', ('draft', 'submitted')),
                                      ('kind', 'in', {'cash': ['cash'], 'online': ['online']}.get(self.book, ['cash', 'online']))])
            if rows or waiting:
                tcr, tdr = sum(r['credit'] for r in rows), sum(r['debit'] for r in rows)
                grand[0] += tcr
                grand[1] += tdr
                days.append({'date': dmy(d), 'rows': rows, 'credit': tcr, 'debit': tdr, 'waiting': waiting,
                             'safe_moved': bool(bf is not None and cf != bf)})
            d += timedelta(days=1)
        return {'days': days, 'credit': grand[0], 'debit': grand[1], 'book': dict(self._fields['book'].selection)[self.book],
                'safe': self.safe_code_id and '%s %s' % (self.safe_code_id.legacy_code, self.safe_code_id.original_name) or ''}

    def _check(self):
        if not self.report_data()['days']:
            raise UserError(_("No approved entry in this book from %s to %s.", dmy(self.date_from), dmy(self.date_to)))

    def action_excel(self):
        self.ensure_one()
        self._check()
        d = self.report_data()
        cols = [('DATE', 'date', None, 11), ('A/C NAME', 'name', None, 28), ('DESCRIPTION', 'desc', None, 44), ('', 'more', None, 14),
                ('CODE', 'code', None, 8), ('CREDIT AMT', 'credit', 2, 15), ('DEBIT AMT', 'debit', 2, 15)]
        sheets = [(day['date'], [_('CASH BOOK OF %s', day['date']), d['book']], cols, day['rows'],
                   [['', '', '', '', '', day['credit'], day['debit']]]) for day in d['days']]
        return self._download(sheets, 'Daily cashbook %s %s.xlsx' % (self.date_from, self.date_to))


# -------------------------------------------------------------------------------------------------------- 4-5 Receivables
class EiReceivables(models.TransientModel):
    _name = 'ei.receivables.report'
    _inherit = 'ei.old.report.mixin'
    _description = 'Receivables, name wise or code wise, as the old RECEIVABLE TILL print'
    _report = 'ei_daybook.action_report_receivables'

    date_to = fields.Date('Till', required=True, default=fields.Date.context_today)
    order = fields.Selection([('name', 'Name wise'), ('code', 'Code wise')], required=True, default='name', string='Order')

    def report_data(self):
        """Every customer code with a balance on the date. T.AMOUNT = a debit balance (what the customer owes), split into RECE. (due)
        and N.RECE. (not due yet, by the customer ledger's rule); PAYABLE = a credit balance (what is owed to the customer). The four
        totals at the top are as the old print: TOTAL AMOUNT = RECEIVABLE + N.RECEIVABLE - PAYABLE."""
        self.ensure_one()
        book = self.env['ei.code.book']
        codes = self.env['ei.legacy.code'].sudo().search([('source_sheet_key', '=', 'CUSTOMER'), ('company_id', '=', self.env.company.id)])
        moves = defaultdict(list)
        for m in book.movements(self.date_to, code_ids=codes.ids):
            moves[m['code'].id].append(m)
        rows = []
        for c in codes:
            ms = moves.get(c.id) or []
            bal = sum(m['dr'] - m['cr'] for m in ms)
            if not bal:
                continue
            if bal > 0:
                nd = min(book.not_due(ms, self.date_to), bal)
                rows.append({'code': c.legacy_code, 'name': c.original_name, 'total': bal, 'rece': bal - nd, 'nrece': nd, 'payable': 0})
            else:
                rows.append({'code': c.legacy_code, 'name': c.original_name, 'total': 0, 'rece': 0, 'nrece': 0, 'payable': -bal})
        if self.order == 'code':
            rows.sort(key=lambda r: (code_key(r['code']), r['name']))
        else:
            rows.sort(key=lambda r: ((r['name'] or '').upper(), code_key(r['code'])))
        tot = {k: sum(r[k] for r in rows) for k in ('total', 'rece', 'nrece', 'payable')}
        return {'rows': rows, 'rece': tot['rece'], 'nrece': tot['nrece'], 'payable': tot['payable'], 'sum_total': tot['total'],
                'total': tot['rece'] + tot['nrece'] - tot['payable'], 'till': dmy(self.date_to),
                'order': dict(self._fields['order'].selection)[self.order]}

    def action_excel(self):
        self.ensure_one()
        d = self.report_data()
        cols = [('CODE', 'code', None, 9), ('PARTY NAME', 'name', None, 36), ('T.AMOUNT', 'total', 0, 15), ('RECE.', 'rece', 0, 15),
                ('N.RECE.', 'nrece', 0, 15), ('PAYABLE', 'payable', 0, 15)]
        head = [_('RECEIVABLE TILL %s (%s)', d['till'], d['order']),
                _('TOTAL AMOUNT %(t)s   RECEIVABLE %(r)s   N.RECEIVABLE %(n)s   PAYABLE %(p)s', t=self.fmt(d['total']), r=self.fmt(d['rece']),
                  n=self.fmt(d['nrece']), p=self.fmt(d['payable']))]
        return self._download([(d['order'], head, cols, d['rows'], [['', 'TOTAL', d['sum_total'], d['rece'], d['nrece'], d['payable']]])],
                              'Receivables %s %s.xlsx' % (self.order, self.date_to))


# ------------------------------------------------------------------------------------------------ 6-7 Group final balances
class EiGroupBalances(models.TransientModel):
    _name = 'ei.group.balance.report'
    _inherit = 'ei.old.report.mixin'
    _description = 'Final balances of code groups (e.g. 4, 14 and 15; or 5) up to a date'
    _report = 'ei_daybook.action_report_group_balances'

    date_to = fields.Date('Up to', required=True, default=fields.Date.context_today)
    groups = fields.Char('Code groups', required=True, default='4, 14, 15',
                         help="The number before the dot of the old code, e.g. 4, 14, 15 (4.23 is in group 4). Several groups: separate "
                              "them with commas.")

    def _group_list(self):
        out = []
        for g in (self.groups or '').replace(';', ',').split(','):
            g = g.strip()
            if g and g not in out:
                out.append(g)
        if not out:
            raise UserError(_("Type at least one code group, e.g. 5 or 4, 14, 15."))
        return out

    def report_data(self):
        """One block per group: GROUP TOTAL (debit balances minus credit balances) and each code with a balance, its balance in the DEBT
        or the CRED column. Codes with a zero balance are left out, as on the old print."""
        self.ensure_one()
        groups = self._group_list()
        codes = self.env['ei.legacy.code'].sudo().search([('company_id', '=', self.env.company.id)]).filtered(
            lambda c: code_group(c.legacy_code) in groups)
        bals = self.env['ei.code.book'].balances(self.date_to, code_ids=codes.ids)
        out = []
        for g in groups:
            rows = []
            for c in codes.filtered(lambda c: code_group(c.legacy_code) == g).sorted(lambda c: code_key(c.legacy_code)):
                _c, tdr, tcr = bals.get(c.id, (c, 0, 0))
                b = tdr - tcr
                if b:
                    rows.append({'code': c.legacy_code, 'name': c.original_name, 'debit': max(b, 0), 'credit': max(-b, 0)})
            out.append({'group': g, 'rows': rows, 'total': sum(r['debit'] - r['credit'] for r in rows),
                        'debit': sum(r['debit'] for r in rows), 'credit': sum(r['credit'] for r in rows),
                        'known': bool(codes.filtered(lambda c: code_group(c.legacy_code) == g))})
        return {'groups': out, 'date': dmy(self.date_to), 'unsold': self.env['ei.code.book'].unsold(self.date_to)}

    def action_excel(self):
        self.ensure_one()
        d = self.report_data()
        cols = [('CODE', 'code', None, 9), ('PNAM', 'name', None, 36), ('DEBT', 'debit', 0, 15), ('CRED', 'credit', 0, 15)]
        sheets = [(_('Group %s', g['group']), [_('DATE %s', d['date']), _('GROUP TOTAL %s.00   %s', g['group'], self.plain(g['total'], 2))],
                   cols, g['rows'], [['', 'TOTAL', g['debit'], g['credit']]]) for g in d['groups']]
        return self._download(sheets, 'Group balances %s %s.xlsx' % ('-'.join(self._group_list()), self.date_to))


# ---------------------------------------------------------------------------------------------------- 11 Customer days
class EiCustomerDays(models.TransientModel):
    _name = 'ei.customer.days.report'
    _inherit = 'ei.old.report.mixin'
    _description = "A customer's balance by number of days (the coils still unpaid, grouped by their days)"
    _report = 'ei_daybook.action_report_customer_days'

    code_id = fields.Many2one('ei.legacy.code', 'Customer code', required=True, domain="[('source_sheet_key', '=', 'CUSTOMER')]")
    as_of = fields.Date('As of', required=True, default=fields.Date.context_today)

    def report_data(self):
        """Money received pays the oldest amounts first (the balance brought forward, then the coils by date); what is left of each
        coil is put under its number of days (as-of date minus the sale date, the ledger's M/DAYS). The days' amounts add up to the
        code's balance; an amount that is not a coil (balance brought forward, money paid out to the customer) is shown on its own line,
        and money received beyond everything owed is shown as a credit, never spread over the days."""
        self.ensure_one()
        ms = self.env['ei.code.book'].movements(self.as_of, code_ids=[self.code_id.id])
        debits = sorted([m for m in ms if m['dr']], key=lambda m: (0 if m['src'] == 'opening' else 1, m['date'], m['order']))
        left = sum(m['cr'] for m in ms)
        buckets, other, opening = OrderedDict(), 0, 0
        for m in debits:
            take = min(m['dr'], left)
            left -= take
            rest = m['dr'] - take
            if not rest:
                continue
            if m['src'] == 'sale':
                days = (self.as_of - m['date']).days
                b = buckets.setdefault(days, {'days': days, 'amount': 0, 'coils': 0})
                b['amount'] += rest
                b['coils'] += 1
            elif m['src'] == 'opening':
                opening += rest
            else:
                other += rest
        rows = sorted(buckets.values(), key=lambda b: -b['days'])
        balance = sum(m['dr'] - m['cr'] for m in ms)
        total = sum(b['amount'] for b in rows) + opening + other - left
        return {'name': self.code_id.original_name, 'code': self.code_id.legacy_code, 'as_of': dmy(self.as_of), 'rows': rows,
                'opening': opening, 'other': other, 'credit_left': left, 'total': total, 'balance': balance,
                'coils_total': sum(b['amount'] for b in rows), 'reconciled': total == balance}

    def action_excel(self):
        self.ensure_one()
        d = self.report_data()
        cols = [('DAYS', 'days', 0, 8), ('AMOUNT', 'amount', 0, 16), ('COILS', 'coils', 0, 8)]
        foot = [['TOTAL', d['coils_total']]]
        if d['opening']:
            foot.append([_('Balance brought forward, unpaid'), d['opening']])
        if d['other']:
            foot.append([_('Other amounts (not coils), unpaid'), d['other']])
        if d['credit_left']:
            foot.append([_('Received beyond what is owed'), -d['credit_left']])
        foot.append([_('Balance of the code'), d['balance']])
        return self._download([(d['code'], ['%s %s' % (d['code'], d['name']), _('As of %s', d['as_of'])], cols, d['rows'], foot)],
                              'Days %s %s.xlsx' % (d['code'], self.as_of))


# ------------------------------------------------------------------------------------------------ 12 Daily level summary
class EiLevelSummary(models.TransientModel):
    _name = 'ei.level.summary.report'
    _inherit = 'ei.old.report.mixin'
    _description = 'Daily level report summary: the day\'s debit, credit and balance of each code in a range of groups'
    _report = 'ei_daybook.action_report_level_summary'

    date = fields.Date('Date', required=True, default=fields.Date.context_today)
    level_start = fields.Integer('Level start', required=True, default=4, help="The first code group (the number before the dot).")
    level_end = fields.Integer('Level end', required=True, default=16, help="The last code group.")
    safe_code_id = fields.Many2one('ei.legacy.code', 'Cash in hand (SAFE) code', default=lambda s: s._safe_default(),
                                   help="As the old summary: this code shows its balance carried forward as DEBIT and its balance brought "
                                        "forward as CREDIT (the difference is the day's cash movement). Empty: it shows the day's movement.")

    @api.constrains('level_start', 'level_end')
    def _check_levels(self):
        for w in self:
            if w.level_end < w.level_start:
                raise UserError(_("Level end is before level start."))

    def report_data(self):
        """Each code of the groups from Level start to Level end that moved on the date: the day's DEBIT, CREDIT and BALANCE (debit minus
        credit, a minus in brackets), from the day's approved entries and sold DA coils. The rows of a few groups need not balance."""
        self.ensure_one()
        book = self.env['ei.code.book']
        inrange = lambda c: code_group(c.legacy_code).isdigit() and self.level_start <= int(code_group(c.legacy_code)) <= self.level_end
        sums = OrderedDict()
        for m in book.movements(self.date, date_from=self.date):
            if m['src'] == 'opening' or not inrange(m['code']):
                continue
            c = m['code']
            s = sums.setdefault(c.id, {'code': c.legacy_code, 'name': c.original_name, 'debit': 0, 'credit': 0, 'safe': False})
            s['debit'] += m['dr']
            s['credit'] += m['cr']
        safe = self.safe_code_id
        if safe and inrange(safe) and safe.id in sums:
            before = sum(m['dr'] - m['cr'] for m in book.movements(self.date - timedelta(days=1), code_ids=[safe.id], with_da=False))
            today = book.movements(self.date, date_from=self.date, code_ids=[safe.id], with_da=False)
            bf = before + sum(m['dr'] - m['cr'] for m in today if m['src'] == 'opening')
            moved = sums[safe.id]['debit'] - sums[safe.id]['credit']
            sums[safe.id].update(debit=bf + moved, credit=bf, safe=True)
        rows = sorted(sums.values(), key=lambda r: code_key(r['code']))
        for r in rows:
            r['balance'] = r['debit'] - r['credit']
            r['date'] = dmy(self.date)
        return {'rows': rows, 'debit': sum(r['debit'] for r in rows), 'credit': sum(r['credit'] for r in rows),
                'balance': sum(r['balance'] for r in rows), 'date': dmy(self.date), 'start': self.level_start, 'end': self.level_end}

    def bracket(self, x):
        return '(%s)' % self.fmt(-x) if x < 0 else ('-' if not x else self.fmt(x))

    def action_excel(self):
        self.ensure_one()
        d = self.report_data()
        cols = [('Date', 'date', None, 11), ('CODE', 'code', None, 8), ('NAME', 'name', None, 30), ('DEBIT', 'debit', 0, 15),
                ('CREDIT', 'credit', 0, 15), ('BALANCE', 'balance', 0, 15)]
        return self._download([(_('Level summary'), [_('Date %s, level %s to %s', d['date'], d['start'], d['end'])], cols, d['rows'],
                                [['', '', '', d['debit'], d['credit'], d['balance']]])], 'Level summary %s.xlsx' % self.date)


# ---------------------------------------------------------------------------------------------- 2 DA / contract, segment wise
class EiSegmentReport(models.TransientModel):
    _name = 'ei.segment.report'
    _inherit = 'ei.old.report.mixin'
    _description = 'DA / contract report, DO wise, grouped by segment or by purchase code'
    _report = 'ei_daybook.action_report_segment'

    date_from = fields.Date('From', required=True, default=fields.Date.context_today)
    date_to = fields.Date('To', required=True, default=fields.Date.context_today)
    group_by = fields.Selection([('segment', 'Segment (as typed on the coil)'), ('code', 'Purchase code (e.g. 14.12)')], required=True,
                                default='segment', string='Group by')
    segment = fields.Char('Only this segment', help="Empty: every segment.")
    trade_code_id = fields.Many2one('ei.legacy.code', 'Only this purchase code', domain="[('source_sheet_key', '=', 'FOR PURCHASE')]")

    @api.constrains('date_from', 'date_to')
    def _check_dates(self):
        for w in self:
            if w.date_to < w.date_from:
                raise UserError(_("The To date is before the From date."))

    def report_data(self):
        """Approved DA coils of the dates, from every operator and every place, put together by segment (or purchase code), then DO
        by DO: for each coil the customer line (DE = sale), the purchase line (CR = purchase value) and the P&L line (CR a profit, DE a
        loss), as the old print. Each DO: CREDIT BALANCE, DEBIT BALANCE, DIFF, the QUANTITY (each coil once, never once per line) and
        the TOTAL INVOICE VALUE (the purchase value). A coil not sold yet has no customer line; it is marked."""
        self.ensure_one()
        env = self.sudo().env
        dom = [('da_id.state', 'in', LIVE_DA), ('da_id.company_id', '=', self.env.company.id), ('da_id.date', '>=', self.date_from),
               ('da_id.date', '<=', self.date_to)]
        if self.trade_code_id:
            dom.append(('trade_code_id', '=', self.trade_code_id.id))
        lines = env['ei.da.line'].search(dom)
        if self.segment:
            lines = lines.filtered(lambda l: (l.segment or '').strip().upper() == self.segment.strip().upper())
        key = (lambda l: (l.segment or '').strip().upper() or _('NO SEGMENT')) if self.group_by == 'segment' else \
            (lambda l: l.trade_code_id.legacy_code or _('NO PURCHASE CODE'))
        groups = OrderedDict()
        for l in lines.sorted(lambda l: (l.da_id.date, l.da_id.name or '', l.id)):
            groups.setdefault(key(l), OrderedDict()).setdefault(l.da_id, []).append(l)
        out = []
        for g in sorted(groups, key=lambda k: code_key(k) if self.group_by == 'code' else (k,)):
            blocks = []
            for da, ls in groups[g].items():
                rows = []
                for l in ls:
                    sale, purchase = rupees(l.sale_amount) if l.customer_code_id else 0, rupees(l.purchase_amount)
                    item = l.material_desc or l.product_id.display_name or ''
                    common = {'do': da.name, 'date': dmy(da.date), 'item': item, 'qty': float(l.mtl or 0)}
                    if l.customer_code_id:
                        rows.append(dict(common, name=l.customer_code_id.original_name, pu=float(l.sale_rate or 0), de=sale, cr=0,
                                         code=l.customer_code_id.legacy_code))
                    else:
                        rows.append(dict(common, name=_('NOT SOLD YET'), pu=0.0, de=0, cr=0, code='', unsold=True))
                    rows.append(dict(common, name=l.trade_code_id.original_name or _('(no purchase code)'), pu=float(l.purchase_rate or 0),
                                     de=0, cr=purchase, code=l.trade_code_id.legacy_code or ''))
                    if l.customer_code_id and (sale - purchase):
                        pl = sale - purchase
                        rows.append(dict(common, name=l.pl_code_id.original_name or _('(no P&L code)'),
                                         pu=float(l.sale_rate or 0) - float(l.purchase_rate or 0), de=max(-pl, 0), cr=max(pl, 0),
                                         code=l.pl_code_id.legacy_code or ''))
                tcr, tde = sum(r['cr'] for r in rows), sum(r['de'] for r in rows)
                blocks.append({'do': da.name, 'rows': rows, 'credit': tcr, 'debit': tde, 'diff': tde - tcr,
                               'qty': float(sum(Decimal(str(l.mtl or 0)) for l in ls)), 'invoice': sum(rupees(l.purchase_amount) for l in ls)})
            out.append({'group': g, 'blocks': blocks, 'qty': sum(b['qty'] for b in blocks), 'invoice': sum(b['invoice'] for b in blocks),
                        'debit': sum(b['debit'] for b in blocks), 'credit': sum(b['credit'] for b in blocks)})
        return {'groups': out, 'from': dmy(self.date_from), 'to': dmy(self.date_to),
                'by': dict(self._fields['group_by'].selection)[self.group_by]}

    def _check(self):
        if not self.report_data()['groups']:
            raise UserError(_("No approved DA coil from %s to %s for this choice.", dmy(self.date_from), dmy(self.date_to)))

    def action_excel(self):
        self.ensure_one()
        self._check()
        d = self.report_data()
        cols = [('DO', 'do', None, 14), ('DATE', 'date', None, 11), ('NAME', 'name', None, 30), ('ITEM', 'item', None, 30),
                ('QTY', 'qty', 3, 9), ('PU', 'pu', 2, 13), ('DE', 'de', 0, 14), ('CR', 'cr', 0, 14), ('CODE', 'code', None, 8)]
        sheets = []
        for g in d['groups']:
            rows = []
            for b in g['blocks']:
                rows += b['rows'] + [{'do': _('CREDIT BALANCE %s  DEBIT BALANCE %s  DIFF %s', b['credit'], b['debit'], b['diff'])},
                                     {'do': _('QUANTITY %s   TOTAL INVOICE VALUE IS RUPEES %s', round(b['qty'], 3), b['invoice'])}, {}]
            sheets.append((str(g['group']), [_('%s %s, %s to %s', d['by'].split(' (')[0], g['group'], d['from'], d['to'])], cols, rows,
                           [['', '', '', 'TOTAL', g['qty'], '', g['debit'], g['credit']]]))
        return self._download(sheets, 'DA segment report %s %s.xlsx' % (self.date_from, self.date_to))
