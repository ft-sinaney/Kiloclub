import type { User } from "./types";

const KEY = "cograde.token";
export const getToken = () => localStorage.getItem(KEY);
export const setToken = (t: string | null) => (t ? localStorage.setItem(KEY, t) : localStorage.removeItem(KEY));

export class ApiError extends Error {
  status: number;
  problems: string[];
  constructor(status: number, message: string, problems: string[] = []) {
    super(message);
    this.status = status;
    this.problems = problems;
  }
}

let onUnauthorized: () => void = () => {};
export const setUnauthorizedHandler = (fn: () => void) => (onUnauthorized = fn);

function describe(detail: unknown): { message: string; problems: string[] } {
  if (typeof detail === "string") return { message: detail, problems: [] };
  if (detail && typeof detail === "object" && "message" in detail) {
    const d = detail as { message: string; problems?: string[] };
    return { message: d.message, problems: d.problems ?? [] };
  }
  if (Array.isArray(detail)) return { message: detail.map((e) => (e as { msg?: string }).msg ?? "Invalid input").join("; "), problems: [] };
  return { message: "Something went wrong. Please try again.", problems: [] };
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  if (init.body && !(init.body instanceof FormData)) headers.set("Content-Type", "application/json");
  let res: Response;
  try {
    res = await fetch(`/api${path}`, { ...init, headers });
  } catch {
    throw new ApiError(0, "Cannot reach the server. Check that the CoGrade backend is running.");
  }
  if (res.status === 401 && path !== "/auth/login") onUnauthorized();
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    const d = describe(body.detail);
    throw new ApiError(res.status, d.message, d.problems);
  }
  const type = res.headers.get("content-type") ?? "";
  return (type.includes("json") ? res.json() : res.blob()) as Promise<T>;
}

const json = (body: unknown): RequestInit => ({ body: JSON.stringify(body) });

export const api = {
  get: <T>(path: string) => request<T>(path),
  post: <T>(path: string, body?: unknown) => request<T>(path, { method: "POST", ...(body === undefined ? {} : json(body)) }),
  put: <T>(path: string, body: unknown) => request<T>(path, { method: "PUT", ...json(body) }),
  patch: <T>(path: string, body: unknown) => request<T>(path, { method: "PATCH", ...json(body) }),
  del: <T>(path: string) => request<T>(path, { method: "DELETE" }),
  form: <T>(path: string, data: FormData) => request<T>(path, { method: "POST", body: data }),
  login: (email: string, password: string) => request<{ token: string; user: User }>("/auth/login", { method: "POST", ...json({ email, password }) }),
};

export async function download(path: string, filename: string) {
  const blob = await api.get<Blob>(path);
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}
