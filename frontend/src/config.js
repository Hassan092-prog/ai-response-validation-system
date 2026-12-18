/**
 * API base URL. Empty in production, where FastAPI serves the UI and the API from one origin;
 * the backend's port 8005 when running under the Vite dev server (port 5173 or 3000).
 */
export const API_BASE = window.location.port === '5173' || window.location.port === '3000'
  ? `http://${window.location.hostname}:8005`
  : '';
