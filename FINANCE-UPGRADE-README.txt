PHARMATRACK NEXUS — INVOICE VALUE & COLLECTION UPGRADE
Based on PharmaTrack_Admin_Review_Upgrade.zip; includes the previous driver thumbnail and Phone.Email integration in that release.

INSTALL
1. Stop both servers. Back up the project and database (including evidence, configuration and secret) before replacing files. SQLite demo.db should be copied only after backend shutdown.
2. Extract the patch into PharmaTrack_Next, preserving directory paths. Replaces backend/main.py and frontend/src/main.tsx and adds tests/test_finance.py. No package installation required.
3. Start backend using existing environment variables, and start npm run dev separately. Startup creates three additional tables: shipment_finance, shipment_collections, shipment_credit_notes. Existing records are not overwritten. Production DB schema permissions need to allow creation; test in staging first.
4. Refresh browser. Admin -> Finance or Shipments -> open invoice. Older invoices show Not recorded; use Record invoice value. New manifests include optional invoice values. Do not enter assumed tax or prices. Values are locked once recorded. Accounting corrections/refunds must be handled outside this release.

FINANCE WORKFLOW
Enter actual goods amount before discount and tax, discount, actual GST/tax, payment terms and ERP/source reference. Amounts are stored in integer paise. No automatic product-level tax calculation, no direct SWIL API.
Driver or admin records collections for arrived/completed shipments, with unique per-shipment reference and method (cash, UPI, cheque, bank). Collection is pending until administrator confirms funds. Payment approval is independent of delivery approval. For credit accounts, no collection is necessary. Prepaid is a term only; it does not itself confirm funds. All amounts are invoice-specific, not customer-wide balances.
Admin may record an already-issued ERP credit note after physical return/quarantine intake. No automatic tax credit notes, refund processing or accounting postings; credits cannot exceed remaining unreserved balance. Accepted delivery value is recorded only for a fully verified receipt, not estimated for partial deliveries. Invoice balances = original invoice total minus recorded ERP credits minus approved collections. Pending amounts are shown separately; overcollection and duplicate references blocked. No payment gateway or automatic bank confirmation.
Admin Finance page shows aggregate totals and shipment registry, and exports finance CSV at shipment granularity (avoids duplicating totals across batches). Refresh summary after changes. A4 delivery report includes financial section, while existing evidence restrictions remain unchanged.

VALIDATION
Python compilation and isolated SQLite API tests passed: additive schema setup preserving previous records, invoice amount validation, role restrictions, payment approval/rejection, duplicate and overpayment protection, return credit records, financial export/summary, audit chain, atomic creation, admin approval, legacy OTP/Phone.Email mock flows and evidence permission regressions. TypeScript syntax transpilation passed. Full React build, browser/print layout, PostgreSQL, concurrency/load, real provider and SWIL testing not performed. This is a staging upgrade, not production certification or a complete accounting system.
