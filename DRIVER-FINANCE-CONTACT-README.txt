PHARMATRACK NEXUS — DRIVER COLLECTION, CONTACT AND INVOICE CALCULATOR
Requires the Invoice & Collection upgrade (all earlier Phone.Email, driver preview,
admin review and print assets/styles must remain installed).

Stop both servers. Back up source and demo.db (or production DB and APP_SECRET)
before extraction. Extract this archive into the existing PharmaTrack_Next root.
Only backend/main.py and frontend/src/main.tsx are replaced; tests and this
readme are added/updated. No new Python or npm dependencies are needed.
The collection_reconciliation table is automatically created at startup.
No existing table or invoice/collection value is rewritten.

DRIVER
- Open assigned shipment. The registered customer phone is retrieved from the
  customer master via the authorized shipment detail API. Call, copy or open
  address in Maps. The latter opens a third-party map with the address only.
- Phone.Email uses the existing secure provider flow. Use the displayed/copyable
  number in its window; automatic provider-side prefill is not implemented.
  Registered-number matching, expiry and token replay checks remain mandatory.
- Record collection: amount and method only. Server generates COL-... reference.
  Older API clients supplying a reference remain compatible. Collection stays
  pending; invoice balance does not decrease before approval.
- After saving a collection, optional screenshot/cheque image can be attached
  to its pending record. One image per collection; JPG/PNG/WebP up to 5 MB.
  Only the reporting driver or admin may attach it. Do not upload unnecessary
  bank details, credentials, OTPs or unrelated personal information.
- Evidence vault shows the actual stored watermarked derivative for driver.
  Driver cannot retrieve original file or print evidence images. Screenshots
  of displayed previews cannot be completely prevented.

ADMIN
- Confirm payment independently. Enter cleared transaction reference for UPI,
  cheque and bank transfer; cash receipt reference optional. Review note required.
  New confirmed references are normalized and unique within payment method.
  Existing historical approved collections retain their old references (no
  retroactive proof/duplicate reconciliation). Reject duplicate or unconfirmed
  claims. Screenshot alone is not proof of settlement.
- Payment approval remains separate from delivery approval. Existing pending
  records can be approved under the new rules. A4 office record includes new
  payment reference and evidence linkage; driver print retains masked phone
  and excludes evidence images.
- Invoice form supports fixed INR or percentage for discount and tax. Percentage
  tax is calculated after discount, assuming a single applicable tax rate.
  Amounts rounded to nearest paise; actual ERP tax amount should be entered for
  multi-rate invoices. Verify total before save. Existing invoices stay locked.

VALIDATION
Isolated SQLite API tests passed: new additive migration with existing finance
and collection rows; assigned customer contact and cross-driver denial; automatic
reference; optional evidence upload and preview/original restriction; actual
reference required at approval; duplicate reference rejection; old cash approval;
confirmed and pending balance; audit chain. Prior finance, admin review, general
API, evidence permission and Phone.Email simulated-provider regressions passed.
TSX syntax transpilation passed; seven calculation cases passed (percentage,
fixed, zero discount, half-paise rounding, invalid percentages, excess discount,
invoice amount limit). Full React build/browser, live SMS, PostgreSQL and SWIL
integration not verified in this environment. No invoice OCR or direct ERP sync
is included in this upgrade.
