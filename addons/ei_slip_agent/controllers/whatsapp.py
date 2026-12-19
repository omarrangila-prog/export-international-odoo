"""WhatsApp Cloud API webhook for payment slips. Inert until an administrator sets the verify token, the app secret and the access
token (see models/slip.py). Every POST is checked against the app secret (X-Hub-Signature-256); a call that fails the check, or any
call while the secret is not set, is refused and stores nothing. Reading the slip happens later (cron), never here."""
import hashlib
import hmac
import json
import logging

import requests

from odoo import http
from odoo.http import request

_logger = logging.getLogger(__name__)
GRAPH = 'https://graph.facebook.com'


def signature_ok(secret, body, header):
    if not secret or not header or not header.startswith('sha256='):
        return False
    want = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(want, header[7:])


class EiSlipWhatsApp(http.Controller):

    def _param(self, key):
        return request.env['ir.config_parameter'].sudo().get_str(key) or ''

    @http.route('/ei/slip/whatsapp', type='http', auth='none', methods=['GET'], csrf=False)
    def verify(self, **kw):
        token = self._param('ei_slip_agent.wa_verify_token')
        if token and kw.get('hub.mode') == 'subscribe' and hmac.compare_digest(kw.get('hub.verify_token') or '', token):
            return request.make_response(kw.get('hub.challenge') or '', headers=[('Content-Type', 'text/plain')])
        return request.make_response('forbidden', status=403)

    @http.route('/ei/slip/whatsapp', type='http', auth='none', methods=['POST'], csrf=False)
    def receive(self, **kw):
        body = request.httprequest.get_data()
        if not signature_ok(self._param('ei_slip_agent.wa_app_secret'), body, request.httprequest.headers.get('X-Hub-Signature-256')):
            return request.make_response('forbidden', status=403)
        try:
            payload = json.loads(body or b'{}')
        except ValueError:
            return request.make_response('bad request', status=400)
        token = self._param('ei_slip_agent.wa_access_token')
        version = self._param('ei_slip_agent.wa_graph_version') or 'v21.0'

        def fetch(media_id):
            if not token:
                return b''
            try:
                head = {'Authorization': 'Bearer %s' % token}
                meta = requests.get('%s/%s/%s' % (GRAPH, version, media_id), headers=head, timeout=20)
                meta.raise_for_status()
                url = meta.json().get('url')
                if not url:
                    return b''
                got = requests.get(url, headers=head, timeout=30)
                got.raise_for_status()
                return got.content if len(got.content) <= 10 * 1024 * 1024 else b''
            except requests.RequestException as e:
                _logger.warning("ei_slip_agent: WhatsApp picture %s not downloaded: %s", media_id, type(e).__name__)
                return b''

        made = request.env['ei.payment.slip'].sudo()._from_whatsapp(payload, fetch)
        if made:
            _logger.info("ei_slip_agent: %s slip(s) received on WhatsApp", len(made))
        return request.make_response('ok')
