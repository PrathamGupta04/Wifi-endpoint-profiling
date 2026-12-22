// All calls to the Flask API go through here, so the login token is added in one place.
export const API = "http://127.0.0.1:5000";

// sessionStorage: the token disappears when the browser tab is closed
const TOKEN_KEY = "ep_token";
let onUnauthorized = () => {};

export const setUnauthorizedHandler = (handler) => {
  onUnauthorized = handler;
};
export const getToken = () => sessionStorage.getItem(TOKEN_KEY);
export const setToken = (token) => {
  if (token) sessionStorage.setItem(TOKEN_KEY, token);
  else sessionStorage.removeItem(TOKEN_KEY);
};

export class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

async function request(path, options = {}) {
  const headers = { ...(options.headers || {}) };
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  if (options.body) headers["Content-Type"] = "application/json";

  let response;
  try {
    response = await fetch(`${API}${path}`, { ...options, headers });
  } catch {
    throw new ApiError("Cannot reach the API. Is the Flask server running?", 0);
  }

  let data = null;
  try {
    data = await response.json();
  } catch {
    // the reply was not JSON
  }

  // a 401 on any page except the login form means the session ended
  if (response.status === 401 && !path.startsWith("/api/auth/login")) {
    onUnauthorized(data?.error);
  }
  if (!response.ok) {
    throw new ApiError(data?.error || `Request failed (${response.status})`, response.status);
  }
  return data;
}

export const getJson = (path) => request(path);
export const postJson = (path, body) => request(path, { method: "POST", body: JSON.stringify(body ?? {}) });
export const patchJson = (path, body) => request(path, { method: "PATCH", body: JSON.stringify(body ?? {}) });
export const deleteJson = (path) => request(path, { method: "DELETE" });