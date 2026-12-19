"""17 Dec 2026: stock codes (reports 8-9). The client's stock codes, listed in the private package, are ticked as stock codes.
19 Dec 2026: the Recovery of Transport code of the private package is set (a code already set stays)."""
import logging

from odoo import SUPERUSER_ID, api

_log = logging.getLogger(__name__)


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    codes = env['ei.legacy.code']._mark_stock_codes()
    _log.info("ei_da_feeding: %s code(s) ticked as stock codes", len(codes))
    env['ei.legacy.code']._transport_settings()
