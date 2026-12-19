"""Due Payments (client, 29 Nov 2026).

A sale is in the customer's ledger from the day its DA is approved. It appears in Due Payments only from its due date (5, 10, 20 days
or a typed date), and only for what is still unpaid. Reaching the due date never creates anything: no second sale, no posting; only
the status of the same sale changes.

What has been paid is what the customer's code has received in the approved day book (Online Feeding and Cash Book: the customer's
code on the credit side, less any reversal on the debit side; a balance brought forward counts as owed first). It is applied to the
sales oldest due date first (first in, first out) - the same rule the old system's ledger balance follows. A read-only view: nothing
here is stored twice, so it can never disagree with the DAs and the day book.
"""
from odoo import api, fields, models, _
from odoo.tools import SQL

DUE_STATES = [('paid', 'Paid'), ('not_due', 'Not yet due'), ('due_today', 'Due today'), ('overdue', 'Overdue')]


class EiDuePayment(models.Model):
    _name = 'ei.due.payment'
    _description = 'Due payment (one approved sale and what is still owed on it)'
    _auto = False
    _order = 'due_date, id'
    _rec_name = 'line_ref'
    # a search here first writes what is still pending on the tables the view reads
    _depends = {'ei.legacy.code': ['is_stock'], 'ei.da.line': ['da_id', 'customer_code_id', 'customer_id', 'sale_amount', 'sales_date', 'due_date', 'pay_term_days', 'coil_no',
                               'currency_id'],
                'ei.da': ['state', 'date', 'name', 'company_id'],
                'ei.daybook.entry': ['state', 'kind', 'amount', 'credit_code_id', 'debit_code_id', 'company_id', 'date']}

    line_id = fields.Many2one('ei.da.line', 'Coil', readonly=True)
    line_ref = fields.Char('Coil / ref.', readonly=True)
    da_id = fields.Many2one('ei.da', 'DA', readonly=True)
    company_id = fields.Many2one('res.company', readonly=True)
    currency_id = fields.Many2one('res.currency', readonly=True)
    code_id = fields.Many2one('ei.legacy.code', 'Sales code', readonly=True)
    customer_id = fields.Many2one('res.partner', 'Customer', readonly=True)
    sales_date = fields.Date(readonly=True)
    due_date = fields.Date(readonly=True)
    pay_term_days = fields.Integer('Term (days)', readonly=True)
    amount = fields.Monetary('Sale amount', currency_field='currency_id', readonly=True)
    received = fields.Monetary('Received', currency_field='currency_id', readonly=True)
    outstanding = fields.Monetary('Outstanding', currency_field='currency_id', readonly=True)
    partly_paid = fields.Boolean('Partly paid', readonly=True)
    status = fields.Selection(DUE_STATES, compute='_compute_status', search='_search_status')
    days_over = fields.Integer('Days overdue', compute='_compute_status')

    @api.model
    def _search(self, domain, *args, **kwargs):
        # a read-only view: what is still pending in memory on the DAs and the day book is written first, so it is always current
        for model in self._depends:
            self.env[model].flush_model()
        self.invalidate_model()           # figures read earlier in this request (a payment approved since) are read again
        return super()._search(domain, *args, **kwargs)

    @property
    def _table_sql(self):
        return SQL("""(
            WITH sale AS (
                SELECT l.id, l.da_id, d.company_id, l.currency_id, l.customer_code_id AS code_id, l.customer_id,
                       COALESCE(l.sales_date, d.date) AS sales_date, COALESCE(l.due_date, l.sales_date, d.date) AS due_date,
                       COALESCE(l.pay_term_days, 0) AS pay_term_days, COALESCE(l.sale_amount, 0) AS amount,
                       COALESCE(NULLIF(l.coil_no, ''), d.name) AS line_ref,
                       SUM(COALESCE(l.sale_amount, 0)) OVER (PARTITION BY d.company_id, l.customer_code_id
                           ORDER BY COALESCE(l.due_date, l.sales_date, d.date), l.id) AS upto
                  FROM ei_da_line l JOIN ei_da d ON d.id = l.da_id
                  JOIN ei_legacy_code sc ON sc.id = l.customer_code_id
                 WHERE d.state IN ('approved', 'fulfilled', 'closed') AND l.customer_code_id IS NOT NULL AND COALESCE(l.sale_amount, 0) > 0
                   AND NOT COALESCE(sc.is_stock, FALSE)          -- a coil put into the company's own stock is owed by nobody
            ), paid AS (
                SELECT company_id, code_id,
                       SUM(CASE WHEN NOT is_opening THEN credit ELSE 0 END) - SUM(CASE WHEN NOT is_opening THEN debit ELSE 0 END)
                       - SUM(CASE WHEN is_opening THEN debit - credit ELSE 0 END) AS paid
                  FROM %(legs)s legs
                 WHERE state IN ('approved', 'reversed')          -- a reversed receipt still counts; its reversal (approved) cancels it
                 GROUP BY company_id, code_id
            )
            SELECT s.id, s.id AS line_id, s.da_id, s.company_id, s.currency_id, s.code_id, s.customer_id, s.sales_date, s.due_date,
                   s.pay_term_days, s.line_ref, s.amount,
                   LEAST(s.amount, GREATEST(0, COALESCE(p.paid, 0) - (s.upto - s.amount))) AS received,
                   s.amount - LEAST(s.amount, GREATEST(0, COALESCE(p.paid, 0) - (s.upto - s.amount))) AS outstanding,
                   LEAST(s.amount, GREATEST(0, COALESCE(p.paid, 0) - (s.upto - s.amount))) > 0
                       AND LEAST(s.amount, GREATEST(0, COALESCE(p.paid, 0) - (s.upto - s.amount))) < s.amount AS partly_paid
              FROM sale s LEFT JOIN paid p ON p.code_id = s.code_id AND p.company_id = s.company_id
        )""", legs=self.env['ei.daybook.leg']._table_sql)

    def _today(self):
        return fields.Date.context_today(self.with_context(tz=self.env.context.get('tz') or self.env.user.tz or 'Asia/Karachi'))

    @api.depends_context('tz')
    def _compute_status(self):
        today = self._today()
        for r in self:
            if r.outstanding <= 0.004:
                r.status, r.days_over = 'paid', 0
            elif not r.due_date or r.due_date > today:
                r.status, r.days_over = 'not_due', 0
            elif r.due_date == today:
                r.status, r.days_over = 'due_today', 0
            else:
                r.status, r.days_over = 'overdue', (today - r.due_date).days

    def _search_status(self, operator, value):
        if operator not in ('=', '!=', 'in', 'not in'):
            raise NotImplementedError(_("Unsupported search on the status."))
        values = [value] if isinstance(value, str) else list(value or [])
        today = fields.Date.to_string(self._today())
        parts = {'paid': [('outstanding', '<=', 0.004)],
                 'not_due': [('outstanding', '>', 0.004), ('due_date', '>', today)],
                 'due_today': [('outstanding', '>', 0.004), ('due_date', '=', today)],
                 'overdue': [('outstanding', '>', 0.004), ('due_date', '<', today)]}
        ids = set()
        for v in values:
            if v in parts:
                ids |= set(self.search(parts[v]).ids)
        return [('id', 'not in' if operator in ('!=', 'not in') else 'in', list(ids))]

    def action_open_da(self):
        self.ensure_one()
        return {'type': 'ir.actions.client', 'tag': 'ei_da_feeding', 'name': _("DA feeding desk"), 'context': {'da_id': self.da_id.id}}
