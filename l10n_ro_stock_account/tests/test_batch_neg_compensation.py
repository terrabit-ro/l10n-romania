# Copyright (C) 2026 Terrabit
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

from itertools import permutations

from odoo.tests import tagged

from .common import TestROStockCommon


@tagged("post_install", "-at_install")
class TestBatchNegativeCompensation(TestROStockCommon):
    """A reception and an outgoing move of the same goods validated together.

    The outgoing move is valued first, at the old cost, then corrected by the
    reception. Its journal entry is created at the end, from the corrected
    value: the correction must not be posted a second time.
    """

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env.company.fifo_location_negative_compensation = True
        cls.customers = cls.env.ref("stock.stock_location_customers")
        cls.suppliers = cls.env.ref("stock.stock_location_suppliers")

    def _prepare(self, product, location_src, location_dest, qty, unit_cost=None):
        move = self.env["stock.move"].create(
            {
                "company_id": self.env.company.id,
                "location_id": location_src.id,
                "location_dest_id": location_dest.id,
                "product_id": product.id,
                "uom_id": product.uom_id.id,
                "product_uom_qty": qty,
            }
        )
        move._action_confirm(merge=False)
        move._set_quantity_done(qty)
        move.picked = True
        if unit_cost is not None:
            move.value_manual = unit_cost * qty
        return move

    def _all_moves(self, product):
        return self.env["stock.move"].search([("product_id", "=", product.id)])

    def _balance(self, product, accounts):
        """Posted by the outgoing moves and by their corrections."""
        moves = self._all_moves(product)
        entries = (
            moves.filtered(lambda m: m.is_out).account_move_id
            | moves.fifo_neg_compensation_move_ids
        )
        lines = entries.line_ids.filtered(lambda line: line.account_id in accounts)
        return sum(lines.mapped("balance"))

    def _expense(self, product):
        return self._balance(
            product,
            self._all_moves(product).account_move_id.line_ids.account_id.filtered(
                lambda account: account.code.startswith("607")
            ),
        )

    def _stock(self, product):
        return self._balance(
            product,
            self._all_moves(product).account_move_id.line_ids.account_id.filtered(
                lambda account: account.code.startswith("371")
            ),
        )

    def _check_delivery(self, product, on_hand, reversed_order=False):
        """``on_hand`` pieces at 40, 6 received at 100 and 6 delivered."""
        # The cost of the product before the lot, from another location
        self._prepare(product, self.suppliers, self.location2, 1.0, 40.0)._action_done()
        if on_hand:
            self._prepare(
                product, self.suppliers, self.location1, on_hand, 40.0
            )._action_done()
        reception = self._prepare(product, self.suppliers, self.location1, 6.0, 100.0)
        delivery = self._prepare(product, self.location1, self.customers, 6.0)
        moves = delivery | reception if reversed_order else reception | delivery
        moves._action_done()

        self.assertAlmostEqual(reception.value, 600.0)
        deliveries = self._all_moves(product).filtered(
            lambda m: m.location_dest_id == self.customers
        )
        self.assertAlmostEqual(sum(deliveries.mapped("quantity")), 6.0)
        if product.cost_method == "average":
            # The average cost of the company, with the piece in location2
            received = (1.0 + on_hand) * 40.0 + 600.0
            expected = product.currency_id.round(received / (7.0 + on_hand) * 6.0)
            product.invalidate_recordset()
            self.assertAlmostEqual(received - expected, product.total_value, places=1)
        else:
            expected = on_hand * 40.0 + (6.0 - on_hand) * 100.0
        self.assertAlmostEqual(-sum(deliveries.mapped("value")), expected)
        self.assertAlmostEqual(self._expense(product), expected)
        self.assertAlmostEqual(self._stock(product), -expected)
        self.assertAlmostEqual(sum(deliveries.mapped("fifo_neg_pending_qty")), 0.0)

    def test_average_delivery_with_its_reception(self):
        self._check_delivery(self.product_avg, 0.0)

    def test_average_delivery_with_its_reception_other_order(self):
        self._check_delivery(self.product_avg, 0.0, reversed_order=True)

    def test_average_delivery_partly_on_hand(self):
        self._check_delivery(self.product_avg, 4.0)

    def test_fifo_delivery_with_its_reception(self):
        self._check_delivery(self.product_fifo, 0.0)

    def test_fifo_delivery_partly_on_hand(self):
        self._check_delivery(self.product_fifo, 4.0)

    def _check_transfer(self, product):
        """The transfer takes to the destination the cost of the reception."""
        self._prepare(product, self.suppliers, self.location2, 1.0, 40.0)._action_done()
        reception = self._prepare(product, self.suppliers, self.location1, 6.0, 100.0)
        transfer = self._prepare(product, self.location1, self.location2, 6.0)
        (reception | transfer)._action_done()

        self.assertAlmostEqual(transfer.value, 600.0)
        entries = (
            transfer.account_move_id
            | self._all_moves(product).fifo_neg_compensation_move_ids
        )
        source = self.location1.l10n_ro_property_stock_valuation_account_id
        self.assertTrue(source)
        lines = entries.line_ids.filtered(lambda line: line.account_id == source)
        self.assertAlmostEqual(sum(lines.mapped("balance")), -600.0)
        self.assertAlmostEqual(transfer.fifo_neg_pending_qty, 0.0)

    def test_average_transfer_with_its_reception(self):
        self._check_transfer(self.product_avg)

    def test_fifo_transfer_with_its_reception(self):
        self._check_transfer(self.product_fifo)

    def test_reception_after_the_delivery_is_posted_apart(self):
        """Validated one after the other: a separate correction, as before."""
        for product in (self.product_avg, self.product_fifo):
            with self.subTest(product=product.name):
                self._prepare(
                    product, self.suppliers, self.location2, 1.0, 40.0
                )._action_done()
                delivery = self._prepare(product, self.location1, self.customers, 6.0)
                delivery._action_done()
                first_entry = delivery.account_move_id
                self._prepare(
                    product, self.suppliers, self.location1, 6.0, 100.0
                )._action_done()

                self.assertEqual(delivery.account_move_id, first_entry)
                self.assertEqual(
                    len(self._all_moves(product).fifo_neg_compensation_move_ids), 1
                )
                self.assertAlmostEqual(self._expense(product), 600.0)
                self.assertAlmostEqual(self._stock(product), -600.0)

    def test_reception_corrects_only_once(self):
        """10 delivered with 6 received: 4 wait for the next reception, not for
        the next valuation of the same one (e.g. by its vendor bill)."""
        # FIFO: 6 x 100 + 4 x 40; average: 10 x 100, the cost after the reception
        for product, expected in (
            (self.product_avg, 1000.0),
            (self.product_fifo, 760.0),
        ):
            with self.subTest(product=product.name):
                if product == self.product_fifo:
                    self._prepare(
                        product, self.suppliers, self.location2, 1.0, 40.0
                    )._action_done()
                reception = self._prepare(
                    product, self.suppliers, self.location1, 6.0, 100.0
                )
                delivery = self._prepare(product, self.location1, self.customers, 10.0)
                (reception | delivery)._action_done()
                self.assertAlmostEqual(delivery.fifo_neg_pending_qty, 4.0)
                self.assertAlmostEqual(self._expense(product), expected)

                reception._set_value()
                self.assertAlmostEqual(delivery.fifo_neg_pending_qty, 4.0)
                self.assertAlmostEqual(self._expense(product), expected)

                self._prepare(
                    product, self.suppliers, self.location1, 4.0, 50.0
                )._action_done()
                self.assertAlmostEqual(delivery.fifo_neg_pending_qty, 0.0)
                # 6 x 100 + 4 x 50
                self.assertAlmostEqual(self._expense(product), 800.0)
                self.assertAlmostEqual(self._stock(product), -800.0)

    def test_average_transfer_partly_on_hand(self):
        """The transfer takes the average cost of the location, which already
        includes the reception: 4 x 40 + 6 x 100 over 10 pieces."""
        product = self.product_avg
        self._prepare(product, self.suppliers, self.location1, 4.0, 40.0)._action_done()
        reception = self._prepare(product, self.suppliers, self.location1, 6.0, 100.0)
        transfer = self._prepare(product, self.location1, self.location2, 6.0)
        (reception | transfer)._action_done()

        self.assertAlmostEqual(transfer.fifo_neg_pending_qty, 0.0)
        self.assertAlmostEqual(transfer.value, 456.0)
        source = self.location1.l10n_ro_property_stock_valuation_account_id
        lines = transfer.account_move_id.line_ids.filtered(
            lambda line: line.account_id == source
        )
        self.assertAlmostEqual(sum(lines.mapped("balance")), -456.0)
        self.assertFalse(self._all_moves(product).fifo_neg_compensation_move_ids)

    def _source_balance(self, product):
        """Balance of the outgoing entries on the stock account of the source."""
        return self._balance(
            product, self.location1.l10n_ro_property_stock_valuation_account_id
        )

    def test_average_transfer_partly_compensated(self):
        """12 moved with 4 on hand and 6 received: 2 wait at the cost used."""
        product = self.product_avg
        self._prepare(product, self.suppliers, self.location1, 4.0, 40.0)._action_done()
        reception = self._prepare(product, self.suppliers, self.location1, 6.0, 100.0)
        transfer = self._prepare(product, self.location1, self.location2, 12.0)
        (reception | transfer)._action_done()
        # 12 x 76
        self.assertAlmostEqual(transfer.value, 912.0)
        self.assertAlmostEqual(transfer.fifo_neg_pending_qty, 2.0)
        self.assertAlmostEqual(transfer.fifo_neg_origin_value, 152.0)

        self._prepare(
            product, self.suppliers, self.location1, 2.0, 100.0
        )._action_done()
        # 160 + 600 + 200: all that came in the location went out
        self.assertAlmostEqual(transfer.value, 960.0)
        self.assertAlmostEqual(self._source_balance(product), -960.0)

    def test_average_transfer_after_an_older_deficit(self):
        """The reception first covers the older delivery, then the transfer
        takes what is left, at the cost of the reception."""
        product = self.product_avg
        self._prepare(product, self.suppliers, self.location2, 1.0, 40.0)._action_done()
        delivery = self._prepare(product, self.location1, self.customers, 2.0)
        delivery._action_done()
        self.assertAlmostEqual(delivery.fifo_neg_pending_qty, 2.0)
        reception = self._prepare(product, self.suppliers, self.location1, 6.0, 100.0)
        transfer = self._prepare(product, self.location1, self.location2, 4.0)
        (reception | transfer)._action_done()

        self.assertAlmostEqual(-delivery.value, 200.0)
        self.assertAlmostEqual(transfer.value, 400.0)
        self.assertAlmostEqual(self._source_balance(product), -600.0)

    def test_average_transfer_after_a_delivery(self):
        """Without negative stock: the delivery lowers the value on hand."""
        product = self.product_avg
        self._prepare(
            product, self.suppliers, self.location1, 10.0, 40.0
        )._action_done()
        self._prepare(product, self.location1, self.customers, 5.0)._action_done()
        transfer = self._prepare(product, self.location1, self.location2, 5.0)
        transfer._action_done()
        self.assertAlmostEqual(transfer.value, 200.0)
        self.assertAlmostEqual(self._source_balance(product), -400.0)

    def test_average_transfers_share_the_cost(self):
        """Two transfers with the reception: both at (4 x 40 + 8 x 100) / 12."""
        product = self.product_avg
        self._prepare(product, self.suppliers, self.location1, 4.0, 40.0)._action_done()
        reception = self._prepare(product, self.suppliers, self.location1, 8.0, 100.0)
        first = self._prepare(product, self.location1, self.location2, 6.0)
        second = self._prepare(product, self.location1, self.location2, 6.0)
        (reception | first | second)._action_done()
        self.assertAlmostEqual(first.value, 480.0)
        self.assertAlmostEqual(second.value, 480.0)
        self.assertAlmostEqual(self._source_balance(product), -960.0)

    def test_reception_transfer_and_delivery_in_any_order(self):
        """The goods received at 100 are moved, then delivered, all at once."""
        for product in (self.product_avg, self.product_fifo):
            for transfer_first in (True, False):
                with self.subTest(product=product.name, transfer_first=transfer_first):
                    self._prepare(
                        product, self.suppliers, self.location, 1.0, 40.0
                    )._action_done()
                    out_before = self._expense(product)
                    args = {
                        "transfer": (self.location1, self.location2),
                        "delivery": (self.location2, self.customers),
                    }
                    names = ["transfer", "delivery"]
                    if not transfer_first:
                        names.reverse()
                    moves = {
                        name: self._prepare(product, *args[name], 6.0) for name in names
                    }
                    reception = self._prepare(
                        product, self.suppliers, self.location1, 6.0, 100.0
                    )
                    (moves["transfer"] | moves["delivery"] | reception)._action_done()
                    self.assertAlmostEqual(moves["transfer"].value, 600.0)
                    self.assertAlmostEqual(-moves["delivery"].value, 600.0)
                    self.assertAlmostEqual(self._expense(product) - out_before, 600.0)

    def _check_stock_account(self, product, received):
        """What stays in the stock account is the value of the stock on hand."""
        product.invalidate_recordset()
        self.assertAlmostEqual(received + self._stock(product), product.total_value)

    def test_average_delivery_shares_the_average_cost(self):
        """3 on hand at 40, 6 received at 100 and 6 delivered. With the
        reception first: 6 x (3 x 40 + 6 x 100) / 9. With the delivery first,
        3 pieces remain at 100."""
        for delivery_first, expected in ((False, 480.0), (True, 420.0)):
            for reverse in (False, True):
                with self.subTest(delivery_first=delivery_first, reverse=reverse):
                    product = self.product_avg.copy()
                    self._prepare(
                        product, self.suppliers, self.location1, 3.0, 40.0
                    )._action_done()
                    if delivery_first:
                        delivery = self._prepare(
                            product, self.location1, self.customers, 6.0
                        )
                    reception = self._prepare(
                        product, self.suppliers, self.location1, 6.0, 100.0
                    )
                    if not delivery_first:
                        delivery = self._prepare(
                            product, self.location1, self.customers, 6.0
                        )
                    moves = delivery | reception if reverse else reception | delivery
                    moves._action_done()
                    self.assertAlmostEqual(-delivery.value, expected)
                    self.assertAlmostEqual(self._expense(product), expected)
                    self.assertAlmostEqual(delivery.fifo_neg_pending_qty, 0.0)
                    self._check_stock_account(product, 720.0)

    def test_average_delivery_between_two_receptions(self):
        """The reception after the delivery does not count in its cost, except
        for the pieces still missing."""
        for first_qty, expected in ((6.0, 480.0), (2.0, 370.0)):
            with self.subTest(first_qty=first_qty):
                product = self.product_avg.copy()
                self._prepare(
                    product, self.suppliers, self.location1, 3.0, 40.0
                )._action_done()
                first = self._prepare(
                    product, self.suppliers, self.location1, first_qty, 100.0
                )
                delivery = self._prepare(product, self.location1, self.customers, 6.0)
                second = self._prepare(
                    product, self.suppliers, self.location1, 4.0, 50.0
                )
                (first | delivery | second)._action_done()
                self.assertAlmostEqual(-delivery.value, expected)
                self.assertAlmostEqual(delivery.fifo_neg_pending_qty, 0.0)
                self._check_stock_account(product, 120.0 + first_qty * 100.0 + 200.0)

    def test_average_delivery_partly_compensated(self):
        """2 of the 3 missing pieces come with the delivery, the last one later:
        6 x (3 x 40 + 2 x 100) / 5 = 384, then + 1 x (100 - 64)."""
        product = self.product_avg
        self._prepare(product, self.suppliers, self.location1, 3.0, 40.0)._action_done()
        reception = self._prepare(product, self.suppliers, self.location1, 2.0, 100.0)
        delivery = self._prepare(product, self.location1, self.customers, 6.0)
        (reception | delivery)._action_done()
        self.assertAlmostEqual(-delivery.value, 384.0)
        self.assertAlmostEqual(delivery.fifo_neg_pending_qty, 1.0)
        self._prepare(
            product, self.suppliers, self.location1, 4.0, 100.0
        )._action_done()
        self.assertAlmostEqual(self._expense(product), 420.0)
        self._check_stock_account(product, 720.0)

    def test_average_deliveries_share_the_average_cost(self):
        """6 on hand at 40, 6 received at 100, two deliveries of 6: only the
        second one takes more than the stock, but both cost 6 x 70. Nothing
        stays in the stock account."""
        for reverse in (False, True):
            with self.subTest(reverse=reverse):
                product = self.product_avg.copy()
                self._prepare(
                    product, self.suppliers, self.location1, 6.0, 40.0
                )._action_done()
                reception = self._prepare(
                    product, self.suppliers, self.location1, 6.0, 100.0
                )
                first = self._prepare(product, self.location1, self.customers, 6.0)
                second = self._prepare(product, self.location1, self.customers, 6.0)
                deliveries = second | first if reverse else first | second
                (reception | deliveries)._action_done()
                self.assertAlmostEqual(-first.value, 420.0)
                self.assertAlmostEqual(-second.value, 420.0)
                self.assertAlmostEqual(self._expense(product), 840.0)
                self._check_stock_account(product, 840.0)

    def test_average_delivery_on_hand_with_a_transfer(self):
        """The delivery is covered by the stock, the transfer is not."""
        product = self.product_avg
        self._prepare(product, self.suppliers, self.location1, 6.0, 40.0)._action_done()
        reception = self._prepare(product, self.suppliers, self.location1, 6.0, 100.0)
        delivery = self._prepare(product, self.location1, self.customers, 6.0)
        transfer = self._prepare(product, self.location1, self.location2, 6.0)
        (reception | delivery | transfer)._action_done()
        self.assertAlmostEqual(-delivery.value, 420.0)
        self.assertAlmostEqual(transfer.value, 420.0)
        self.assertAlmostEqual(self._source_balance(product), -840.0)

    def test_average_reception_between_two_deliveries(self):
        """6 on hand at 40; created in this order: a delivery of 6, a reception
        of 6 at 100, a delivery of 6. The first one takes the stock on hand,
        the second one the reception, whatever the order of the validation."""
        for order in permutations(range(3)):
            with self.subTest(order=order):
                product = self.product_avg.copy()
                self._prepare(
                    product, self.suppliers, self.location1, 6.0, 40.0
                )._action_done()
                first = self._prepare(product, self.location1, self.customers, 6.0)
                reception = self._prepare(
                    product, self.suppliers, self.location1, 6.0, 100.0
                )
                second = self._prepare(product, self.location1, self.customers, 6.0)
                moves = (first, reception, second)
                self.env["stock.move"].concat(*(moves[i] for i in order))._action_done()
                self.assertAlmostEqual(-first.value, 240.0)
                self.assertAlmostEqual(-second.value, 600.0)
                self.assertAlmostEqual(self._expense(product), 840.0)
                self._check_stock_account(product, 840.0)
