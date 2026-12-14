PharmaTrack Nexus — Driver evidence preview upgrade
Based on the V3.4 driver restriction patch and existing Evidence Print Upgrade stylesheet.
Replace backend/main.py and frontend/src/main.tsx; optional test tests/test_evidence_permissions.py.
Keep the existing style.css, callback files, demo.db, .venv, node_modules and environment configuration.
Driver: preview assigned shipment evidence on screen using a separate authenticated API returning a reduced, watermarked JPEG. No Download button, no original image access, no evidence images in driver print record. Office roles retain the original download and image print feature.
Preview copies can still be captured or saved using browser tools/screenshots. This is not DRM and cannot prevent all copying. Previously downloaded copies cannot be revoked.
Tests: isolated SQLite integration test passed for photo/signature/challan previews, original downloads denied for drivers, cross-driver access denied, unauthenticated access denied, office originals preserved. Existing mocked Phone.Email tests passed. TSX syntax transpilation passed. Full React/browser interaction and live Phone.Email were not tested.
Stop both servers; back up files; extract ZIP into project root and restart as usual with Phone.Email environment variables. Press Ctrl+F5 after startup.
