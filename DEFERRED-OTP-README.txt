PHARMATRACK NEXUS — ADMINISTRATOR DEFERRED OTP UPGRADE
Based on Message Central No Daily Limit upgrade. No new dependencies or schema changes.
Stop both servers and back up backend/main.py, frontend/src/main.tsx and demo.db.
Extract this ZIP directly into PharmaTrack_Next; keep .venv and node_modules.
Start backend using existing Message Central token configuration and frontend using npm.cmd run dev.
If a token is not available, deferred submission still works, but fresh SMS cannot be sent.

Driver: open assigned arrived shipment. Check quantities and collect available evidence.
In Customer acknowledgement select 'Submit without OTP — administrator to verify'.
Enter recipient, condition and reason OTP could not be collected. Submit without OTP.
The receipt is saved in Review with explicit OTP verification pending. No provider request is made.
Any outstanding driver OTP attempt is retired. No final verified delivery approval is permitted.

Administrator: Delivery Review > Open shipment > OTP verification pending.
Contact registered customer, independently confirm receipt and obtain consent.
Send fresh customer OTP; enter the customer's new six-digit code; Verify customer OTP.
The backend checks the registered number and provider verification ID for the saved receipt.
OTP confirmation is logged with admin actor and timestamp; shipment stays in Review.
Review delivery evidence and approve separately. Until OTP is verified, admin may keep
provisional or mark disputed, not approve verified. Disputed is a terminal status in existing workflow.
Alternative receipt methods remain unchanged; deferred OTP cannot be converted into an alternate
method after submission. Existing legacy records are not rewritten or certified as fresh OTP.
Payment collection and payment approval remain separate. Printed record and ERP CSV show OTP status.
Driver original-image download restrictions remain in place. No application-wide daily SMS cap;
60-second resend cooldown, per-number/shipment throttling, expiry and attempt limits are retained.
No credentials are bundled. Real SMS consumes provider credit; do not share tokens or OTPs.
Tests run successfully on isolated SQLite: test_deferred_otp.py, test_message_central.py,
test_admin_review.py, test_finance.py, test_driver_finance_contact.py, test_evidence_permissions.py.
Provider responses mocked, no live SMS. Python compilation and TSX syntax transpilation passed.
Full browser interaction, npm build, live provider and PostgreSQL deployment remain untested.
