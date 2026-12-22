import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { getJson, getToken, postJson, setToken, setUnauthorizedHandler } from "./api";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [checking, setChecking] = useState(Boolean(getToken()));
  const [notice, setNotice] = useState("");

  const clear = useCallback((message) => {
    setToken(null);
    setUser(null);
    if (message) setNotice(message);
  }, []);

  // any 401 from the API signs the user out and explains why
  useEffect(() => {
    setUnauthorizedHandler((message) => clear(message || "Your session has ended. Please sign in again."));
  }, [clear]);

  // after a page reload, check that the stored token is still valid
  useEffect(() => {
    if (!getToken()) return;
    getJson("/api/auth/me")
      .then(setUser)
      .catch(() => clear())
      .finally(() => setChecking(false));
  }, [clear]);

  // sign out automatically when the token expires
  useEffect(() => {
    if (!user?.expires_at) return undefined;
    const wait = new Date(user.expires_at).getTime() - Date.now();
    const timer = setTimeout(() => clear("Your session expired. Please sign in again."), Math.max(wait, 0));
    return () => clearTimeout(timer);
  }, [user?.expires_at, clear]);

  const login = async (username, password) => {
    const data = await postJson("/api/auth/login", { username, password });
    setToken(data.token);
    setUser({ ...data.user, expires_at: new Date(Date.now() + data.expires_in * 1000).toISOString() });
    setNotice("");
  };

  const logout = async () => {
    try {
      await postJson("/api/auth/logout");
    } catch {
      // even if the call fails, sign out on this device
    }
    clear();
  };

  return (
    <AuthContext.Provider value={{ user, checking, notice, login, logout }}>{children}</AuthContext.Provider>
  );
}

export const useAuth = () => useContext(AuthContext);