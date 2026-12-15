# Copyright (C) 2017 Forest and Biomass Romania
# Copyright (C) 2020 NextERP Romania
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

import codecs
import csv
import json
import os
from unittest.mock import Mock, patch

import requests

from odoo.tests.common import TransactionCase
from odoo.tools import mute_logger

from odoo.addons.l10n_ro_fiscal_validation.models.res_partner import ANAF_BULK_URL

MODULE = "odoo.addons.l10n_ro_fiscal_validation.models.res_partner"


class TestPartnerUpdateVatSubjectedBase(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.partner_model = cls.env["res.partner"]
        parts = cls.partner_model.search(
            [("country_id", "=", cls.env.ref("base.ro").id)]
        )
        parts.write({"country_id": False})
        data_dir = os.path.join(
            os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "examples/"
        )
        context = {
            "tracking_disable": True,
            "no_vat_validation": True,
        }

        f = open(os.path.join(data_dir, "res.partner.csv"), "rb")

        csvdata = csv.DictReader(codecs.iterdecode(f, "utf-8"))

        lines = [line for line in csvdata if any(line)]
        cls.env.user.company_id.write({"vat_check_vies": False})
        for line in lines:
            cls.partner_model.with_context(**context).create(
                {
                    "id": line["id"],
                    "name": line["name"],
                    "vat": line["vat"],
                    "is_company": line["is_company"],
                    "country_id": cls.env.ref("base.ro").id,
                }
            )


class TestUpdatePartner(TestPartnerUpdateVatSubjectedBase):
    def test_vat_subjected_cron(self):
        """Check methods vat from ANAF."""

        def post(url, **kwargs):
            response = Mock()
            response.status_code = 200
            response._content = b"ok"
            return response

        with mute_logger("odoo.addons.l10n_ro_fiscal_validation.models.res_partner"):
            with (
                patch.object(requests, "post", post),
                patch.object(requests.Session, "post", post),
            ):
                self.partner_model._update_l10n_ro_vat_subjected_all()

    def _anaf_response(self, status_code, body):
        response = Mock(status_code=status_code, text=json.dumps(body))
        response.json.return_value = body
        return response

    def _anaf_found(self, cui, name):
        return {
            "date_generale": {"cui": cui, "denumire": name},
            "inregistrare_scop_Tva": {"scpTVA": True},
            "adresa_domiciliu_fiscal": {
                "ddenumire_Strada": "Str. Coralilor",
                "dnumar_Strada": "22",
                "ddetalii_Adresa": "",
                "ddenumire_Localitate": "Sector 1 Mun. Bucureşti",
                "ddenumire_Judet": "MUNICIPIUL BUCUREŞTI",
                "dcod_JudetAuto": "B",
                "dcod_Postal": "13329",
            },
        }

    def _create_partner(self, vat):
        return self.partner_model.with_context(
            no_vat_validation=True, skip_ro_vat_change=True
        ).create(
            {
                "name": f"Old name {vat}",
                "vat": vat,
                "is_company": True,
                "country_id": self.env.ref("base.ro").id,
            }
        )

    def _sync(self, partners, responses):
        with (
            patch.object(requests, "post", side_effect=responses) as post,
            patch(f"{MODULE}.time.sleep") as sleep,
        ):
            partners.update_l10n_ro_vat_subjected()
        return post, sleep

    def test_sync_v9_with_not_found(self):
        """The CUIs ANAF does not know are plain numbers in ``notFound``."""
        partner = self._create_partner("1590082")
        unknown = self._create_partner("99999992")
        body = {
            "found": [self._anaf_found(1590082, "OMV PETROM SA")],
            "notFound": [99999992],
        }
        with self.assertNoLogs(MODULE, "WARNING"):
            post, sleep = self._sync(
                partner | unknown, [self._anaf_response(200, body)]
            )
        self.assertEqual(post.call_args.args[0], ANAF_BULK_URL)
        self.assertIn("/api/PlatitorTvaRest/v9/tva", ANAF_BULK_URL)
        sleep.assert_not_called()
        self.assertEqual(partner.name, "OMV PETROM SA")
        self.assertTrue(partner.l10n_ro_vat_subjected)
        self.assertEqual(unknown.name, "Old name 99999992")

    def test_sync_none_found(self):
        """ANAF answers 404 when it knows none of the CUIs: not an error."""
        partner = self._create_partner("99999992")
        body = {"found": [], "notFound": [99999992]}
        with self.assertNoLogs(MODULE, "WARNING"):
            self._sync(partner, [self._anaf_response(404, body)])
        self.assertEqual(partner.name, "Old name 99999992")

    def test_sync_error_is_logged_and_next_chunk_processed(self):
        """A refused request is logged; the next one waits a second and goes on."""
        self.env["ir.config_parameter"].sudo().set_param(
            "l10n_ro_fiscal_validation.anaf_bulk_number", "1"
        )
        first = self._create_partner("1590082")
        second = self._create_partner("9010105")
        error = self._anaf_response(404, {})
        error.json.side_effect = ValueError("not JSON")
        body = {
            "found": [self._anaf_found(9010105, "ORANGE ROMANIA SA")],
            "notFound": [],
        }
        with self.assertLogs(MODULE, "WARNING") as logs:
            post, sleep = self._sync(
                first | second, [error, self._anaf_response(200, body)]
            )
        self.assertIn("404", logs.output[0])
        self.assertEqual(post.call_count, 2)
        sleep.assert_called_once_with(1)
        self.assertEqual(first.name, "Old name 1590082")
        self.assertEqual(second.name, "ORANGE ROMANIA SA")
