import logging

from odoo import SUPERUSER_ID, api

_logger = logging.getLogger(__name__)


def _get_transfer_account(env, company):
    # In 18.0, when the company had no stock transfer account, the moves through
    # a transit location fell back on the valuation account of that location.
    # Since 19.0 the transfer account is read only from the company. That account
    # is kept only when it is a 482 one: a stock, expense or intercompany account
    # must not become the transfer account of the whole company.
    transit_locations = (
        env["stock.location"]
        .with_company(company)
        .search(
            [("usage", "=", "transit"), ("company_id", "in", [company.id, False])],
            order="company_id, id",
        )
    )
    location_account = env["account.account"]
    for location in transit_locations:
        account = location.l10n_ro_property_stock_valuation_account_id
        if not account:
            continue
        if not (account.code or "").startswith("482"):
            _logger.warning(
                "l10n_ro_stock_account: account %s of the transit location %s is "
                "not used as stock transfer account of company %s, check the goods "
                "in transit",
                account.code,
                location.display_name,
                company.name,
            )
        elif not location_account:
            location_account = account
    if location_account:
        return location_account
    account = (
        env["account.chart.template"]
        .with_company(company)
        .ref("pcg_482", raise_if_not_found=False)
    )
    if not account:
        account = (
            env["account.account"]
            .with_company(company)
            .search(
                [
                    ("company_ids", "parent_of", company.id),
                    ("code", "=like", "482%"),
                ],
                limit=1,
            )
        )
    return account


def migrate(cr, version):
    """Set the stock transfer account (482) of the companies that have none.

    Port of the 19.0.1.14.0 script. A database can come to 20.0 from 18.0 or from
    an earlier 19.0 version, or be on 20.0 already. Without the account every
    move through a transit location fails with a missing debit account. An
    account already set is kept.
    """
    env = api.Environment(cr, SUPERUSER_ID, {})
    companies = env["res.company"].search(
        [
            ("l10n_ro_accounting", "=", True),
            ("l10n_ro_property_stock_transfer_account_id", "=", False),
        ]
    )
    for company in companies:
        account = _get_transfer_account(env, company)
        if not account:
            _logger.warning(
                "l10n_ro_stock_account: no stock transfer account (482) found "
                "for company %s, set it in the Romanian accounting settings",
                company.name,
            )
            continue
        company.l10n_ro_property_stock_transfer_account_id = account
        _logger.info(
            "l10n_ro_stock_account: stock transfer account %s set on company %s",
            account.with_company(company).code,
            company.name,
        )
