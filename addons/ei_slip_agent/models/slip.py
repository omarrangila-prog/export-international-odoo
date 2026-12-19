"""Payment slips: the client's AI agent (19 Dec 2026, answer 12). A customer's payment slip (a screenshot or a photo of a bank deposit
slip) arrives on the company's WhatsApp Business number, or a person uploads it. The agent:
  1. reads it: amount, date, bank, transaction reference, payer (with Claude, only when an administrator switched reading on and an API
     key is set; otherwise a person types the details beside the picture);
  2. proposes the customer code from the sender's WhatsApp number (a number written on the code, or the phone of the party linked to
     it) and the bank code from the receiving account number on the slip - only when exactly one code fits, never a guess;
  3. checks for duplicates: the same picture, the same bank reference on another slip or entry, the same amount, date and customer;
  4. prepares a DRAFT Online Feeding entry with the slip attached.
A person checks it and presses Yes: only then is the entry submitted, and the day book's own approval (maker-checker) still applies.
Nothing is posted by itself; an unclear slip goes to a person. What is sent to Anthropic when reading is on: the picture and the fixed
instruction below, nothing else.

Settings (Settings > Technical > System Parameters, administrator only):
  ei_slip_agent.read_enabled       true to let Claude read slips (off by default; Ask's language model must be on too)
  ei_slip_agent.wa_verify_token    the verify token typed in the Meta app's webhook setup
  ei_slip_agent.wa_app_secret      the Meta app secret (every WhatsApp call is checked against it; without it nothing is accepted)
  ei_slip_agent.wa_access_token    the WhatsApp Cloud API access token (to download the pictures)
  ei_slip_agent.wa_graph_version   the Graph API version of the Meta app (e.g. v21.0)
"""
import hashlib
import re
from datetime import date

from odoo import api, fields, models, _
from odoo.exceptions import UserError
from odoo.tools.binary import BinaryBytes

from odoo.addons.ei_legacy_master.models.parsing import upload_bytes


STATES = [('new', 'New'), ('read', 'Read: check it'), ('needs_person', 'A person must read it'), ('prepared', 'Entry prepared'),
          ('sent', 'Sent (Yes pressed)'), ('rejected', 'Not a payment / rejected')]
READ_PROMPT = (
    "This picture was sent to a steel trading company in Pakistan as proof that a customer paid money into the company's bank account. "
    "Read only what is printed or written on it. Never guess or work out a value that is not on it: leave a text empty and an amount 0 "
    "when it is not there or cannot be read for certain. amount: the amount paid in Pakistani rupees, as a number. date: the date of the "
    "payment as YYYY-MM-DD (empty if not shown). bank: the bank or app the money was sent from or deposited at. reference: the "
    "transaction ID / reference / TID / slip number exactly as printed. payer_name and payer_account: who sent it. receiver_name and "
    "receiver_account: who received it (account number or IBAN exactly as printed, masked digits as printed). is_payment: true only if "
    "this is a payment slip, transfer receipt or deposit slip. legible: false if any of amount, date or reference is hard to read. "
    "doubts: anything unclear, in one short sentence, or empty."
)
READ_SCHEMA = {
    'type': 'object',
    'properties': {
        'is_payment': {'type': 'boolean'}, 'legible': {'type': 'boolean'}, 'amount': {'type': 'number'}, 'date': {'type': 'string'},
        'bank': {'type': 'string'}, 'reference': {'type': 'string'}, 'payer_name': {'type': 'string'}, 'payer_account': {'type': 'string'},
        'receiver_name': {'type': 'string'}, 'receiver_account': {'type': 'string'}, 'doubts': {'type': 'string'},
    },
    'required': ['is_payment', 'legible', 'amount', 'date', 'bank', 'reference', 'payer_name', 'payer_account', 'receiver_name',
                 'receiver_account', 'doubts'],
    'additionalProperties': False,
}
IMAGE_TYPES = {b'\xff\xd8\xff': 'image/jpeg', b'\x89PNG': 'image/png', b'RIFF': 'image/webp', b'GIF8': 'image/gif'}


def phone_key(phone):
    """The last 10 digits of a phone number: 0300-1234567, +92 300 1234567 and 923001234567 are the same number."""
    digits = re.sub(r'\D', '', phone or '')
    return digits[-10:] if len(digits) >= 10 else ''


def media_type(data):
    for magic, kind in IMAGE_TYPES.items():
        if data[:len(magic)] == magic:
            return kind
    return ''


class EiLegacyCode(models.Model):
    _inherit = 'ei.legacy.code'

    wa_phones = fields.Char('WhatsApp numbers', help="Numbers this customer sends payment slips from, separated by commas. The slip agent "
                                                     "proposes this code for a slip from one of them. A number is added here when a person "
                                                     "confirms a slip from it for this code.")


class EiPaymentSlip(models.Model):
    _name = 'ei.payment.slip'
    _description = 'Payment slip (WhatsApp or uploaded), read and prepared as an Online Feeding entry'
    _inherit = ['mail.thread']
    _order = 'id desc'

    name = fields.Char('Slip', readonly=True, copy=False, default='New')
    company_id = fields.Many2one('res.company', required=True, default=lambda s: s.env.company, readonly=True, index=True)
    currency_id = fields.Many2one('res.currency', default=lambda s: s.env.ref('base.PKR'), readonly=True)
    state = fields.Selection(STATES, default='new', required=True, readonly=True, tracking=True, index=True)
    source = fields.Selection([('whatsapp', 'WhatsApp'), ('upload', 'Uploaded')], default='upload', required=True, readonly=True)
    image = fields.Binary('Slip picture', attachment=True)
    image_sha256 = fields.Char(readonly=True, index=True, copy=False)
    sender_phone = fields.Char('Sent from (WhatsApp number)')
    sender_name = fields.Char('WhatsApp name', readonly=True)
    message_text = fields.Text('Message with the slip', readonly=True)
    wa_message_id = fields.Char(readonly=True, copy=False, index=True)
    received_at = fields.Datetime(default=fields.Datetime.now, readonly=True)
    # what is on the slip
    read_by = fields.Selection([('model', 'Claude (language model)'), ('person', 'A person')], readonly=True)
    amount = fields.Monetary(currency_field='currency_id', tracking=True)
    slip_date = fields.Date('Date on the slip', tracking=True)
    bank_name = fields.Char('Bank / app')
    reference = fields.Char('Transaction reference', tracking=True)
    payer_name = fields.Char('Paid by')
    payer_account = fields.Char('From account')
    receiver_account = fields.Char('To account')
    read_note = fields.Char('Doubts when reading', readonly=True)
    # the entry it becomes
    credit_code_id = fields.Many2one('ei.legacy.code', 'Customer code (credit)', tracking=True,
                                     domain="[('company_id', '=', company_id), ('source_sheet_key', '=', 'CUSTOMER')]")
    debit_code_id = fields.Many2one('ei.legacy.code', 'Bank code (debit)', tracking=True,
                                    domain="[('company_id', '=', company_id), ('source_sheet_key', '=', 'BANK')]")
    match_note = fields.Char('How the codes were found', readonly=True)
    duplicate_note = fields.Char('Possible duplicate', compute='_compute_duplicate_note')
    entry_id = fields.Many2one('ei.daybook.entry', 'Online Feeding entry', readonly=True, copy=False)
    entry_state = fields.Selection(related='entry_id.state', string='Entry status')
    reject_reason = fields.Char(readonly=True)

    _wa_uniq = models.Constraint('unique(wa_message_id)', 'This WhatsApp message is already here.')

    @api.model_create_multi
    def create(self, vals_list):
        for v in vals_list:
            if v.get('name', 'New') == 'New':
                v['name'] = self.env['ir.sequence'].sudo().next_by_code('ei.payment.slip') or 'New'
        recs = super().create(vals_list)
        recs._stamp_image()
        return recs

    def write(self, vals):
        res = super().write(vals)
        if 'image' in vals:
            self._stamp_image()
        return res

    def _stamp_image(self):
        for s in self:
            sha = hashlib.sha256(upload_bytes(s.image)).hexdigest() if s.image else False
            if s.image_sha256 != sha:
                super(EiPaymentSlip, s).write({'image_sha256': sha})

    # ------------------------------------------------------------------ duplicates
    def _duplicates(self):
        """[text] every earlier slip or entry this one may repeat."""
        self.ensure_one()
        out = []
        Slip, Entry = self.sudo(), self.env['ei.daybook.entry'].sudo()
        live_slip = [('id', '!=', self.id), ('company_id', '=', self.company_id.id), ('state', '!=', 'rejected')]
        if self.image_sha256:
            out += [_("the same picture is %s", s.name) for s in Slip.search(live_slip + [('image_sha256', '=', self.image_sha256)], limit=3)]
        ref = (self.reference or '').strip()
        if ref:
            out += [_("reference %(r)s is on %(s)s", r=ref, s=s.name) for s in Slip.search(live_slip + [('reference', '=ilike', ref)], limit=3)]
        live = [('company_id', '=', self.company_id.id), ('state', 'not in', ('rejected', 'reversed')), ('reversal_of_id', '=', False)]
        if self.entry_id:
            live.append(('id', '!=', self.entry_id.id))
        if ref:
            out += [_("reference %(r)s is on entry %(e)s", r=ref, e=e.name) for e in Entry.search(live + [('proof_ref', '=ilike', ref)], limit=3)]
        if self.amount and self.slip_date and self.credit_code_id:
            for e in Entry.search(live + [('amount', '=', self.amount), ('date', '=', self.slip_date),
                                          ('credit_code_id', '=', self.credit_code_id.id)], limit=3):
                out.append(_("entry %(e)s has the same date, amount and customer", e=e.name))
        return out

    @api.depends('image_sha256', 'reference', 'amount', 'slip_date', 'credit_code_id', 'entry_id')
    def _compute_duplicate_note(self):
        for s in self:
            s.duplicate_note = '; '.join(s._duplicates()) if s.id else False

    # ------------------------------------------------------------------ reading
    def _reading_on(self):
        """Claude reads slips only when this switch is on AND the language model set up for Ask is on (key, SDK, switch)."""
        return self.env['ir.config_parameter'].sudo().get_bool('ei_slip_agent.read_enabled', False) and \
            self.env['ei.assistant'].sudo()._llm_available()

    def action_read(self):
        """Read the slip with Claude (the document reader approved for supplier invoices) when reading is on; otherwise, or when
        anything is unclear, it waits for a person. The codes are then proposed from the sender's number and the receiving account."""
        on = self._reading_on()
        todo = self.filtered(lambda x: x.state in ('new', 'needs_person', 'read'))
        for s in todo:
            if not s.image:
                s._to_person(_("No picture."))
                continue
            data = upload_bytes(s.image)
            kind = media_type(data)
            if not on:
                s._to_person(_("Reading by the language model is off: type the details from the picture."))
                continue
            if not kind:
                s._to_person(_("The file is not a picture the language model can read (JPEG, PNG, WEBP or GIF)."))
                continue
            try:
                got = self.env['ei.assistant'].sudo()._docread(s.name, kind, data, READ_SCHEMA, READ_PROMPT)
            except UserError as e:
                s._to_person(str(e.args[0]))
                continue
            s._apply_reading(got)
        todo._match_codes()
        return True

    def _apply_reading(self, got):
        try:
            day = date.fromisoformat((got.get('date') or '').strip()) if got.get('date') else False
        except ValueError:
            day = False
        amount = float(got.get('amount') or 0)
        doubts = (got.get('doubts') or '').strip()
        vals = {'read_by': 'model', 'amount': amount if amount > 0 else 0, 'slip_date': day,
                'bank_name': (got.get('bank') or '').strip() or False, 'reference': (got.get('reference') or '').strip() or False,
                'payer_name': (got.get('payer_name') or '').strip() or False,
                'payer_account': (got.get('payer_account') or '').strip() or False,
                'receiver_account': (got.get('receiver_account') or '').strip() or False, 'read_note': doubts or False}
        clear = got.get('is_payment') and got.get('legible') and amount > 0 and day and vals['reference'] and not doubts
        if not got.get('is_payment'):
            vals.update(state='needs_person', read_note=doubts or _("This does not look like a payment slip."))
        else:
            vals['state'] = 'read' if clear else 'needs_person'
            if not clear and not doubts:
                vals['read_note'] = _("The amount, the date or the reference could not be read for certain.")
        self.write(vals)

    def _to_person(self, why):
        self.write({'state': 'needs_person', 'read_note': why})

    # ------------------------------------------------------------------ the codes
    def _match_codes(self):
        """Customer code from the sender's number, bank code from the receiving account: only when exactly one code fits."""
        Code = self.env['ei.legacy.code'].sudo()
        for s in self:
            notes, vals = [], {}
            key = phone_key(s.sender_phone)
            if key and not s.credit_code_id:
                customers = Code.search([('company_id', '=', s.company_id.id), ('source_sheet_key', '=', 'CUSTOMER')])
                on_code = customers.filtered(lambda c: key in {phone_key(p) for p in (c.wa_phones or '').split(',')})
                partners = self.env['res.partner'].sudo().search([('phone', '!=', False)]).filtered(lambda p: phone_key(p.phone) == key)
                linked = customers.filtered(lambda c: c.linked_model == 'res.partner' and c.linked_res_id in partners.ids)
                found = on_code | linked
                if len(found) == 1:
                    vals['credit_code_id'] = found.id
                    notes.append(_("customer %(c)s: the sender's number is on it", c=found.legacy_code))
                elif found:
                    notes.append(_("the sender's number is on %s codes (%s): choose one", len(found), ', '.join(found.mapped('legacy_code'))))
                else:
                    notes.append(_("the sender's number is on no customer code: choose the code"))
            digits = re.sub(r'\D', '', s.receiver_account or '')
            if len(digits) >= 4 and not s.debit_code_id:
                tail = digits[-4:]
                banks = Code.search([('company_id', '=', s.company_id.id), ('source_sheet_key', '=', 'BANK')]).filtered(
                    lambda c: tail in re.sub(r'\D', '', '%s %s' % (c.original_name or '', c.nickname or '')))
                if len(banks) == 1:
                    vals['debit_code_id'] = banks.id
                    notes.append(_("bank %(c)s: account ending %(t)s is in its name", c=banks.legacy_code, t=tail))
                elif banks:
                    notes.append(_("account ending %s fits %s bank codes: choose one", tail, len(banks)))
                else:
                    notes.append(_("account ending %s is in no bank code's name: choose the bank code", tail))
            elif not s.debit_code_id:
                notes.append(_("no receiving account on the slip: choose the bank code"))
            vals['match_note'] = '; '.join(notes) or False
            s.write(vals)

    # ------------------------------------------------------------------ the entry
    def action_prepare(self):
        """A draft Online Feeding entry from the slip, with the picture attached. Nothing is submitted here."""
        for s in self:
            if s.state in ('sent', 'rejected'):
                raise UserError(_("%s is already done.", s.name))
            missing = [label for label, ok in ((_("amount"), s.amount > 0), (_("date on the slip"), s.slip_date),
                                               (_("customer code"), s.credit_code_id), (_("bank code"), s.debit_code_id)) if not ok]
            if missing:
                raise UserError(_("%(s)s: fill in %(m)s first.", s=s.name, m=', '.join(missing)))
            if not s.read_by:
                s.read_by = 'person'
            vals = {'date': s.slip_date, 'amount': s.amount, 'credit_code_id': s.credit_code_id.id, 'debit_code_id': s.debit_code_id.id,
                    'credit_narration': ' '.join(filter(None, [s.payer_name, s.bank_name])) or _("Payment slip %s", s.name),
                    'proof_ref': s.reference or ''}
            desk = self.env['ei.daybook.desk']
            row = desk.desk_save('online', s.entry_id.id if s.entry_id and s.entry_id.state == 'draft' else False, vals, False)['entry']
            entry = self.env['ei.daybook.entry'].browse(row['id'])
            if s.image and not self.env['ir.attachment'].sudo().search_count([('res_model', '=', entry._name), ('res_id', '=', entry.id)]):
                data = upload_bytes(s.image)
                ext = {'image/png': 'png', 'image/webp': 'webp', 'image/gif': 'gif'}.get(media_type(data), 'jpg')
                self.env['ir.attachment'].create({'name': '%s.%s' % (s.name.replace('/', '-'), ext), 'raw': BinaryBytes(data),
                                                  'res_model': entry._name, 'res_id': entry.id})
            entry.message_post(body=_("Prepared from payment slip %(s)s (%(src)s, read by %(by)s).", s=s.name,
                                      src=dict(s._fields['source'].selection)[s.source], by=dict(s._fields['read_by'].selection)[s.read_by]))
            s.write({'entry_id': entry.id, 'state': 'prepared'})
        return True

    def action_yes(self):
        """The person checked the prepared entry: it is submitted (the day book's approval still applies). The sender's number is
        written on the customer code, so the next slip from it finds the code by itself."""
        for s in self:
            if s.state != 'prepared' or not s.entry_id:
                raise UserError(_("Prepare the entry first and check it."))
            if s.entry_id.state == 'draft':
                s.entry_id.action_submit()
            key = phone_key(s.sender_phone)
            code = s.credit_code_id.sudo()
            if key and key not in {phone_key(p) for p in (code.wa_phones or '').split(',')}:
                code.with_context(ei_system_write=True).write({'wa_phones': ', '.join(filter(None, [code.wa_phones, s.sender_phone.strip()]))})
            s.write({'state': 'sent'})
            s.message_post(body=_("Yes pressed by %(u)s: entry %(e)s submitted.", u=self.env.user.name, e=s.entry_id.name))
        return True

    def action_reject(self):
        for s in self:
            if s.state == 'sent':
                raise UserError(_("%s was already sent; correct its entry in Online Feeding.", s.name))
            if s.entry_id and s.entry_id.state == 'draft':
                s.entry_id.sudo().unlink()
            s.write({'state': 'rejected', 'reject_reason': _("Rejected by %s", self.env.user.name)})
        return True

    @api.model
    def _cron_read_new(self):
        self.search([('state', '=', 'new')], limit=50).action_read()

    # ------------------------------------------------------------------ WhatsApp
    @api.model
    def _from_whatsapp(self, payload, fetch):
        """Slips from a WhatsApp Cloud API webhook payload (already checked against the app secret). fetch(media_id) -> bytes.
        Pictures (and picture documents) become new slips; any other message is ignored. Returns the slips created."""
        made = self.browse()
        for entry in payload.get('entry') or []:
            for change in entry.get('changes') or []:
                value = change.get('value') or {}
                names = {c.get('wa_id'): (c.get('profile') or {}).get('name') for c in value.get('contacts') or []}
                for m in value.get('messages') or []:
                    media = m.get('image') or (m.get('document') if (m.get('document') or {}).get('mime_type', '').startswith('image/') else None)
                    if not media or not media.get('id') or self.sudo().search_count([('wa_message_id', '=', m.get('id'))]):
                        continue
                    data = fetch(media['id'])
                    if not data:
                        continue
                    made |= self.sudo().create({
                        'source': 'whatsapp', 'image': BinaryBytes(data), 'sender_phone': m.get('from') or '',
                        'sender_name': names.get(m.get('from')) or False, 'message_text': media.get('caption') or False,
                        'wa_message_id': m.get('id')})
        return made
