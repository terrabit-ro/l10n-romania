# Copyright (C) 2026 Terrabit
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

import logging

from odoo.tests import tagged

from .common import TestROStockCommon

_logger = logging.getLogger(__name__)


@tagged("post_install", "-at_install")
class TestAVGInternalTransfer(TestROStockCommon):
    """An internal transfer must move the value of the source warehouse.

    The product is received at two different prices in two warehouses with
    different valuation accounts, so that the global average matches neither
    of them. Valuing the transfer at the global average would leave value
    behind in the source warehouse without any quantity to carry it.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Warehouse 2 already has its own valuation account (371001); give
        # warehouse 3 one too, so both ends of the transfer are identifiable
        # warehouses rather than the product's default account.
        cls.account_valuation_wh3 = cls.env.company.account_stock_valuation_id.copy(
            {"code": "371003"}
        )
        cls.location2.write(
            {
                "l10n_ro_property_stock_valuation_account_id": (
                    cls.account_valuation_wh3.id
                )
            }
        )

    def _receive(self, location, qty, price):
        self.test_case(
            {
                "steps": [
                    {
                        "type": "purchase",
                        "currency_id": self.env.company.currency_id,
                        "partner_id": self.supplier_1,
                        "product_id": self.product_avg,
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

    def _transfer(self, location_src, location_dest, qty):
        move = self.env["stock.move"].create(
            {
                "company_id": self.env.company.id,
                "location_id": location_src.id,
                "location_dest_id": location_dest.id,
                "product_id": self.product_avg.id,
                "product_uom": self.product_avg.uom_id.id,
                "product_uom_qty": qty,
            }
        )
        move._action_confirm()
        move._action_assign()
        move._set_quantity_done(qty)
        move.picked = True
        move._action_done()
        return move

    def test_internal_transfer_valued_at_source_warehouse_cost(self):
        self._receive(self.location1, 10.0, 40.0)
        self._receive(self.location2, 10.0, 60.0)

        # The global average is 50, which is the cost of neither warehouse.
        self.assertAlmostEqual(self.product_avg.standard_price, 50.0)

        move = self._transfer(self.location1, self.location2, 10.0)

        self.assertEqual(move.l10n_ro_move_type, "internal_transfer")
        # Without the fix the move is valued at the global average, 500.
        self.assertAlmostEqual(move.value, 400.0)

        # Both legs of the entry are built from that single value, so the
        # source warehouse is emptied of exactly what it held.
        account_move = move.account_move_id
        self.assertTrue(account_move)
        source_lines = account_move.line_ids.filtered(
            lambda line: line.account_id
            == self.location1.l10n_ro_property_stock_valuation_account_id
        )
        self.assertAlmostEqual(sum(source_lines.mapped("balance")), -400.0)

    def test_internal_transfer_without_source_account_keeps_standard_cost(self):
        """No valuation account on the source location: nothing changes.

        Source and destination then share the product's account, so there is
        no per-warehouse cost to follow and the standard behaviour applies.
        """
        self._receive(self.location, 10.0, 40.0)
        self._receive(self.location2, 10.0, 60.0)

        self.assertAlmostEqual(self.product_avg.standard_price, 50.0)
        self.assertFalse(
            self.location.l10n_ro_property_stock_valuation_account_id,
        )

        move = self._transfer(self.location, self.location2, 10.0)

        self.assertEqual(move.l10n_ro_move_type, "internal_transfer")
        self.assertAlmostEqual(move.value, 500.0)

    def test_internal_transfer_out_of_a_negative_warehouse(self):
        """A warehouse holding a negative balance falls back to the standard.

        The per-warehouse cost is the balance over the quantity, so a warehouse
        left by earlier mis-valuations with a negative balance and goods still
        on hand yields a negative cost. Valuing the move at it would make the
        move value negative, which runs the whole entry backwards: the source
        warehouse comes out debited instead of credited, so the transfer
        deepens its negative balance instead of relieving it. There is no cost
        the goods can honestly be taken out at here, so the standard valuation
        is kept.
        """
        self._receive(self.location1, 10.0, 40.0)
        self._receive(self.location2, 10.0, 60.0)
        self.assertAlmostEqual(self.product_avg.standard_price, 50.0)

        # Warehouse 1 still holds the 10 pieces, but an earlier mis-valuation
        # left its balance at -100, i.e. a cost of -10 a piece.
        receipt_move = self.env["stock.move"].search(
            [
                ("product_id", "=", self.product_avg.id),
                ("location_dest_id", "=", self.location1.id),
                ("state", "=", "done"),
            ]
        )
        self.assertTrue(receipt_move)
        receipt_move.value = -100.0

        # Writing that balance off also moves the product's global average,
        # and the average is recomputed again while the transfer is processed,
        # so no particular figure is asserted here: what the fix owes is a
        # positive cost and an entry that runs the right way round.
        move = self._transfer(self.location1, self.location2, 10.0)

        self.assertEqual(move.l10n_ro_move_type, "internal_transfer")
        # Falls back to the standard valuation instead of the negative
        # per-warehouse cost (-10), so the value stays positive. Unguarded,
        # the move came out at -100.
        self.assertGreater(move.value, 0.0)

        # And the entry runs the right way round: the source warehouse is
        # credited for the value of the move. Unguarded, the whole entry ran
        # backwards - the source warehouse came out debited by 100.
        account_move = move.account_move_id
        self.assertTrue(account_move)
        source_lines = account_move.line_ids.filtered(
            lambda line: line.account_id
            == self.location1.l10n_ro_property_stock_valuation_account_id
        )
        self.assertAlmostEqual(sum(source_lines.mapped("balance")), -move.value, 2)

    def test_internal_transfer_counterpart_is_destination_stock_account(self):
        """With ``l10n_ro_stock_account_change`` set the transfer still ends in
        the stock account of the destination location.

        The per-location expense account of the source (607) overwrote the
        counterpart, so each transfer posted Dr 482 / Cr 371.src and
        Dr 607.src / Cr 482 instead of Dr 371.dest / Cr 482.
        """
        self.assertTrue(self.category_marfa_avg.l10n_ro_stock_account_change)
        expense_src = self.location1.l10n_ro_property_account_expense_location_id
        self.assertTrue(expense_src)
        self._receive(self.location1, 10.0, 40.0)

        move = self._transfer(self.location1, self.location2, 4.0)

        self.assertEqual(move.l10n_ro_move_type, "internal_transfer")
        lines = move.account_move_id.line_ids
        self.assertFalse(lines.filtered(lambda line: line.account_id == expense_src))
        dest_lines = lines.filtered(
            lambda line: line.account_id
            == self.location2.l10n_ro_property_stock_valuation_account_id
        )
        self.assertAlmostEqual(sum(dest_lines.mapped("balance")), move.value)

    def _get_compensations(self):
        moves = self.env["stock.move"].search(
            [("product_id", "=", self.product_avg.id)]
        )
        return moves.fifo_neg_compensation_move_ids

    def test_transfer_emptying_location_is_not_negative_stock(self):
        """The goods were on hand: a later reception at another price must not
        change the transfer, nor post a compensation entry."""
        self._receive(self.location1, 6.0, 40.0)

        move = self._transfer(self.location1, self.location2, 6.0)
        self.assertAlmostEqual(move.value, 240.0)
        self.assertAlmostEqual(move.fifo_neg_pending_qty, 0.0)
        self.assertAlmostEqual(move.fifo_neg_origin_value, 0.0)

        self._receive(self.location1, 6.0, 100.0)
        self.assertAlmostEqual(move.value, 240.0)
        self.assertFalse(self._get_compensations())

    def test_transfer_of_most_of_the_stock_is_not_negative_stock(self):
        """What is left in the location (4) is less than what was moved (6)."""
        self._receive(self.location1, 10.0, 40.0)

        move = self._transfer(self.location1, self.location2, 6.0)
        self.assertAlmostEqual(move.fifo_neg_pending_qty, 0.0)

        self._receive(self.location1, 6.0, 100.0)
        self.assertAlmostEqual(move.value, 240.0)
        self.assertFalse(self._get_compensations())

    def test_transfer_over_the_stock_is_compensated(self):
        """Only the quantity really missing (3 of 4) waits for a reception."""
        self._receive(self.location1, 1.0, 40.0)

        move = self._transfer(self.location1, self.location2, 4.0)
        self.assertAlmostEqual(move.value, 160.0)
        self.assertAlmostEqual(move.fifo_neg_pending_qty, 3.0)
        self.assertAlmostEqual(move.fifo_neg_origin_value, 120.0)

        self._receive(self.location1, 3.0, 100.0)
        self.assertAlmostEqual(move.fifo_neg_pending_qty, 0.0)
        # 1 x 40 + 3 x 100
        self.assertAlmostEqual(move.value, 340.0)
        self.assertEqual(len(self._get_compensations()), 1)

    def _prepare_move(self, location_src, location_dest, demand, quantity=None):
        move = self.env["stock.move"].create(
            {
                "company_id": self.env.company.id,
                "location_id": location_src.id,
                "location_dest_id": location_dest.id,
                "product_id": self.product_avg.id,
                "product_uom": self.product_avg.uom_id.id,
                "product_uom_qty": demand,
            }
        )
        move._action_confirm(merge=False)
        move._set_quantity_done(demand if quantity is None else quantity)
        move.picked = True
        return move

    def test_partial_transfer_is_not_negative_stock(self):
        """The demand (10) is over the stock (6), the quantity moved (4) not."""
        self._receive(self.location1, 6.0, 40.0)

        move = self._prepare_move(self.location1, self.location2, 10.0, 4.0)
        move._action_done()

        self.assertAlmostEqual(move.quantity, 4.0)
        self.assertAlmostEqual(move.value, 160.0)
        self.assertAlmostEqual(move.fifo_neg_pending_qty, 0.0)

        self._receive(self.location1, 6.0, 100.0)
        self.assertAlmostEqual(move.value, 160.0)
        self.assertFalse(self._get_compensations())

    def _check_moves_validated_together(self, location_dest):
        """10 on hand, 6 + 6 moved at once: 2 are missing in total."""
        self._receive(self.location1, 10.0, 40.0)
        moves = self._prepare_move(
            self.location1, location_dest, 6.0
        ) | self._prepare_move(self.location1, location_dest, 6.0)
        self.assertEqual(len(moves), 2)
        moves._action_done()
        self.assertAlmostEqual(sum(moves.mapped("fifo_neg_pending_qty")), 2.0)
        self.assertAlmostEqual(sum(moves.mapped("fifo_neg_origin_value")), 80.0)

        # 10 x 40 + 2 x 100
        self._receive(self.location1, 5.0, 100.0)
        self.assertAlmostEqual(sum(moves.mapped("fifo_neg_pending_qty")), 0.0)
        self.assertAlmostEqual(sum(moves.mapped("value")), 600.0)
        self.assertEqual(len(self._get_compensations()), 1)

    def test_deliveries_validated_together_share_the_deficit(self):
        self._check_moves_validated_together(
            self.env.ref("stock.stock_location_customers")
        )

    def test_transfer_and_delivery_validated_together_share_the_deficit(self):
        """The transfers are valued before the other moves of the batch: what
        an already marked transfer takes still counts for the delivery."""
        customers = self.env.ref("stock.stock_location_customers")
        self._receive(self.location1, 10.0, 40.0)
        transfer = self._prepare_move(self.location1, self.location2, 12.0)
        delivery = self._prepare_move(self.location1, customers, 3.0)
        (transfer | delivery)._action_done()
        self.assertAlmostEqual(transfer.fifo_neg_pending_qty, 2.0)
        self.assertAlmostEqual(delivery.fifo_neg_pending_qty, 3.0)

        # 10 x 40 + 5 x 100
        self._receive(self.location1, 8.0, 100.0)
        self.assertAlmostEqual(transfer.value + delivery.value, 900.0)

    def test_two_transfers_and_delivery_validated_together(self):
        """10 on hand, 6 + 6 transferred and 3 delivered at once: 5 missing,
        whatever the order of the moves."""
        customers = self.env.ref("stock.stock_location_customers")
        self._receive(self.location1, 10.0, 40.0)
        delivery = self._prepare_move(self.location1, customers, 3.0)
        moves = delivery
        for _i in range(2):
            moves |= self._prepare_move(self.location1, self.location2, 6.0)
        moves._action_done()
        self.assertAlmostEqual(sum(moves.mapped("fifo_neg_pending_qty")), 5.0)

    def test_transfers_validated_together_share_the_deficit(self):
        self._check_moves_validated_together(self.location2)
