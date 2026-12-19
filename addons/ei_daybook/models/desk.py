"""The short Online Feeding and Cash Book screen (client, 29 Nov 2026): the FoxPro form, field for field, and nothing else.

DATE, AMOUNT, CREDIT code (its name appears), credit narration, DEBIT code (its name appears), debit narration, CHQ #, SLIP #,
PARTICULAR DATE. Enter moves to the next box. Everything else of the full entry form (proof, bank statement line, a code that is
not in the list, "not a duplicate") stays on that form, reached with "Open full form" when it is needed. The same model, the same
checks and the same maker-checker: this screen only collects what is typed and calls the entry's own methods.
"""
from odoo import api, fields, models, _
from odoo.exceptions import UserError

FIELDS = ('date', 'amount', 'credit_code_id', 'credit_narration', 'debit_code_id', 'debit_narration', 'chq_no', 'slip_no',
          'particular_date', 'proof_ref', 'duplicate_ok_reason')


class EiDaybookDesk(models.AbstractModel):
    _name = 'ei.daybook.desk'
    _description = 'Online feeding / cash book: the short screen'

    def _code(self, c):
        return c and {'id': c.id, 'code': c.legacy_code, 'name': c.original_name, 'list': c.source_sheet_key or '',
                      'verified': c.verification_status == 'approved'} or None

    def _row(self, e):
        return {'id': e.id, 'name': e.name, 'kind': e.kind, 'state': e.state, 'state_label': dict(e._fields['state'].selection).get(e.state),
                'date': fields.Date.to_string(e.date), 'amount': e.amount, 'credit': self._code(e.credit_code_id), 'debit': self._code(e.debit_code_id),
                'credit_narration': e.credit_narration or '', 'debit_narration': e.debit_narration or '', 'chq_no': e.chq_no or '',
                'slip_no': e.slip_no or '', 'particular_date': e.particular_date and fields.Date.to_string(e.particular_date) or '',
                'proof_ref': e.proof_ref or '', 'warning': e.code_warning or '', 'maker': e.maker_id.name,
                'mine': e.maker_id == self.env.user, 'missing_code': e.missing_code or '',
                'is_reversal': bool(e.reversal_of_id), 'corrects': e.corrects_id.name or '', 'reversal': e.reversal_id.name or '',
                'reverse_reason': e.reverse_reason or ''}

    @api.model
    def desk_list(self, kind, day=False):
        E = self.env['ei.daybook.entry']
        dom = [('kind', '=', kind)] if kind != 'cash' else [('kind', 'in', ('cash', 'opening'))]
        if day:
            dom.append(('date', '=', day))
        rows = E.search(dom, order='date desc, id desc', limit=80)
        safe = E._safe_code() if kind == 'cash' else self.env['ei.legacy.code']
        return {'rows': [self._row(e) for e in rows], 'can_create': E.has_access('create'), 'safe': self._code(safe),
                'total': sum(rows.filtered(lambda e: e.state != 'rejected').mapped('amount'))}

    @api.model
    def desk_codes(self, term, side='', kind='online'):
        """Codes of the client's list by code, name or nickname. The bank side of an online entry offers BANK codes first."""
        Code = self.env['ei.legacy.code']
        term = (term or '').strip()
        if not term or not Code.has_access('read'):
            return []
        dom = [('verification_status', '!=', 'rejected'), '|', '|', ('legacy_code', '=like', term + '%'),
               ('original_name', 'ilike', term), ('nickname', 'ilike', term)]
        found = Code.search(dom, limit=40)
        bank_first = kind == 'online' and side == 'debit'
        found = found.sorted(lambda c: (c.legacy_code != term, bank_first and c.source_sheet_key != 'BANK',
                                        not c.legacy_code.startswith(term), c.legacy_code))
        return [self._code(c) for c in found[:25]]

    def _vals(self, kind, vals):
        out = {'kind': kind}
        for k in FIELDS:
            if k in vals:
                v = vals[k]
                if k in ('credit_code_id', 'debit_code_id'):
                    v = int(v) if v else False
                elif k == 'amount':
                    try:
                        v = float(str(v or '0').replace(',', ''))
                    except ValueError:
                        raise UserError(_("Amount: type a number, for example 1800 or 1,500,000."))
                elif k in ('date', 'particular_date'):
                    v = v or False
                else:
                    v = (v or '').strip() or False
                out[k] = v
        if 'date' in vals and not out.get('date'):            # a new entry without a date is today's; an edit keeps its date
            out['date'] = fields.Date.context_today(self)
        return out

    @api.model
    def desk_save(self, kind, entry_id, vals, submit=False):
        """Save (a draft), or Save & Submit. A draft never posts anything; the entry reaches the ledgers only once a different
        person approves it (or at once when approval is switched off for the day book)."""
        if kind not in ('online', 'cash'):
            raise UserError(_("Unknown kind of entry."))
        E = self.env['ei.daybook.entry']
        v = self._vals(kind, vals)
        if not v.get('amount') or v['amount'] <= 0:
            raise UserError(_("Amount: type the amount (more than zero)."))
        if entry_id:
            e = E.browse(int(entry_id)).exists()
            if not e:
                raise UserError(_("This entry no longer exists."))
            if e.state != 'draft':
                raise UserError(_("%s is not a draft any more. An approved entry is corrected with Reverse.", e.name))
            e.write(v)
        else:
            e = E.create(v)
        e._fill_safe()                                # single-entry cash book: the other side is the SAFE (client, 19 Dec 2026)
        if submit:
            e.action_submit()
        return {'entry': self._row(e), 'list': self.desk_list(kind)}

    @api.model
    def desk_submit(self, kind, entry_id):
        e = self.env['ei.daybook.entry'].browse(int(entry_id)).exists()
        if not e:
            raise UserError(_("This entry no longer exists."))
        e.action_submit()
        return {'entry': self._row(e), 'list': self.desk_list(kind)}

    @api.model
    def desk_withdraw(self, kind, entry_id):
        """A submitted entry that is wrong: the maker takes it back (it becomes a draft again), corrects it and submits again."""
        e = self.env['ei.daybook.entry'].browse(int(entry_id)).exists()
        if not e or e.state != 'submitted':
            raise UserError(_("Only an entry waiting for approval can be taken back."))
        e.action_withdraw()
        return {'entry': self._row(e), 'list': self.desk_list(kind)}

    @api.model
    def desk_correct(self, kind, entry_id, reason):
        """An approved entry that is wrong (date, amount, party, bank, cheque...): it is never edited. It is reversed (an equal entry
        with the sides swapped, which both ledgers show), and a new draft with the same details is opened to be corrected and approved
        again. Both entries and the reason stay; the new draft says which entry it corrects."""
        E = self.env['ei.daybook.entry']
        e = E.browse(int(entry_id)).exists()
        if not e or e.state != 'approved' or e.reversal_of_id:
            raise UserError(_("Only an approved entry can be corrected this way (a draft is simply edited; an entry waiting for "
                              "approval is first taken back)."))
        if not (reason or '').strip():
            raise UserError(_("Write what is wrong with %s; the reason stays with both entries.", e.name))
        e.action_reverse(reason)
        new = E.create({'kind': e.kind, 'date': e.date, 'amount': e.amount, 'credit_code_id': e.credit_code_id.id,
                        'credit_narration': e.credit_narration, 'debit_code_id': e.debit_code_id.id, 'debit_narration': e.debit_narration,
                        'chq_no': e.chq_no, 'slip_no': e.slip_no, 'particular_date': e.particular_date, 'proof_ref': e.proof_ref,
                        'corrects_id': e.id})
        new.message_post(body=_("Opened to correct %(n)s (reversed by %(r)s): %(w)s", n=e.name, r=e.reversal_id.name, w=reason.strip()))
        return {'entry': self._row(new), 'list': self.desk_list(kind)}

    @api.model
    def desk_delete(self, kind, entry_id):
        e = self.env['ei.daybook.entry'].browse(int(entry_id)).exists()
        if e:
            e.unlink()
        return self.desk_list(kind)
