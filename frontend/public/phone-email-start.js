'use strict';
const out = document.getElementById('result');
const launch = document.getElementById('launch');
const close = document.getElementById('close');
const key = 'nexus-phone-email-attempt-v2';
let attempt, url, channel, child, timer, acknowledged = false;
close.addEventListener('click', () => window.close());
try {
  attempt = JSON.parse(sessionStorage.getItem(key) || 'null');
  url = new URL(sessionStorage.getItem('nexus-phone-email-url-v3') || '');
  const redirect = new URL(url.searchParams.get('redirect_url') || '');
  if (!attempt || !/^[A-Za-z0-9_-]{43}$/.test(attempt.state) || !Number.isFinite(attempt.expires) || attempt.expires <= Date.now() || url.origin !== 'https://www.phone.email' || url.pathname !== '/auth/log-in' || url.username || url.password || !url.searchParams.get('client_id') || redirect.href !== location.origin + '/phone-email-return.html' || !('BroadcastChannel' in window)) throw Error('Invalid attempt');
  channel = new BroadcastChannel('nexus-phone-email-v1');
  channel.onmessage = e => {
    if (e.data?.type !== 'phone-email-ack' || e.data.state !== attempt.state) return;
    acknowledged = true;
    clearInterval(timer);
    launch.disabled = true;
    out.textContent = 'Delivery tab acknowledged the provider response. Return to PharmaTrack and submit the receipt for server validation.';
    sessionStorage.removeItem('nexus-phone-email-url-v3');
  };
  launch.disabled = false;
  out.textContent = 'Ready. Click Continue to Phone.Email to open the verification window.';
} catch (_) { out.textContent = 'Missing, expired or invalid verification attempt. Return to the original shipment and start again.'; }
launch.addEventListener('click', () => {
  if (!attempt || !url || !channel || acknowledged || Date.now() >= attempt.expires) { out.textContent = 'Attempt expired. Start again from the original shipment.'; launch.disabled = true; return; }
  // Keep the provider's opener as this isolated bridge, never the delivery tab.
  child = window.open(url.href, '_blank', 'popup,width=500,height=650');
  if (!child) { out.textContent = 'Popup blocked. Allow popups for this site and click Continue again.'; return; }
  launch.disabled = true;
  out.textContent = 'Waiting for Phone.Email verification. Keep this window and the original shipment open.';
  timer = setInterval(() => {
    if (acknowledged) return;
    if (Date.now() >= attempt.expires) { clearInterval(timer); out.textContent = 'Verification attempt expired. Start again from the original shipment.'; return; }
    if (child.closed) { clearInterval(timer); out.textContent = 'Phone.Email window closed. No acknowledgment yet. If this message remains, the provider did not return a usable response to this window. Do not submit an unverified receipt.'; }
  }, 1000);
});
