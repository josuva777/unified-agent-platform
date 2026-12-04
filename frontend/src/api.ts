export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

let tokenPrompt: Promise<string | null> | null = null;

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }
  const token = sessionStorage.getItem("uap_api_token");
  if (token) headers.set("Authorization", `Bearer ${token}`);

  let response = await fetch(path, { ...init, headers });
  if (response.status === 401 && !headers.has("Authorization")) {
    tokenPrompt ??= Promise.resolve(window.prompt("Enter the UAP API token")).finally(() => {
      tokenPrompt = null;
    });
    const entered = await tokenPrompt;
    if (entered) {
      sessionStorage.setItem("uap_api_token", entered);
      headers.set("Authorization", `Bearer ${entered}`);
      response = await fetch(path, { ...init, headers });
    }
  }

  const text = await response.text();
  let data: unknown;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = { detail: `Request failed (${response.status})` };
  }
  if (!response.ok) {
    const message =
      typeof data === "object" && data !== null && "detail" in data
        ? String(data.detail)
        : `Request failed (${response.status})`;
    throw new ApiError(message, response.status);
  }
  return data as T;
}

export function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : "Something went wrong.";
}
