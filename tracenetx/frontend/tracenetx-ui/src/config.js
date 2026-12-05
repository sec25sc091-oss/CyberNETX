/**
 * Shared frontend API configuration and Analyst Key session storage helper.
 * Never hardcodes API keys in source; Analyst Key lives in sessionStorage/React state only.
 */
export const API_URL = process.env.REACT_APP_API_URL || "http://localhost:8001";

export function getAnalystKey() {
  try {
    return window.sessionStorage.getItem("tracenetx_analyst_key") || "";
  } catch {
    return "";
  }
}

export function setAnalystKey(key) {
  try {
    if (key) {
      window.sessionStorage.setItem("tracenetx_analyst_key", key);
    } else {
      window.sessionStorage.removeItem("tracenetx_analyst_key");
    }
  } catch {
    // ignore storage errors in restricted environments
  }
}

export function authHeaders(extra = {}) {
  const key = getAnalystKey();
  return key ? { ...extra, "X-API-Key": key } : { ...extra };
}
