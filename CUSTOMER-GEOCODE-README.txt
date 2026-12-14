PHARMATRACK NEXUS | CUSTOMER LOCATION UPGRADE
Base: PharmaTrack_Deferred_OTP_Admin_Upgrade (latest supplied edition).
Replaces backend/main.py and frontend/src/main.tsx; adds tests/test_customer_geocode.py.
Stop both servers before copying. Back up the project and demo.db; do not delete either.
No new pip/npm dependencies. SQLAlchemy creates one additive customer_location_sources table
on startup; original customers, shipments, OTP and financial tables remain intact.

CONFIGURATION
Create a Geoapify API key at https://myprojects.geoapify.com/.
Free plan terms: https://www.geoapify.com/pricing/ . Keep the key on the backend.
PowerShell, from PharmaTrack_Next:
$env:PHARMATRACK_DEMO = '1'
$env:MESSAGE_CENTRAL_AUTH_TOKEN = [System.Net.NetworkCredential]::new('', (Read-Host 'Paste Message Central authToken' -AsSecureString)).Password
$env:GEOAPIFY_API_KEY = [System.Net.NetworkCredential]::new('', (Read-Host 'Paste Geoapify API key' -AsSecureString)).Password
.\.venv\Scripts\python.exe -m uvicorn main:app --app-dir backend --host 127.0.0.1 --port 8000
Separate terminal: npm.cmd run dev

TEST
Admin or warehouse -> Customers -> + Customer. Enter a public business delivery address
with building/shop, street, locality, city and PIN. Tab or click away from address.
The lookup automatically populates coordinates and presents matching addresses.
Select the correct match, check the map, then confirm before saving. Broad or low-confidence
provider results cannot be directly confirmed in the form. Enter independently verified
manual coordinates or continue without coordinates. A building-level result is not a
certainty; the user must verify it. Coordinates are used by the existing GPS comparison.
Do not use a city centroid as a customer location. Existing records are not modified.
Only address text (no separate name/phone fields) is sent to Geoapify. Do not include
personal/confidential information in the address text. Check provider data handling policy
and commercial usage limits before real deployment. Geoapify and data-source attribution
are shown in the form and stored-result customer list. No key is shipped in the ZIP.

TESTING
python tests/test_customer_geocode.py (mock provider, authorization, missing key, failure,
country, precision, optional coordinate pair, persistence and attribution passed).
python tests/test_deferred_otp.py, tests/test_driver_finance_contact.py and
tests/test_evidence_permissions.py passed against isolated temporary databases.
Python syntax and TypeScript transpile syntax passed. Full React runtime/build,
real Geoapify requests and Windows browser interaction have not been tested.
