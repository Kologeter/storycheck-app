// Central fetch helper (Phase 5). The app currently scatters raw `fetch()` calls; this wraps
// them so every backend request can carry the Telegram WebApp `initData` header — the signed
// value the backend's IDOR guard (require_telegram_user / optional_telegram_user) verifies.
//
// Use `apiFetch(path, options)` instead of `fetch`. It:
//   - prefixes a configurable API base (REACT_APP_API_BASE, default same-origin) for relative paths,
//   - attaches `X-Telegram-Init-Data` when running inside Telegram,
//   - otherwise behaves exactly like `fetch`.

const API_BASE = process.env.REACT_APP_API_BASE || '';

/** The signed Telegram WebApp initData string, or '' outside Telegram. */
export function telegramInitData() {
  if (typeof window === 'undefined') return '';
  return window.Telegram?.WebApp?.initData || '';
}

/** True for absolute URLs (http/https) — those are passed through without the API base. */
function isAbsolute(path) {
  return /^https?:\/\//i.test(path);
}

/**
 * fetch wrapper that adds the Telegram auth header and the API base for relative paths.
 * @param {string} path - relative (`/api/...`) or absolute URL
 * @param {RequestInit} [options]
 * @returns {Promise<Response>}
 */
export function apiFetch(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  const initData = telegramInitData();
  // Only attach the signed initData to OUR backend (relative paths). Never send it to an
  // absolute URL — that could be a third party (e.g. ipapi.co) and would leak the signature.
  if (initData && !isAbsolute(path)) headers['X-Telegram-Init-Data'] = initData;
  const url = isAbsolute(path) ? path : `${API_BASE}${path}`;
  return fetch(url, { ...options, headers });
}

/** Convenience: apiFetch + JSON parse. Throws on non-OK responses. */
export async function apiJson(path, options = {}) {
  const res = await apiFetch(path, options);
  if (!res.ok) {
    throw new Error(`Request to ${path} failed: ${res.status}`);
  }
  return res.json();
}
