/**
 * Centralized API URL configuration.
 *
 * Uses VITE_API_URL when set at build time (e.g. Render backend URL on Vercel).
 * Strips trailing slashes to avoid double-slash URLs (//api/...).
 * Falls back to empty string locally so Vite's dev proxy handles /api/* requests.
 */
export const API_BASE_URL = (import.meta.env.VITE_API_URL || '').replace(/\/+$/, '');

export function apiUrl(path: string): string {
  const normalizedPath = path.startsWith('/') ? path : `/${path}`;
  return `${API_BASE_URL}${normalizedPath}`;
}
