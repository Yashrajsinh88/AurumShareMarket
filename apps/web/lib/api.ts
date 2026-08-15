const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? "/api/v1";

export class ApiError extends Error {
  constructor(
    public readonly status: number,
    message: string,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

interface ValidationIssue {
  loc?: unknown[];
  msg?: string;
}

export function apiErrorMessage(body: unknown): string {
  if (!body || typeof body !== "object") return "The service could not complete this request.";
  const problem = body as { detail?: unknown; title?: unknown };
  if (typeof problem.detail === "string") return problem.detail;
  if (Array.isArray(problem.detail)) {
    const messages = problem.detail
      .filter((issue): issue is ValidationIssue => Boolean(issue) && typeof issue === "object")
      .map((issue) => issue.msg)
      .filter((message): message is string => Boolean(message));
    if (messages.length) return messages.join("; ");
  }
  if (typeof problem.title === "string") return problem.title;
  return "The service could not complete this request.";
}

function csrfToken(): string | null {
  if (typeof document === "undefined") return null;
  const value = document.cookie
    .split("; ")
    .find((part) => part.startsWith("aurum_csrf="))
    ?.split("=")[1];
  return value ? decodeURIComponent(value) : null;
}

export async function apiRequest<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Accept", "application/json");
  if (init.body) headers.set("Content-Type", "application/json");
  if (init.method && !["GET", "HEAD", "OPTIONS"].includes(init.method.toUpperCase())) {
    const csrf = csrfToken();
    if (csrf) headers.set("X-CSRF-Token", csrf);
  }
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
    credentials: "include",
  });
  if (!response.ok) {
    const body: unknown = await response.json().catch(() => null);
    throw new ApiError(response.status, apiErrorMessage(body));
  }
  return (await response.json()) as T;
}
