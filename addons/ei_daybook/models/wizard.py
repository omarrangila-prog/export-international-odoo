"""Print the day book of a date (or a range): the balances brought forward first, apart, then the day's entries with their Dr and Cr
codes, then the totals. Counted from the saved entries only; approved entries by default (drafts can be included, marked)."""
from odoo import api, fields, models, _
from odoo.exceptions import UserError

from .entry import KINDS


class EiDaybookPrint(models.TransientModel):
    _name = 'ei.daybook.print'
    _description = 'Print the day book'

    date_from = fields.Date(required=True, default=fields.Date.context_today)
    date_to = fields.Date(required=True, default=fields.Date.context_today)
    kind = fields.Selection([('all', 'Online feeding and cash book')] + [k for k in KINDS if k[0] != 'opening'], default='all', required=True,
                            string='Which book')
    include_waiting = fields.Boolean('Include drafts and entries waiting for approval', help="They are marked as not approved.")

    @api.constrains('date_from', 'date_to')
    def _check_dates(self):
        for w in self:
            if w.date_to < w.date_from:
                raise UserError(_("The end date is before the start date."))

    def _entries(self):
        self.ensure_one()
        states = ['approved', 'reversed'] + (['draft', 'submitted'] if self.include_waiting else [])
        dom = [('date', '>=', self.date_from), ('date', '<=', self.date_to), ('state', 'in', states)]
        if self.kind == 'online':
            dom.append(('kind', '=', 'online'))
        elif self.kind == 'cash':
            dom.append(('kind', 'in', ('cash', 'opening')))
        return self.env['ei.daybook.entry'].search(dom, order='date, kind desc, id')

    def report_data(self):
        """Everything the printed page shows, also used by the tests (the page and the numbers come from one place). The totals count
        approved entries only; drafts and entries waiting for approval (when asked for) are listed apart, never in a total."""
        self.ensure_one()
        es = self._entries()
        live = es.filtered(lambda e: e.state in ('approved', 'reversed'))
        opening = live.filtered(lambda e: e.kind == 'opening')
        moves = live - opening
        return {
            'opening': opening, 'moves': moves, 'waiting': es - live,
            'opening_total': sum(opening.mapped('amount')),
            'debit_total': sum(moves.filtered('debit_code_id').mapped('amount')),
            'credit_total': sum(moves.filtered('credit_code_id').mapped('amount')),
            'codes': self._code_balances(moves | opening),
            'title': _("Day book %(f)s%(t)s", f=self.date_from.strftime('%d/%m/%Y'),
                       t='' if self.date_to == self.date_from else ' - ' + self.date_to.strftime('%d/%m/%Y')),
            'book': dict(self._fields['kind'].selection)[self.kind],
        }

    def _code_balances(self, entries):
        """Each code moved in the period: its balance before the first day (every approved entry of the code, both books, and its
        balance brought forward), the period's Dr and Cr, and the balance after (Dr positive). From the approved entries only."""
        codes = (entries.mapped('debit_code_id') | entries.mapped('credit_code_id')).sorted(lambda c: (c.source_sheet_key or '', c.legacy_code or ''))
        if not codes:
            return []
        Leg = self.env['ei.daybook.leg'].sudo()
        base = [('code_id', 'in', codes.ids), ('state', 'in', ('approved', 'reversed')), ('company_id', '=', self.env.company.id)]
        before, during = {}, {}
        for g in Leg.search(base + [('date', '<', self.date_from)]):
            before[g.code_id.id] = before.get(g.code_id.id, 0) + g.debit - g.credit
        book = {'online': ('online',), 'cash': ('cash', 'opening')}.get(self.kind)
        for g in Leg.search(base + [('date', '>=', self.date_from), ('date', '<=', self.date_to)] + ([('kind', 'in', book)] if book else [])):
            if g.is_opening:            # a balance brought forward is where the code starts, never a movement of the day
                before[g.code_id.id] = before.get(g.code_id.id, 0) + g.debit - g.credit
                continue
            dr, cr = during.get(g.code_id.id, (0, 0))
            during[g.code_id.id] = (dr + g.debit, cr + g.credit)
        out = []
        for c in codes:
            o = before.get(c.id, 0)
            dr, cr = during.get(c.id, (0, 0))
            close = o + dr - cr
            out.append({'code': c.legacy_code, 'name': c.original_name, 'list': c.source_sheet_key, 'opening': abs(o), 'opening_dc': 'Dr' if o >= 0 else 'Cr',
                        'debit': dr, 'credit': cr, 'closing': abs(close), 'closing_dc': 'Dr' if close >= 0 else 'Cr'})
        return out

    def action_view(self):
        """The same page on screen (no PDF), to read before printing."""
        self.ensure_one()
        return self.env.ref('ei_daybook.action_report_daybook_html').report_action(self)

    def action_direct(self):
        """Print: the day book opens in the browser's print window (7 Dec 2026)."""
        self.ensure_one()
        return self.env['ei.list.print'].direct_report('ei_daybook.action_report_daybook_html', self.ids)

    def action_excel(self):
        """The same day book as an Excel file: the approved entries, the codes' balances, and (apart) what is not approved yet."""
        self.ensure_one()
        from .reports import _xlsx
        d = self.report_data()
        dmy = lambda x: x.strftime('%d/%m/%Y') if x else ''
        entry = lambda e: {'date': dmy(e.date), 'name': e.name, 'credit': '%s %s' % (e.credit_code_id.legacy_code or '', e.credit_code_id.original_name or ''),
                           'debit': '%s %s' % (e.debit_code_id.legacy_code or '', e.debit_code_id.original_name or ''),
                           'narr': ' / '.join(filter(None, [e.credit_narration, e.debit_narration if e.debit_narration != e.credit_narration else ''])),
                           'chq': ' / '.join(filter(None, [e.chq_no, e.slip_no])),
                           'cr': float(e.amount) if e.credit_code_id else None, 'dr': float(e.amount) if e.debit_code_id else None,
                           'state': dict(e._fields['state'].selection).get(e.state)}
        cols = [('DATE', 'date', None, 11), ('ENTRY', 'name', None, 15), ('CREDIT CODE / NAME', 'credit', None, 30), ('DEBIT CODE / NAME', 'debit', None, 30),
                ('NARRATION', 'narr', None, 30), ('CHQ / SLIP', 'chq', None, 14), ('CR', 'cr', 2, 15), ('DR', 'dr', 2, 15), ('STATUS', 'state', None, 16)]
        codes = [('CODE', 'code', None, 10), ('NAME', 'name', None, 32), ('OPENING', 'opening', 2, 16), ('', 'opening_dc', None, 4), ('DR', 'debit', 2, 16),
                 ('CR', 'credit', 2, 16), ('CLOSING', 'closing', 2, 16), ('', 'closing_dc', None, 4)]
        head = [d['title'], d['book'], _('Amounts in PKR. Totals count approved entries only.')]
        sheets = [(_('Approved'), head + ([_('Balance brought forward: %s', d['opening_total'])] if d['opening'] else []), cols,
                   [entry(e) for e in d['opening'] | d['moves']], [['', '', '', '', '', _('TOTAL'), d['credit_total'], d['debit_total'], '']]),
                  (_('Code balances'), head, codes, d['codes'], [])]
        if d['waiting']:
            sheets.append((_('Not approved yet'), head + [_('Not in any total.')], cols, [entry(e) for e in d['waiting']], []))
        return self.env['ei.report.download']._download(_xlsx(sheets), '%s.xlsx' % d['title'].replace('/', '-'))

    @api.model
    def ei_today(self, kind, mode='view', day=False):
        """Today's cash book (or online feeding) in one click from the entry screen (client, 7 Dec 2026): on screen, PDF, Excel or Print.
        `day` is the date on the entry screen (ISO), so the book printed is the day being entered; today when not given."""
        vals = {'kind': kind if kind in ('online', 'cash') else 'all', 'include_waiting': True}
        if day:
            vals.update(date_from=fields.Date.to_date(day), date_to=fields.Date.to_date(day))
        w = self.create(vals)
        mode = {True: 'pdf', False: 'view'}.get(mode, mode)          # older screens sent True / False
        return {'pdf': w.action_print, 'excel': w.action_excel, 'print': w.action_direct}.get(mode, w.action_view)()

    def action_print(self):
        self.ensure_one()
        return self.env.ref('ei_daybook.action_report_daybook').report_action(self)
