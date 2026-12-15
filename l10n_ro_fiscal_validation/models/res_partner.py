# Copyright (C) 2018 Forest and Biomass Romania
# Copyright (C) 2020 NextERP Romania
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

import logging
import time

import requests

from odoo import api, fields, models

_logger = logging.getLogger(__name__)

CEDILLATRANS = bytes.maketrans(
    "\u015f\u0163\u015e\u0162".encode(),
    "\u0219\u021b\u0218\u021a".encode(),
)

headers = {
    "User-Agent": "Mozilla/5.0 (compatible; MSIE 7.01; Windows NT 5.0)",
    "Content-Type": "application/json;",
}

# ANAF synchronous service. The asynchronous one (AsynchWebService v8) no longer
# answers; its two-step protocol is kept for a custom ``anaf_bulk_url``.
# https://static.anaf.ro/static/10/Anaf/Informatii_R/Servicii_web/doc_WS_V9.txt
ANAF_BULK_URL = "https://webservicesp.anaf.ro/api/PlatitorTvaRest/v9/tva"
ANAF_CORR = "https://webservicesp.anaf.ro/AsynchWebService/api/v8/ws/tva?id=%s"
# ANAF limits: 100 VAT numbers per request, one request per second
ANAF_BULK_NUMBER = 100


class ResPartner(models.Model):
    _inherit = "res.partner"

    @api.model
    def update_l10n_ro_vat_subjected(self):  # noqa C901
        if not self._context.get("test_data"):
            get_param = self.env["ir.config_parameter"].sudo().get_param
            anaf_url = get_param(
                "l10n_ro_fiscal_validation.anaf_bulk_url", ANAF_BULK_URL
            )
            anaf_api_key_header_tag = get_param(
                "l10n_ro_partner_create_by_vat.anaf_api_key_header_tag", "x-api-key"
            )
            anaf_api_key = get_param("l10n_ro_partner_create_by_vat.anaf_api_key", "")
            if anaf_api_key:
                headers.update({anaf_api_key_header_tag: anaf_api_key})
            anaf_corr = get_param("l10n_ro_fiscal_validation.anaf_corr", ANAF_CORR)
            if get_param("l10n_ro_partner_create_by_vat.anaf_authorization", False):
                headers["Authorization"] = "Bearer " + get_param(
                    "l10n_ro_partner_create_by_vat.anaf_authorization"
                )
            anaf_dict = []
            check_date = fields.Date.to_string(fields.Date.today())
            # Build list of vat numbers to be checked on ANAF
            for partner in self:
                anaf_dict.append(partner.l10n_ro_vat_number)
            chunk = []
            chunks = []
            # Process at most 100 vat numbers once
            max_no = int(
                get_param(
                    "l10n_ro_fiscal_validation.anaf_bulk_number", ANAF_BULK_NUMBER
                )
            )
            for position in range(0, len(anaf_dict), max_no):
                chunk = anaf_dict[position : position + max_no]
                chunks.append(chunk)
            for index, chunk in enumerate(chunks):
                if index:
                    time.sleep(1)
                anaf_ask = []
                for item in chunk:
                    if item:
                        anaf_ask.append({"cui": int(item), "data": check_date})
                try:
                    res = requests.post(
                        anaf_url, json=anaf_ask, headers=headers, timeout=30
                    )
                    result = {}
                    try:
                        result = res.json()
                    except Exception:
                        _logger.debug("ANAF sync: the response is not JSON")
                    # 404 with "notFound": ANAF knows none of the CUIs
                    if not result or (
                        res.status_code != 200 and "notFound" not in result
                    ):
                        _logger.warning(
                            "ANAF sync not working: status %s, response %s",
                            res.status_code,
                            res.text[:200],
                        )
                        continue

                    if result.get("correlationId"):
                        time.sleep(3)
                        resp = False
                        try:
                            resp = requests.get(
                                anaf_corr % result["correlationId"],
                                headers=headers,
                                timeout=30,
                            )
                        except Exception as e:
                            _logger.warning(f"ANAF sync not working: {e}")
                        if resp and resp.status_code == 200:
                            result = resp.json()

                    # "notFound" holds only the CUI numbers: nothing to update
                    for result_partner in result.get("found", []):
                        vat = result_partner.get("date_generale").get("cui")
                        if vat:
                            partners = self.search(
                                [
                                    ("l10n_ro_vat_number", "=", vat),
                                    ("is_company", "=", True),
                                ]
                            )
                            for partner in partners:
                                data = partner._Anaf_to_Odoo(result_partner)
                                partner.update(data)
                except Exception as e:
                    _logger.warning(f"ANAF sync not working: {e}")

    @api.model
    def update_l10n_ro_vat_subjected_all(self):
        if self._context.get("test_data"):
            domain = [
                ("is_company", "=", True),
                ("country_id", "=", self.env.ref("base.ro").id),
            ]
        else:
            domain = [
                ("l10n_ro_vat_number", "!=", False),
                ("l10n_ro_vat_number", "!=", ""),
                ("country_id", "=", self.env.ref("base.ro").id),
                ("is_company", "=", True),
            ]
        partners = self.search(domain)
        partners.update_l10n_ro_vat_subjected()

    @api.model
    def _update_l10n_ro_vat_subjected_all(self):
        self.update_l10n_ro_vat_subjected_all()
