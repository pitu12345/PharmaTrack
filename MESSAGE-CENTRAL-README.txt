PHARMATRACK NEXUS — MESSAGE CENTRAL FRESH OTP UPGRADE
Based on the Driver Collection & Contact Upgrade. No new packages.

Stop both servers. Back up the project files and demo.db (with servers stopped).
Extract the ZIP into the PharmaTrack_Next folder, not a new subfolder.
Two runtime files change: backend/main.py, frontend/src/main.tsx.
Two additive database tables are created on startup. Historical records are preserved.

Message Central console: https://console.messagecentral.com/
Developer Guide / Test Pad: find the VerifyNow SMS OTP authToken, or generate one
using the official API documentation:
https://www.messagecentral.com/en-in/product/verify-now/api-india
Do not share the token, API key, account password, or live SMS OTP in chat.
The integration uses an existing authToken, not the raw account password or customer ID.
If the token expires, obtain a replacement and restart Python. Automatic token renewal
is not implemented. No account credentials are included in this package.

PowerShell terminal 1, project root:
$env:PHARMATRACK_DEMO = '1'
$env:MESSAGE_CENTRAL_AUTH_TOKEN = [System.Net.NetworkCredential]::new('', (Read-Host 'Paste Message Central authToken' -AsSecureString)).Password
.\.venv\Scripts\python.exe -m uvicorn main:app --app-dir backend --host 127.0.0.1 --port 8000

Terminal 2: npm.cmd run dev
Open http://127.0.0.1:5173 and Ctrl+F5.
Use your existing demo account. Test only with your own consenting active mobile.
Create/dispatch a test shipment, log in as driver, arrive, verify cartons, upload
sample evidence, enter recipient and receipt details, select Message Central,
press Send fresh SMS OTP. Enter the actual new code then click Verify OTP & submit
receipt. Admin reviews independently. No Phone.Email popup is required.
Demo mode can send REAL SMS with the configured token. The built-in fictional
ABC Medical Store (demo) is blocked from SMS sending. Do not use real production
records in demo mode. Use signed challan or signature if SMS is unavailable.

The backend uses the documented POST send and GET validateOtp endpoints, keeps the
provider verification ID server-side and requires matching mobile and ID, successful
VERIFICATION_COMPLETED status, current receipt details, attempt freshness and assignment.
The old /otp and /phone-email/start routes and old receipt methods are blocked for
new submissions. Existing historical Phone.Email and demo records are not rewritten
or retroactively certified. All new receipts enter administrator review.

No application-wide daily SMS cap. Provider balance and limits still apply.
The obsolete MESSAGE_CENTRAL_DAILY_LIMIT setting is ignored.
Retained: 60-second resend wait, 3 per number/shipment in 10 minutes, max 5 validations,
expiry no longer than 5 minutes or the shorter provider timeout. No automated retries
or paid-provider fallback. Carrier delivery and provider charges are not guaranteed.
Check actual provider balance and rates. A new send may cost credits even if it fails.

Offline checks passed: tests/test_message_central.py (mocked SMS provider),
existing finance/contact tests and tests/test_admin_review.py, Python syntax,
TypeScript syntax transpilation. Old test scripts that expect legacy OTP methods to
work are obsolete; do not use them to validate new SMS flows.
Live provider account, browser runtime, PostgreSQL and production deployment untested.
