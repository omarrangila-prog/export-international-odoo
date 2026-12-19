"""19 Dec 2026: single-entry cash book. The client's cash in hand (SAFE) code, listed in the private package, is set once."""
from odoo import SUPERUSER_ID, api

from odoo.addons.ei_daybook import _cash_settings


def migrate(cr, version):
    import logging
    _cash_settings(api.Environment(cr, SUPERUSER_ID, {}), )
    logging.getLogger(__name__).info("ei_daybook: cash in hand code set from the private package (if listed)")
