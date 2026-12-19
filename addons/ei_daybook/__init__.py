from . import models


def post_init_hook(env):
    """Maker-checker is the client's process (Nov 2026): online and cash book entries start with approval ON."""
    env['ir.config_parameter'].sudo().set_bool('ei_approval.daybook', True)
    _cash_settings(env)


def _cash_settings(env):
    """The cash in hand (SAFE) code of the client (client_data/cash_settings.json of the private package, {"cash_in_hand_code": "5.01"};
    confirmed by the client 19 Dec 2026). Set once; a value already set by hand is kept. This public source names none."""
    import json
    import os
    from odoo.modules.module import get_module_path
    base = get_module_path('export_international')
    path = base and os.path.join(base, 'client_data', 'cash_settings.json')
    if not path or not os.path.isfile(path):
        return
    code = (json.load(open(path)).get('cash_in_hand_code') or '').strip()
    P = env['ir.config_parameter'].sudo()
    if code and not P.get_str('ei_daybook.cash_in_hand_code'):
        P.set_str('ei_daybook.cash_in_hand_code', code)
