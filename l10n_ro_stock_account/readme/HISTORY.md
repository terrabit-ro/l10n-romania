## 20.0.1.16.0

- Fix internal transfers posting on the expense account when the product
  category does not change accounts per location
  (`l10n_ro_stock_account_change` unset). The counterpart of an internal
  transfer was switched to a stock account only for categories with that flag,
  so on the others it stayed 607: each valued transfer posted Dr 482 / Cr 371 and
  Dr 607 / Cr 482, net Dr 607 / Cr 371, and the stock account drifted away from
  the stock valuation. The goods now stay on the stock account of the category
  and the transfer posts nothing. The stock accounts of the locations are
  ignored for such a category, as in its receptions and deliveries.
- Set the company stock transfer account (482) on the databases where it is
  missing. In 18.0 a transfer through a transit location without that account
  fell back on the valuation account of the transit location; since 19.0 the
  account is read only from the company, so validating such a transfer failed
  with a missing debit account. The end-migration fills it on every Romanian
  company that has none, from the transit location account when it is a 482
  one, else 482. A transit location with another account is written in the log:
  goods in transit during the update entered that account and leave from 482.
  It is for the databases that skipped 19.0.1.14.0, or are on 20.0 already; an
  account already set is not changed.

Entries already posted are not changed. Check after the update, for the
categories without `l10n_ro_stock_account_change`:

- The internal transfers with an entry on 607. The value was taken out of the
  stock account at the transfer and, when the goods were sold, once more at the
  delivery, so the correction is needed for the sold goods too: Dr 371 / Cr 607
  in the current year, normally Dr 371 / Cr 1174 for a closed one. Do not correct
  again a difference already settled at an inventory. Ask the accountant for the
  account and the period of the correction.
- The databases coming from 19.0.1.15.0 or later, where a transfer to a location
  with its own stock account posted Dr 371.location / Cr 371 although the
  deliveries from there use the account of the category. That balance does not
  close by itself: move it back with Dr 371 / Cr 371.location. When the location
  must have its own account, set `l10n_ro_stock_account_change` on the category
  and move the balance of the goods in stock.

**Known limitation:** a direct transfer between two warehouses uses only the
fiscal position of the source warehouse. When the fiscal position of a warehouse
changes the stock account, transfer the goods through a transit location.

## 20.0.1.15.5

- Fix the FIFO cost of moves of the same product validated together from the same
  location: each of them was valued from the first layer. With 4 @ 10 and 5 @ 20
  in stock, two deliveries of 4 posted 80 instead of 120. What they took together
  over the stock was not marked as negative stock and never compensated.
- Fix the internal transfers whose quantity moved is not the demand of the move:
  - for average cost products the demand was valued: a transfer without demand
    had no value and no entry, a larger one was undervalued, and one done in part
    without a backorder was overvalued;
  - for FIFO products the value was correct, but the layer in the destination had
    the demand as quantity, so a later delivery from there could get a wrong cost
    or be marked as negative stock.
- The cost of the source warehouse, used for the transfers of average cost
  products, and the quantity on the stock entries are also based on the quantity
  moved. After a reception larger than its demand the cost was too high.

Moves already done and the entries already posted are not changed. Check after
the update:

- Deliveries and consumptions of the same FIFO product validated together before
  the update: compare the current stock value with the stock account and correct
  the difference manually.
- Transfers of the same FIFO product validated together before the update: correct
  the value of the transfer itself (Adjust Valuation) and post the difference
  between the two stock accounts, not on the expense account. When both locations
  have the same stock account no entry is needed.
- Done internal transfers of average cost products with a quantity different from
  the demand. Correct them before the next reception or transfer of the product, in
  any warehouse: their old value, now divided by the real quantity, changes the
  cost of the source and of the destination warehouse and the average cost of the
  company. After 10 @ 40 and an old transfer of 5 valued 120, the source warehouse
  holds 280 for 5, so the next transfer goes out at 56 each, and the average cost
  becomes 34.67 at the next valuation. Correct the value of the move itself (Adjust
  Valuation) and post the difference between the two stock accounts manually: the
  journal entry alone does not change the cost, and the value does not change the
  entry.
- Outgoing moves (deliveries, consumptions, transfers, returns) of FIFO products
  from the destination of such transfers, with a negative stock pending quantity
  larger than the real shortage. Before the next reception, reduce the pending
  quantity to the real shortage and the initial value in proportion, both to zero
  only if all the goods were on hand. Otherwise the reception posts a compensation
  entry for goods that were not missing. After an old transfer of 5 @ 40 with a
  demand of 3, a delivery of 7 was marked with 4 missing instead of 2: change 4 to
  2 and 160 to 80. The two fields are read-only in the form: use a server action or
  a script. Check the value of these moves as well. The FIFO stock value of the
  destination can also change without a journal entry.

For the errors of a closed financial year, ask the accountant for the account and
the period of the correction.

## 20.0.1.15.4

- Fix the value of a product (`total_value`) and the remaining quantity of its
  incoming moves being zero when the stock sits in a sublocation while the
  header of the move still points to the parent location, as on moves done
  before the header was aligned with its lines, or moves whose lines go to
  several sublocations. The per-location FIFO now takes the location of the
  goods from the move lines. A move split over several sublocations counts in
  each of them only with the quantity that went there.
- Fix the negative stock pending quantity of the moves of average cost products,
  which the next reception compensates with a journal entry:
  - an internal transfer over the stock on hand was marked with an initial value
    of zero, so the compensation posted the whole value of the reception instead
    of the price difference;
  - a transfer moving less than its demand was marked although the goods were on
    hand;
  - a done move valued again after the location went negative took over a deficit
    that was not its own;
  - moves of the same product validated together were each marked with the whole
    deficit.

  The deficit is now found once, before the validation. Moves already marked and
  the entries already posted are not changed.
- Fix the cost posted twice when a reception and an outgoing move of the same
  goods are validated together and the outgoing move is over the stock on hand
  (FIFO and average cost). The outgoing move was corrected with the price of the
  reception, the correction was posted, and then its own entry was created from
  the corrected value: 6 pieces at the old cost of 40, received at 100, gave 960
  on 607 / 371 instead of 600. The moves validated together now get the
  correction only in their own entry. Entries already posted are not changed.
- Fix the value of an internal transfer of an average cost product from a
  location with its own stock account, after goods had left that location. In
  Odoo 20 the value of an outgoing move is negative and was added to the value
  on hand instead of lowering it: 10 received at 40, 5 delivered, then 5 moved
  gave 600 instead of 200. The transfers already done are not changed: check
  them on the databases already used on 20.0.
- An average cost transfer validated together with the receptions of its source
  is valued after them, and what is still missing waits at that same cost.
- A delivery of an average cost product that takes more than the stock on hand,
  validated together with the reception, gets the average cost after the
  reception for its whole quantity, as on 19.0: 3 on hand at 40, 6 received at
  100 and 6 delivered cost 480, not 420. The stock account keeps the value of the
  remaining stock. The average is the one of the company, not of the warehouse.
  The other deliveries of the product in the same validation get the same cost.
  A reception created after the delivery corrects only the missing pieces, in
  the order in which Odoo computes the average cost.
- Fix the 19.0.0.1.0 migration script marking `l10n_ro_stock_account_notice` as
  installed on databases where the module was not installed, so Odoo logged "Some
  modules are not loaded" at every start. A new migration script uninstalls the
  module on the databases already left in that state.

## 20.0.1.15.3

- Fix the stock account kept on a delivery, consumption, inventory loss or
  return to supplier from a location with its own stock account
  (`l10n_ro_stock_account_change`). These moves kept the account of the
  category: the storage sheet (`l10n_ro_stock_report`) took the goods out of 371
  while they had entered, for example, on 371.11. The account now follows
  the rules of the journal entry (location, category and its parents, fiscal
  position of the warehouse). It is no longer searched in the posted entry by
  value, which could pick 327 on a reception in progress or the account of
  another product with the same value.
- The transfer account of a stock move (`l10n_ro_transfer_account_id`) is set
  only on moves between two stock locations (internal or transit), and the
  accounts of the locations are used on a transfer only when the category allows
  it, as in the journal entries.
- The account of a move follows the location changed by a putaway rule.
- The journal entries are not changed.
- **Known limitation:** moves already done are not changed. Where locations have
  their own stock account, the goods received before this version stay on the
  account of the category, while they are delivered from now on from the account
  of the location. Per account, the storage sheet can then show a negative
  balance on the location account and a leftover on the category account; the
  total per product and location stays right. Correct the history separately, per
  database, after validation.

## 20.0.1.15.2

- Fill the value of a dropship move only while the move is validated, when its
  valuation entry is posted (forward port of the 19.0 fix for vendor bills
  posted again). On 20.0 a dropship move is not linked to the vendor bill, so
  the bill does not reach it; the guard keeps any other caller of `_set_value`
  from filling a historical zero value without a journal entry.

## 20.0.1.15.1

- Fix the stock entries of Romanian moves being booked a second time when a
  vendor bill revalues them (e.g. 371 and 408 doubled on a notice reception).
  Since odoo/odoo@501a537 core updates the journal entry of a move after
  every revaluation, taking `_get_account_move_line_vals()` as the
  correction, while for a Romanian move it returns the whole entry of the
  move type. Romanian moves are now left out of that update: their entries
  are posted when the move is done and are not rewritten afterwards, as up to
  this core change.

## 20.0.1.15.0

- Fix an outgoing FIFO move consuming a layer worth zero (goods received free
  of charge) being valued at the price of earlier deliveries. The FIFO split
  stores the value of each outgoing move as a manual value, but core creates
  no `product.value` for a manual value of zero, so `_set_value` walked the
  FIFO stack again, of the destination location (the customer location,
  holding the previous deliveries) and after the stock had already left. The
  value computed by the split is now always kept, zero included, and a move
  that does not go through the split is valued from the stack of its source
  location. Moves already posted are not changed.
- Post the negative stock compensation on the accounts of the outgoing move it
  corrects. The compensation always went to the stock variation / expense
  account, so an internal transfer out of an empty warehouse was corrected on
  607 instead of between the two stock accounts (371 destination / 482 / 371
  source), and a consumption or an inventory loss on the expense account
  instead of its own. The correction now reuses the account mapping of the
  move type, in red (storno) when the move was overvalued, and is dated like
  the stock entries of core (`force_period_date`, else today). Compensations
  already posted are not changed.
- Fix a FIFO move valued from its origin moves (no bill, order, production or
  return to value it) when it has several of them, e.g. the second step of a
  reception received in two batches. Only the first origin was taken, at its
  price for the whole quantity, and building the description raised
  `Expected singleton`, blocking the validation. The unit value is now taken
  over all the origin moves.
- Fix the value of a FIFO product (`total_value`, `avg_cost`) with FIFO per
  location. It came from a single company-wide FIFO run, taking the last
  incoming moves of the company whatever location they were consumed from:
  receiving 10 @ 10 in a warehouse and 10 @ 20 in another, then delivering
  the second ones, showed 150 instead of the 100 left in stock. The value is
  now the sum of the FIFO value of each valued location, as on the quants,
  also at a past date. The product-level valuation and the stock/accounting
  reconciliation built on it (`l10n_ro_stock_sheet`) now match the
  per-location value.
- Fix the negative stock compensation of an internal transfer correcting its
  value the wrong way. 20.0 values the outgoing moves negative and the
  compensation subtracted the difference from them, but a transfer, both
  incoming and outgoing, is valued positive: a transfer of 320 compensated by
  80 went down to 240 instead of up to 400, while its entry was right. The
  difference now follows the sign of the move.

## 20.0.1.14.0

- Fix internal transfers posting on the expense account when the product
  category changes accounts per location (`l10n_ro_stock_account_change`
  set). The expense account of the source location overwrote the
  counterpart of the transfer, so each valued transfer between locations with
  different stock accounts posted Dr 482 / Cr 371 (source) and
  Dr 607 (source) / Cr 482 - net Dr 607 / Cr 371 - instead of
  Dr 371 (destination) / Cr 482. The counterpart is now always the stock
  account of the destination location. Entries already posted are not
  changed.

## 20.0.1.13.0

- Fix a transfer that mixes FIFO products with products costed otherwise
  shipping only the non-FIFO lines. The per-location FIFO stack has to be
  walked before anything is marked done, so `stock_move._action_done` validated
  the non-FIFO moves on their own first and only then handled the FIFO ones.
  That first call hands core a strict subset of the transfer's moves, and
  `_create_backorder` moves everything outside that subset - every FIFO move -
  into a fresh backorder, clearing `picked` on the way. The second call then
  looked for those moves behind core's `moves_todo` filter, which drops
  anything with `picked` unset, and found nothing left to do. The FIFO goods
  never left the warehouse: the operator saw a validated transfer, the stock
  was never decreased, and the leftover backorder sat `assigned` with a
  quantity nobody would think to look for. Point of Sale made it worse, since
  it validates its own transfer in the background - a receipt mixing a FIFO
  product with a non-FIFO one silently failed to decrease the stock, with
  nothing surfacing to the cashier. The split is now computed first and the
  whole transfer, split moves included, goes through a single
  `super()._action_done()`.

## 19.0.1.8.0

- Fix dropship moves retroactively repricing unrelated real stock of the
  same product, for average-cost (AVCO) products. Core `stock_account`'s
  `_set_value()` adds a move's product to `products_to_recompute` whenever
  `is_dropship or is_in` is true, regardless of whether the move ends up
  contributing any value there, and later recomputes the average cost for
  every product in that set. Core's own averaging engine
  (`product._run_average_batch`) explicitly includes `is_dropship` moves in
  the same moving-average pool as real purchases, and since Odoo 19 derives
  average-cost quant values live from `standard_price`, that recompute
  retroactively changes the reported value of a product's real stock held
  elsewhere, purely because the same product was also dropshipped — even
  though the dropship transaction never touched that stock. Confirmed this
  reproduces in plain Odoo (no Romanian accounting involved) as well as on
  a Romanian-accounted company before this fix. Dropship moves now bypass
  core's `_set_value()` entirely on Romanian-accounted companies (this
  module already sets their `value` itself, see the 19.0.1.7.0 entry
  below) so they never enter that recompute. FIFO products were never
  affected: core's FIFO branch reprices existing stock strictly from its
  own `total_value`/`qty_available`, neither of which a dropship move ever
  touches.

## 19.0.1.7.0

- Fix missing stock valuation entries for dropshipped stock moves. A move
  from a supplier location straight to a customer location (dropship) never
  gets `stock.move.value` populated by core `stock_account`: `_action_done`
  routes it through the same `moves_in._set_value()` call used for regular
  incoming moves (the filter is `is_in or is_dropship`), but the assignment
  `move.value = move._get_value()` inside `_set_value` only runs when
  `is_in` is true, never for a pure dropship move. On top of that,
  `_get_l10n_ro_move_type_account_list()` mapped `"dropshipped"` and
  `"dropshipped_return"` to an empty account list, so even a correctly
  valued move would have produced no accounting line. Combined, the vendor
  bill kept debiting the stock valuation account (371) on receipt, the
  customer invoice kept crediting the sale account (707) as usual, but the
  stock side was never credited back and the cost of goods sold expense
  account (607) was never debited — the stock valuation account accumulated
  an ever-growing balance with no goods behind it, and gross margin was
  permanently overstated by the un-recognised cost. Dropship moves now get
  `value` populated the same way `internal_transfer` moves already do in
  this module, and use the same account mapping as `delivery`/
  `delivery_return` (debit expense, credit stock valuation, symmetric on
  the return). This only affects new moves going forward; historical
  dropship moves already validated before this fix keep their original
  (missing) accounting and need a separate, deliberate regularisation
  entry if the accumulated balance is to be cleared.

## 19.0.1.5.0

- Keep the standard valuation for an internal transfer whose source warehouse
  holds a negative balance with goods still on hand, a state left behind by
  earlier mis-valuations. The per-warehouse cost is the balance over the
  quantity, so such a warehouse yields a negative cost; valuing the move at it
  made the move value negative, which ran the whole entry backwards: the
  source warehouse came out debited instead of credited, so the transfer
  deepened its negative balance instead of relieving it.

## 19.0.1.3.0

- Value an internal transfer at the cost the source warehouse actually holds
  for the product, instead of the product's global average. Both legs of the
  transfer entry are built from a single `stock.move.value`, so they can never
  diverge on this series - what was wrong is the amount itself: a transfer
  between two warehouses took out of the source warehouse the average computed
  over *all* warehouses. When that average was higher than what the source
  warehouse held, the warehouse was left with value and no quantity to carry
  it (and the other way round when it was lower), which is what the storage
  sheet shows per warehouse. The accounting stayed balanced throughout, only
  the per-warehouse valuation was off.
- The new `_l10n_ro_get_source_account_unit_cost` rebuilds that cost from the
  done moves in and out of the locations sharing the source valuation account.
  It is plugged into `_get_value_from_std_price`, the last step of the standard
  valuation chain, so a value coming from a bill, a quotation, a return or a
  landed cost keeps priority exactly as before; only the fallback to the
  product's global cost is replaced. FIFO and lot valued products are left
  alone - there the cost already comes from the layers or from the lot - and so
  are source locations without a valuation account of their own, where there is
  no per-warehouse cost to follow.
- Same defect as the one fixed on 18.0 by `_l10n_ro_get_source_account_unit_cost`
  in 18.0.1.29.0, but with a different mechanism: on this series the valuation
  layer is gone and the value lives on the move.

## 19.0.1.1.1

- Fix silent over-delivery in `stock_move._split_for_fifo_assignment`: it
  walked the per-location FIFO stack for `product_uom_qty`/`product_qty` -
  the *ordered* demand - instead of `quantity`, the amount actually being
  shipped on this transfer. Reducing `quantity` below the ordered demand so
  the remainder backorders is the normal Odoo workflow (core's own
  `_create_backorder` compares `quantity` against `product_uom_qty` for
  exactly this); `product_uom_qty` is supposed to stay at the full order.
  Consuming/valuing FIFO layers against the full order instead of the
  actual shipped quantity meant that whenever satisfying the (wrongly
  inflated) target required more than one price layer, the split created
  an extra `stock.move` for the difference and shipped it too - delivering
  the full original demand regardless of what was actually picked, with no
  backorder. When a single layer happened to cover the full order the bug
  was silent (wrong valuation, same visible outcome). The split now walks
  the stack for `quantity` (what's actually shipping), matching what core
  already uses for its own backorder decision; a consistency check raises
  a clear error instead of silently completing the transfer if the amount
  accounted for by the split still doesn't match.

## 19.0.1.0.0

- Recognise the exchange rate difference on the 408 pivot (*Furnizori - facturi nesosite*) when
  a reception on notice (`picking.l10n_ro_notice`) comes from a purchase order in a foreign
  currency. Until now the 408 leg of the notice entry was booked in company currency only, so
  the order currency was lost and nothing could compute the rate delta: it stayed as a silent
  balance on 408, a manual reconciliation could not clear it, and the stock ledger drifted away
  from the stock account by that same delta.
- The 408 leg now keeps the order currency, since the estimated liability is a monetary item,
  while the stock leg stays in company currency at the reception rate. When the invoice is
  posted, the rate delta on the quantity already received is booked as `Dr 408 / Cr 765`
  (favourable) or `Cr 408 / Dr 665` (unfavourable) - per OMFP 1802/2014 the function of account
  408 lists exactly these differences as "recorded when the invoice is received". The lines are
  `cogs` lines on the bill, so the invoice total is untouched, they stay out of the e-invoice
  and they are removed when the bill is reset to draft.
- Account 408 therefore does **not** need to be reconcilable: the pivot closes by document, not
  by matching amounts. No reconciliation is attempted.
- `_get_value_from_bill` keeps the reception rate for the quantity received on notice, so
  inventory is no longer revalued for exchange rate movements (IAS 21 / OMFP 1802: a
  non-monetary asset is not retranslated) and the stock ledger agrees with the stock account.
  Only the quantity invoiced beyond the reception - a genuine price difference, whose liability
  arises at the invoice date - is taken at the invoice rate.

## 19.0.0.26.1

- Expose the `stock.move.l10n_ro_move_type` selection as the module level
  `MOVE_TYPE` constant, so other modules can reuse it instead of duplicating the
  list. Up to 18.0 the same list was available as `VALUED_TYPE` on
  `stock.valuation.layer`. No functional change.

## 19.0.0.25.1

- Fix `IndexError: list index out of range` in
  `stock_move._l10n_ro_process_fifo_split` when validating an outgoing move.
  An incoming move with nothing left to consume (its valued quantity is zero,
  for instance a reception corrected to 0 after validation) still entered the
  per-location FIFO stack; `_split` returns no values for a quantity that is
  zero at the UoM rounding, so indexing its result crashed the transfer. Such
  moves no longer enter the stack, zero-quantity slices are skipped by the
  outgoing split, and the quantities are compared with the UoM rounding
  instead of raw floats.

## 19.0.0.19.1

- Fix `TypeError: '<' not supported between instances of 'bool' and 'str'` in
  `stock_move._compute_account` when sorting the account move lines. A journal item
  without an account (or whose account has no code) returns `False` for
  `account_id.code`, which cannot be compared against the string codes of the
  other lines. The sort key now falls back to an empty string, and the
  subsequent `code[0]` check guards against an empty/falsy code.
