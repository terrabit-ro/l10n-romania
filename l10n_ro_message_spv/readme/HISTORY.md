**20.0.2.21.2 (2026-12-23)**

- The accounting *Administrator* has explicit access rights on the SPV messages
  and on the reject wizard. In Enterprise nothing changes for the users: the
  Administrator already includes the Bookkeeper. In Community the Administrator
  can now also change the messages, not only read them.

**20.0.2.21.1 (2026-12-19)**

- The multi-company rule of the SPV messages has the standard form
  `['|', ('company_id', '=', False), ('company_id', 'in', company_ids)]`.
  The records the users see are the same. The old form
  (`company_ids + [False]`) is not a plain list of conditions.

**20.0.2.21.0 (2026-12-17)**

- New button *Invoice* on the form of the message and on each row of the list:
  it opens the linked invoice.
- *Show Invoice* opens the form when the selected messages have a single
  invoice, instead of a list with one row.

**20.0.2.20.1 (2026-12-17)**

- *Create Invoice*: when the import of the XML fails, the message goes to
  *Error* with the reason, and no empty draft bill is left behind. Until now
  the message went to *Invoice*, linked to an empty draft bill.
- *Get Invoice*: a message without a reference is no longer linked to an
  invoice without a reference found for another message.

**20.0.2.20.0 (2026-12-17)**

- *Get Invoice* (and the upgrade to 20.0.2.18.0 that runs it on the unlinked
  messages) no longer links an invoice of another company. In a group of
  companies, the invoice issued by one company has the same number as the
  reference of the message received by the other one, and the upgrade stopped
  with "no company crossover is allowed". The candidates are now only the
  invoices of the company of the message and, for a message received, only
  vendor documents (for a message sent, only customer documents).
- The cron *Download ZIP SPV Message* asks ANAF only for the messages of the
  last 60 days, the time ANAF keeps them. An older message used to fail and
  was put back in the queue every day, forever.
- New setting *Download only received invoices*: the cron downloads the
  archives of the received invoices only.
- In the settings, *Review received invoices* and *Download only received
  invoices* show the checkbox next to the label, with the explanation below.
- The filter *In Invoices* also shows the received invoices paid with a
  fiscal receipt (*In Receipt*).
- *Create Invoice* no longer fails with "savepoint does not exist" when the
  XML import commits the transaction, as Odoo core does. The draft bill is
  linked to the message and the purchase order again.

**20.0.2.18.1 (2026-11-26)**

- Button icons use Material Symbols (`refresh`, `picture_as_pdf`, `code`, `folder_zip`, `attach_file`) instead of Font Awesome, which Odoo 20 no longer renders.

**20.0.2.18.0 (2026-11-22)**

- *Get Invoice* on a received invoice with code 751 (paid with a fiscal
  receipt, stored as *In Receipt*) now finds the vendor bill with the
  same reference and supplier. It used to look among the customer
  invoices and never found it.
- An empty draft bill holding the SPV index of a message (left by a failed
  import) no longer hides the real bill: when several bills match, the
  posted one is linked first, then a draft with a supplier or lines, an
  empty draft last. *Create Invoice* no longer leaves an empty draft behind
  when the XML import fails.
- Posting a vendor bill links the SPV messages not yet linked that have
  the same reference and supplier (or CIF), without pressing *Get
  Invoice*.
- At upgrade, the received SPV messages without an invoice are matched
  again with these rules; the log shows how many were linked.

**20.0.2.17.1 (2026-11-21)**

- The SPV messages received before 20.0.2.17.0 now show their partner too.
  At upgrade, a message linked to a real partner takes its name. A message
  with no partner, or with a partner created by earlier versions for an
  unknown CIF ("Unknown" or named after the CIF), re-reads its invoice
  XML from the stored ZIP: it gets the partner name, the due date and the
  amounts, and that partner takes the real name from the XML. Messages
  whose ZIP was never downloaded fill in when it is downloaded.
- A partner named after its CIF, created by the former `get_partner()`,
  is renamed from the XML like the "Unknown" ones.

**20.0.2.17.0 (2026-11-21)**

- The invoice XML is read in full: besides number, date, currency and
  total, the message now holds the partner name, the due date, the
  untaxed amount and the VAT. The SPV message list shows them, with
  search, filters (due date, review, accounted) and grouping by partner,
  review and currency, and downloads the PDF and the XML from each row.
- No partner is created any more while SPV messages are synchronized or
  linked. An unknown CIF used to create an "Unknown" partner (and the
  matching created one named after the CIF), which filled the partner
  list. The message now shows the name and CIF from the XML, and the
  partner is created from the XML only when the bill is created. A
  partner named "Unknown" left by earlier versions takes the real name
  from the XML when its message is read.
- Received invoices can be reviewed before processing: new setting
  *Review received invoices* in the e-Factura settings, off by default.
  When it is on, new received invoices arrive as To Review, can be
  accepted or rejected (with a mandatory reason, logged in the chatter
  with the decision history), and a bill can be created only from an
  accepted invoice. Accepting creates or posts nothing.
- `process_xml()` is the extension point for the values read from the
  XML; `l10n_ro_message_spv_purchase` uses it to fill the purchase order
  reference.

**20.0.2.16.1 (2026-11-21)**

- Indexed the SPV message attachment. Every deleted attachment checks this
  column, and without an index each check scanned the whole message table:
  on a database with ~90,000 SPV messages, a batch deletion of attachments
  ran past odoo.sh's 66 s statement limit.

**20.0.2.16.0 (2026-11-21)**

- The Refresh, Download, Get Invoice and Create Invoice buttons are shown
  only to accounting users. A read-only user saw them, and Refresh failed
  with an access error, because the synchronization deletes and creates
  messages.
- "No XML found in the downloaded ZIP." in the message's Error field is
  now translated.

**20.0.2.15.0 (2026-10-20)**

- The last synchronization error is no longer shown in the e-Factura
  settings, where nobody looks every day. A new synchronization error is
  sent as a notification (in Discuss or by email, according to each
  user's notification preference) to the company's accounting managers
  and settings administrators, who can regenerate the ANAF token. The
  same error is not sent again on every run, only when it changes. The
  settings keep only the time of the last successful synchronization.
  The manual refresh button shows the error to the user.
- The notification is not linked to a record. In Odoo 20, Discuss lists
  notifications and a click opens their record; the company partner
  does not show such a message, so the click would open an empty form.
  Without a record, the click opens the full message in a dialog.
- SPV message views: the `Currency` and `Invoice Amount` columns are no
  longer shown empty in the list, the `Error` state has a red badge, the
  empty `Errors and Info` group is hidden, and the form has no `New`
  button (messages come only from ANAF).
- The strings added in 20.0.2.14.0 are now in the `.pot` file as well;
  without them the Romanian translations were dropped at load time.

**20.0.2.14.0 (2026-10-20)**

- The SPV message list download no longer fails silently. When ANAF
  answered with HTTP 200 and `status: 401` in the body (expired token),
  the listing returned `False` and the daily cron crashed with a
  `TypeError`, stopping the download for all companies. Any other error
  (HTTP 401/403/500, request limit, an `eroare` from ANAF) was treated
  as an empty list, with nothing logged. Now every such response is
  reported as an error; only ANAF's "Nu exista mesaje" answer means an
  empty list.
- Each company is synchronized in its own savepoint: an error at one
  company does not stop the others and leaves nothing half-done behind
  (the old error messages are no longer deleted when the listing fails).
- The company keeps the time of the last successful synchronization and
  the last error, shown in the e-Factura settings. The manual refresh
  button shows the error to the user.

**20.0.2.13.1 (2026-10-01)**

- The partner lookup by CIF returns the commercial entity, never one of its
  contacts. In Odoo 20 `is_company` is computed and `l10n_ro_edi` decides it
  for Romanian partners from the CIF alone, so the contacts of a company,
  which carry its CIF, could be matched instead of the company.

**19.0.2.11.0 (2026-08-19)**

- The partner lookup by tax ID now accepts both spellings of the Romanian
  CIF. ANAF sends the code sometimes with and sometimes without the `RO`
  prefix, while the partner in Odoo may hold the other variant; the
  lookup used to fail in that case and a duplicate `Unknown` partner was
  created for a company already in the database. Both variants are now
  searched, and the tax ID written on a newly created partner is
  normalized without the prefix.
- Multi-company isolation on SPV messages: `Invoice`, `Partner` and
  `Attachment` are company-checked, the downloaded ZIP is stored in the
  message's company, the invoice is created explicitly in that company,
  and the partner lookup/creation is restricted to the message's company
  (or to partners shared between companies). The `Company` field is shown
  in the list, form and search views, together with a `Company` grouping,
  only for users with multi-company rights.

**19.0.2.9.1 (2026-08-13)**

- Matching an SPV message to an invoice no longer leaves the invoice in
  the `invoice_sent` E-Factura state. The EDI document created at match
  time is now `invoice_validated`, a terminal state: the document is
  already in the SPV (the message proves it) and this instance never
  uploaded it, so there is nothing to fetch a status for. With
  `invoice_sent`, the fetch-status cron queried ANAF with an empty
  `l10n_ro_edi_index`, failed on every run, logged the failure in the
  chatter and re-triggered itself every 2 minutes for as long as such an
  invoice existed — an endless loop. This shows up on self-billed
  invoices a customer issues in the supplier's name, which can only be
  matched by hand. Re-sending to the SPV stays blocked, as before.
- Invoices this instance did upload are unaffected: they already carry an
  EDI document with the upload index, so their normal
  `invoice_sent` -> `invoice_validated` flow and signature retrieval are
  untouched.

**19.0.2.7.0 (2026-07-28)**

- The product can now be corrected on a bill line imported from SPV
  without losing the data received from the supplier: the description
  and the unit price read from the XML are kept when a different product
  is selected. Previously the description was overwritten with the
  product name as soon as the product changed on bills fetched by the
  standard `l10n_ro_edi` SPV import (those bills carry
  `l10n_ro_edi_index`, not `l10n_ro_edi_download`, so the former guard
  did not apply to them).
- The guard is now evaluated per line instead of per bill: lines added
  by hand on an SPV bill are filled in from the product as usual, while
  the imported lines keep their SPV values.
- The vendor item code received from SPV is available as an optional
  column on the bill lines, so the user can see what the supplier
  invoiced while correcting the product.

**19.0.2.1.2 (2026-07-09)**

- Fixed duplicate vendor bills when a bill already exists in Odoo (e.g.
  created from a purchase order) and is still in draft when the matching
  invoice is later downloaded from SPV: the deduplication search used to
  only match `posted` invoices, so a draft bill with the same reference
  and vendor was never found, and a second draft bill was created for the
  same document. The search now matches any non-cancelled invoice.

**19.0.2.1.1 (2026-07-05)**

- Clicking "Download embedded PDF" when the invoice XML has no embedded
  PDF now raises a user-friendly error instead of navigating to a raw
  404 page.
- The form view no longer shows the derived attachment fields (ZIP, XML,
  ANAF PDF, embedded PDF) with their file names, since those are only
  materialized on demand and often have no name to display. The four
  download actions are now buttons with suggestive icons in the form
  header instead.

**19.0.2.0.0 (2026-07-02)**

Storage optimization: the signed ANAF ZIP is now the only file stored per
SPV message.

- The XML extracted from the ZIP is no longer stored as a separate
  attachment at download time; the message metadata (reference, amount,
  invoice date, currency) is parsed in memory.
- `attachment_xml_id`, `attachment_anaf_pdf_id` and
  `attachment_embedded_pdf_id` became non-stored computed fields that
  expose the files materialized on the linked invoice.
- The XML is created once, directly on the vendor bill, when the invoice
  is created from the message; the PDF embedded in the XML is attached
  once on the bill as its preview (main attachment).
- The ANAF PDF and the embedded PDF are no longer persisted per message:
  the download buttons stream them on the fly, derived from the ZIP, via
  the new `/l10n_ro/message_spv/<id>/{xml,anaf_pdf,embedded_pdf}` routes.
- Migration: derived attachments of messages linked to an invoice are
  relinked to the invoice; those of messages without an invoice are
  deleted (they can be re-extracted from the ZIP), reclaiming the
  duplicated filestore space.
