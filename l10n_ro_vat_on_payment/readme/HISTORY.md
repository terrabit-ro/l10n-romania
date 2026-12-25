## 20.0.0.7.2

- Fix the VAT on payment flag staying set on partners whose tax ID has no `RO`
  prefix. When a company loses its VAT registration, its tax ID is stored as
  the bare CUI and ANAF publishes, at the same time, its removal from the VAT
  on payment register. The daily update only loaded the ANAF history for tax
  IDs starting with `RO`, so the removal was never recorded and the partner
  kept the VAT on payment fiscal position. The history is now loaded for every
  numeric CUI of a Romanian partner; affected partners are corrected on the next
  run of the cron.

Bills already recorded, drafts included, are not changed. Check after the update:

- The bills of these partners dated after the removal, which still have the VAT on
  payment fiscal position. The ones dated before it, not paid yet, are right: their
  VAT stays on 4428 until the payment.
- The new bills of a supplier that is no longer registered for VAT. Without the
  VAT on payment position they take the default taxes of the product, deducted at
  once: remove the VAT when the document has none, and ask the accountant when it
  has.
- A bill dated before the removal but entered after it: set the bill date, then
  select the supplier again. The fiscal position is not computed again when only
  the date changes.
