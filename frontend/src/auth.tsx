import React, { useEffect, useState } from "react";
import "./auth.css";

type User = { username: string; expires_at: number };
const key = "sdlc-token";

export async function authorizedFetch(path: string, options: RequestInit = {}) {
  const token = sessionStorage.getItem(key);
  const headers = new Headers(options.headers);
  if (token) headers.set("Authorization", "Bearer " + token);
  const response = await fetch(path, { ...options, headers });
  if (response.status === 401 && token && token === sessionStorage.getItem(key)) {
    window.dispatchEvent(new Event("session-ended"));
  }
  return response;
}

export function ProtectedRoute({ children }: {
  children: (props: { username: string; logout: () => void }) => React.ReactNode;
}) {
  const [user, setUser] = useState<User | null>(null);
  const [busy, setBusy] = useState(!!sessionStorage.getItem(key));
  const [message, setMessage] = useState("");

  function clearSession(reason: string) {
    sessionStorage.removeItem(key);
    document.documentElement.dataset.theme = "dark";
    setUser(null);
    setMessage(reason);
  }

  useEffect(() => {
    let active = true;
    const expired = () => clearSession("Your session ended. Please sign in again.");
    window.addEventListener("session-ended", expired);
    if (sessionStorage.getItem(key)) {
      authorizedFetch("/auth/me")
        .then(async (response) => {
          if (response.status === 401) return;
          if (!response.ok) throw Error();
          const current = await response.json();
          if (active && sessionStorage.getItem(key)) setUser(current);
        })
        .catch(() => { if (active) clearSession("Could not verify your session. Please sign in again."); })
        .finally(() => { if (active) setBusy(false); });
    }
    return () => {
      active = false;
      window.removeEventListener("session-ended", expired);
    };
  }, []);

  useEffect(() => {
    if (!user) return;
    const timer = window.setTimeout(
      () => clearSession("Session expired. Please sign in again."),
      user.expires_at * 1000 - Date.now(),
    );
    return () => window.clearTimeout(timer);
  }, [user]);

  async function logout() {
    const request = authorizedFetch("/auth/logout", { method: "POST" });
    clearSession("");
    setBusy(true);
    try {
      const response = await request;
      if (!response.ok && response.status !== 401) throw Error();
    } catch {
      setMessage("Signed out locally. The server could not confirm logout.");
    } finally {
      setBusy(false);
    }
  }

  async function login(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setBusy(true);
    setMessage("");
    try {
      const response = await fetch("/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ username: form.get("username"), password: form.get("password") }),
      });
      if (response.status === 401) return setMessage("Incorrect username or password.");
      if (!response.ok) throw Error();
      const session = await response.json();
      sessionStorage.setItem(key, session.access_token);
      setUser({ username: session.username, expires_at: session.expires_at });
    } catch {
      setMessage("Sign-in unavailable. Check the API connection and try again.");
    } finally {
      setBusy(false);
    }
  }

  if (user) return children({ username: user.username, logout });
  return (
    <div className="login-screen">
      <form className="login-card" onSubmit={login}>
        <div className="login-brand">
          <img alt="" width="44" height="44" src="/workbench/favicon.svg" />
          SDLC Workbench
        </div>
        <h1>Sign in</h1>
        <p>Access your projects and review workflows.</p>
        <label>Username
          <input name="username" autoComplete="username" required autoFocus />
        </label>
        <label>Password
          <input name="password" type="password" autoComplete="current-password" required />
        </label>
        {message && <div role="alert">{message}</div>}
        <button type="submit" disabled={busy}>{busy ? "Please wait…" : "Sign in"}</button>
      </form>
    </div>
  );
}
