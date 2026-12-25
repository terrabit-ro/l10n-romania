# Copyright (C) 2026 Terrabit
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

from datetime import timedelta

from odoo import fields
from odoo.tests import tagged

from .common import TestROStockCommon


@tagged("post_install", "-at_install")
class TestROStockNegativeSameBatch(TestROStockCommon):
    """A reception validated together with the move that takes its goods: the
    price difference must reach the accounts only once."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.suppliers = cls.env.ref("stock.stock_location_suppliers")
        cls.customers = cls.env.ref("stock.stock_location_customers")

    def _prepare(self, product, location_src, location_dest, qty, price=None):
        move = self.env["stock.move"].create(
            {
                "company_id": self.env.company.id,
                "location_id": location_src.id,
                "location_dest_id": location_dest.id,
                "product_id": product.id,
                "product_uom": product.uom_id.id,
                "product_uom_qty": qty,
            }
        )
        move._action_confirm(merge=False)
        move._set_quantity_done(qty)
        move.picked = True
        if price is not None:
            move.value_manual = qty * price
        return move

    def _set_cost(self, product, cost):
        """Cost set the day before: core does not average the receptions dated
        up to the second of a manual cost."""
        product.standard_price = cost
        self.env["product.value"].search(
            [("product_id", "=", product.id), ("move_id", "=", False)],
            order="date desc, id desc",
            limit=1,
        ).date = fields.Datetime.now() - timedelta(days=1)

    def _source_balance(self, product):
        """What left the stock account of the source location."""
        lines = self.env["account.move.line"].search(
            [
                ("product_id", "=", product.id),
                ("parent_state", "=", "posted"),
                (
                    "account_id",
                    "=",
                    self.location1.l10n_ro_property_stock_valuation_account_id.id,
                ),
            ]
        )
        return -sum(lines.mapped("balance"))

    def _check(self, product, location_dest, stock, expected, out_first=False):
        self._set_cost(product, 40)
        if stock:
            self._prepare(
                product, self.suppliers, self.location1, stock, 40
            )._action_done()
        reception = self._prepare(product, self.suppliers, self.location1, 6, 100)
        out = self._prepare(product, self.location1, location_dest, 6)
        batch = out | reception if out_first else reception | out
        batch._action_done()
        outs = self.env["stock.move"].search(
            [
                ("product_id", "=", product.id),
                ("location_id", "=", self.location1.id),
                ("state", "=", "done"),
            ]
        )
        self.assertAlmostEqual(sum(outs.mapped("fifo_neg_pending_qty")), 0.0)
        self.assertAlmostEqual(self._source_balance(product), expected)
        self.assertAlmostEqual(sum(outs.mapped("value")), expected)
        if location_dest == self.location2:
            # The destination takes in what left the source
            source_account = self.location1.l10n_ro_property_stock_valuation_account_id
            lines = outs.account_move_id.line_ids.filtered(
                lambda line: line.account_id.code.startswith("371")
                and line.account_id != source_account
            )
            self.assertAlmostEqual(sum(lines.mapped("balance")), expected)

    def test_avg_delivery_empty_location(self):
        self._check(self.product_avg, self.customers, 0, 600.0)

    def test_avg_delivery_before_reception(self):
        self._check(self.product_avg, self.customers, 0, 600.0, out_first=True)

    def test_avg_delivery_partly_on_hand(self):
        """(3 x 40 + 6 x 100) / 9 = 80, as when the reception comes first. The
        stock account is left with the value of the stock on hand."""
        for out_first in (False, True):
            with self.subTest(out_first=out_first), self.env.cr.savepoint() as sp:
                self._check(self.product_avg, self.customers, 3, 480.0, out_first)
                self.assertAlmostEqual(self.product_avg.standard_price, 80.0)
                sp.rollback()
                self.env.invalidate_all()

    def test_avg_transfer_empty_location(self):
        self._check(self.product_avg, self.location2, 0, 600.0)

    def test_avg_transfer_partly_on_hand(self):
        """Valued at the average cost after the reception, as when the
        reception is validated first: (3 x 40 + 6 x 100) / 9 = 80."""
        self._check(self.product_avg, self.location2, 3, 480.0)

    def test_fifo_delivery_empty_location(self):
        self._check(self.product_fifo, self.customers, 0, 600.0)

    def test_fifo_delivery_partly_on_hand(self):
        # 3 x 40 + 3 x 100
        self._check(self.product_fifo, self.customers, 3, 420.0)

    def test_fifo_transfer_empty_location(self):
        self._check(self.product_fifo, self.location2, 0, 600.0)

    def test_fifo_transfer_partly_on_hand(self):
        self._check(self.product_fifo, self.location2, 3, 420.0)

    def test_transfer_before_reception(self):
        for product, expected in (
            (self.product_avg, 480.0),
            (self.product_fifo, 420.0),
        ):
            with self.subTest(cost_method=product.cost_method):
                self._check(product, self.location2, 3, expected, out_first=True)

    def _expense_balance(self, product):
        lines = self.env["account.move.line"].search(
            [("product_id", "=", product.id), ("parent_state", "=", "posted")]
        )
        return sum(
            lines.filtered(lambda line: line.account_id.code.startswith("607")).mapped(
                "balance"
            )
        )

    def _for_each_case(self, check):
        """Average cost and FIFO, with the reception first and last in the
        batch."""
        for product in (self.product_avg, self.product_fifo):
            for reverse in (False, True):
                with (
                    self.subTest(cost_method=product.cost_method, reverse=reverse),
                    self.env.cr.savepoint() as sp,
                ):
                    self._set_cost(product, 40)
                    check(product, reverse)
                    sp.rollback()
                    self.env.invalidate_all()

    def _validate_together(self, moves, reverse):
        batch = self.env["stock.move"].concat(*(moves[::-1] if reverse else moves))
        batch._action_done()

    def test_transfer_compensates_destination_at_corrected_cost(self):
        """2 delivered before from the empty destination wait for the goods the
        transfer brings, at the price of the reception."""

        def check(product, reverse):
            delivery = self._prepare(product, self.location2, self.customers, 2)
            delivery._action_done()
            self.assertAlmostEqual(delivery.fifo_neg_pending_qty, 2.0)
            reception = self._prepare(product, self.suppliers, self.location1, 6, 100)
            transfer = self._prepare(product, self.location1, self.location2, 6)
            self._validate_together([reception, transfer], reverse)
            self.assertAlmostEqual(transfer.value, 600.0)
            self.assertAlmostEqual(delivery.fifo_neg_pending_qty, 0.0)
            self.assertAlmostEqual(delivery.value, 200.0)
            self.assertAlmostEqual(self._expense_balance(product), 200.0)
            self.assertAlmostEqual(self._source_balance(product), 600.0)

        self._for_each_case(check)

    def test_reception_transfer_and_delivery_together(self):
        def check(product, reverse):
            reception = self._prepare(product, self.suppliers, self.location1, 6, 100)
            transfer = self._prepare(product, self.location1, self.location2, 6)
            delivery = self._prepare(product, self.location2, self.customers, 6)
            self._validate_together([reception, transfer, delivery], reverse)
            self.assertAlmostEqual(transfer.value, 600.0)
            self.assertAlmostEqual(delivery.value, 600.0)
            self.assertAlmostEqual(self._expense_balance(product), 600.0)
            self.assertAlmostEqual(self._source_balance(product), 600.0)

        self._for_each_case(check)

    def test_reception_below_the_deficit(self):
        """2 of the 6 come with the move, the other 4 later, all at 100."""
        for location_dest in (self.customers, self.location2):

            def check(product, reverse, location_dest=location_dest):
                reception = self._prepare(
                    product, self.suppliers, self.location1, 2, 100
                )
                out = self._prepare(product, self.location1, location_dest, 6)
                self._validate_together([reception, out], reverse)
                self._prepare(
                    product, self.suppliers, self.location1, 4, 100
                )._action_done()
                self.assertAlmostEqual(self._source_balance(product), 600.0)

            self._for_each_case(check)
