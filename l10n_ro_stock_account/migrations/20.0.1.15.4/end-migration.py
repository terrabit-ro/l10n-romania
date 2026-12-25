import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)


# Modules of 18.0 merged into l10n_ro_stock_account, without code since 19.0
MODULES_TO_REMOVE = [
    "l10n_ro_stock_account_notice",
]


def migrate(cr, version):
    """Uninstall the modules left as installed by the 19.0.0.1.0 script.

    That script set the state of the modules to remove to ``installed`` even when
    they were not installed (never installed, or already uninstalled by another
    script) and then left them like that, so Odoo logged "Some modules are not
    loaded" at every start. It is fixed since 19.0.1.18.2, but a database can come
    to 20.0 from an earlier 19.0 version, or be on 20.0 already. A real uninstall
    is run for them, which also removes any record they may still own.
    """
    env = api.Environment(cr, SUPERUSER_ID, {})
    modules = env["ir.module.module"].search(
        [
            ("name", "in", MODULES_TO_REMOVE),
            ("state", "in", ("installed", "to upgrade")),
        ]
    )
    if not modules:
        return
    _logger.info("Uninstalling modules: %s", modules.mapped("name"))
    modules.button_uninstall()
