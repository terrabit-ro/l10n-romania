# Copyright (C) 2026 Terrabit
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

from odoo import Command
from odoo.tests import tagged

from .common import TestROStockCommon


@tagged("post_install", "-at_install")
class TestROStockFifoProductValue(TestROStockCommon):
    """With FIFO per location, the value of the product is the sum of the
    values of its stock in each location."""

    def _receive(self, location, qty, price):
        self.test_case(
            {
                "steps": [
                    {
                        "type": "purchase",
                        "currency_id": self.env.company.currency_id,
                        "partner_id": self.supplier_1,
                        "product_id": self.product_fifo,
                        "location": location,
                        "step": 1,
                        "qty": qty,
                        "stock_qty": qty,
                        "inv_qty": qty,
                        "price": price,
                        "inv_price": price,
                    }
                ]
            }
        )

    def _deliver(self, location, qty):
        move = self.env["stock.move"].create(
            {
                "company_id": self.env.company.id,
                "location_id": location.id,
                "location_dest_id": self.env.ref("stock.stock_location_customers").id,
                "product_id": self.product_fifo.id,
                "product_uom": self.product_fifo.uom_id.id,
                "product_uom_qty": qty,
            }
        )
        move._action_confirm()
        move._action_assign()
        move._set_quantity_done(qty)
        move.picked = True
        move._action_done()
        return move

    def test_product_value_is_sum_of_locations(self):
        self._receive(self.location1, 10, 10)
        self._receive(self.location2, 10, 20)
        # The later, dearer layer leaves; what is left is the cheaper one.
        self._deliver(self.location2, 10)
        quants = self.env["stock.quant"].search(
            [
                ("product_id", "=", self.product_fifo.id),
                ("location_id.usage", "=", "internal"),
            ]
        )
        self.assertAlmostEqual(sum(quants.mapped("value")), 100.0)
        product = self.product_fifo
        product.invalidate_recordset(["total_value"])
        self.assertAlmostEqual(product.total_value, 100.0)

    def _receive_in_sublocation_under_parent_header(self, qty):
        """Goods received in a sublocation while the header of the move still
        points to the parent location, as on moves done before the header was
        aligned with its lines."""
        self.product_fifo.standard_price = 10
        sublocation = self.env["stock.location"].create(
            {
                "name": "Shelf",
                "location_id": self.location1.id,
                "usage": "internal",
            }
        )
        move = self.env["stock.move"].create(
            {
                "company_id": self.env.company.id,
                "location_id": self.env.ref("stock.stock_location_suppliers").id,
                "location_dest_id": self.location1.id,
                "product_id": self.product_fifo.id,
                "product_uom": self.product_fifo.uom_id.id,
                "product_uom_qty": qty,
                "price_unit": 10,
            }
        )
        move._action_confirm()
        move._action_assign()
        move._set_quantity_done(qty)
        move.move_line_ids.write({"location_dest_id": sublocation.id})
        move.picked = True
        move._action_done()
        move.location_dest_id = self.location1
        return move, sublocation

    def test_product_value_stock_in_sublocation_of_move_header(self):
        move, sublocation = self._receive_in_sublocation_under_parent_header(10)
        self.assertEqual(move.location_dest_id, self.location1)
        self.assertEqual(move.move_line_ids.location_dest_id, sublocation)
        self.assertGreater(move.value, 0)
        product = self.product_fifo
        product.invalidate_recordset(["total_value", "avg_cost"])
        self.assertAlmostEqual(product.total_value, move.value)

    def test_remaining_qty_stock_in_sublocation_of_move_header(self):
        move, _sublocation = self._receive_in_sublocation_under_parent_header(10)
        move.invalidate_recordset(["remaining_qty", "remaining_value"])
        self.assertAlmostEqual(move.remaining_qty, 10)
        self.assertAlmostEqual(move.remaining_value, move.value)

    def _receive_in_two_sublocations(self, shelves, quantities, price):
        """One move, with the header on the parent location and a line in each
        sublocation."""
        move = self.env["stock.move"].create(
            {
                "company_id": self.env.company.id,
                "location_id": self.env.ref("stock.stock_location_suppliers").id,
                "location_dest_id": self.location1.id,
                "product_id": self.product_fifo.id,
                "product_uom": self.product_fifo.uom_id.id,
                "product_uom_qty": sum(quantities),
                "price_unit": price,
            }
        )
        move._action_confirm()
        move.move_line_ids.unlink()
        move.move_line_ids = [
            Command.create(
                {
                    "product_id": self.product_fifo.id,
                    "product_uom_id": self.product_fifo.uom_id.id,
                    "location_id": move.location_id.id,
                    "location_dest_id": shelf.id,
                    "quantity": quantity,
                }
            )
            for shelf, quantity in zip(shelves, quantities, strict=True)
        ]
        move.picked = True
        move._action_done()
        move.value_manual = sum(quantities) * price
        return move

    def _create_shelves(self):
        return self.env["stock.location"].create(
            [
                {
                    "name": name,
                    "location_id": self.location1.id,
                    "usage": "internal",
                }
                for name in ("Shelf A", "Shelf B")
            ]
        )

    def test_value_of_move_split_over_sublocations(self):
        """Each sublocation is valued only with its own part of the move."""
        shelves = self._create_shelves()
        first = self._receive_in_two_sublocations(shelves, (4, 6), 10)
        second = self._receive_in_two_sublocations(shelves, (5, 5), 20)
        self.assertEqual(first.location_dest_id, self.location1)
        self.assertAlmostEqual(first.value, 100.0)
        self.assertAlmostEqual(second.value, 200.0)

        quants = self.env["stock.quant"].search(
            [
                ("product_id", "=", self.product_fifo.id),
                ("location_id", "in", shelves.ids),
            ]
        )
        values = {quant.location_id: quant.value for quant in quants}
        # Shelf A: 4 @ 10 + 5 @ 20; shelf B: 6 @ 10 + 5 @ 20
        self.assertAlmostEqual(values[shelves[0]], 140.0)
        self.assertAlmostEqual(values[shelves[1]], 160.0)
        product = self.product_fifo
        product.invalidate_recordset(["total_value", "avg_cost"])
        self.assertAlmostEqual(product.total_value, 300.0)

    def test_remaining_qty_of_move_split_over_sublocations(self):
        shelves = self._create_shelves()
        first = self._receive_in_two_sublocations(shelves, (4, 6), 10)
        second = self._receive_in_two_sublocations(shelves, (5, 5), 20)
        (first | second).invalidate_recordset(["remaining_qty", "remaining_value"])
        self.assertAlmostEqual(first.remaining_qty, 10.0)
        self.assertAlmostEqual(second.remaining_qty, 10.0)

    def test_delivery_from_sublocation_of_split_move(self):
        shelves = self._create_shelves()
        self._receive_in_two_sublocations(shelves, (4, 6), 10)
        self._receive_in_two_sublocations(shelves, (5, 5), 20)
        self._deliver(shelves[0], 6)
        deliveries = self.env["stock.move"].search(
            [
                ("product_id", "=", self.product_fifo.id),
                ("location_id", "=", shelves[0].id),
                ("state", "=", "done"),
            ]
        )
        # 4 @ 10 + 2 @ 20
        self.assertAlmostEqual(sum(deliveries.mapped("value")), 80.0)
        product = self.product_fifo
        product.invalidate_recordset(["total_value", "avg_cost"])
        self.assertAlmostEqual(product.total_value, 220.0)
