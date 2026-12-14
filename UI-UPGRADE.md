# Nexus Studio — visual upgrade V3.1

The existing V3 backend, database models, demo.db, API endpoints, dependency manifests and AI settings are unchanged. The four roles use a redesigned responsive UI and role-specific overview. The new original 3D raster artwork is illustrative, not a real product photo or interactive 3D environment. All runtime shipment numbers come from /api/metrics and /api/shipments; screenshot fixture values are fictional. No extra npm packages are needed.

## Update an existing Windows installation

1. Back up the existing `frontend/src/main.tsx`, `frontend/src/style.css` and `frontend/index.html` (or your whole project).
2. Extract the UI patch ZIP, then copy its `frontend` folder into your current `PharmaTrack_Next` project folder and approve merging/replacing matching files. Do not delete `frontend/node_modules`, `demo.db`, `.venv`, `.env`, or the backend.
3. Keep the Python server running. Vite usually hot-reloads; otherwise stop only the frontend terminal with Ctrl+C, then run `npm.cmd run dev` from the project root. Refresh Chrome (Ctrl+F5). Log in again if required.
4. Optional production build check from the root: `npm.cmd run build`.

## Validation

- The two TSX sources were syntax-transpiled using the installed TypeScript compiler.
- Chromium rendered static HTML snapshots generated from the actual TSX component tree with fixture states, at desktop 1366px and mobile 390px widths. These snapshots check CSS and assets; they do not execute the React 19 runtime or API interactions. All four roles and the login screen were included in desktop checks; admin, driver and login were included in mobile checks.
- npm registry DNS was unavailable; full React typechecking, Vite production build and live browser interactions were not verified in this environment. No new dependencies were added. Existing V3 production-readiness limitations remain.
