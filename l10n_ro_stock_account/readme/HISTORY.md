## 19.0.1.18.9

- Correct the checks to make after the updates to 19.0.1.18.6 and 19.0.1.18.7,
  listed under those versions. The negative stock pending quantity of a move has to
  be reduced to the real shortage, not always cleared: clearing it also loses the
  compensation of the goods that were really missing. No change in the code.

## 19.0.1.18.8

- Fix the cost of the deliveries of average cost products validated together with
  a reception, when they take more than the stock on hand. The average cost at
  the end of the validation was used, not the one at the delivery, so the stock
  account did not keep the value of the remaining stock:
  - a delivery created before the reception: 3 on hand at 40, 6 delivered and 6
    received at 100 cost 600 instead of 420;
  - two deliveries, only one of them over the stock on hand: the other one kept
    the cost before the reception;
  - a delivery between two receptions: the second one changed its whole cost.

  The average cost now follows the order in which Odoo computes it, by date and
  creation. A reception created after the delivery corrects only the missing
  pieces.

Moves already done and the entries already posted are not changed. For the
products received and delivered in the same validation, compare the stock account
with the stock report. Correct a difference with a justified journal entry, after
the accountant has checked it.

Not changed:

- A single delivery covered by the stock on hand keeps the cost before the
  reception validated with it.
- Internal transfers take the stock on hand before the deliveries validated with
  them, whatever the order of creation.
- The average cost is the one of the company. When a delivery is over the stock of
  one warehouse and another one, validated with it, is covered by the stock of
  another warehouse, the stock account can differ from the stock report.

## 19.0.1.18.7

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
  have the same stock account no entry is needed. This is enough only while the
  goods are still in the destination: the deliveries made from there took over the
  wrong cost, so correct their value too and post their part on the expense
  account. With 4 @ 10 and 5 @ 20, two transfers of 4 had 40 + 40 instead of
  40 + 80: when all those goods are sold, the missing 40 belongs to the expense.
- Done internal transfers of average cost products with a quantity different from
  the demand. Correct them before the next transfer of the product from the source
  or from the destination warehouse: their old value, now divided by the real
  quantity, changes the cost of both warehouses. After 10 @ 40 and an old transfer
  of 5 valued 120, the source warehouse holds 280 for 5 and the destination 120
  for 5, so the next transfers go out at 56 and at 24 each. The average cost of the
  company does not change. Correct the value of the move itself (Adjust Valuation)
  and post the difference between the two stock accounts manually: the journal
  entry alone does not change the cost, and the value does not change the entry.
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

## 19.0.1.18.6

- Fix the negative stock pending quantity of the moves of average cost products,
  which the next reception compensates with a journal entry:
  - an internal transfer moving less than its demand was marked although the
    goods were on hand, because the demand was compared with the stock and not
    the quantity moved;
  - moves of the same product validated together were each compared with the
    whole stock, so what they took together over it was not marked and never
    compensated.
- Fix the price difference of negative stock being posted twice when a reception
  is validated together with the delivery or the transfer that takes its goods:
  once in the compensation entry and once in the entry of the move itself, made
  afterwards with the corrected value. The move now takes the corrected value
  and no compensation entry is posted: the average cost after the reception, or
  the FIFO layers. A transfer validated with the reception of its goods hands
  over the corrected cost to its destination.
  Only the moves that took more than the stock on hand get the new average cost.
- Fix the FIFO value of a sublocation when the lines of a reception go to
  several sublocations: each of them took the quantity of the whole move. The
  value of the quants, the remaining quantity of the reception and the value of
  the deliveries from the sublocation were wrong. A move now counts in a
  location only with the quantity that went there.

Moves already done and the entries already posted are not changed. Check after
the update:

- Done internal transfers of average cost products that moved less than their
  demand and still have a negative stock pending quantity larger than the real
  shortage: the next reception at another price posts a compensation entry for
  goods that were not missing. Before that reception, reduce the pending quantity
  to the real shortage not covered yet and the initial value in proportion, both
  to zero only if all the goods were on hand. With 6 @ 40 on hand, a transfer of 8
  with a demand of 10 was marked with 4 missing instead of 2: change 4 to 2 and 160
  to 80. The two fields are read-only in the form: use a server action or a script.
  Done without a backorder, such a transfer also has the value of the demand, 400
  instead of 320: correct it as described under 19.0.1.18.7.
- Moves validated together before the update and not marked are not compensated
  by the next reception; correct the difference manually.
- Compensation entries of receptions validated together with a delivery, or with
  an internal transfer of an average cost product, before the update: the
  difference is in the stock account twice. Reverse only the lines of those
  moves, then compare the stock account with the stock report. Do not reverse
  them for internal transfers of FIFO products: their entries are correct, only
  the value of the move, and so the stock report, is wrong.
- The FIFO stock in sublocations of a split reception can change its value
  without a journal entry, and past deliveries from them can have a wrong cost:
  compare the current stock value with the stock account.

## 19.0.1.18.5

- Fix internal transfers of average cost products being marked as taken from
  negative stock although the goods were on hand. A transfer is valued once
  before and once after its validation; the second time the stock of the source
  location no longer includes the goods just moved, so a transfer leaving in the
  location less than it had taken got a pending quantity. The next reception at
  another price then changed the value of the transfer and posted a "Negative
  stock compensation" entry that was not due. The pending quantity is now set
  only before the validation. Moves already marked are not changed.

## 19.0.1.18.4

- Fix the stock account kept on a delivery, consumption, inventory loss or
  return to supplier from a location with its own stock account
  (`l10n_ro_stock_account_change`). The location was chosen by the sign of the
  value, but since 19.0 the value is positive on outgoing moves too, so these
  moves kept the account of the category: the storage sheet (`l10n_ro_stock_report`)
  took the goods out of 371 while they had entered, for example, on 371.11.
  A transfer with no value took the category account for its destination in the
  same way. The account now follows the direction of the move. The journal
  entries were and stay on the right accounts. Moves already done are not
  changed.
- The stock account taken from the journal entry is now the one of the line with
  the product and the direction of the move: not the 327 of a reception in
  progress, nor the account of another move of the same entry and value.

## 19.0.1.18.3

- Fix the value of a product (`total_value`) and the remaining quantity of its
  incoming moves being zero when the stock sits in a sublocation while the
  header of the move still points to the parent location, as on moves done
  before the header was aligned with its lines, or moves whose lines go to
  several sublocations. The per-location FIFO took only the locations of the
  move headers, where the quantity counted strictly is zero, so the goods in
  the sublocation were never valued. The locations of the move lines are now
  taken into account too, in the value of the product, in the FIFO stack of a
  location and in the remaining quantity of a move.

## 19.0.1.18.2

- Fix the 19.0.0.1.0 migration script marking `l10n_ro_stock_account_notice`
  as installed on databases where the module was not installed (never
  installed, or already uninstalled by another migration script). The state
  was forced to `installed` for every row, but only the modules found as not
  uninstalled were then uninstalled, so Odoo logged "Some modules are not
  loaded" at every start. Only the modules really installed are now marked to
  remove, and a new migration script uninstalls the module on the databases
  already left in that state.

## 19.0.1.18.1

- Fix posting again a vendor bill linked to a done dropship move filling the
  value of that move. Core values the bill's dropship moves when the bill is
  posted, and the module completed every dropship move still valued at zero
  with its full value (not the bill difference), without any journal entry,
  e.g. a historical move going from 0 to its full value after a 0.10 change on
  the bill. The value of a dropship move is now filled only while the move is
  validated, when its valuation entry is posted. Historical zero values are
  not recomputed; review them with `l10n_ro_stock_account_check`.

## 19.0.1.18.0

- Fix an outgoing FIFO move consuming a layer worth zero (goods received free
  of charge) being valued at the price of earlier deliveries. The FIFO split
  stores the value of each outgoing move in `value_manual`, but `_set_value`
  only kept it when it was not zero; otherwise it walked the FIFO stack again,
  of the destination location (the customer location, holding the previous
  deliveries) and after the stock had already left. The value computed by the
  split is now always kept, and a move that does not go through the split is
  valued from the stack of its source location. Moves already posted are not
  changed.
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

## 19.0.1.17.0

- The transfer account of a stock move (`l10n_ro_transfer_account_id`) is set
  only on moves between two stock locations (internal or transit). It kept the
  category stock account on any move whose own account was different, for
  example a reception on a location with its own stock account, and the
  storage sheet showed that reception on the category account. The migration
  clears it on the existing moves.

## 19.0.1.16.0

- Fix internal transfers posting on the expense account when the product
  category changes accounts per location (`l10n_ro_stock_account_change`
  set). The expense account of the source location overwrote the
  counterpart of the transfer, so each valued transfer between locations with
  different stock accounts posted Dr 482 / Cr 371 (source) and
  Dr 607 (source) / Cr 482 - net Dr 607 / Cr 371 - instead of
  Dr 371 (destination) / Cr 482. The counterpart is now always the stock
  account of the destination location. Entries already posted are not
  changed.

## 19.0.1.15.0

- Fix internal transfers posting on the expense account when the product
  category does not change accounts per location
  (`l10n_ro_stock_account_change` unset). The counterpart of an internal
  transfer was switched to a stock account only for categories with that flag,
  so on the others it stayed 607: with valued internal transfers (FIFO per
  location) each one posted Dr 482 / Cr 371 and Dr 607 / Cr 482, net
  Dr 607 / Cr 371, and the stock account drifted away from the stock
  valuation report. The counterpart is now the stock account of the
  destination location, else the stock valuation account, so a transfer
  within the same stock account posts nothing. Entries already posted are not
  changed.

## 19.0.1.14.0

- Set the company stock transfer account (482) on databases migrated from
  18.0. In 18.0 a transfer through a transit location without that account
  fell back on the valuation account of the transit location; in 19.0 the
  account is read only from the company, so validating such a transfer failed
  with a missing debit account. The end-migration fills it on every Romanian
  company that has none, from the transit location account, else 482.

## 19.0.1.13.0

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
