"""The payment slip agent (client, 19 Dec 2026), on synthetic codes and a stand-in language model (no network, no cost):
read -> codes proposed only when exactly one fits -> duplicates flagged -> draft entry with the picture -> a person presses Yes."""
import hashlib
import hmac
import json

from odoo import Command
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged
from odoo.tools.binary import BinaryBytes

from odoo.addons.ei_slip_agent.controllers.whatsapp import signature_ok
from odoo.addons.ei_slip_agent.models.slip import phone_key

PNG = b'\x89PNG\r\n\x1a\n' + b'synthetic slip picture'


@tagged('post_install', '-at_install', 'ei')
class TestSlip(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env
        env['ei.approval.policy'].sudo().set_all(False)
        cls.maker = env['res.users'].with_context(no_reset_password=True).create({
            'name': 'slip_maker', 'login': 'slip_maker',
            'group_ids': [Command.set([env.ref(g).id for g in ('ei_bank_operations.group_ei_bank_officer', 'ei_legacy_master.group_ei_user')])]})
        batch = env['ei.import.batch'].sudo().create({'name': 'synthetic slips'})
        code = lambda c, sheet, name, **kw: env['ei.legacy.code'].sudo().create(dict({
            'legacy_code': c, 'source_sheet': sheet, 'source_sheet_key': sheet, 'source_row': 3, 'original_name': name, 'batch_id': batch.id,
            'verification_status': 'approved'}, **kw))
        cls.c_a = code('91.10', 'CUSTOMER', 'SYN ALPHA TRADERS', wa_phones='0300-1112223')
        cls.c_b = code('91.11', 'CUSTOMER', 'SYN BETA STEEL')
        cls.bank = code('92.01', 'BANK', 'SYN MEEZAN 0102-4455')
        cls.bank2 = code('92.02', 'BANK', 'SYN HBL 7788')
        cls.Slip = env['ei.payment.slip'].with_user(cls.maker)

    def model_says(self, **got):
        """Reading on, with a stand-in client that answers `got` (the strict JSON the real model returns)."""
        full = dict({'is_payment': True, 'legible': True, 'amount': 250000, 'date': '2026-12-18', 'bank': 'SYN BANK APP',
                     'reference': 'SYN-TID-001', 'payer_name': 'SYN ALPHA', 'payer_account': '', 'receiver_name': 'SYN EXPORT',
                     'receiver_account': 'PK00 SYN 0000 0102 4455', 'doubts': ''}, **got)
        calls = []

        def docread(model, name, mime, data, schema, task):
            calls.append({'mime': mime, 'schema': schema, 'task': task, 'data': data})
            return dict(full)

        self.env['ir.config_parameter'].sudo().set_bool('ei_slip_agent.read_enabled', True)
        A = type(self.env['ei.assistant'])
        self.patch(A, '_llm_available', lambda s: True)
        self.patch(A, '_docread', docread)
        return calls

    def slip(self, phone='+92 300 1112223', data=PNG):
        return self.Slip.create({'image': BinaryBytes(data), 'sender_phone': phone})

    def test_01_read_match_prepare_yes(self):
        calls = self.model_says()
        s = self.slip()
        s.action_read()
        self.assertEqual((calls[0]['mime'], calls[0]['data'], calls[0]['schema']['required'][:2]), ('image/png', PNG, ['is_payment', 'legible']))
        self.assertEqual((s.state, s.read_by, s.amount, str(s.slip_date), s.reference), ('read', 'model', 250000, '2026-12-18', 'SYN-TID-001'))
        self.assertEqual((s.credit_code_id, s.debit_code_id), (self.c_a, self.bank), s.match_note)
        self.assertFalse(s.entry_id, "reading never makes an entry")
        s.action_prepare()
        e = s.entry_id
        self.assertEqual((e.state, e.kind, e.amount, e.credit_code_id, e.debit_code_id, e.proof_ref), ('draft', 'online', 250000, self.c_a, self.bank, 'SYN-TID-001'))
        self.assertEqual(e.attachment_count, 1)
        s.action_yes()
        self.assertEqual(s.state, 'sent')
        self.assertIn(e.state, ('submitted', 'approved'))

    def test_02_unclear_or_off_goes_to_a_person(self):
        self.model_says(legible=False, doubts='the amount is smudged')
        s = self.slip()
        s.action_read()
        self.assertEqual((s.state, s.read_note), ('needs_person', 'the amount is smudged'))
        self.model_says(is_payment=False)
        s2 = self.slip(data=PNG + b'2')
        s2.action_read()
        self.assertEqual(s2.state, 'needs_person')
        # reading switched off (the default): a person types what is on the picture; the customer still comes from the number
        self.env['ir.config_parameter'].sudo().set_bool('ei_slip_agent.read_enabled', False)
        s3 = self.env['ei.payment.slip'].with_user(self.maker).create({'image': BinaryBytes(PNG + b'3'), 'sender_phone': '923001112223'})
        s3.action_read()
        self.assertEqual(s3.state, 'needs_person')
        self.assertIn('off', s3.read_note)
        self.assertEqual(s3.credit_code_id, self.c_a)
        with self.assertRaisesRegex(UserError, 'amount'):
            s3.action_prepare()
        s3.write({'amount': 1800, 'slip_date': '2026-12-18', 'debit_code_id': self.bank2.id, 'reference': 'SYN-SLIP-9'})
        s3.action_prepare()
        self.assertEqual((s3.read_by, s3.entry_id.amount), ('person', 1800))

    def test_03_no_guess_when_several_or_none_fit(self):
        self.c_b.sudo().write({'wa_phones': '03001112223'})
        self.model_says(receiver_account='')
        s = self.slip()
        s.action_read()
        self.assertFalse(s.credit_code_id)
        self.assertIn('2 codes', s.match_note)
        self.assertFalse(s.debit_code_id)
        self.model_says()
        s2 = self.slip(phone='03009990000', data=PNG + b'x')
        s2.action_read()
        self.assertFalse(s2.credit_code_id)
        self.assertIn('no customer code', s2.match_note)
        # the person chooses; Yes writes the number on the code, so the next slip from it finds the code
        s2.write({'credit_code_id': self.c_b.id})
        s2.action_prepare()
        s2.action_yes()
        self.assertIn('03009990000', self.c_b.wa_phones)
        self.assertEqual(phone_key('+92 300 9990000'), phone_key(self.c_b.wa_phones.split(',')[-1]))

    def test_04_duplicates(self):
        self.model_says()
        s = self.slip()
        s.action_read()
        s.action_prepare()
        s.action_yes()
        again = self.slip()                                  # the same picture sent twice
        again.action_read()
        self.assertIn(s.name, again.duplicate_note)
        self.assertIn('SYN-TID-001', again.duplicate_note)
        with self.assertRaisesRegex(UserError, 'cannot be fed twice'):
            again.action_prepare()
        again.action_reject()
        self.assertEqual(again.state, 'rejected')

    def test_05_reject_removes_the_draft(self):
        self.model_says()
        s = self.slip()
        s.action_read()
        s.action_prepare()
        e = s.entry_id
        s.action_reject()
        self.assertFalse(e.exists())
        with self.assertRaises(UserError):
            s.action_prepare()

    def test_06_whatsapp_payload_and_signature(self):
        payload = {'entry': [{'changes': [{'value': {
            'contacts': [{'wa_id': '923001112223', 'profile': {'name': 'SYN Alpha'}}],
            'messages': [
                {'id': 'wamid.SYN1', 'from': '923001112223', 'type': 'image', 'image': {'id': 'm1', 'caption': 'payment today'}},
                {'id': 'wamid.SYN2', 'from': '923001112223', 'type': 'text', 'text': {'body': 'hello'}},
                {'id': 'wamid.SYN3', 'from': '923001112223', 'type': 'document', 'document': {'id': 'm3', 'mime_type': 'application/pdf'}},
            ]}}]}]}
        got = self.env['ei.payment.slip']._from_whatsapp(payload, lambda mid: PNG if mid == 'm1' else b'')
        self.assertEqual(len(got), 1)
        self.assertEqual((got.source, got.sender_phone, got.sender_name, got.message_text, got.state), ('whatsapp', '923001112223', 'SYN Alpha', 'payment today', 'new'))
        self.assertFalse(self.env['ei.payment.slip']._from_whatsapp(payload, lambda mid: PNG), "the same message is stored once")
        body = json.dumps(payload).encode()
        good = 'sha256=' + hmac.new(b'syn-secret', body, hashlib.sha256).hexdigest()
        self.assertTrue(signature_ok('syn-secret', body, good))
        self.assertFalse(signature_ok('syn-secret', body + b' ', good))
        self.assertFalse(signature_ok('', body, good), "no secret set: nothing is accepted")
        # the cron reads it (reading off here: it waits for a person, customer found from the number)
        self.env['ei.payment.slip']._cron_read_new()
        self.assertEqual((got.state, got.credit_code_id), ('needs_person', self.c_a))
