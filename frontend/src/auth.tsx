import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import {
  api, clearTokens, hasSession, setSessionExpiredHandler, storeTokens, type Tokens, type User,
} from "./api";

interface Auth {
  user: User | null;
  /** Message for the login page, e.g. why the user was logged out. */
  notice: string;
  login: (email: string, password: string, code: string) => Promise<void>;
  startSession: (tokens: Tokens, user: User) => void;
  updateUser: (user: User) => void;
  logout: (notice?: string) => void;
}

const AuthContext = createContext<Auth | null>(null);

export function useAuth(): Auth {
  const auth = useContext(AuthContext);
  if (!auth) throw new Error("useAuth() needs an <AuthProvider>");
  return auth;
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [notice, setNotice] = useState("");
  const [loading, setLoading] = useState(hasSession);
  const [loadError, setLoadError] = useState("");

  function logout(message = "") {
    clearTokens();
    setUser(null);
    setNotice(message);
  }

  function startSession(tokens: Tokens, newUser: User) {
    storeTokens(tokens);
    setNotice("");
    setUser(newUser);
  }

  async function login(email: string, password: string, code: string) {
    storeTokens(await api.login(email, password, code));
    setUser(await api.me());
    setNotice("");
  }

  function restore() {
    setLoading(true);
    setLoadError("");
    api.me()
      .then(setUser)
      .catch((error: Error) => {
        // An ended session was cleared by the handler; otherwise offer a retry.
        if (hasSession()) setLoadError(error.message);
      })
      .finally(() => setLoading(false));
  }

  useEffect(() => {
    setSessionExpiredHandler(() => logout("Your session has expired. Please log in again."));
    if (hasSession()) restore();
  }, []);

  if (loading) return <p className="center" role="status">Loading…</p>;
  if (loadError) {
    return (
      <div className="center">
        <p role="alert">{loadError}</p>
        <button onClick={restore}>Try again</button>
      </div>
    );
  }
  return (
    <AuthContext value={{ user, notice, login, startSession, updateUser: setUser, logout }}>
      {children}
    </AuthContext>
  );
}
