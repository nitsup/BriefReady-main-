import { getSupabaseClient } from "./supabase";

interface ApiConfig {
  baseUrl: string | null;
}

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code: string | null = null,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

export function getApiConfig(): ApiConfig {
  const baseUrl = import.meta.env.VITE_API_BASE_URL?.trim();

  return {
    baseUrl: baseUrl ? baseUrl.replace(/\/+$/, "") : null,
  };
}

export function getApiUrl(path: string): string {
  const { baseUrl } = getApiConfig();
  if (!baseUrl) {
    throw new ApiError(
      "The API address is not configured. Set VITE_API_BASE_URL and reload the app.",
      0,
    );
  }

  try {
    const parsedBaseUrl = new URL(baseUrl);
    const isLocalhost =
      parsedBaseUrl.hostname === "localhost" ||
      parsedBaseUrl.hostname === "127.0.0.1" ||
      parsedBaseUrl.hostname === "[::1]";
    if (
      parsedBaseUrl.username ||
      parsedBaseUrl.password ||
      (parsedBaseUrl.protocol !== "https:" &&
        !(isLocalhost && parsedBaseUrl.protocol === "http:"))
    ) {
      throw new ApiError(
        "The API address must use HTTPS except for local development.",
        0,
      );
    }

    return new URL(
      path.replace(/^\/+/, ""),
      `${parsedBaseUrl.toString().replace(/\/+$/, "")}/`,
    ).toString();
  } catch (error) {
    if (error instanceof ApiError) {
      throw error;
    }
    throw new ApiError("VITE_API_BASE_URL must be a valid absolute URL.", 0);
  }
}

export async function authenticatedFetch(
  path: string,
  accessToken: string,
  userId: string,
  init: RequestInit = {},
): Promise<Response> {
  const url = getApiUrl(path);
  const response = await fetch(url, createAuthenticatedInit(accessToken, init));
  const method = (init.method ?? "GET").toUpperCase();
  if (
    response.status !== 401 ||
    (method !== "GET" && method !== "HEAD") ||
    init.signal?.aborted
  ) {
    return response;
  }

  const { data, error } = await getSupabaseClient().auth.refreshSession();
  if (
    error ||
    data.session?.user.id !== userId ||
    !data.session.access_token ||
    data.session.access_token === accessToken
  ) {
    return response;
  }

  return fetch(
    url,
    createAuthenticatedInit(data.session.access_token, init),
  );
}

function createAuthenticatedInit(
  accessToken: string,
  init: RequestInit,
): RequestInit {
  const headers = new Headers(init.headers);
  headers.set("Authorization", `Bearer ${accessToken}`);
  return { ...init, headers };
}

export async function throwApiError(response: Response): Promise<never> {
  const body = await response.text();
  let message = `The request failed with status ${response.status}.`;
  let code: string | null = null;

  if (body) {
    try {
      const parsed: unknown = JSON.parse(body);
      if (isRecord(parsed)) {
        if (typeof parsed.error === "string") {
          code = parsed.error;
        }
        if (typeof parsed.detail === "string" && parsed.detail.length > 0) {
          message = parsed.detail;
        } else if (Array.isArray(parsed.detail)) {
          message = parsed.detail
            .map((item) =>
              isRecord(item) && typeof item.msg === "string" ? item.msg : null,
            )
            .filter((item): item is string => item !== null)
            .join(" ");
          if (!message) {
            message = `The request failed with status ${response.status}.`;
          }
        }
      }
    } catch {
      message = body;
    }
  }

  throw new ApiError(message, response.status, code);
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null;
}
