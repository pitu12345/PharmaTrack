'use strict';
// State belongs to the popup's own same-origin session storage. Do not accept a
// token from an unrelated tab or silently infer the shipment from the main app.
const out = document.getElementById('result');
const close = document.getElementById('close');
close.addEventListener('click', () => window.close());
const key = 'nexus-phone-email-attempt-v2';
const params = new URLSearchParams(location.search);
const tokens = params.getAll('access_token');
const token = tokens.length === 1 ? tokens[0] : '';
let attempt = null;
try { attempt = JSON.parse(sessionStorage.getItem(key) || 'null'); } catch (_) {}
const stateOK = !!attempt && typeof attempt.state === 'string' && /^[A-Za-z0-9_-]{43}$/.test(attempt.state) && Number.isFinite(attempt.expires) && attempt.expires > Date.now();
const tokenOK = !!token && token.length <= 4096;
const channelOK = 'BroadcastChannel' in window;
const suppliedStates = params.getAll('state');
const stateMatches = suppliedStates.length === 0 || (suppliedStates.length === 1 && stateOK && suppliedStates[0] === attempt.state);
history.replaceState(null, '', location.pathname);
if (!stateOK || !tokenOK || !channelOK || !stateMatches) {
  out.textContent = 'Verification incomplete. Local attempt: ' + (stateOK ? 'present' : 'missing or expired') + '. Provider access token: ' + (tokenOK ? 'present' : 'missing or invalid') + '. Browser channel: ' + (channelOK ? 'available' : 'unavailable') + '. State match: ' + (stateMatches ? 'yes' : 'no') + '. Do not submit. Return to the delivery tab. If the provider opened this page automatically after OTP acceptance, report these statuses without sharing the OTP or token.';
} else {
  const ch = new BroadcastChannel('nexus-phone-email-v1');
  let retry = null, timeout = null;
  const send = () => ch.postMessage({type:'phone-email-return',state:attempt.state,token});
  ch.onmessage = e => {
    if(e.data?.type !== 'phone-email-ack' || e.data.state !== attempt.state) return;
    clearInterval(retry); clearTimeout(timeout);
    try { sessionStorage.removeItem(key); } catch (_) {}
    out.textContent = 'Delivery tab acknowledged the provider response. Return to that tab and click Submit receipt. The server still needs to validate the registered mobile number.';
    ch.close();
  };
  out.textContent = 'Provider response received. Waiting for the original delivery tab to acknowledge it…';
  retry = setInterval(send, 500);
  timeout = setTimeout(() => { clearInterval(retry); ch.close(); out.textContent = 'Provider token received, but the delivery tab did not acknowledge it. Keep the original shipment open and start a fresh attempt if necessary. Do not submit an unverified receipt.'; }, 8000);
  send();
}
