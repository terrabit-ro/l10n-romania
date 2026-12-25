# Copyright (C) 2025 NextERP Romania
# License AGPL-3.0 or later (http://www.gnu.org/licenses/agpl.html).

import logging
from collections import defaultdict

from odoo import Command, api, fields, models
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)


class StockMove(models.Model):
    _name = "stock.move"
    _inherit = ["stock.move", "l10n.ro.mixin"]

    # Partial composite index that backs the per-location FIFO stack lookup
    # (_run_fifo_get_stack). Cuts ~200ms searches down to ~3-5ms on large
    # histories. Partial WHERE keeps it small.
    _fifo_stack_idx = models.Index(
        "(product_id, location_dest_id, date DESC, id DESC) "
        "WHERE state = 'done' AND is_in = TRUE"
    )
    # Partial index for the negative-stock compensation lookup
    # (_fifo_neg_apply_compensation). Only OUT moves with pending > 0
    # are indexed (typically << total moves).
    _fifo_neg_pending_idx = models.Index(
        "(product_id, location_id, company_id, date, id) "
        "WHERE fifo_neg_pending_qty > 0 AND state = 'done'"
    )

    fifo_neg_pending_qty = fields.Float(
        string="Negative Stock Pending Qty",
        copy=False,
        readonly=True,
        help="Quantity from a FIFO outgoing move that was valued at "
        "standard_price because the location stack was empty. "
        "Compensated FIFO on the next incoming move for the same "
        "(product, location) pair.",
    )
    fifo_neg_origin_value = fields.Monetary(
        string="Negative Stock Initial Value",
        currency_field="company_currency_id",
        copy=False,
        readonly=True,
    )
    fifo_neg_compensation_move_ids = fields.One2many(
        "account.move",
        "fifo_neg_origin_move_id",
        string="Negative Stock Compensation Entries",
        readonly=True,
    )

    def _compute_remaining_qty(self):
        res = super()._compute_remaining_qty()
        ro_fifo_moves = self.filtered(
            lambda move: move.company_id.fifo_per_location
            and move.product_id.cost_method == "fifo"
            and not move.product_id.lot_valuated
        )
        if not ro_fifo_moves:
            return res
        # Share a request-scoped cache across the batch (e.g. list view
        # showing N moves of the same product/location). Reduces one
        # _run_fifo_get_stack call per (product, location) pair instead of
        # one per move. Without this, a 80-row view takes ~4s; with it,
        # under 0.5s for typical groupings.
        cache = self.env.context.get("fifo_stack_cache")
        if cache is None:
            cache = {}
            ro_fifo_moves = ro_fifo_moves.with_context(fifo_stack_cache=cache)
        # Prefetch the location-related fields used inside the loop in one
        # round-trip; avoids one DB hit per move.
        ro_fifo_moves.fetch(["location_dest_id", "product_id"])
        for move in ro_fifo_moves:
            move.remaining_qty = 0
            # The header of the move can point to a parent location while its
            # lines went to one or more sublocations: the lines tell where the
            # goods are.
            locations = move.move_line_ids.location_dest_id
            for location in locations.filtered(lambda loc: loc._should_be_valued()):
                remaining_by_product = move.product_id._get_remaining_moves_ro(
                    location=location
                )
                move.remaining_qty += remaining_by_product.get(move.product_id, {}).get(
                    move, 0
                )
        return res

    def _l10n_ro_get_location_valued_qty(self, location):
        """Valued quantity of the move that went to ``location``: only a part
        of it when the lines of the move go to several locations."""
        self.ensure_one()
        if self.move_line_ids.location_dest_id <= location:
            return self._get_valued_qty()
        lines = self._get_in_move_lines() if self.is_in else self._get_out_move_lines()
        return sum(
            lines.filtered(lambda line: line.location_dest_id == location).mapped(
                "quantity_product_uom"
            )
        )

    def search_remaining_qty(self, operator, value):
        """For companies with ``fifo_per_location``, iterate per location so
        the search result matches the per-location ``remaining_qty`` computed
        by ``_compute_remaining_qty``. Falls back to the base behavior for
        companies that use company-wide FIFO."""
        if operator != "=" or not isinstance(value, bool) or value is not True:
            return super().search_remaining_qty(operator, value)
        ro_companies = self.env.companies.filtered("fifo_per_location")
        if not ro_companies:
            return super().search_remaining_qty(operator, value)
        # Non-RO companies: keep base behavior on those
        other_companies = self.env.companies - ro_companies
        move_ids = []
        if other_companies:
            base_domain = super(
                StockMove, self.with_context(allowed_company_ids=other_companies.ids)
            ).search_remaining_qty(operator, value)
            # base returns [('id', 'in', ids)]
            if base_domain and isinstance(base_domain[0], tuple):
                move_ids += list(base_domain[0][2])

        # RO companies: iterate locations × products
        products = (
            "default_product_id" in self.env.context
            and self.env["product.product"].browse(
                self.env.context["default_product_id"]
            )
            or self.env["product.product"]
        )
        for company in ro_companies:
            company_products = products
            if not company_products:
                company_products = self.env["product.product"].search(
                    [("is_storable", "=", True), ("qty_available", ">", 0)]
                )
            locations = self.env["stock.location"].search(
                [
                    ("is_valued_internal", "=", True),
                    ("company_id", "=", company.id),
                ]
            )
            for location in locations:
                remaining = company_products.with_company(
                    company
                )._get_remaining_moves_ro(location=location)
                for qty_by_move in remaining.values():
                    move_ids.extend(m.id for m in qty_by_move)
        return [("id", "in", list(set(move_ids)))]

    @api.depends("value", "quantity", "product_id.stock_move_ids.value")
    def _compute_remaining_value(self):
        return super()._compute_remaining_value()

    def _action_done(self, cancel_backorder=False):
        # A move that is not picked is not validated: splitting it would take
        # layers from the others and ship the part split off.
        ro_fifo_moves_out = self.filtered(
            lambda m: m.picked
            and m._is_out()
            and m.product_id.cost_method == "fifo"
            and m.company_id.fifo_per_location
            and not m.product_id.lot_valuated
            and m.product_uom.compare(m.quantity, 0) != 0
        )
        # The FIFO stack has to be walked before anything is marked done -
        # `_split_for_fifo_assignment` reads `move.quantity` and the layers
        # still standing at the source location - but the resulting moves must
        # then reach `super()._action_done()` in the *same* call as the rest of
        # the transfer.
        #
        # Validating the non-FIFO moves on their own first (what this used to
        # do) hands core a strict subset of the transfer's moves, and
        # `_create_backorder` moves everything outside that subset - that is,
        # every FIFO move - into a fresh backorder, resetting `picked` to False
        # on the way. The second `_action_done` then found those moves behind
        # core's `moves_todo` filter, which drops anything with `picked` unset,
        # so they stayed `assigned` for good: on a transfer mixing FIFO and
        # non-FIFO products the FIFO goods were never shipped and the stock was
        # never decreased - silently, the operator seeing a validated transfer.
        moves_out_fifo_splitted = self.env["stock.move"]
        if ro_fifo_moves_out:
            moves_out_fifo_splitted = ro_fifo_moves_out._split_for_fifo_assignment()
            for move in moves_out_fifo_splitted:
                move._set_quantity_done(move.quantity)
                move.picked = True
        # The split already valued these moves from the source location stack
        # (``value_manual``, possibly zero for a free layer): tell `_set_value`
        # to keep that value instead of walking the stack again once the stock
        # has left the location.
        valued_ids = (ro_fifo_moves_out | moves_out_fifo_splitted).ids
        if valued_ids:
            self = self.with_context(  # noqa: PLW0642
                l10n_ro_fifo_valued_move_ids=valued_ids
            )
        # The moves validated together get their entry only after all of them
        # are valued: see `_fifo_neg_apply_compensation`.
        self = self.with_context(  # noqa: PLW0642
            l10n_ro_validating_move_ids=(self | moves_out_fifo_splitted).ids,
            l10n_ro_avg_opening=self._fifo_neg_get_avg_opening(),
        )
        return super(StockMove, self | moves_out_fifo_splitted)._action_done(
            cancel_backorder=cancel_backorder
        )

    def _set_value(self, correction_quantity=None):
        ro_fifo_out_moves = self.filtered(
            lambda move: move.company_id.fifo_per_location
            and move._is_out()
            and move.product_id.cost_method == "fifo"
            and not move.product_id.lot_valuated
        )
        res = super(StockMove, self - ro_fifo_out_moves)._set_value(
            correction_quantity=correction_quantity
        )
        if ro_fifo_out_moves:
            valued_ids = set(self.env.context.get("l10n_ro_fifo_valued_move_ids", ()))
            for move in ro_fifo_out_moves:
                if correction_quantity:
                    # Quantity edited after validation: value the correction at
                    # the move's current unit value (the FIFO layers were
                    # already consumed at validation), like base Odoo does.
                    previous_qty = move.quantity - correction_quantity
                    if previous_qty:
                        move.value += move.value / previous_qty * correction_quantity
                    continue
                if move.id in valued_ids or move.value_manual:
                    move.value = move.value_manual
                    continue
                # Not valued by the split (e.g. a move created already done):
                # consume from the stack of the location the goods leave.
                value = 0
                for move_line in move.move_line_ids:
                    value += move.product_id._run_fifo_value(
                        move_line.quantity_product_uom,
                        lot=move_line.lot_id,
                        at_date=move.date,
                        location=move_line.location_id,
                    )
                move.value = value
        # AVG: mark outgoing moves that consumed more than the on-hand qty
        # at the source location, so they get compensated on the next IN.
        # For FIFO this is handled by the explicit split into FIFO layers.
        # Only before the move is done: an internal transfer is also an
        # incoming move, so core values it a second time after validation, when
        # the on-hand qty no longer includes what it has just taken out.
        avg_out_moves = self.filtered(
            lambda m: m.state != "done"
            and m.company_id.fifo_per_location
            and m.company_id.fifo_location_negative_compensation
            and m._is_out()
            and m.product_id.cost_method == "average"
            and not m.product_id.lot_valuated
        )
        # The internal transfers are valued on their own before the outgoing
        # moves validated with them, so some can be marked already: what they
        # found in the stock comes off first, and they are not marked again.
        # The others go in the order in which core computes the average cost:
        # validated together, they all get the same date, so by id.
        avg_out_moves = avg_out_moves.sorted(
            lambda m: (not m.fifo_neg_pending_qty, m.id)
        )
        available = {}
        for move in avg_out_moves:
            valued_qty = move._get_valued_qty()
            if not valued_qty:
                continue
            quantity = sum(move._get_out_move_lines().mapped("quantity_product_uom"))
            # Deficit = how much of this OUT exceeded the on-hand stock at
            # the source. qty_available is measured BEFORE state=done, so it
            # does not include the effect of any move of this batch: the moves
            # validated together consume the same stock one after the other.
            key = (move.company_id, move.product_id, move.location_id)
            if key not in available:
                available[key] = (
                    move.product_id.with_company(move.company_id)
                    .with_context(location=move.location_id.id)
                    .qty_available
                )
            if move.fifo_neg_pending_qty:
                available[key] -= quantity - move.fifo_neg_pending_qty
                continue
            deficit = quantity - max(0, available[key])
            available[key] -= quantity
            if move.product_id.uom_id.compare(deficit, 0) <= 0:
                continue
            unit_price = move.value / valued_qty
            move.write(
                {
                    "fifo_neg_pending_qty": deficit,
                    "fifo_neg_origin_value": unit_price * deficit,
                }
            )
        # Negative stock compensation on incoming moves (FIFO and AVG).
        ins = self.filtered(
            lambda m: m.company_id.fifo_per_location
            and m.company_id.fifo_location_negative_compensation
            and m.is_in
            and m.product_id.cost_method in ("fifo", "average")
            and not m.product_id.lot_valuated
        )
        ins = ins.with_context(
            l10n_ro_avg_revalued_ids=ins._fifo_neg_revalue_avg_deliveries()
        )
        for move in ins._fifo_neg_sort_by_source():
            if move.is_out and move.product_id.cost_method == "average":
                # An internal transfer hands over the cost of its source, which
                # the incoming moves before it can have changed.
                move.value = move.sudo()._get_value()
            move._fifo_neg_apply_compensation()
        return res

    def _fifo_neg_sort_by_source(self):
        """Incoming moves in the order the goods go through the locations: a
        transfer comes after the moves that bring goods to its source. The
        receptions go by date and creation, as in the average cost."""
        todo = self.sorted(lambda move: (bool(move.is_out), move.date, move.id))
        result = self.browse()
        while todo:
            move = next(
                (
                    move
                    for move in todo
                    if not (todo - move).filtered(
                        lambda m, move=move: m.product_id == move.product_id
                        and m.location_dest_id == move.location_id
                    )
                ),
                todo[0],  # goods going round in a circle
            )
            result |= move
            todo -= move
        return result

    def _fifo_neg_get_avg_opening(self):
        """Quantity and average cost of the products before the validation, by
        company and product."""
        opening = {}
        for move in self:
            product = move.product_id.with_company(move.company_id)
            key = (move.company_id.id, product.id)
            if (
                key not in opening
                and move.company_id.fifo_per_location
                and move.company_id.fifo_location_negative_compensation
                and product.cost_method == "average"
                and not product.lot_valuated
            ):
                opening[key] = (
                    product._with_valuation_context().qty_available,
                    product.standard_price,
                )
        return opening

    def _fifo_neg_revalue_avg_deliveries(self):
        """Value again the average cost deliveries validated together with these
        incoming moves, at the average cost after the receptions. Returns their
        ids.

        Only for the products of which a move took more than the stock on hand,
        but then for all their deliveries: what one of them leaves out would
        stay in the stock account.

        Core rebuilds the average cost from the moves ordered by date and id.
        Only the receptions before the delivery in that order count, otherwise
        the stock account would not keep the value of the remaining stock. The
        ones after it correct the delivery like any later reception."""
        opening = self.env.context.get("l10n_ro_avg_opening") or {}
        batch = self.browse(self.env.context.get("l10n_ro_validating_move_ids", ()))
        batch = (
            batch.exists()
            .filtered(lambda m: m.state == "done")
            .sorted(lambda m: (m.date, m.id))
        )
        revalued_ids = []
        for company, product in {(m.company_id, m.product_id) for m in self}:
            if (company.id, product.id) not in opening:
                continue
            moves = batch.filtered(
                lambda m, company=company, product=product: m.company_id == company
                and m.product_id == product
            )
            if not any(moves.mapped("fifo_neg_pending_qty")):
                continue
            quantity, cost = opening[company.id, product.id]
            has_reception = False
            for move in moves:
                # A transfer does not change the quantity of the company
                if move.is_in == move.is_out:
                    continue
                move_qty = move._get_valued_qty()
                if not move_qty:
                    continue
                if move.is_in:
                    # Same rule as `_run_average_batch`
                    if quantity > 0:
                        cost = (quantity * cost + move.value) / (quantity + move_qty)
                    else:
                        cost = move.value / move_qty
                    quantity += move_qty
                    has_reception = True
                    continue
                quantity -= move_qty
                if not has_reception or move.account_move_id:
                    continue
                move.write(
                    {
                        "value": cost * move_qty,
                        "fifo_neg_origin_value": cost * move.fifo_neg_pending_qty,
                    }
                )
                revalued_ids.append(move.id)
        return revalued_ids

    def _fifo_neg_revalue_avg_transfer(self, compensated_qty):
        """Value an internal transfer of an average cost product at the cost of
        its source after the reception it is validated with."""
        self.ensure_one()
        valued_qty = self._get_valued_qty()
        value = self.sudo()._get_value()
        pending_qty = self.fifo_neg_pending_qty - compensated_qty
        self.write(
            {
                "value": value,
                "fifo_neg_pending_qty": pending_qty,
                "fifo_neg_origin_value": value / valued_qty * pending_qty
                if valued_qty
                else 0,
            }
        )

    def _get_value_from_origin_move(
        self,
        quantity,
        forced_std_price=False,
        at_date=False,
        ignore_manual_update=False,
    ):
        if self.move_orig_ids:
            # A move can come from several origins (e.g. the second step of a
            # reception received in two batches): take the unit value over all
            # of them, not the first one only.
            origin_value = origin_qty = 0.0
            for move_origin in self.move_orig_ids:
                origin_data = move_origin._get_value_data(
                    forced_std_price=forced_std_price,
                    at_date=at_date,
                    ignore_manual_update=ignore_manual_update,
                )
                origin_value += origin_data["value"]
                origin_qty += origin_data["quantity"]
            proportion = quantity / origin_qty if origin_qty else 0
            return {
                "value": proportion * origin_value,
                "quantity": quantity,
                "description": self.env._(
                    "Value based on origin move %(reference)s",
                    reference=", ".join(
                        filter(None, self.move_orig_ids.mapped("reference"))
                    ),
                ),
            }
        return {}

    def _get_value_from_std_price(self, quantity, std_price=False, at_date=None):
        res = super()._get_value_from_std_price(
            quantity=quantity, std_price=std_price, at_date=at_date
        )
        ro_fifo_move_with_origin = self.filtered(
            lambda move: move.company_id.fifo_per_location
            and move.product_id.cost_method == "fifo"
            and not move.product_id.lot_valuated
            and move.move_orig_ids
            and quantity
        )
        if ro_fifo_move_with_origin:
            res = ro_fifo_move_with_origin._get_value_from_origin_move(
                quantity=quantity, at_date=at_date
            )
        return res

    def _split_for_fifo_assignment(self):
        """Splits moves based on FIFO list coming from product
        _run_fifo_layers."""
        # The FIFO stack must be walked for what this move is actually
        # shipping right now - `move.quantity` (what's picked, the same
        # quantity core's own `_create_backorder` compares against
        # `product_uom_qty` to decide what goes to a backorder) - not for
        # `product_uom_qty`/`product_qty`, the *ordered* demand. When an
        # operator ships less than ordered (reducing `quantity` so the rest
        # backorders, the normal Odoo workflow), `product_uom_qty` stays at
        # the full order on purpose. Consuming/valuing against it here
        # would draw FIFO layers - and split off an extra stock.move - for
        # the un-shipped remainder too, shipping the full original demand
        # regardless of what was actually picked.
        self.invalidate_recordset(["product_uom_qty", "quantity", "product_qty"])
        fifo_split_vals_list = []
        # The stock and the layers do not change until the moves are done: what
        # the moves before took from the same location has to be skipped.
        consumed = defaultdict(float)
        for move in self:
            quantity_to_ship = move.product_uom._compute_quantity(
                move.quantity, move.product_id.uom_id, round=False
            )
            key = (move.company_id, move.product_id, move.location_id)
            # The goods of another owner are not in the layers: they neither
            # take from them nor come after the own goods.
            own_qty = sum(
                move.move_line_ids.filtered(
                    lambda line: line.picked
                    and not line._should_exclude_for_valuation()
                ).mapped("quantity_product_uom")
            )
            skip_qty = consumed[key] if own_qty else 0.0
            fifo_list = move.product_id.with_context(
                location=move.location_id.ids
            )._run_fifo_layers(skip_qty + quantity_to_ship, location=move.location_id)
            fifo_list = self._l10n_ro_skip_fifo_quantity(
                move.product_id, fifo_list, skip_qty
            )
            consumed[key] += own_qty
            quantity = quantity_to_ship
            vals_before = len(fifo_split_vals_list)
            while quantity >= move.quantity and fifo_list:
                fifo_split_vals_list, quantity = self._l10n_ro_process_fifo_split(
                    move, fifo_list, quantity, fifo_split_vals_list
                )
            # Safety net: whatever's left on `move` plus whatever got split
            # off of it must add up to what this move is actually shipping
            # (`quantity_to_ship`), not more, not less. If it doesn't, stop
            # instead of silently shipping/valuing the wrong amount -
            # nothing has been marked done yet at this point.
            split_qty_for_move = sum(
                vals.get("quantity", 0.0) for vals in fifo_split_vals_list[vals_before:]
            )
            accounted_for = move.quantity + split_qty_for_move
            if move.product_uom.compare(accounted_for, quantity_to_ship):
                raise UserError(
                    self.env._(
                        "Verificare de consistență FIFO eșuată la transferul"
                        " %(picking)s, produsul %(product)s: se livrează"
                        " %(shipping)s dar %(accounted)s a fost procesat la"
                        " validare. Nimic nu a fost livrat încă - anulează și"
                        " reia operația (verifică rezervarea/cantitatea).",
                        picking=move.picking_id.display_name,
                        product=move.product_id.display_name,
                        shipping=quantity_to_ship,
                        accounted=accounted_for,
                    )
                )
        if fifo_split_vals_list:
            fifo_splitted_moves = self.env["stock.move"].create(fifo_split_vals_list)
            fifo_splitted_moves.write({"state": "assigned"})
            return fifo_splitted_moves
        return self.env["stock.move"]

    @api.model
    def _l10n_ro_skip_fifo_quantity(self, product, fifo_list, quantity):
        """Slices of ``fifo_list`` left after ``quantity`` is taken from its
        beginning; the slice it ends in is kept in part."""
        result = []
        for fifo_item in fifo_list:
            item_qty = fifo_item["quantity"]
            if product.uom_id.compare(quantity, 0) <= 0:
                result.append(fifo_item)
                continue
            left_qty = item_qty - quantity
            quantity -= item_qty
            if product.uom_id.compare(left_qty, 0) > 0:
                result.append(
                    dict(
                        fifo_item,
                        quantity=left_qty,
                        value=fifo_item["value"] * left_qty / item_qty,
                    )
                )
        return result

    @api.model
    def _l10n_ro_update_fifo_move(self, fifo_item, move):
        """Updates the move based on FIFO item."""
        if move:
            move._set_quantity_done(move.quantity)

    @api.model
    def _l10n_ro_process_fifo_split(
        self, move, fifo_list, quantity, fifo_split_vals_list
    ):
        """Processes the FIFO split for a given move."""
        fifo_item = fifo_list.pop(0)
        fifo_quantity = fifo_item["quantity"]
        # A slice with nothing left to consume (a stack move with zero valued
        # quantity, or a rounding residue) carries no value and cannot become
        # a stock move: ``_split`` returns no values for a quantity that is
        # zero at the UoM rounding. Drop it and keep consuming the next one.
        if move.product_id.uom_id.compare(fifo_quantity, 0) <= 0:
            return fifo_split_vals_list, quantity
        if move.product_id.uom_id.compare(fifo_quantity, quantity) < 0:
            new_move_vals_list = move._split(fifo_quantity)
            if not new_move_vals_list:
                # Nothing could be split off; leave the quantity on the
                # original move instead of losing it.
                return fifo_split_vals_list, quantity
            new_move_vals_list[0].update(
                {
                    "value_manual": fifo_item["value"],
                    "price_unit": fifo_item["value"] / fifo_quantity,
                }
            )
            quantity -= fifo_quantity
            move.quantity = quantity
        else:
            quantity = 0
            move_vals = {
                "value_manual": fifo_item["value"] / fifo_quantity * move.quantity,
                "price_unit": fifo_item["value"] / fifo_quantity,
            }
            # No-split case: the whole move is on negative stock (forced value).
            # Mark it for compensation on the next incoming move.
            if (
                not fifo_item.get("move_id")
                and move.company_id.fifo_location_negative_compensation
            ):
                unit = fifo_item["value"] / fifo_quantity if fifo_quantity else 0
                move_vals["fifo_neg_pending_qty"] = move.quantity
                move_vals["fifo_neg_origin_value"] = unit * move.quantity
            move.write(move_vals)
            new_move_vals_list = []
            if fifo_item:
                move._l10n_ro_update_fifo_move(fifo_item, move)
        if new_move_vals_list:
            for new_move_vals in new_move_vals_list:
                self._l10n_ro_update_fifo_split_move_vals(
                    move, new_move_vals, fifo_item, fifo_quantity
                )
        fifo_split_vals_list += new_move_vals_list
        return fifo_split_vals_list, quantity

    @api.model
    def _l10n_ro_update_fifo_split_move_vals(
        self, move, new_move_vals, fifo_item, fifo_quantity
    ):
        """Updates the move vals for a FIFO split move."""
        new_move_vals["picking_id"] = move.picking_id.id
        new_move_vals["quantity"] = fifo_quantity
        new_move_vals["date"] = move.date
        # Mark split moves generated from a 'forced value' (negative stock on
        # the location) so they get compensated on the next incoming move.
        if (
            not fifo_item.get("move_id")
            and move.company_id.fifo_location_negative_compensation
        ):
            new_move_vals["fifo_neg_pending_qty"] = fifo_quantity
            new_move_vals["fifo_neg_origin_value"] = fifo_item["value"]

    # ------------------------------------------------------------------
    # Negative stock compensation
    # ------------------------------------------------------------------
    def _fifo_neg_apply_compensation(self):
        """Allocate the current incoming move's value over previous outgoing
        moves with ``fifo_neg_pending_qty > 0`` on the same
        (product, location_dest_id) pair and emit a correction accounting
        entry for the price difference.

        Idempotent: if this incoming move has already generated compensation
        entries (e.g. _set_value is re-called when the invoice is posted),
        we return immediately to avoid doubling the effect."""
        self.ensure_one()
        if self.sudo().fifo_neg_compensation_move_ids:
            return
        location = self.location_dest_id
        if not location._should_be_valued():
            return
        valued_qty = self._get_valued_qty()
        if not valued_qty or not self.value:
            return
        pending_moves = self.env["stock.move"].search(
            [
                ("product_id", "=", self.product_id.id),
                ("location_id", "=", location.id),
                ("company_id", "=", self.company_id.id),
                ("fifo_neg_pending_qty", ">", 0),
                ("state", "=", "done"),
                ("date", "<=", self.date),
            ],
            order="date, id",
        )
        if not pending_moves:
            return
        validating_ids = self.env.context.get("l10n_ro_validating_move_ids", ())
        revalued_ids = self.env.context.get("l10n_ro_avg_revalued_ids", ())
        in_price = self.value / valued_qty
        remaining_in_qty = valued_qty
        line_vals = []
        for out_move in pending_moves:
            if remaining_in_qty <= 0:
                break
            consume_qty = min(out_move.fifo_neg_pending_qty, remaining_in_qty)
            if not consume_qty:
                continue
            # Validated together with this reception: the entry of the move is
            # not posted yet and will take its corrected value.
            same_batch = out_move.id in validating_ids and not out_move.account_move_id
            if (
                same_batch
                and out_move.is_in
                and out_move.product_id.cost_method != "fifo"
            ):
                out_move._fifo_neg_revalue_avg_transfer(consume_qty)
                remaining_in_qty -= consume_qty
                continue
            unit_origin = (
                out_move.fifo_neg_origin_value / out_move.fifo_neg_pending_qty
                if out_move.fifo_neg_pending_qty
                else 0
            )
            old_value_for_qty = unit_origin * consume_qty
            new_value_for_qty = in_price * consume_qty
            delta = new_value_for_qty - old_value_for_qty
            if (
                same_batch
                and out_move.id in revalued_ids
                and (self.is_out or (self.date, self.id) < (out_move.date, out_move.id))
            ):
                # Already at the average cost that includes these goods
                delta = 0
            out_move.write(
                {
                    "value": out_move.value + delta,
                    "fifo_neg_pending_qty": out_move.fifo_neg_pending_qty - consume_qty,
                    "fifo_neg_origin_value": out_move.fifo_neg_origin_value
                    - old_value_for_qty,
                }
            )
            remaining_in_qty -= consume_qty
            if self.company_id.currency_id.is_zero(delta):
                continue
            if same_batch:
                if out_move.is_in:
                    # Valued again as incoming, a FIFO transfer would go back to
                    # the value of the split: keep the corrected one on it.
                    self.env["product.value"].sudo().with_context(
                        l10n_ro_skip_set_value=True
                    ).create(
                        {
                            "move_id": out_move.id,
                            "value": out_move.value,
                            "company_id": out_move.company_id.id,
                            "description": self.env._(
                                "Negative stock compensation %s",
                                self.reference or self.name,
                            ),
                        }
                    )
                continue
            line_vals += self._fifo_neg_build_adjust_lines(out_move, delta, consume_qty)
        if not line_vals:
            return
        journal = self.company_id.account_stock_journal_id
        if not journal:
            _logger.warning(
                "FIFO compensation: missing stock journal on company %s",
                self.company_id.display_name,
            )
            return
        adjust = (
            self.env["account.move"]
            .sudo()
            .create(
                {
                    "ref": self.env._(
                        "Negative stock compensation %s",
                        self.reference or self.name,
                    ),
                    "journal_id": journal.id,
                    # Same rule as the stock entries of core.
                    "date": self.env.context.get("force_period_date")
                    or fields.Date.context_today(self),
                    "fifo_neg_origin_move_id": self.id,
                    "line_ids": [Command.create(v) for v in line_vals],
                }
            )
        )
        adjust._post()
        return adjust

    def _fifo_neg_build_adjust_lines(self, out_move, delta, quantity):
        """Journal lines for the negative stock correction of ``out_move``.

        The correction posts on the same accounts as the entry of the outgoing
        move itself (by ``l10n_ro_move_type``): 607 / 371 for a delivery, the
        consumption account for a consumption, 371 destination / 482 / 371
        source for an internal transfer, and so on. A positive delta (move
        undervalued) adds to that entry; a negative one reverses it in red
        (storno), like every other entry of the module."""
        account_list = out_move._get_l10n_ro_move_type_account_list()
        if not account_list:
            return []
        lines = out_move._get_l10n_ro_move_line_vals_list(
            account_list, [], forced_value=delta
        )
        label = self.env._(
            "FIFO location compensation: %(product)s / %(loc)s",
            product=out_move.product_id.display_name,
            loc=out_move.location_id.display_name,
        )
        for line in lines:
            line.update({"name": label, "quantity": quantity})
        return lines
