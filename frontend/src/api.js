export const API_BASE = import.meta.env.VITE_API_BASE || "http://localhost:5000/api";

const TOKEN_KEY = "krushimitra_token";
const LEGACY_KEYS = [
  "krushi_mkt_v2",
  "krushi_coop_v1",
  "krushiconnect_farm_profiles",
  "user",
  "authUser",
];

export function getAuthToken() {
  try {
    return localStorage.getItem(TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setAuthToken(token) {
  try {
    if (token) {
      localStorage.setItem(TOKEN_KEY, token);
    }
  } catch (err) {
    console.error("Failed to store auth token:", err);
  }
}

export function clearAuthStorage() {
  try {
    localStorage.removeItem(TOKEN_KEY);
    for (const key of LEGACY_KEYS) {
      localStorage.removeItem(key);
    }
    // Remove any leftover Firebase auth keys in localStorage/sessionStorage
    for (let i = localStorage.length - 1; i >= 0; i--) {
      const k = localStorage.key(i);
      if (k && k.startsWith("firebase:")) {
        localStorage.removeItem(k);
      }
    }
    for (let i = sessionStorage.length - 1; i >= 0; i--) {
      const k = sessionStorage.key(i);
      if (k && k.startsWith("firebase:")) {
        sessionStorage.removeItem(k);
      }
    }
  } catch (err) {
    console.error("Failed to clear auth storage:", err);
  }
}

export function authHeaders(extra = {}) {
  const token = getAuthToken();
  return {
    "Content-Type": "application/json",
    ...(token ? { Authorization: `Bearer ${token}` } : {}),
    ...extra,
  };
}

export async function registerUser({ name, email, password }) {
  const res = await fetch(`${API_BASE}/auth/register`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, email, password }),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.error || "Registration failed.");
  }
  if (data.token) {
    setAuthToken(data.token);
  }
  return data;
}

export async function loginUser({ email, password }) {
  const res = await fetch(`${API_BASE}/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    throw new Error(data.error || "Invalid email or password.");
  }
  if (data.token) {
    setAuthToken(data.token);
  }
  return data;
}

export async function fetchCurrentUser() {
  const token = getAuthToken();
  if (!token) return null;

  try {
    const res = await fetch(`${API_BASE}/auth/me`, {
      method: "GET",
      headers: authHeaders(),
    });
    if (!res.ok) {
      clearAuthStorage();
      return null;
    }
    const data = await res.json();
    return data.user || null;
  } catch {
    return null;
  }
}

export async function logoutUser() {
  const token = getAuthToken();
  try {
    if (token) {
      await fetch(`${API_BASE}/auth/logout`, {
        method: "POST",
        headers: authHeaders(),
      });
    }
  } catch (err) {
    console.warn("Logout request error:", err);
  } finally {
    clearAuthStorage();
  }
}

export async function predictPrice(payload) {
  const res = await fetch(`${API_BASE}/predict_price`, {
    method: "POST",
    headers: authHeaders(),
    body: JSON.stringify(payload),
  });
  return res.json();
}

export async function estimateYield(payload) {
  const res = await fetch(`${API_BASE}/estimate_yield`, {
    method: "POST",
    headers: authHeaders(),
    body: JSON.stringify(payload),
  });
  return res.json();
}

export async function recommendCrop(payload) {
  const res = await fetch(`${API_BASE}/recommend_crop`, {
    method: "POST",
    headers: authHeaders(),
    body: JSON.stringify(payload),
  });
  return res.json();
}
