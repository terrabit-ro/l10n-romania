import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)


# Modules of 18.0 merged into l10n_ro_stock_account, without code on 19.0
MODULES_TO_REMOVE = [
    "l10n_ro_stock_account_notice",
]


def _uninstall_modules(env):
    # Only the modules that are really installed are marked to remove. The state
    # of the other rows must stay as it is: a module that was never installed, or
    # that another script has already uninstalled, would otherwise be reported at
    # every start as installed but not loaded.
    modules = env["ir.module.module"].search(
        [
            ("name", "in", MODULES_TO_REMOVE),
            ("state", "in", ("installed", "to upgrade")),
        ]
    )
    if not modules:
        _logger.info("No module to uninstall among %s", MODULES_TO_REMOVE)
        return
    _logger.info("Uninstalling modules: %s", modules.mapped("name"))
    modules.button_uninstall()


def migrate(cr, version):
    env = api.Environment(cr, SUPERUSER_ID, {})
    _uninstall_modules(env)
