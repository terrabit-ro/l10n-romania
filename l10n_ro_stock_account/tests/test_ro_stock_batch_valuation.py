# Copyright (C) 2026 Terrabit
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

from odoo.tests import tagged

from .common import TestROStockCommon


class BatchValuationCommon(TestROStockCommon):
    def _receive(self, product, location, qty, price):
        self.test_case(
            {
                "steps": [
                    {
                        "type": "purchase",
                        "currency_id": self.env.company.currency_id,
                        "partner_id": self.supplier_1,
                        "product_id": product,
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

    def _prepare_move(self, product, location, location_dest, demand, quantity=None):
        move = self.env["stock.move"].create(
            {
                "company_id": self.env.company.id,
                "location_id": location.id,
                "location_dest_id": location_dest.id,
                "product_id": product.id,
                "uom_id": product.uom_id.id,
                "product_uom_qty": demand,
            }
        )
        move._action_confirm(merge=False)
        move._set_quantity_done(demand if quantity is None else quantity)
        move.picked = True
        return move

    def _get_moves_from(self, product, location):
        """The FIFO split adds moves: take all of them, not only the initial."""
        return self.env["stock.move"].search(
            [
                ("product_id", "=", product.id),
                ("location_id", "=", location.id),
                ("state", "=", "done"),
            ]
        )

    def _get_total_value(self, moves):
        """20.0: the value of a delivery is negative, the one of an internal
        transfer is positive."""
        return sum(abs(move.value) for move in moves)

    def _get_account_balance(self, moves, account):
        lines = moves.account_move_id.line_ids.filtered(
            lambda line: line.account_id == account
        )
        return sum(lines.mapped("balance"))


@tagged("post_install", "-at_install")
class TestROStockFifoBatch(BatchValuationCommon):
    """Moves of the same FIFO product validated together consume the layers of
    the location one after the other."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.customers = cls.env.ref("stock.stock_location_customers")

    def test_deliveries_validated_together(self):
        product = self.product_fifo
        self._receive(product, self.location1, 4, 10)
        self._receive(product, self.location1, 5, 20)
        moves = self._prepare_move(
            product, self.location1, self.customers, 4
        ) | self._prepare_move(product, self.location1, self.customers, 4)
        moves._action_done()

        moves = self._get_moves_from(product, self.location1)
        self.assertAlmostEqual(sum(moves.mapped("quantity")), 8.0)
        # 4 @ 10 + 4 @ 20
        self.assertAlmostEqual(self._get_total_value(moves), 120.0)
        stock_account = self.location1.l10n_ro_property_stock_valuation_account_id
        self.assertAlmostEqual(self._get_account_balance(moves, stock_account), -120.0)
        product.invalidate_recordset(["total_value"])
        self.assertAlmostEqual(product.total_value, 20.0)

    def test_deliveries_validated_together_over_the_stock(self):
        product = self.product_fifo
        self._receive(product, self.location1, 10, 10)
        moves = self._prepare_move(
            product, self.location1, self.customers, 6
        ) | self._prepare_move(product, self.location1, self.customers, 6)
        moves._action_done()

        moves = self._get_moves_from(product, self.location1)
        self.assertAlmostEqual(sum(moves.mapped("quantity")), 12.0)
        self.assertAlmostEqual(sum(moves.mapped("fifo_neg_pending_qty")), 2.0)

        # 10 @ 10 + 2 @ 30
        self._receive(product, self.location1, 5, 30)
        self.assertAlmostEqual(sum(moves.mapped("fifo_neg_pending_qty")), 0.0)
        self.assertAlmostEqual(self._get_total_value(moves), 160.0)

    def test_deliveries_ending_inside_a_layer(self):
        """The second delivery starts in the middle of a layer and crosses to
        the next one."""
        product = self.product_fifo
        self._receive(product, self.location1, 4, 10)
        self._receive(product, self.location1, 5, 20)
        first = self._prepare_move(product, self.location1, self.customers, 3)
        second = self._prepare_move(product, self.location1, self.customers, 4)
        (first | second)._action_done()
        self.assertAlmostEqual(first.value, -30.0)
        moves = self._get_moves_from(product, self.location1)
        self.assertAlmostEqual(sum(moves.mapped("quantity")), 7.0)
        # 4 @ 10 + 3 @ 20
        self.assertAlmostEqual(self._get_total_value(moves), 100.0)

    def test_transfer_and_delivery_validated_together(self):
        product = self.product_fifo
        self._receive(product, self.location1, 4, 10)
        self._receive(product, self.location1, 5, 20)
        moves = self._prepare_move(
            product, self.location1, self.location2, 4
        ) | self._prepare_move(product, self.location1, self.customers, 4)
        moves._action_done()

        moves = self._get_moves_from(product, self.location1)
        self.assertAlmostEqual(self._get_total_value(moves), 120.0)

    def _receive_and_prepare_transfers(self, quantities):
        product = self.product_fifo
        self._receive(product, self.location1, 4, 10)
        self._receive(product, self.location1, 5, 20)
        moves = self.env["stock.move"]
        for quantity in quantities:
            moves |= self._prepare_move(
                product, self.location1, self.location2, quantity
            )
        return moves

    def test_move_not_picked_takes_no_layer(self):
        moves = self._receive_and_prepare_transfers([4, 4])
        moves[0].picked = False
        moves._action_done()
        self.assertNotEqual(moves[0].state, "done")
        self.assertEqual(moves[1].state, "done")
        self.assertAlmostEqual(moves[1].value, 40.0)
        self.product_fifo.invalidate_recordset(["total_value"])
        self.assertAlmostEqual(self.product_fifo.total_value, 140.0)

    def test_move_not_picked_is_not_shipped(self):
        """The one not picked would be split between two layers."""
        moves = self._receive_and_prepare_transfers([3, 4])
        moves[1].picked = False
        moves._action_done()
        done = self._get_moves_from(self.product_fifo, self.location1)
        self.assertEqual(done, moves[0])
        self.assertAlmostEqual(done.quantity, 3.0)
        self.assertAlmostEqual(moves[1].quantity, 4.0)

    def _check_consigned_transfer_and_delivery(self, consigned_first):
        """5 own @ 10 and 5 of another owner: the delivery of the own goods is
        not negative stock because of the transfer of the others."""
        product = self.product_fifo
        owner = self.env["res.partner"].create({"name": "Owner"})
        self._receive(product, self.location1, 5, 10)
        self.env["stock.quant"]._update_available_quantity(
            product, self.location1, 5, owner_id=owner
        )
        delivery = self._prepare_move(product, self.location1, self.customers, 5)
        transfer = self._prepare_move(product, self.location1, self.location2, 5)
        transfer.move_line_ids.owner_id = owner
        moves = transfer + delivery if consigned_first else delivery + transfer
        moves._action_done()
        moves = self._get_moves_from(product, self.location1)
        self.assertAlmostEqual(sum(moves.mapped("quantity")), 10.0)
        self.assertAlmostEqual(sum(moves.mapped("fifo_neg_pending_qty")), 0.0)
        self.assertAlmostEqual(delivery.value, -50.0)
        self._receive(product, self.location1, 5, 30)
        self.assertFalse(moves.fifo_neg_compensation_move_ids)
        self.assertAlmostEqual(delivery.value, -50.0)

    def test_consigned_transfer_before_delivery(self):
        self._check_consigned_transfer_and_delivery(True)

    def test_consigned_transfer_after_delivery(self):
        self._check_consigned_transfer_and_delivery(False)

    def test_deliveries_from_two_locations_validated_together(self):
        """Each location has its own layers."""
        product = self.product_fifo
        for location in (self.location1, self.location2):
            self._receive(product, location, 4, 10)
            self._receive(product, location, 5, 20)
        moves = self._prepare_move(
            product, self.location1, self.customers, 4
        ) | self._prepare_move(product, self.location2, self.customers, 4)
        moves._action_done()
        self.assertAlmostEqual(self._get_total_value(moves), 80.0)


@tagged("post_install", "-at_install")
class TestROStockTransferOverDemand(BatchValuationCommon):
    """An internal transfer is valued for the quantity moved, not the demand."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        account = cls.env.company.account_stock_valuation_id.copy({"code": "371003"})
        cls.location2.l10n_ro_property_stock_valuation_account_id = account

    def _check_transfer(self, product, demand, quantity):
        self._receive(product, self.location1, 10, 40)
        move = self._prepare_move(
            product, self.location1, self.location2, demand, quantity
        )
        move._action_done()
        self.assertEqual(move.l10n_ro_move_type, "internal_transfer")
        self.assertAlmostEqual(move.quantity, quantity)
        self.assertAlmostEqual(move.value, quantity * 40.0)
        for location, sign in ((self.location1, -1), (self.location2, 1)):
            self.assertAlmostEqual(
                self._get_account_balance(
                    move, location.l10n_ro_property_stock_valuation_account_id
                ),
                sign * quantity * 40.0,
            )
        return move

    def test_entry_quantity_of_transfer_over_demand(self):
        move = self._check_transfer(self.product_fifo, 3.0, 5.0)
        self.assertTrue(move.account_move_id)
        for line in move.account_move_id.line_ids:
            self.assertAlmostEqual(line.quantity, 5.0)

    def test_avg_transfer_without_demand(self):
        self._check_transfer(self.product_avg, 0.0, 4.0)

    def test_avg_transfer_over_demand(self):
        self._check_transfer(self.product_avg, 3.0, 5.0)

    def test_avg_transfer_after_transfer_over_demand(self):
        """The cost of the source warehouse counts the quantity moved too."""
        self._check_transfer(self.product_avg, 3.0, 5.0)
        move = self._prepare_move(self.product_avg, self.location1, self.location2, 2.0)
        move._action_done()
        self.assertAlmostEqual(move.value, 80.0)

    def test_avg_transfer_over_demand_with_its_reception(self):
        """The transfer is valued again after the reception validated with it,
        still for the quantity moved."""
        product = self.product_avg
        self._receive(product, self.location1, 10, 40)
        product.standard_price = 100.0
        reception = self._prepare_move(
            product,
            self.env.ref("stock.stock_location_suppliers"),
            self.location1,
            10.0,
        )
        transfer = self._prepare_move(product, self.location1, self.location2, 3.0, 5.0)
        (reception | transfer)._action_done()
        self.assertAlmostEqual(transfer.value, (400.0 + reception.value) / 20.0 * 5.0)
        self.assertAlmostEqual(transfer.fifo_neg_pending_qty, 0.0)

    def test_correct_the_value_of_an_old_transfer(self):
        """A transfer valued at its demand before the fix distorts the cost of
        the source warehouse until the value of the move is corrected."""
        old = self._check_transfer(self.product_avg, 3.0, 5.0)
        old.value = 120.0
        entry = old.account_move_id
        old.value_manual = 200.0
        self.assertAlmostEqual(old.value, 200.0)
        # The entry is not changed: the difference has to be posted manually.
        self.assertEqual(old.account_move_id, entry)
        move = self._prepare_move(self.product_avg, self.location1, self.location2, 2.0)
        move._action_done()
        self.assertAlmostEqual(move.value, 80.0)

    def _receive_after_old_transfer(self, corrected):
        product = self.product_avg
        old = self._check_transfer(product, 3.0, 5.0)
        old.value = 120.0
        if corrected:
            old.value_manual = 200.0
        self._receive(product, self.location1, 10, 40)
        return product.standard_price

    def test_average_cost_after_an_old_transfer(self):
        """Core rebuilds the average cost of the company from all the moves,
        the transfers included: (400 + 120) / 15 = 34.67, then 10 @ 40."""
        self.assertAlmostEqual(self._receive_after_old_transfer(False), 37.33, 2)

    def test_average_cost_after_correcting_an_old_transfer(self):
        self.assertAlmostEqual(self._receive_after_old_transfer(True), 40.0)

    def test_fifo_transfer_without_demand(self):
        self._check_transfer(self.product_fifo, 0.0, 4.0)

    def test_fifo_transfer_over_demand(self):
        self._check_transfer(self.product_fifo, 3.0, 5.0)

    def test_avg_transfer_under_demand_without_backorder(self):
        """The demand stays on the move when the rest is not postponed."""
        self._receive(self.product_avg, self.location1, 10, 40)
        move = self._prepare_move(
            self.product_avg, self.location1, self.location2, 9.0, 4.0
        )
        move._action_done(cancel_backorder=True)
        self.assertAlmostEqual(move.quantity, 4.0)
        self.assertAlmostEqual(move.value, 160.0)

    def test_avg_transfer_after_reception_over_demand(self):
        """The reception was larger than its demand: 12 @ 40, 10 ordered."""
        self.product_avg.standard_price = 40.0
        reception = self._prepare_move(
            self.product_avg,
            self.env.ref("stock.stock_location_suppliers"),
            self.location1,
            10.0,
            12.0,
        )
        reception._action_done()
        self.assertAlmostEqual(reception.value, 480.0)
        move = self._prepare_move(self.product_avg, self.location1, self.location2, 2.0)
        move._action_done()
        self.assertAlmostEqual(move.value, 80.0)

    def test_fifo_transfer_under_demand_without_backorder(self):
        product = self.product_fifo
        self._receive(product, self.location1, 10, 40)
        move = self._prepare_move(product, self.location1, self.location2, 9.0, 4.0)
        move._action_done(cancel_backorder=True)
        self.assertAlmostEqual(move.quantity, 4.0)
        self.assertAlmostEqual(move.value, 160.0)
        product.invalidate_recordset(["total_value"])
        self.assertAlmostEqual(product.total_value, 400.0)

    def test_fifo_delivery_after_transfer_over_demand(self):
        """The whole quantity moved is a layer of the destination."""
        product = self.product_fifo
        self._check_transfer(product, 3.0, 5.0)
        self._receive(product, self.location1, 10, 90)
        customers = self.env.ref("stock.stock_location_customers")
        self._prepare_move(product, self.location2, customers, 5.0)._action_done()
        moves = self._get_moves_from(product, self.location2)
        self.assertAlmostEqual(sum(moves.mapped("quantity")), 5.0)
        self.assertAlmostEqual(self._get_total_value(moves), 200.0)
        self.assertAlmostEqual(sum(moves.mapped("fifo_neg_pending_qty")), 0.0)
