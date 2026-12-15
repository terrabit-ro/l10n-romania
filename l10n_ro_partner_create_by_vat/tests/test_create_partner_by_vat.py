# Copyright (C) 2015 Forest and Biomass Romania
# Copyright (C) 2020 NextERP Romania
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).


from unittest.mock import Mock, patch

import requests

from odoo.tests import Form, tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon

from .anaf_data import ANAF_TEST_DATA


@tagged("post_install", "-at_install")
class TestCreatePartnerBase(AccountTestInvoicingCommon):
    @classmethod
    @AccountTestInvoicingCommon.setup_country("ro")
    def setUpClass(cls):
        cls._super_send = requests.Session.send
        super().setUpClass()
        cls.env.company.l10n_ro_accounting = True
        cls.mainpartner = cls.env["res.partner"].create({"name": "Test partner"})
        cls.anaf_data = ANAF_TEST_DATA
        cls.mainpartner = cls.mainpartner.with_context(anaf_data=cls.anaf_data)

    @staticmethod
    def _check_vies_validity_iap(record):
        return "valid" if record.vat == "BE0477472701" else "unassigned"

    @classmethod
    def _request_handler(cls, s, r, /, **kw):
        """Don't block external requests."""
        return cls._super_send(s, r, **kw)


@tagged("post_install", "-at_install")
class TestCreatePartner(TestCreatePartnerBase):
    def test_vat_anaf(self):
        """Check methods vat from ANAF."""
        # Test retrieve information from ANAF
        cod = "30834857"
        with patch(
            "odoo.addons.l10n_ro_partner_create_by_vat.models.res_partner.ResPartner._get_Anaf",  # NOQA
            new=Mock(return_value=("", ANAF_TEST_DATA.get(cod, {}))),
        ):
            error, result = self.mainpartner._get_Anaf(cod)
            if not error and result:
                res = self.mainpartner._Anaf_to_Odoo(result)
                self.assertEqual(res["name"], "FOREST AND BIOMASS ROMÂNIA S.A.")
                self.assertEqual(res["l10n_ro_vat_subjected"], True)
                # Odoo 20: company_type removed, is_company is computed from vat
                self.assertNotIn("company_type", res)
                self.assertEqual(res["vat"], "RO" + cod)
                self.assertEqual(res["nrc"], "J2012002622359")
                self.assertEqual(res["street"], "Ferma 5-6")
                self.assertEqual(res["street2"], "")
                self.assertEqual(res["state_id"], self.env.ref("base.RO_TM"))
                self.assertEqual(res["city"], "Sat Giulvăz Com Giulvăz")
                self.assertEqual(res["zip"], "307225")
                self.assertEqual(res["phone"], "0356179038")

    def test_write_anaf_history(self):
        """Test write method in l10n.ro.res.partner.anaf.scptva
        and l10n.ro.res.partner.anaf.status"""
        cod = "30834857"
        partner = self.env["res.partner"].create(
            {
                "name": "Test Partner ANAF",
                "vat": "RO" + cod,
            }
        )
        # Force recompute or manually set l10n_ro_vat_number if needed,
        # but normally it should be computed if l10n_ro_config is installed.
        partner.flush_recordset()
        self.assertEqual(partner.l10n_ro_vat_number, cod)

        # Test l10n.ro.res.partner.anaf.scptva
        scptva = self.env["l10n.ro.res.partner.anaf.scptva"].create(
            {
                "vat_number": "123456",  # different VAT
            }
        )
        self.assertFalse(scptva.partner_id)
        scptva.write({"vat_number": cod})
        self.assertEqual(scptva.partner_id, partner)

        # Test l10n.ro.res.partner.anaf.status
        status = self.env["l10n.ro.res.partner.anaf.status"].create(
            {
                "vat_number": "123456",  # different VAT
            }
        )
        self.assertFalse(status.partner_id)
        status.write({"vat_number": cod})
        self.assertEqual(status.partner_id, partner)

    def test_vat_anaf_error(self):
        """Check methods vat from ANAF."""
        # Test retrieve information from ANAF
        cod = "3083485711"
        with patch(
            "odoo.addons.l10n_ro_partner_create_by_vat.models.res_partner.ResPartner._get_Anaf",  # NOQA
            new=Mock(return_value=("Nu exista date pentru CUI-ul introdus", {})),
        ):
            error, result = self.mainpartner._get_Anaf(cod)
            self.assertTrue(len(error) > 3)
            self.assertEqual(result, {})

    def test_onchange_vat_anaf(self):
        """Check onchange vat from ANAF."""
        # Test onchange from ANAF
        mainpartner = self.mainpartner
        mainpartner.country_id = self.env.ref("base.ro")
        cod = "30834857"
        with patch(
            "odoo.addons.l10n_ro_partner_create_by_vat.models.res_partner.ResPartner._get_Anaf",  # NOQA
            new=Mock(return_value=("", ANAF_TEST_DATA.get(cod, {}))),
        ):
            mainpartner.vat = cod
            mainpartner.ro_vat_change()
            self.assertEqual(mainpartner.name, "FOREST AND BIOMASS ROMÂNIA S.A.")
            self.assertEqual(mainpartner.street, "Ferma 5-6")
            self.assertEqual(mainpartner.street2, "")
            self.assertEqual(mainpartner.state_id, self.env.ref("base.RO_TM"))
            self.assertEqual(mainpartner.city, "Sat Giulvăz Com Giulvăz")
            self.assertEqual(mainpartner.country_id, self.env.ref("base.ro"))
            # Odoo 20: is_company is computed from vat (company_type removed)
            self.assertTrue(mainpartner.is_company)

        # Check inactive vatnumber
        cod = "27193515"
        with patch(
            "odoo.addons.l10n_ro_partner_create_by_vat.models.res_partner.ResPartner._get_Anaf",  # NOQA
            new=Mock(return_value=("", ANAF_TEST_DATA.get(cod, {}))),
        ):
            mainpartner.vat = cod
            mainpartner.ro_vat_change()
            self.assertEqual(
                mainpartner.name, "FOREST AND BIOMASS SERVICES ROMANIA S.A."
            )
            self.assertEqual(mainpartner.street, "Cal. Buziașului Nr. 11 A")
            self.assertEqual(mainpartner.street2, "Corp B, Zona Nr.1, Etaj 3")
            self.assertEqual(mainpartner.state_id, self.env.ref("base.RO_TM"))
            self.assertEqual(mainpartner.city, "Timișoara")
            self.assertEqual(mainpartner.country_id, self.env.ref("base.ro"))

        # Check address from commune
        cod = "8235738"
        with patch(
            "odoo.addons.l10n_ro_partner_create_by_vat.models.res_partner.ResPartner._get_Anaf",  # NOQA
            new=Mock(return_value=("", ANAF_TEST_DATA.get(cod, {}))),
        ):
            mainpartner.vat = cod
            mainpartner.ro_vat_change()
            self.assertEqual(mainpartner.name, "HOLZINDUSTRIE ROMANESTI S.R.L.")
            self.assertEqual(mainpartner.street, "Românești Nr. 69/A")
            self.assertEqual(mainpartner.state_id, self.env.ref("base.RO_TM"))
            self.assertTrue(mainpartner.city in "Sat Românești Com Tomești")
            self.assertEqual(mainpartner.country_id, self.env.ref("base.ro"))

        # Check address from vat without country code - vat subjected
        cod = "4264242"
        with patch(
            "odoo.addons.l10n_ro_partner_create_by_vat.models.res_partner.ResPartner._get_Anaf",  # NOQA
            new=Mock(return_value=("", ANAF_TEST_DATA.get(cod, {}))),
        ):
            mainpartner.vat = cod
            mainpartner.ro_vat_change()
            self.assertEqual(mainpartner.name, "CUMPANA 1993 SRL")
            self.assertEqual(mainpartner.street, "Str. Alexander Von Humboldt Nr. 10")
            self.assertEqual(mainpartner.street2, "Parter")
            self.assertEqual(mainpartner.state_id, self.env.ref("base.RO_B"))
            self.assertEqual(mainpartner.city.replace(" ", ""), "Sector3")
            self.assertEqual(mainpartner.country_id, self.env.ref("base.ro"))
            self.assertEqual(mainpartner.vat, "RO4264242")
            self.assertEqual(mainpartner.l10n_ro_vat_subjected, True)

        # Check address from vat without country code - no vat subjected
        cod = "42078234"
        with patch(
            "odoo.addons.l10n_ro_partner_create_by_vat.models.res_partner.ResPartner._get_Anaf",  # NOQA
            new=Mock(return_value=("", ANAF_TEST_DATA.get(cod, {}))),
        ):
            mainpartner.vat = cod
            mainpartner.ro_vat_change()
            self.assertEqual(
                mainpartner.name,
                "COJOCARU AURELIAN-MARCEL SOFTWARE PERSOANĂ FIZICĂ AUTORIZATĂ",
            )
            self.assertEqual(mainpartner.street, "Str. Holdelor Nr. 11")
            self.assertEqual(mainpartner.state_id, self.env.ref("base.RO_TM"))
            self.assertEqual(mainpartner.city, "Timișoara")
            self.assertEqual(mainpartner.country_id, self.env.ref("base.ro"))
            self.assertEqual(mainpartner.vat, "RO42078234")
            self.assertEqual(mainpartner.l10n_ro_vat_subjected, True)
            # Check split vat with no country code in vat
            vat_country, vat_number = self.mainpartner._split_vat(mainpartner.vat)
            self.assertEqual(vat_country, "RO")
            self.assertEqual(vat_number, "42078234")
            # Check vat subjected onchange
            mainpartner.l10n_ro_vat_subjected = True
            self.assertEqual(mainpartner.l10n_ro_vat_subjected, True)

    def test_anaf_exception(self):
        """Check anaf exception."""
        set_str = self.env["ir.config_parameter"].sudo().set_str
        anaf_url = "https://webservicesp.anaf.ro/PlatitorTvaRest/api/v7/ws/tvaERROR"
        set_str("l10n_ro_partner_create_by_vat.anaf_url", anaf_url)
        cod = "20603502"
        mainpartner = self.mainpartner
        mainpartner.country_id = self.env.ref("base.ro")
        with patch(
            "odoo.addons.l10n_ro_partner_create_by_vat.models.res_partner.ResPartner._get_Anaf",  # NOQA
            new=Mock(
                return_value=("Anaf request error", {"message": "Anaf request error"})
            ),
        ):  # NOQA
            error, res = mainpartner._get_Anaf(cod)
            self.assertEqual(error, "Anaf request error")
            self.assertEqual(res, {"message": "Anaf request error"})
            mainpartner.vat = cod
            res = mainpartner.ro_vat_change()
            self.assertTrue(res.get("warning"))

    def test_anaf_not_found(self):
        """ANAF answers 404, with the usual body, for a CUI it does not know."""
        cod = "99999992"
        body = {"found": [], "notFound": [99999992]}
        response = Mock(
            status_code=404, headers={"content-type": "application/json"}, text=""
        )
        response.json.return_value = body
        with patch.object(requests, "post", return_value=response):
            error, result = self.mainpartner._get_Anaf(cod)
            self.assertIn("didn't find any company", error)
            self.assertFalse(result)
            error, result = self.mainpartner._get_Anaf([cod])
            self.assertFalse(error)
            self.assertEqual(result, body)
            # any other 404 is still an error
            response.headers = {"content-type": "text/html"}
            error, result = self.mainpartner._get_Anaf(cod)
            self.assertIn("Anaf request error", error)

    def test_vat_vies(self):
        # Odoo 20: base_vat merged into base; the VIES check lives in
        # l10n_eu_account_vies (_check_vies_iap -> _check_vies_validity_iap).
        # The patch is a no-op when that module is not installed.
        with patch(
            "odoo.addons.l10n_eu_account_vies.models.res_partner."
            "ResPartner._check_vies_validity_iap",
            TestCreatePartnerBase._check_vies_validity_iap,
        ):
            self.env.company.vat_check_vies = True
            partner_odoo = Form(self.env["res.partner"])
            partner_odoo.name = "Test partner"
            partner_odoo.country_id = self.env.ref("base.be")
            partner_odoo.vat = "BE0477472701"
            partner = partner_odoo.save()
            self.assertEqual(partner.vat, "BE0477472701")
