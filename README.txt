V3.4 isolated popup bridge (local test)
Requires V3.3 backend already installed. No backend/database changes.
The old V3.3 popup severed its opener. This bridge keeps a separate same-origin
window as the provider's opener, with no opener link to the delivery tab.
After clicking Open Phone.Email SMS verification, click Continue to Phone.Email
in the bridge. Keep the bridge and original shipment open. Submit only after
receipt acknowledgment. Backend still validates the access token and phone.
If provider closes without acknowledgment, do not retry repeatedly. Live
provider behavior is not confirmed; the JavaScript plugin flow may be required.
