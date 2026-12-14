PharmaTrack Nexus V3.4 — A4 print layout fix

Based on the V3.4 Phone.Email Bridge frontend and V3.1 Studio stylesheet.
Stop only the React development server. Back up frontend/src/main.tsx and frontend/src/style.css. Extract into the project root. Restart npm.cmd run dev and refresh. Open a shipment and select Print delivery record. Choose A4 portrait and disable browser Headers and footers.

No backend, database, callback files, dependencies, or OTP logic modified. The report uses persisted shipment data, not editable form values. Review and other nonverified statuses are explicitly labeled. Demo records are marked. Evidence images remain in the vault; the report lists evidence references and digests.

Validation: TypeScript syntax transpilation passed. Chromium PDF rendering of static snapshots from the actual print component passed: 1-page A4 sample; 75 batch lines / 15 evidence entries span 6 A4 pages. Full React runtime, npm build, and Windows Edge printing not tested here.
