# Copyright (C) 2026 Terrabit
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

from collections import defaultdict
from unittest.mock import patch

from odoo import Command
from odoo.exceptions import UserError
from odoo.modules.migration import exec_script
from odoo.tests import TransactionCase, tagged
from odoo.tools.misc import file_path

NOTICE = {"l10n_ro_notice": True}


@tagged("post_install", "-at_install")
class TestStockMoveAccount(TransactionCase):
    """The stock account kept on a move is the one its journal entry uses."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.company = cls.env["res.company"].create(
            {"name": "RO stock accounts", "country_id": cls.env.ref("base.ro").id}
        )
        cls.env.user.company_ids += cls.company
        cls.env = cls.env(
            context=dict(cls.env.context, allowed_company_ids=cls.company.ids)
        )
        cls.company = cls.company.with_env(cls.env)
        cls.account_goods = cls._account("371000", "Goods")
        cls.account_goods_a = cls._account("371110", "Goods A")
        cls.account_goods_b = cls._account("371220", "Goods B")
        cls.account_material = cls._account("301000", "Raw materials")
        cls.account_in_progress = cls._account("327000", "Goods in progress")
        cls.account_transfer = cls._account("482000", "Transfer")
        cls.account_payable = cls._account(
            "408000", "Not invoiced", "liability_current"
        )
        cls.account_expense = cls._account("607000", "Cost", "expense")
        cls.account_goods.l10n_ro_reception_in_progress_account_id = (
            cls.account_in_progress
        )
        cls.journal = cls.env["account.journal"].create(
            {
                "name": "Stock",
                "code": "STK",
                "type": "general",
                "company_id": cls.company.id,
            }
        )
        cls.company.write(
            {
                "l10n_ro_accounting": True,
                "anglo_saxon_accounting": True,
                "account_stock_journal_id": cls.journal.id,
                "l10n_ro_property_stock_transfer_account_id": (cls.account_transfer.id),
                "l10n_ro_property_stock_picking_payable_account_id": (
                    cls.account_payable.id
                ),
            }
        )
        cls.warehouse = cls.env["stock.warehouse"].search(
            [("company_id", "=", cls.company.id)], limit=1
        )
        cls.stock = cls.warehouse.lot_stock_id
        cls.location_a = cls._location("A", cls.account_goods_a)
        cls.location_b = cls._location("B", cls.account_goods_b)
        cls.supplier = cls.env.ref("stock.stock_location_suppliers")
        cls.customer = cls.env.ref("stock.stock_location_customers")
        cls.goods = cls._product("Goods", cls.account_goods, True)
        cls.material = cls._product("Material", cls.account_material, True)
        cls.goods_no_change = cls._product("No change", cls.account_goods, False)

    @classmethod
    def _account(cls, code, name, account_type="asset_current"):
        return cls.env["account.account"].create(
            {
                "code": code,
                "name": name,
                "account_type": account_type,
                "company_ids": [Command.set(cls.company.ids)],
            }
        )

    @classmethod
    def _location(cls, name, account):
        return cls.env["stock.location"].create(
            {
                "name": name,
                "usage": "internal",
                "location_id": cls.stock.id,
                "l10n_ro_property_stock_valuation_account_id": account.id,
            }
        )

    @classmethod
    def _product(cls, name, account, account_change):
        category = cls.env["product.category"].create(
            {
                "name": name,
                "property_cost_method": "average",
                "property_valuation": "real_time",
                "property_account_expense_categ_id": cls.account_expense.id,
                "property_stock_valuation_account_id": account.id,
                "property_stock_journal": cls.journal.id,
                "l10n_ro_stock_account_change": account_change,
            }
        )
        return cls.env["product.product"].create(
            {
                "name": name,
                "is_storable": True,
                "categ_id": category.id,
                "standard_price": 50,
            }
        )

    def _transfer(self, products, source, destination, picking_vals=None):
        if source.usage == "supplier":
            picking_type = self.warehouse.in_type_id
        elif destination.usage == "customer":
            picking_type = self.warehouse.out_type_id
        else:
            picking_type = self.warehouse.int_type_id
        picking = self.env["stock.picking"].create(
            {
                "picking_type_id": picking_type.id,
                "location_id": source.id,
                "location_dest_id": destination.id,
                **(picking_vals or {}),
            }
        )
        for product in products:
            self.env["stock.move"].create(
                {
                    "product_id": product.id,
                    "uom_id": product.uom_id.id,
                    "product_uom_qty": 1,
                    "picking_id": picking.id,
                    "location_id": source.id,
                    "location_dest_id": destination.id,
                    "company_id": self.company.id,
                }
            )
        picking.action_confirm()
        # as between two requests: the stored accounts are written before the
        # validation
        picking.move_ids.flush_recordset()
        picking.move_ids.quantity = 1
        picking.move_ids.picked = True
        picking.button_validate()
        self.assertEqual(set(picking.move_ids.mapped("state")), {"done"})
        return picking.move_ids

    def test_reception_in_progress(self):
        """371 = 327: the stock account is 371, in both directions."""
        vals = {"l10n_ro_reception_in_progress": True}
        move = self._transfer([self.goods], self.supplier, self.stock, vals)
        self.assertEqual(move.l10n_ro_move_type, "reception_in_progress")
        self.assertIn(
            self.account_in_progress, move.account_move_id.line_ids.account_id
        )
        self.assertEqual(move.l10n_ro_account_id, self.account_goods)

        move = self._transfer([self.goods], self.stock, self.supplier, vals)
        self.assertEqual(move.l10n_ro_move_type, "reception_in_progress_return")
        self.assertEqual(move.l10n_ro_account_id, self.account_goods)

    def test_same_value_on_one_entry(self):
        """Two products of the same value share an entry, not an account."""
        products = self.goods + self.material
        self._transfer(products, self.supplier, self.stock)
        moves = self._transfer(products, self.stock, self.customer)
        self.assertEqual(len(moves.account_move_id), 1)
        self.assertEqual(len(set(moves.mapped("value"))), 1)
        by_product = {move.product_id: move.l10n_ro_account_id for move in moves}
        self.assertEqual(by_product[self.goods], self.account_goods)
        self.assertEqual(by_product[self.material], self.account_material)

    def test_transfer_category_without_account_change(self):
        """The accounts of the locations are ignored, as in the entries."""
        product = self.goods_no_change
        move = self._transfer([product], self.supplier, self.location_a)
        self.assertEqual(move.l10n_ro_account_id, self.account_goods)
        move = self._transfer([product], self.location_a, self.location_b)
        self.assertEqual(move.l10n_ro_account_id, self.account_goods)
        self.assertFalse(move.l10n_ro_transfer_account_id)

    def _balances(self, moves):
        """Balance per account of the entries of the moves, without the zeros."""
        balances = defaultdict(float)
        for line in moves.account_move_id.line_ids:
            balances[line.account_id] += line.balance
        return {
            account: value for account, value in balances.items() if round(value, 2)
        }

    def test_transfer_entry_category_without_account_change(self):
        """The goods stay on the account of the category: nothing to post.

        The counterpart was the expense account: Dr 482 / Cr 371 and
        Dr 607 / Cr 482. The account of the destination location must not be
        used either, the delivery from there goes out of the category account.
        """
        product = self.goods_no_change
        moves = self._transfer([product], self.supplier, self.location_a, NOTICE)
        moves += self._transfer([product], self.location_a, self.location_b)
        self.assertEqual(moves[1].l10n_ro_move_type, "internal_transfer")
        self.assertTrue(moves[1].value)
        self.assertFalse(moves[1].account_move_id)
        moves += self._transfer([product], self.location_b, self.customer)
        value = moves[0].account_move_id.amount_total
        self.assertEqual(
            self._balances(moves),
            {self.account_payable: -value, self.account_expense: value},
        )

    def test_transfer_entry_category_with_account_change(self):
        """371.B = 371.A through 482; the category account without its own one."""
        self._transfer([self.goods], self.supplier, self.location_a)
        move = self._transfer([self.goods], self.location_a, self.location_b)
        value = abs(move.value)
        self.assertTrue(value)
        self.assertEqual(
            self._balances(move),
            {self.account_goods_a: -value, self.account_goods_b: value},
        )
        self.assertIn(self.account_transfer, move.account_move_id.line_ids.account_id)
        move = self._transfer([self.goods], self.location_b, self.stock)
        self.assertEqual(
            self._balances(move),
            {self.account_goods_b: -value, self.account_goods: value},
        )

    def test_transit_category_without_account_change(self):
        """In and out of the transit location stay on 482."""
        product = self.goods_no_change
        transit = self.env["stock.location"].create(
            {"name": "Transit", "usage": "transit", "company_id": self.company.id}
        )
        self._transfer([product], self.supplier, self.location_a)
        move = self._transfer([product], self.location_a, transit)
        self.assertEqual(move.l10n_ro_account_id, self.account_transfer)
        self.assertEqual(move.l10n_ro_transfer_account_id, self.account_goods)
        move = self._transfer([product], transit, self.location_b)
        self.assertEqual(move.l10n_ro_account_id, self.account_goods)
        self.assertEqual(move.l10n_ro_transfer_account_id, self.account_transfer)

    def _run_transfer_account_migration(self):
        module = "l10n_ro_stock_account"
        script = file_path(f"{module}/migrations/20.0.1.16.0/end-migration.py")
        exec_script(self.env.cr, "18.0.1.0.0", script, module, "end")

    def test_migration_sets_transfer_account(self):
        """A company without stock transfer account gets 482, so the transfers
        through a transit location do not fail any more."""
        product = self.goods_no_change
        transit = self.env["stock.location"].create(
            {"name": "Transit", "usage": "transit", "company_id": self.company.id}
        )
        self._transfer([product], self.supplier, self.location_a)
        self.company.l10n_ro_property_stock_transfer_account_id = False
        with self.assertRaisesRegex(UserError, "Missing debit account"):
            with self.env.cr.savepoint():
                self._transfer([product], self.location_a, transit)

        self._run_transfer_account_migration()
        self.assertEqual(
            self.company.l10n_ro_property_stock_transfer_account_id,
            self.account_transfer,
        )
        move = self._transfer([product], self.location_a, transit)
        self.assertEqual(
            self._balances(move),
            {self.account_goods: move.value, self.account_transfer: -move.value},
        )

    def test_migration_transfer_account_of_transit_location(self):
        """The account of the transit location, used in 18.0, comes first; an
        account already set is kept."""
        account = self._account("482100", "Transit", "liability_current")
        self.env["stock.location"].create(
            {
                "name": "Transit",
                "usage": "transit",
                "company_id": self.company.id,
                "l10n_ro_property_stock_valuation_account_id": account.id,
            }
        )
        self._run_transfer_account_migration()
        self.assertEqual(
            self.company.l10n_ro_property_stock_transfer_account_id,
            self.account_transfer,
        )
        self.company.l10n_ro_property_stock_transfer_account_id = False
        self._run_transfer_account_migration()
        self.assertEqual(
            self.company.l10n_ro_property_stock_transfer_account_id, account
        )

    def test_migration_ignores_other_account_of_transit_location(self):
        """A stock account of a transit location does not become the transfer
        account of the company."""
        self.env["stock.location"].create(
            {
                "name": "Transit",
                "usage": "transit",
                "company_id": self.company.id,
                "l10n_ro_property_stock_valuation_account_id": self.account_goods_a.id,
            }
        )
        self.company.l10n_ro_property_stock_transfer_account_id = False
        with self.assertLogs(level="WARNING") as logs:
            self._run_transfer_account_migration()
        self.assertIn("371110", logs.output[0])
        self.assertEqual(
            self.company.l10n_ro_property_stock_transfer_account_id,
            self.account_transfer,
        )

    def test_putaway(self):
        """The account follows the location the goods are put in."""
        self.env["stock.putaway.rule"].create(
            {
                "product_id": self.goods.id,
                "location_in_id": self.stock.id,
                "location_out_id": self.location_a.id,
                "company_id": self.company.id,
            }
        )
        move = self._transfer([self.goods], self.supplier, self.stock)
        self.assertEqual(move.location_dest_id, self.location_a)
        self.assertEqual(move.l10n_ro_account_id, self.account_goods_a)
        move = self._transfer([self.goods], self.location_a, self.customer)
        self.assertEqual(move.l10n_ro_account_id, self.account_goods_a)

    def test_warehouse_fiscal_position(self):
        """Every move of the warehouse is on the mapped account."""
        account_mapped = self._account("371500", "Goods mapped")
        fiscal_position = self.env["account.fiscal.position"].create(
            {"name": "Warehouse", "company_id": self.company.id}
        )
        self.env["account.fiscal.position.account"].create(
            {
                "position_id": fiscal_position.id,
                "account_src_id": self.account_goods.id,
                "account_dest_id": account_mapped.id,
            }
        )
        self.warehouse.l10n_ro_fiscal_position_id = fiscal_position
        self._transfer([self.goods], self.supplier, self.stock)
        self._transfer([self.goods], self.supplier, self.stock)
        delivery = self._transfer([self.goods], self.stock, self.customer)
        self.assertIn(account_mapped, delivery.account_move_id.line_ids.account_id)
        self.assertEqual(delivery.l10n_ro_account_id, account_mapped)
        transfer = self._transfer([self.goods], self.stock, self.location_b)
        self.assertIn(account_mapped, transfer.account_move_id.line_ids.account_id)
        self.assertEqual(transfer.l10n_ro_account_id, self.account_goods_b)
        self.assertEqual(transfer.l10n_ro_transfer_account_id, account_mapped)

    def test_account_inherited_by_category(self):
        """A category without account uses the one of its parent."""
        parent = self.goods.categ_id
        self.goods.categ_id = parent.copy(
            {
                "name": "Child",
                "parent_id": parent.id,
                "property_stock_valuation_account_id": False,
            }
        )
        move = self._transfer([self.goods], self.supplier, self.stock)
        self.assertEqual(move.l10n_ro_account_id, self.account_goods)
        move = self._transfer([self.goods], self.stock, self.location_b)
        self.assertEqual(move.l10n_ro_account_id, self.account_goods_b)
        self.assertEqual(move.l10n_ro_transfer_account_id, self.account_goods)

    def test_create_move_without_product_accounts(self):
        """Creating a move does not need the accounts of the product.

        Other modules raise when they are asked for outside an entry (e.g. an
        account determination by transaction key).
        """
        template = self.env.registry["product.template"]
        with patch.object(
            template, "_get_product_accounts", side_effect=UserError("No key")
        ):
            move = self.env["stock.move"].create(
                {
                    "product_id": self.goods.id,
                    "uom_id": self.goods.uom_id.id,
                    "product_uom_qty": 1,
                    "location_id": self.supplier.id,
                    "location_dest_id": self.location_a.id,
                    "company_id": self.company.id,
                }
            )
            move.flush_recordset()
            self.assertEqual(move.l10n_ro_account_id, self.account_goods_a)
