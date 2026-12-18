# Frontend: AI Response Validation System

> **Client application:** React 19 single-page app built with Vite 8, plain CSS, Recharts, Lucide icons and jsPDF
> **Backend:** the FastAPI REST API, same origin in production, port `8005` in development (see `src/config.js`)

---

## 1. Component Layout

```text
src/
├── main.jsx                   # Mounts <AuthGate /> in StrictMode
├── AuthGate.jsx               # Asks /api/auth/session who is signed in; shows LoginPage or App;
│                              # any 401 response sends the user back to the login page
├── LoginPage.jsx / .css       # Invite-only sign-in: email + password, optional Google button
├── config.js                  # API base URL ('' in production, :8005 under the Vite dev server)
├── App.jsx                    # Shell: header (health widget, theme toggle, sign-out), tabs,
│                              # single-evaluation form with file drag-and-drop and 7 demo cases
│
├── Tabs and views
│   ├── Results.jsx            # One evaluation: polls every 3 s, verdict, scores, reasoning,
│   │                          # confidence badges, PDF / JSON / CSV export
│   ├── SentenceHeatmap.jsx    # Sentences marked supported / unsupported / contradiction,
│   │                          # click to highlight the matching source text
│   ├── BatchUpload.jsx        # CSV upload, optional webhook URL + secret, progress polled every 5 s,
│   │                          # risk filters and an expandable row inspector
│   ├── BatchAnalyticsView.jsx # One batch: summary, charts, row table, PDF / CSV export,
│   │                          # "save as golden benchmark"
│   ├── Benchmarks.jsx         # Golden benchmark list, comparison runner, delta table, verdict banner
│   ├── KnowledgeBase.jsx      # Vector store status, document upload / list / delete, search playground
│   └── AnalyticsDashboard.jsx # Totals, radar chart, score over time, year activity calendar,
│                              # cache stats, judge weight sliders (/api/config/weights)
│
└── Styles
    ├── App.css                # Glass-style components, light/dark theme variables, badges
    └── index.css              # Global typography and resets
```

Every file starts with a short comment describing what it does.

---

## 2. Sign-in Flow

1. `AuthGate` calls `GET /api/auth/session` with cookies included.
2. If nobody is signed in (and sign-in is required), it renders `LoginPage`; otherwise it renders `App` with the user and a sign-out handler.
3. `LoginPage` posts to `/api/auth/login`, or sends the browser to `/api/auth/google/start` when Google sign-in is enabled. There is no sign-up form; accounts are created with `python -m backend.manage_users`.
4. `AuthGate` wraps `window.fetch`, so a `401` from any API call returns the user to the login page with a "Your session has ended" notice.

---

## 3. Configuration

The API base URL is resolved in [`src/config.js`](src/config.js):
```javascript
export const API_BASE = window.location.port === '5173' || window.location.port === '3000'
  ? `http://${window.location.hostname}:8005`
  : '';
```
In development the backend must run with `ARVS_AUTH_REQUIRED=false`, because the session cookie is not shared across the two ports.

---

## 4. Scripts

```bash
npm install        # install dependencies
npm run dev        # dev server with hot reload on http://localhost:5173
npm run lint       # ESLint (flat config in eslint.config.js)
npm run build      # production build into dist/ (served by FastAPI in Docker)
npm run preview    # preview the production build
```

---

## 5. Code Quality

`npm run lint` reports **0 errors**. It shows 8 warnings from the React Compiler hook rules (`react-hooks/set-state-in-effect`, `react-hooks/immutability`, `react-hooks/exhaustive-deps`), mostly for loading data inside `useEffect` on mount. They are deliberately kept as warnings: fixing them means restructuring how each tab loads its data, which is a behaviour change rather than a clean-up.
