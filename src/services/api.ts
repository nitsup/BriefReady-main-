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
    return new URL(path.replace(/^\/+/, ""), `${baseUrl}/`).toString();
  } catch {
    throw new ApiError("VITE_API_BASE_URL must be a valid absolute URL.", 0);
  }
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
