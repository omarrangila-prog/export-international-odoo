"""19 Dec 2026: the client's UPDATED CODE LIST. The deploy package carries the new list; it is loaded once as a new audited batch
(new codes start "not verified", as every imported code). A name the client changed in the list is applied to the code."""
from odoo import SUPERUSER_ID, api

from odoo.addons.ei_legacy_master.hooks import apply_renames, autoload_client_codes


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    batch = autoload_client_codes(env)
    if batch and batch.state == 'imported':
        apply_renames(env, batch)
