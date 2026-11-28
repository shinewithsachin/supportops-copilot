import { readStore, writeStore } from "./storage";

const BASE = (import.meta.env.VITE_API_URL as string | undefined) ?? "";
export const API = `${BASE}/api/v1`;
const TOKEN_KEY = "supportops.token";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

export const getToken = () => readStore(TOKEN_KEY);
export const setToken = (token: string | null) => writeStore(TOKEN_KEY, token);

async function errorMessage(res: Response): Promise<string> {
  try {
    const body = await res.json();
    if (typeof body.detail === "string") return body.detail;
    if (Array.isArray(body.detail)) {
      return body.detail.map((d: { msg?: string }) => d.msg ?? "Invalid input").join(", ");
    }
  } catch {
    /* not JSON */
  }
  return `Request failed (${res.status})`;
}

export async function request<T>(
  path: string,
  options: RequestInit & { auth?: boolean; headers?: Record<string, string> } = {},
): Promise<T> {
  const { auth = true, headers = {}, ...rest } = options;
  const finalHeaders: Record<string, string> = { ...headers };
  if (rest.body && !(rest.body instanceof FormData)) finalHeaders["Content-Type"] = "application/json";
  const token = getToken();
  if (auth && token) finalHeaders.Authorization = `Bearer ${token}`;

  const res = await fetch(path.startsWith("http") || path.startsWith("/health") ? `${BASE}${path}` : `${API}${path}`, {
    ...rest,
    headers: finalHeaders,
  });
  if (res.status === 401 && auth) {
    setToken(null);
    if (!window.location.pathname.startsWith("/login")) window.location.assign("/login");
  }
  if (!res.ok) throw new ApiError(res.status, await errorMessage(res));
  if (res.status === 204) return undefined as T;
  return (await res.json()) as T;
}

export const api = {
  get: <T>(path: string) => request<T>(path),
  post: <T>(path: string, body?: unknown) =>
    request<T>(path, { method: "POST", body: body === undefined ? undefined : JSON.stringify(body) }),
  patch: <T>(path: string, body: unknown) =>
    request<T>(path, { method: "PATCH", body: JSON.stringify(body) }),
  del: <T>(path: string) => request<T>(path, { method: "DELETE" }),
  upload: <T>(path: string, form: FormData) => request<T>(path, { method: "POST", body: form }),
};
