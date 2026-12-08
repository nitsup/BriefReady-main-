import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError, authenticatedFetch, getApiUrl } from "./api";

const authMocks = vi.hoisted(() => ({
  refreshSession: vi.fn(),
}));

vi.mock("./supabase", () => ({
  getSupabaseClient: () => ({
    auth: { refreshSession: authMocks.refreshSession },
  }),
}));

describe("authenticated API requests", () => {
  beforeEach(() => {
    vi.stubEnv("VITE_API_BASE_URL", "https://api.briefready.example");
    vi.stubGlobal("fetch", vi.fn());
    authMocks.refreshSession.mockResolvedValue({
      data: {
        session: {
          access_token: "refreshed-user-jwt",
          user: { id: "user-1" },
        },
      },
      error: null,
    });
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
    vi.clearAllMocks();
  });

  it("only allows HTTPS API origins outside localhost", () => {
    vi.stubEnv("VITE_API_BASE_URL", "http://api.example");
    expect(() => getApiUrl("/api/projects")).toThrow(ApiError);

    vi.stubEnv("VITE_API_BASE_URL", "http://localhost:8000");
    expect(getApiUrl("/api/projects")).toBe(
      "http://localhost:8000/api/projects",
    );
  });

  it("refreshes and retries an expired token for idempotent reads only", async () => {
    vi.mocked(fetch)
      .mockResolvedValueOnce(new Response(null, { status: 401 }))
      .mockResolvedValueOnce(new Response("[]", { status: 200 }));

    const response = await authenticatedFetch(
      "/api/projects",
      "expired-user-jwt",
      "user-1",
    );

    expect(response.status).toBe(200);
    expect(authMocks.refreshSession).toHaveBeenCalledOnce();
    expect(vi.mocked(fetch)).toHaveBeenCalledTimes(2);
    expect(
      new Headers(vi.mocked(fetch).mock.calls[0][1]?.headers).get("Authorization"),
    ).toBe("Bearer expired-user-jwt");
    expect(
      new Headers(vi.mocked(fetch).mock.calls[1][1]?.headers).get("Authorization"),
    ).toBe("Bearer refreshed-user-jwt");
  });

  it("does not replay a non-idempotent request after an authentication failure", async () => {
    vi.mocked(fetch).mockResolvedValue(new Response(null, { status: 401 }));

    const response = await authenticatedFetch(
      "/api/projects",
      "expired-user-jwt",
      "user-1",
      { method: "POST", body: "{}" },
    );

    expect(response.status).toBe(401);
    expect(vi.mocked(fetch)).toHaveBeenCalledOnce();
    expect(authMocks.refreshSession).not.toHaveBeenCalled();
  });

  it("does not retry a request if the refreshed session belongs to another user", async () => {
    authMocks.refreshSession.mockResolvedValue({
      data: {
        session: {
          access_token: "other-user-jwt",
          user: { id: "user-2" },
        },
      },
      error: null,
    });
    vi.mocked(fetch).mockResolvedValue(new Response(null, { status: 401 }));

    const response = await authenticatedFetch(
      "/api/projects",
      "expired-user-jwt",
      "user-1",
    );

    expect(response.status).toBe(401);
    expect(vi.mocked(fetch)).toHaveBeenCalledOnce();
  });
});
