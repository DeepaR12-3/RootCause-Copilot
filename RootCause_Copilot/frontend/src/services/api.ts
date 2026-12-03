/** Thin API client. Every backend response is {data, error}; errors become ApiError. */
const BASE = "/api/v1";
const TOKEN_KEY = "rootcause.token";
const USER_KEY = "rootcause.user";

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export interface SessionUser {
  username: string;
  role: "viewer" | "engineer" | "admin";
}

function read(storageKey: string): string | null {
  try {
    return sessionStorage.getItem(storageKey);
  } catch {
    return null;
  }
}

export function getUser(): SessionUser | null {
  const raw = read(USER_KEY);
  return raw && read(TOKEN_KEY) ? (JSON.parse(raw) as SessionUser) : null;
}

export function logout(): void {
  sessionStorage.removeItem(TOKEN_KEY);
  sessionStorage.removeItem(USER_KEY);
}

export async function login(username: string, password: string): Promise<SessionUser> {
  const response = await fetch(`${BASE}/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/x-www-form-urlencoded" },
    body: new URLSearchParams({ username, password }),
  });
  const body = await response.json();
  if (!response.ok) throw new ApiError(response.status, body.error?.message ?? "Login failed");
  const user: SessionUser = { username: body.username, role: body.role };
  sessionStorage.setItem(TOKEN_KEY, body.access_token);
  sessionStorage.setItem(USER_KEY, JSON.stringify(user));
  return user;
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = { Authorization: `Bearer ${read(TOKEN_KEY) ?? ""}` };
  let payload: BodyInit | undefined;
  if (body instanceof FormData) {
    payload = body;
  } else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  let response: Response;
  try {
    response = await fetch(BASE + path, { method, headers, body: payload });
  } catch {
    throw new ApiError(0, "Cannot reach the backend. Check that it is running.");
  }
  if (response.status === 401) {
    logout();
    window.location.assign("/login");
  }
  const parsed = await response.json().catch(() => null);
  if (!response.ok) throw new ApiError(response.status, parsed?.error?.message ?? `Request failed (${response.status})`);
  return parsed.data as T;
}

export const api = {
  get: <T,>(path: string) => request<T>("GET", path),
  post: <T,>(path: string, body?: unknown) => request<T>("POST", path, body),
  put: <T,>(path: string, body?: unknown) => request<T>("PUT", path, body),
  del: <T,>(path: string) => request<T>("DELETE", path),
};
