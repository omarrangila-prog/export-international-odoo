from . import models


def post_init_hook(env):
    env['ei.legacy.code']._mark_stock_codes()
    env['ei.legacy.code']._transport_settings()
