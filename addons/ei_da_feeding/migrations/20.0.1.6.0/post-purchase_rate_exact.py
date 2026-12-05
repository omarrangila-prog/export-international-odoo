"""4 Dec 2026: the purchase value of a coil is quantity x the formula's purchase rate before it is rounded to paisa (the client's
FoxPro order request). Existing coils get that rate from their own saved inputs; the rate itself does not change, only the value can
move by a paisa. A coil whose inputs no longer give an answer keeps its rounded rate."""
import logging

from odoo import SUPERUSER_ID, api

from odoo.addons.ei_da_feeding.models import feeding_engine as fe

_log = logging.getLogger(__name__)


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {'ei_system': True})
    lines = env['ei.da.line'].search([('feeding_method', '!=', False), ('purchase_rate_exact', '=', 0)])
    done = moved = 0
    for l in lines:
        try:
            r = l._feed(l.contract_line_id, l._feed_vals())
        except (fe.FeedingError, Exception):          # an old coil that no longer works out keeps its rounded rate
            continue
        if fe.money(r['purchase_rate']) != fe.money(l.purchase_rate or 0):
            continue                                  # rates changed by hand: not touched
        before = l.purchase_amount
        l.with_context(ei_system=True).write({'purchase_rate_exact': float(r['purchase_rate_exact'])})
        done += 1
        moved += before != l.purchase_amount
    _log.info("ei_da_feeding: full-precision purchase rate set on %s coil(s); purchase value changed by a paisa on %s", done, moved)
