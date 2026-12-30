.. image:: https://img.shields.io/badge/licence-LGPL--3-blue.svg
   :target: http://www.gnu.org/licenses/lgpl-3.0-standalone.html
   :alt: License: LGPL-3

==============================
Uruguay - E-Invoicing POS UX
==============================

Improves how the Point of Sale handles the CFE of its invoices in Uruguay.

Functional description
======================

**Problems solved:**

1. **Invoice with CFE in error from the POS**: when DGI does not validate the CFE of a sale, the sale goes on and its invoice stays posted with its temporary name (``* <id>``). It gets no PDF: neither the invoice report of Odoo nor a proforma. The invoice is fixed and sent again from the backend, even with the session still open.

2. **The cashier did not notice the error**: after paying, the POS warns that the sale was registered but its tax receipt was not issued, with the detail DGI or Uruware returned and what to do: ask a supervisor to fix the tax receipt from the backend, giving them the order number. In Orders of the POS and in the list of POS orders of the backend, each sale shows the state of its CFE in its own column.

3. **PDF of Uruware only when it is needed**: the POS does not download the invoice after each sale. The PDF of Uruware is asked the first time it is needed: when the invoice is printed from Orders in the POS, or when the customer opens it in the portal. It stays attached to the invoice, so the next prints and visits use the same file. Only a real PDF is kept: any other answer of Uruware is an error, and the PDF is asked again the next time.

4. **The portal showed a proforma**: a receipt with a validated CFE prints the QR of DGI, which opens the DGI query and not the portal. The customer gets to the portal with the link of the invoice, or with the QR of the standard receipt of Odoo, printed when the CFE was in error (even if it was fixed later). There, the portal shows a preview of the PDF of Uruware, also on a mobile phone, and Download gives only that PDF. It never shows the invoice report of Odoo nor a proforma. When the CFE was not issued, the portal says so and invites the customer to leave a comment so it is sent later. When the CFE was issued but Uruware does not return its PDF, the portal says the PDF is not available yet and to try again in a few minutes; Download asks Uruware again. Printing from the POS an invoice without CFE shows the error instead of a PDF.

**New functionalities added:**

1. **CFE in error filter**: in the invoices and in the POS orders of the backend, to find the sales whose CFE was not issued.

2. **Final consumer limit**: before paying, the POS asks for an identified customer (ID number, address, city, state and country) when the sale exceeds the amount DGI allows for an unidentified one: 50000 UI, taxes included. Without it, that sale is registered with its CFE in error. Backport of Odoo 20, to be removed when migrating the module.

Configuration
=============

The module installs itself with the Uruguayan e-invoicing and the Point of Sale.

The final consumer limit needs no configuration: it is always checked in Uruguay, with the rate of the indexed unit (UYI) of the day.

Usage
=====

**Fixing an invoice with CFE in error:**

- Filter the invoices (or the POS orders) by **CFE in error**
- Open the invoice, reset it to draft and fix what DGI rejects (for example, the customer data). When the customer changes, the document type follows it (e-Ticket or e-Invoice) and the POS order takes the new customer
- Confirm it: the CFE is sent again and the payment of the POS is reconciled, before or after closing the session

Contributors
============

* ADHOC

Maintainer
==========

This module is maintained by ADHOC
