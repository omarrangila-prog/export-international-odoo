"""Two printed reports of the old system, rebuilt on the same records (client, 2 Dec 2026). Nothing here posts or stores money.

ORDER REQUEST (supplier x purchasing company, one day): the purchase summary of the day's approved DA coils, before the supplier's
invoice arrives. VALUE is the PURCHASE value of each coil (quantity x the purchase rate before it is rounded to paisa, rounded once),
never the sale rate. One sheet per supplier and purchasing company; the same DA on several lines is never merged.

CUSTOMER LEDGER (one old code, a period): opening balance, then every approved sale (DA coil with that sales code) and every approved
day-book entry on the code, with the running balance, DUE DATE, LIFTING DT, and PAYMENT NOT DUE / PAYMENT DUE as of a date. A sale is
in the ledger from its approval; it is "not due" until its due date.

Open points that are the client's to confirm (shown on the reports, never guessed): what M/DAYS means (printed here as the days from
the sale to the as-of date, which gives the 2 of the client's sample), whether ledger amounts are kept in whole rupees (the client's
sample is; that is the default here), the meaning of the order request's D-1 column. PAYMENT (7 Dec 2026): approved day-book payments of the day to the sheet's purchase
code, see EiOrderRequest._payments.
"""
import io
from collections import OrderedDict
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP

from odoo import api, fields, models, _
from odoo.exceptions import UserError

from odoo.addons.ei_da_feeding.models.desk import item_dims

LIVE_DA = ('approved', 'fulfilled', 'closed')
LIVE_ENTRY = ('approved', 'reversed')        # a reversed entry happened; its reversal (approved) cancels it


def rupees(x):
    return int(Decimal(str(x or 0)).quantize(Decimal('1'), rounding=ROUND_HALF_UP))


def dmy(d):
    return d.strftime('%d/%m/%Y') if d else ''


def _xlsx(sheets):
    """[(title, header_rows, columns, rows, footer_rows)] -> xlsx bytes (one worksheet each)."""
    import xlsxwriter
    buf = io.BytesIO()
    wb = xlsxwriter.Workbook(buf, {'in_memory': True})
    bold = wb.add_format({'bold': True})
    head = wb.add_format({'bold': True, 'bg_color': '#E8ECF3', 'border': 1, 'text_wrap': True})
    num = {d: wb.add_format({'num_format': '#,##0' + ('.' + '0' * d if d else '')}) for d in (0, 2, 3)}
    for n, (title, top, cols, rows, foot) in enumerate(sheets, 1):
        ws = wb.add_worksheet(('%d %s' % (n, title))[:31].replace('/', '-').replace(':', ''))
        r = 0
        for line in top:
            ws.write(r, 0, line, bold)
            r += 1
        r += 1
        for c, (label, _key, _d, width) in enumerate(cols):
            ws.write(r, c, label, head)
            ws.set_column(c, c, width)
        ws.freeze_panes(r + 1, 0)
        for row in rows:
            r += 1
            for c, (_label, key, d, _w) in enumerate(cols):
                v = row.get(key)
                if d is not None and isinstance(v, (int, float)):
                    ws.write_number(r, c, v, num[d])
                else:
                    ws.write(r, c, '' if v is None else v)
        for line in foot:
            r += 1
            for c, v in enumerate(line):
                if isinstance(v, (int, float)):
                    ws.write_number(r, c, v, wb.add_format({'bold': True, 'num_format': '#,##0.###'}))
                elif v:
                    ws.write(r, c, v, bold)
    wb.close()
    return buf.getvalue()


class EiReportDownload(models.AbstractModel):
    _name = 'ei.report.download'
    _description = 'A spreadsheet made from a report, to download'

    @api.model
    def _download(self, data, filename):
        att = self.env['ir.attachment'].create({'name': filename, 'raw': data, 'res_model': False,
                                                'mimetype': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'})
        return {'type': 'ir.actions.act_url', 'url': '/web/content/%s?download=true' % att.id, 'target': 'download'}


class EiOrderRequest(models.TransientModel):
    _name = 'ei.order.request'
    _description = 'Order request: the day\'s purchase summary, supplier by purchasing company'

    date = fields.Date('Date', required=True, default=fields.Date.context_today)
    supplier_id = fields.Many2one('res.partner', 'Supplier (parent / mill)', help="Empty: every supplier of the day, one sheet each.")
    purchaser_id = fields.Many2one('res.partner', 'Purchasing company', help="Empty: every purchasing company, one sheet each.")
    opening = fields.Float('Balance brought forward', digits=(16, 2),
                           help="The BALANCE column starts from this figure (from your last sheet). Left at 0, the sheet says that no "
                                "balance was given: it is never made up.")

    def _lines(self):
        self.ensure_one()
        # a coil sold from the company's own stock is not bought from the mill: it is not on the mill's order request
        dom = [('da_id.date', '=', self.date), ('da_id.state', 'in', LIVE_DA), ('feeding_method', '!=', False), ('from_stock_line_id', '=', False)]
        if self.supplier_id:
            dom.append(('da_id.parent_partner_id', '=', self.supplier_id.id))
        if self.purchaser_id:
            dom.append(('da_id.purchase_in_id', '=', self.purchaser_id.id))
        return self.env['ei.da.line'].search(dom).sorted(lambda l: (l.da_id.parent_partner_id.name or '', l.da_id.purchase_in_id.name or '',
                                                                    l.da_id.name or '', l.id))

    def _payments(self, groups, extra=(), unknown=()):
        """PAYMENT of each sheet (client, 7 Dec 2026): an APPROVED day-book entry dated on the sheet's date that DEBITS one of the
        sheet's purchase codes (the coils' "purchase / sale code", e.g. 14.12) is a payment to that supplier; the approved reversal of
        such a payment (it credits the code back) takes it out again. Each entry is listed once, never per coil. A payment is NOT put
        on a sheet when the code is on coils of more than one supplier / purchasing company that day, or when the code is linked to
        another mill or buyer: it is then listed as not allocated, with the reason, and the balance is not touched."""
        env = self.sudo().env
        cid = self.env.company.id
        # every sheet of the day (not only the chosen one): a code shared by two sheets cannot be allocated by the report
        owners = {}
        for l in env['ei.da.line'].search([('da_id.date', '=', self.date), ('da_id.state', 'in', LIVE_DA), ('feeding_method', '!=', False),
                                           ('trade_code_id', '!=', False)]):
            owners.setdefault(l.trade_code_id.id, set()).add((l.da_id.parent_partner_id.id, l.da_id.purchase_in_id.id))
        codes = set(extra) | set(unknown)
        for lines in groups.values():
            codes |= {l.trade_code_id.id for l in lines if l.trade_code_id}
        legs = env['ei.daybook.leg'].search([('code_id', 'in', list(codes)), ('date', '=', self.date), ('is_opening', '=', False),
                                             ('state', 'in', LIVE_ENTRY), ('company_id', '=', cid)], order='entry_id, side')
        out, loose = {}, []
        for g in legs:
            e = g.entry_id
            if g.side == 'debit' and not e.reversal_of_id:
                amount, what = g.debit, _('Payment')
            elif g.side == 'credit' and e.reversal_of_id and e.reversal_of_id.debit_code_id == g.code_id:
                amount, what = -g.credit, _('Reversal of %s', e.reversal_of_id.name)
            else:
                continue          # money received from the code, or the reversal of something that was not a payment: not a payment
            code = g.code_id
            row = {'entry': e.name, 'entry_id': e.id, 'date': dmy(e.date), 'code': '%s %s' % (code.legacy_code or '', code.original_name or ''),
                   'from': '%s %s' % (g.other_code_id.legacy_code or '', g.other_code_id.original_name or ''),
                   'narration': g.narration or '', 'amount': float(amount), 'what': what, 'kind': e.kind}
            sheets = owners.get(code.id, set())
            if not sheets and code.id in extra:
                # no coil on this code today: a payment-only sheet of the code's own mill and buyer (16 Dec 2026)
                sheets = {(code.mill_partner_id.id, code.buyer_partner_id.id)}
            mine = [k for k in sheets if k in {(s.id, p.id) for s, p in groups}]
            if code.id in unknown:
                row['reason'] = _('code %s has no coil this day and its mill / buying company is not known: say which supplier it was paid to',
                                  code.legacy_code)
                loose.append(row)
                continue
            if len(sheets) != 1 or not mine:
                row['reason'] = _('code %s is on the coils of %s sheets of this day: say which supplier it was paid to',
                                  code.legacy_code, len(sheets))
                loose.append(row)
                continue
            sup_id, pin_id = mine[0]
            if (code.mill_partner_id and code.mill_partner_id.id != sup_id) or (code.buyer_partner_id and code.buyer_partner_id.id != pin_id):
                row['reason'] = _('code %s is linked to %s / %s, not to this sheet', code.legacy_code,
                                  code.mill_partner_id.name or '-', code.buyer_partner_id.name or '-')
                loose.append(row)
                continue
            out.setdefault((sup_id, pin_id), []).append(row)
        return out, loose

    def _payment_only_codes(self, groups):
        """Purchase codes paid on the date that have no coil that day (client, 16 Dec 2026: "if a company has no MTL, only its payment
        should be shown"). Only a code whose mill and buying company are known gets a sheet; any other payment stays listed as not put
        on any sheet, with the reason. Returns (codes with a payment-only sheet, codes whose mill / buyer is not known)."""
        env = self.sudo().env
        on_sheets = {l.trade_code_id.id for lines in groups.values() for l in lines if l.trade_code_id}
        legs = env['ei.daybook.leg'].search([('date', '=', self.date), ('is_opening', '=', False), ('state', 'in', LIVE_ENTRY),
                                             ('company_id', '=', self.env.company.id), ('side', '=', 'debit'),
                                             ('code_id.source_sheet_key', '=', 'FOR PURCHASE')])
        out = unknown = env['ei.legacy.code']
        for code in legs.mapped('code_id'):
            if code.id in on_sheets:
                continue
            if not (code.mill_partner_id and code.buyer_partner_id):
                if not (self.supplier_id or self.purchaser_id):
                    unknown |= code           # listed as not put on any sheet, with the reason (never hidden)
                continue
            if self.supplier_id and code.mill_partner_id != self.supplier_id:
                continue
            if self.purchaser_id and code.buyer_partner_id != self.purchaser_id:
                continue
            out |= code
        return out, unknown

    def sheets(self):
        """One dict per supplier x purchasing company: header, rows (each coil its own row), the day's payments and totals. Used by the
        PDF, the spreadsheet and the tests (one source)."""
        self.ensure_one()
        groups = OrderedDict()
        for l in self._lines():
            groups.setdefault((l.da_id.parent_partner_id, l.da_id.purchase_in_id), []).append(l)
        extra, unknown = self._payment_only_codes(groups)
        for code in extra:
            groups.setdefault((code.mill_partner_id, code.buyer_partner_id), [])
        paid, loose = self._payments(groups, extra.ids, unknown.ids)
        out = []
        for (sup, pin), lines in groups.items():
            bal = Decimal(str(self.opening or 0))
            rows, methods = [], set()
            for l in lines:
                f = (l.feeding_calc or {}).get('formula') or {}
                if f.get('code'):
                    methods.add('%s v%s' % (f['code'], f.get('version') or 1))
                value = Decimal(str(l.purchase_amount or 0))
                bal += value
                inv = l.inv_number or l.trace_invoice or ''
                thick, width = l.coil_thickness, l.coil_width
                if not (thick and width):
                    # older coils saved before the sizes were kept: read them from the item name (1.24MM X 1250MM), never guessed
                    d = item_dims(l.material_desc or l.product_id.name or '') or ('', '')
                    thick, width = thick or str(d[0]), width or str(d[1])
                rows.append({
                    'order': l.da_id.name + ('' if not l.da_id.amendment_no else ' (am.%s)' % l.da_id.amendment_no),
                    'party': l.customer_code_id.original_name or l.customer_id.name or _('NOT SOLD YET'),
                    'cn': l.cn_text or (l.cn_amount and '%s' % l.cn_amount) or '',
                    'inv_date': dmy(l.inv_date), 'inv_no_date': ('%s %s' % (inv, dmy(l.inv_date))).strip(),
                    'mtl_final': l.coil_no or l.line_ref or '', 'item': l.material_desc or l.product_id.display_name or '',
                    'thick': thick or '', 'width': width or '', 'd1': l.d1 or '', 'grade': l.coil_grade or '',
                    'rate': float(l.basic_rate or l.purchase_rate or 0), 'weight': float(l.mtl or 0),
                    'rate_wo_comm': float(l.purchase_rate or 0), 'rate_exact': float(l.purchase_rate_exact or l.purchase_rate or 0),
                    'value': float(value), 'payment': None, 'balance': float(bal), 'line_id': l.id,
                })
            total_value = Decimal(str(sum(Decimal(str(r['value'])) for r in rows)))
            pays = paid.get((sup.id, pin.id), [])
            for p in pays:
                bal -= Decimal(str(p['amount']))
                p['balance'] = float(bal)
            total_paid = sum(Decimal(str(p['amount'])) for p in pays)
            opening_given = bool(self.opening)
            # paid more than the sheet and no balance brought forward: the payment may be for earlier purchases. The sheet says
            # so and shows no balance, rather than a made-up negative one (client example: 15,000,000 paid, 6,918,985.05 bought)
            unexplained = float(total_paid - total_value) if (not opening_given and total_paid > total_value) else 0.0
            if not rows and not pays:
                continue
            out.append({
                'purchaser': pin.name or _('Purchasing company not known'), 'supplier': sup.name or _('Supplier not known'),
                'method': ', '.join(sorted(methods)) or (_('direct rates') if rows else _('payment only, no coil this day')), 'date': dmy(self.date), 'rows': rows,
                'total_weight': float(sum(Decimal(str(r['weight'])) for r in rows)),
                'total_value': float(total_value), 'opening': float(self.opening or 0),
                'opening_given': opening_given, 'closing': float(bal), 'payments': pays, 'total_paid': float(total_paid),
                'unexplained': unexplained, 'balance_known': not unexplained,
                'codes': ', '.join(sorted({'%s %s' % (l.trade_code_id.legacy_code, l.trade_code_id.original_name or '')
                                           for l in lines if l.trade_code_id})),
            })
        if out:
            out[0]['loose'] = loose
        return out

    def fmt(self, x, d=2):
        return ('{:,.%df}' % d).format(float(x or 0))

    COLUMNS = [('ORDER', 'order', None, 14), ('PARTY', 'party', None, 28), ('CN', 'cn', None, 18), ('INV_DATE', 'inv_date', None, 11),
               ('INV NUMBER & DATE', 'inv_no_date', None, 18), ('MTL_FINAL', 'mtl_final', None, 12), ('ITEM', 'item', None, 26),
               ('THICK', 'thick', None, 7), ('WIDTH', 'width', None, 7), ('D-1', 'd1', None, 12), ('GRADE', 'grade', None, 9),
               ('RATE', 'rate', 2, 13), ('WEIGHT', 'weight', 3, 9), ('RATE WITHOUT COMMISSION', 'rate_wo_comm', 2, 14),
               ('VALUE', 'value', 2, 15), ('PAYMENT', 'payment', 2, 11), ('BALANCE', 'balance', 2, 16)]

    def action_print(self):
        self.ensure_one()
        if not self.sheets():
            raise UserError(_("No approved DA coil on %s for this choice.", dmy(self.date)))
        return self.env.ref('ei_daybook.action_report_order_request').report_action(self)

    def action_preview(self):
        self.ensure_one()
        if not self.sheets():
            raise UserError(_("No approved DA coil on %s for this choice.", dmy(self.date)))
        return self.env.ref('ei_daybook.action_report_order_request_html').report_action(self)

    def action_direct(self):
        """Print: the sheets open in the browser's print window (7 Dec 2026)."""
        self.ensure_one()
        if not self.sheets():
            raise UserError(_("No approved DA coil on %s for this choice.", dmy(self.date)))
        return self.env['ei.list.print'].direct_report('ei_daybook.action_report_order_request_html', self.ids)

    def action_excel(self):
        self.ensure_one()
        sheets = self.sheets()
        if not sheets:
            raise UserError(_("No approved DA coil on %s for this choice.", dmy(self.date)))
        def pay_rows(s):
            return [{'order': p['entry'], 'party': p['from'], 'inv_date': p['date'], 'item': '%s to %s %s' % (p['what'], p['code'], p['narration']),
                     'payment': p['amount'], 'balance': p['balance'] if s['balance_known'] else None} for p in s['payments']]

        def head(s):
            h = [s['purchaser'], _('DATE %s', s['date']), '%s (%s)' % (s['supplier'], s['method']),
                 _('Balance brought forward: %s', s['opening']) if s['opening_given'] else _('Balance brought forward: not given')]
            if s['unexplained']:
                h.append(_('BALANCE PENDING: %(p)s paid, coils %(v)s; enter the balance brought forward', p=s['total_paid'], v=s['total_value']))
            for p in s.get('loose') or []:
                h.append(_('Not put on any sheet: %(e)s %(a)s to %(c)s (%(r)s)', e=p['entry'], a=p['amount'], c=p['code'], r=p['reason']))
            return h
        data = _xlsx([('%s %s' % (s['purchaser'][:12], s['supplier'][:12]), head(s), self.COLUMNS, s['rows'] + pay_rows(s),
                       [['TOTAL', '', '', '', '', '', '', '', '', '', '', '', s['total_weight'], '', s['total_value'],
                         s['total_paid'] or '', s['closing'] if s['balance_known'] else 'PENDING']])
                      for s in sheets])
        return self.env['ei.report.download']._download(data, 'Order request %s.xlsx' % self.date)


class EiCustomerLedger(models.TransientModel):
    _name = 'ei.customer.ledger'
    _description = 'Customer ledger of one old code, as the old system printed it'

    code_id = fields.Many2one('ei.legacy.code', 'Customer code', required=True, domain="[('source_sheet_key', '=', 'CUSTOMER')]")
    date_from = fields.Date('From', required=True, default=lambda s: fields.Date.context_today(s).replace(day=1))
    date_to = fields.Date('To', required=True, default=fields.Date.context_today)
    as_of = fields.Date('Due as of', help="PAYMENT DUE / NOT DUE are worked out on this day. Empty: the To date.")
    whole_rupees = fields.Boolean('Whole rupees (as the old ledger)', default=True,
                                  help="Each sale is shown in whole rupees, and the running balance adds those amounts, as the client's "
                                       "FoxPro ledger does (4.110 x 264,832.50 = 1,088,462). Untick to show paisa.")

    @api.constrains('date_from', 'date_to')
    def _check_dates(self):
        for w in self:
            if w.date_to < w.date_from:
                raise UserError(_("The To date is before the From date."))

    def fmt(self, x, d=2):
        return ('{:,.%df}' % d).format(float(x or 0))

    def money(self, x):
        return self.fmt(x, 0 if self.whole_rupees else 2)

    def rate_text(self, x):
        if not x:
            return '0.0'
        t = '{:.2f}'.format(float(x)).rstrip('0')
        return t + '0' if t.endswith('.') else t

    def _amount(self, x):
        return rupees(x) if self.whole_rupees else float(Decimal(str(x or 0)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))

    def _movements(self, upto):
        """Every approved movement of the code up to a date, in ledger order: (date, order, kind, record, debit, credit)."""
        self.ensure_one()
        code, cid = self.code_id, self.env.company.id
        out = []
        # read as the system, for this one code of this company: who may print a ledger is set on the report itself (its menu and
        # access rights), so a DA clerk can print a customer's ledger without rights on the bank book's entries
        env = self.sudo().env
        for l in env['ei.da.line'].search([('customer_code_id', '=', code.id), ('da_id.state', 'in', LIVE_DA),
                                                ('da_id.company_id', '=', cid)]):
            day = l.sales_date or l.da_id.date
            if day <= upto and (l.sale_amount or 0) > 0:
                out.append((day, 0, 'sale', l, self._amount(l.sale_amount), 0))
        for g in env['ei.daybook.leg'].search([('code_id', '=', code.id), ('state', 'in', LIVE_ENTRY), ('company_id', '=', cid),
                                                    ('date', '<=', upto)]):
            out.append((g.date, 2 if g.is_opening else 1, 'opening' if g.is_opening else 'entry', g,
                        self._amount(g.debit), self._amount(g.credit)))
        # same date: brought-forward balances, then the sales, then the money received (the client's printed order)
        out.sort(key=lambda m: (m[0], {2: 0, 0: 1, 1: 2}[m[1]], m[3].id))
        return out

    def _lifting_date(self, line):
        if 'ei.lifting' not in self.env:
            return False
        lift = self.env['ei.lifting'].sudo().search([('da_line_id', '=', line.id), ('state', '=', 'verified')], order='date', limit=1)
        return lift.date

    def ledger(self):
        """Everything the printed ledger shows (also used by the spreadsheet and the tests)."""
        self.ensure_one()
        as_of = self.as_of or self.date_to
        moves = self._movements(max(self.date_to, as_of))
        opening = sum(m[4] - m[5] for m in moves if m[0] < self.date_from)
        bal, rows = opening, []
        for day, _o, kind, rec, dr, cr in moves:
            if day < self.date_from or day > self.date_to:
                continue
            bal += dr - cr
            if kind == 'sale':
                l = rec
                desc = ' '.join(filter(None, [l.da_id.name, l.material_desc or l.product_id.display_name]))
                rows.append({'date': dmy(day), 'description': desc, 'qty': float(l.mtl or 0), 'rate': float(l.sale_rate or 0),
                             'mdays': (as_of - day).days if as_of >= day else 0, 'debit': dr, 'credit': cr, 'dc': 'DR' if bal >= 0 else 'CR',
                             'balance': abs(bal), 'due_date': dmy(l.due_date), 'lifting': dmy(self._lifting_date(l)), 'kind': 'sale',
                             'res_model': 'ei.da', 'res_id': l.da_id.id})
            else:
                g = rec
                other = g.other_code_id
                desc = ('%s %s' % (other.original_name or g.narration or '', dmy(g.date))).strip() if kind == 'entry' else \
                    self.env._('Balance brought forward')       # self.env._: this method has a local 'cr' (credit), which _() takes for a cursor
                rows.append({'date': dmy(day), 'description': desc, 'qty': 0.0, 'rate': 0.0, 'mdays': 0, 'debit': dr, 'credit': cr,
                             'dc': 'DR' if bal >= 0 else 'CR', 'balance': abs(bal), 'due_date': '', 'lifting': '', 'kind': kind,
                             'res_model': 'ei.daybook.entry', 'res_id': g.entry_id.id})
        closing = bal
        not_due = self._not_due(moves, as_of)
        return {
            'name': self.code_id.original_name, 'code': self.code_id.legacy_code, 'from': dmy(self.date_from), 'to': dmy(self.date_to),
            'printed': dmy(fields.Date.context_today(self)), 'as_of': dmy(as_of), 'opening': opening,
            'opening_dc': 'DR' if opening >= 0 else 'CR', 'rows': rows,
            'total_qty': float(sum(Decimal(str(r['qty'])) for r in rows if r['kind'] == 'sale')),
            'total_debit': sum(r['debit'] for r in rows), 'total_credit': sum(r['credit'] for r in rows),
            # 16 Dec 2026: a credit balance (money received beyond the sales) is never shown as a negative PAYMENT DUE; it is printed
            # on its own line as a credit balance (advance). The balance itself is unchanged.
            'closing': closing, 'closing_dc': 'DR' if closing >= 0 else 'CR', 'not_due': not_due, 'due': max(closing - not_due, 0),
            'advance': max(-closing, 0),
            'whole_rupees': self.whole_rupees,
        }

    def _not_due(self, moves, as_of):
        """What of the balance is not due yet on the as-of day: money received pays the oldest due sale first (as Due Payments);
        a sale whose due date is after the as-of day, still unpaid, is not due. A sale without a due date is due."""
        paid = sum(m[5] - m[4] for m in moves if m[2] == 'entry' and m[0] <= as_of)
        owed_first = sum(m[4] - m[5] for m in moves if m[2] == 'opening' and m[0] <= as_of)     # the brought-forward balance is owed first
        sales = sorted([m for m in moves if m[2] == 'sale' and m[0] <= as_of], key=lambda m: (m[3].due_date or m[0], m[3].id))
        left = paid - owed_first
        not_due = 0
        for day, _o, _k, l, dr, _cr in sales:
            take = min(dr, max(left, 0))
            left -= take
            if l.due_date and l.due_date > as_of:
                not_due += dr - take
        return not_due

    def action_print(self):
        self.ensure_one()
        return self.env.ref('ei_daybook.action_report_customer_ledger').report_action(self)

    def action_preview(self):
        self.ensure_one()
        return self.env.ref('ei_daybook.action_report_customer_ledger_html').report_action(self)

    def action_direct(self):
        """Print: the ledger opens in the browser's print window (7 Dec 2026)."""
        self.ensure_one()
        return self.env['ei.list.print'].direct_report('ei_daybook.action_report_customer_ledger_html', self.ids)

    def action_excel(self):
        self.ensure_one()
        d = self.ledger()
        cols = [('DATE', 'date', None, 11), ('DESCRIPTION', 'description', None, 42), ('QTY', 'qty', 3, 9), ('RATE', 'rate', 2, 12),
                ('M/DAYS', 'mdays', 0, 8), ('DEBIT', 'debit', 0 if d['whole_rupees'] else 2, 14),
                ('CREDIT', 'credit', 0 if d['whole_rupees'] else 2, 14), ('DC', 'dc', None, 4),
                ('BAL.AMOUNT', 'balance', 0 if d['whole_rupees'] else 2, 16), ('DUE DATE', 'due_date', None, 11), ('LIFTING DT', 'lifting', None, 11)]
        rows = [{'date': '', 'description': _('Opening Bal.'), 'qty': None, 'rate': None, 'mdays': None, 'debit': None, 'credit': None,
                 'dc': d['opening_dc'], 'balance': abs(d['opening']), 'due_date': '', 'lifting': ''}] + d['rows']
        data = _xlsx([('%s %s' % (d['code'], d['name'][:20]),
                       ['%s    %s' % (d['name'], d['code']), _('FROM %s TO %s', d['from'], d['to']), _('Current Date:- %s', d['printed'])],
                       cols, rows, [['', 'TOTAL', d['total_qty'], '', '', d['total_debit'], d['total_credit']],
                                    ['', '', '', '', '', '', '', '', '', 'PAYMENT NOT DUE', d['not_due']],
                                    ['', '', '', '', '', '', '', '', '', 'PAYMENT DUE', d['due']]]
                                   + ([['', '', '', '', '', '', '', '', '', 'CREDIT BALANCE (ADVANCE)', d['advance']]] if d['advance'] else []))])
        return self.env['ei.report.download']._download(data, 'Ledger %s %s.xlsx' % (d['code'], self.date_to))
