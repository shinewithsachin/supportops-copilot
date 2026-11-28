// Browser storage can be unavailable (private mode, blocked site data): never let it throw.

export function readStore(key: string, store: "local" | "session" = "local"): string | null {
  try {
    return (store === "local" ? window.localStorage : window.sessionStorage).getItem(key);
  } catch {
    return null;
  }
}

export function writeStore(key: string, value: string | null, store: "local" | "session" = "local") {
  try {
    const s = store === "local" ? window.localStorage : window.sessionStorage;
    if (value === null) s.removeItem(key);
    else s.setItem(key, value);
  } catch {
    /* ignore */
  }
}
