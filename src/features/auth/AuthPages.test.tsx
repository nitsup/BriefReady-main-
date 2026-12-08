import { vi, beforeEach, describe, expect, it } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import {
  AuthSessionProvider,
  getSafeReturnPath,
  useAuthSession,
} from "../../app/AuthSession";
import {
  AuthCallbackPage,
  ForgotPasswordPage,
  LoginPage,
  RequireAuth,
  ResetPasswordPage,
  SignupPage,
} from "./AuthPages";

const authMocks = vi.hoisted(() => ({
  session: null as {
    access_token: string;
    user: { id: string; email: string };
  } | null,
  listener: null as ((event: string, session: unknown) => void) | null,
  siteKey: null as string | null,
  getSession: vi.fn(),
  signUp: vi.fn(),
  signInWithPassword: vi.fn(),
  signInWithOAuth: vi.fn(),
  resend: vi.fn(),
  resetPasswordForEmail: vi.fn(),
  updateUser: vi.fn(),
  signOut: vi.fn(),
}));

vi.mock("../../services/supabase", () => ({
  getSupabaseClient: () => ({
    auth: {
      getSession: authMocks.getSession,
      onAuthStateChange: (
        callback: (event: string, session: unknown) => void,
      ) => {
        authMocks.listener = callback;
        return {
          data: { subscription: { unsubscribe: vi.fn() } },
        };
      },
      signUp: authMocks.signUp,
      signInWithPassword: authMocks.signInWithPassword,
      signInWithOAuth: authMocks.signInWithOAuth,
      resend: authMocks.resend,
      resetPasswordForEmail: authMocks.resetPasswordForEmail,
      updateUser: authMocks.updateUser,
      signOut: authMocks.signOut,
    },
  }),
  getAuthRedirectUrl: (path = "/auth/callback") =>
    new URL(path, window.location.origin).toString(),
  getTurnstileSiteKey: () => authMocks.siteKey,
}));

vi.mock("@marsidev/react-turnstile", () => ({
  Turnstile: ({
    onSuccess,
    onExpire,
  }: {
    onSuccess?: (token: string) => void;
    onExpire?: () => void;
  }) => (
    <div>
      <button onClick={() => onSuccess?.("captcha-token")} type="button">
        Complete CAPTCHA
      </button>
      <button onClick={() => onExpire?.()} type="button">
        Expire CAPTCHA
      </button>
    </div>
  ),
}));

function createSession() {
  return {
    access_token: "signed-in-user-jwt",
    user: { id: "user-1", email: "person@example.com" },
  };
}

function PrivatePage() {
  const { session, signOut } = useAuthSession();
  return (
    <section>
      <h1>Private workspace</h1>
      <p>{session?.user.email}</p>
      <output data-testid="access-token">{session?.access_token}</output>
      <button onClick={() => void signOut()} type="button">
        Test sign out
      </button>
    </section>
  );
}

function renderAuthPage(initialEntry: string) {
  return render(
    <MemoryRouter initialEntries={[initialEntry]}>
      <AuthSessionProvider>
        <Routes>
          <Route element={<LoginPage />} path="/login" />
          <Route element={<SignupPage />} path="/signup" />
          <Route element={<ForgotPasswordPage />} path="/forgot-password" />
          <Route element={<AuthCallbackPage />} path="/auth/callback" />
          <Route element={<ResetPasswordPage />} path="/reset-password" />
          <Route element={<RequireAuth />}>
            <Route element={<PrivatePage />} path="/private" />
          </Route>
        </Routes>
      </AuthSessionProvider>
    </MemoryRouter>,
  );
}

describe("Supabase authentication experience", () => {
  beforeEach(() => {
    authMocks.session = null;
    authMocks.listener = null;
    authMocks.siteKey = "public-test-sitekey";
    authMocks.getSession.mockResolvedValue({
      data: { session: null },
      error: null,
    });
    authMocks.signUp.mockResolvedValue({
      data: { session: null, user: { id: "new-user" } },
      error: null,
    });
    authMocks.resend.mockResolvedValue({ data: { user: null }, error: null });
    authMocks.signInWithPassword.mockImplementation(async () => {
      const session = createSession();
      authMocks.session = session;
      authMocks.listener?.("SIGNED_IN", session);
      return { data: { session }, error: null };
    });
    authMocks.signInWithOAuth.mockResolvedValue({
      data: { provider: "google", url: "https://accounts.example" },
      error: null,
    });
    authMocks.resetPasswordForEmail.mockResolvedValue({ data: {}, error: null });
    authMocks.updateUser.mockResolvedValue({
      data: { user: { id: "user-1" } },
      error: null,
    });
    authMocks.signOut.mockImplementation(async () => {
      authMocks.session = null;
      authMocks.listener?.("SIGNED_OUT", null);
      return { error: null };
    });
    vi.clearAllMocks();
  });

  it("accepts only safe same-origin post-auth destinations", () => {
    expect(getSafeReturnPath("/projects/one?tab=history")).toBe(
      "/projects/one?tab=history",
    );
    expect(getSafeReturnPath("//outside.example")).toBe("/");
    expect(getSafeReturnPath("/\\\\outside.example")).toBe("/");
    expect(getSafeReturnPath("/auth/callback")).toBe("/");
  });

  it("restores an existing session before showing a protected route", async () => {
    authMocks.session = createSession();
    authMocks.getSession.mockResolvedValue({
      data: { session: authMocks.session },
      error: null,
    });

    renderAuthPage("/private");

    expect(await screen.findByRole("heading", { name: "Private workspace" }))
      .toBeInTheDocument();
    expect(screen.getByText("person@example.com")).toBeInTheDocument();
  });

  it("uses refreshed sessions and follows Supabase account changes", async () => {
    authMocks.session = createSession();
    authMocks.getSession.mockResolvedValue({
      data: { session: authMocks.session },
      error: null,
    });
    renderAuthPage("/private");

    expect(await screen.findByTestId("access-token")).toHaveTextContent(
      "signed-in-user-jwt",
    );
    authMocks.listener?.("TOKEN_REFRESHED", {
      ...createSession(),
      access_token: "refreshed-user-jwt",
    });
    expect(await screen.findByTestId("access-token")).toHaveTextContent(
      "refreshed-user-jwt",
    );

    authMocks.listener?.("SIGNED_IN", {
      access_token: "second-user-jwt",
      user: { id: "user-2", email: "second@example.com" },
    });
    expect(await screen.findByText("second@example.com")).toBeInTheDocument();
  });

  it("allows sign-in after a transient session-restoration failure", async () => {
    const user = userEvent.setup();
    authMocks.getSession.mockRejectedValue(new Error("network unavailable"));
    renderAuthPage("/private");

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Your previous session could not be restored.",
    );
    await user.type(screen.getByLabelText(/Email address/), "person@example.com");
    await user.type(screen.getByLabelText(/^Password/), "password123");
    expect(screen.getByRole("button", { name: "Sign in" })).toBeEnabled();
    await user.click(screen.getByRole("button", { name: "Complete CAPTCHA" }));
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("heading", { name: "Private workspace" }))
      .toBeInTheDocument();
  });

  it("requires authentication and navigates to the protected route after login", async () => {
    const user = userEvent.setup();
    renderAuthPage("/private");

    await user.type(await screen.findByLabelText(/Email address/), "person@example.com");
    await user.type(screen.getByLabelText(/^Password/), "password123");
    await user.click(screen.getByRole("button", { name: "Complete CAPTCHA" }));
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("heading", { name: "Private workspace" }))
      .toBeInTheDocument();
    expect(authMocks.signInWithPassword).toHaveBeenCalledWith({
      email: "person@example.com",
      password: "password123",
      options: { captchaToken: "captcha-token" },
    });
  });

  it("sends a Turnstile token for email signup and displays the verification state", async () => {
    const user = userEvent.setup();
    renderAuthPage("/signup");

    await user.type(await screen.findByLabelText(/Email address/), "new@example.com");
    await user.type(screen.getByLabelText(/^Password/), "password123");
    await user.type(screen.getByLabelText(/Confirm password/), "password123");
    await user.click(screen.getByRole("button", { name: "Complete CAPTCHA" }));
    await user.click(screen.getByRole("button", { name: "Create account" }));

    expect(await screen.findByRole("status")).toHaveTextContent(
      "Check your email for a verification link",
    );
    expect(authMocks.signUp).toHaveBeenCalledWith({
      email: "new@example.com",
      password: "password123",
      options: {
        captchaToken: "captcha-token",
        emailRedirectTo: "http://localhost:3000/auth/callback",
      },
    });
  });

  it("resends the email verification link with a fresh CAPTCHA token", async () => {
    const user = userEvent.setup();
    renderAuthPage("/signup");

    await user.type(await screen.findByLabelText(/Email address/), "new@example.com");
    await user.type(screen.getByLabelText(/^Password/), "password123");
    await user.type(screen.getByLabelText(/Confirm password/), "password123");
    await user.click(screen.getByRole("button", { name: "Complete CAPTCHA" }));
    await user.click(screen.getByRole("button", { name: "Create account" }));
    await user.click(screen.getByRole("button", { name: "Complete CAPTCHA" }));
    await user.click(screen.getByRole("button", { name: "Resend verification email" }));

    expect(await screen.findByRole("status")).toHaveTextContent(
      "a new link is on its way",
    );
    expect(authMocks.resend).toHaveBeenCalledWith({
      type: "signup",
      email: "new@example.com",
      options: {
        emailRedirectTo: "http://localhost:3000/auth/callback",
        captchaToken: "captcha-token",
      },
    });
  });

  it("explains that an unverified email must be verified before signing in", async () => {
    const user = userEvent.setup();
    authMocks.signInWithPassword.mockResolvedValue({
      data: { session: null, user: null },
      error: { code: "email_not_confirmed", message: "Email not confirmed" },
    });
    renderAuthPage("/login");

    await user.type(await screen.findByLabelText(/Email address/), "new@example.com");
    await user.type(screen.getByLabelText(/^Password/), "password123");
    await user.click(screen.getByRole("button", { name: "Complete CAPTCHA" }));
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Please verify your email address before signing in.",
    );
  });

  it("passes the CAPTCHA token and safe callback target to Google OAuth", async () => {
    const user = userEvent.setup();
    renderAuthPage("/private");
    await screen.findByLabelText(/Email address/);
    await user.click(screen.getByRole("button", { name: "Complete CAPTCHA" }));
    await user.click(screen.getByRole("button", { name: "Continue with Google" }));

    await waitFor(() => {
      expect(authMocks.signInWithOAuth).toHaveBeenCalledWith({
        provider: "google",
        options: {
          captchaToken: "captcha-token",
          redirectTo: "http://localhost:3000/auth/callback?next=%2Fprivate",
        },
      });
    });
  });

  it("handles the OAuth callback and returns to its validated destination", async () => {
    authMocks.session = createSession();
    authMocks.getSession.mockResolvedValue({
      data: { session: authMocks.session },
      error: null,
    });

    renderAuthPage("/auth/callback?next=%2Fprivate");

    expect(await screen.findByRole("heading", { name: "Private workspace" }))
      .toBeInTheDocument();
  });

  it("shows a clear message when the OAuth provider cancels sign-in", async () => {
    renderAuthPage("/auth/callback?error=access_denied");

    expect(await screen.findByRole("heading", { name: "Sign-in could not be completed" }))
      .toBeInTheDocument();
    expect(screen.getByText(/Google sign-in was cancelled/)).toBeInTheDocument();
  });

  it("requests password recovery with a CAPTCHA token", async () => {
    const user = userEvent.setup();
    renderAuthPage("/forgot-password");

    await user.type(await screen.findByLabelText(/Email address/), "person@example.com");
    await user.click(screen.getByRole("button", { name: "Complete CAPTCHA" }));
    await user.click(screen.getByRole("button", { name: "Send reset link" }));

    expect(await screen.findByRole("status")).toHaveTextContent(
      "If an account exists for that address",
    );
    expect(authMocks.resetPasswordForEmail).toHaveBeenCalledWith(
      "person@example.com",
      {
        captchaToken: "captcha-token",
        redirectTo: "http://localhost:3000/reset-password",
      },
    );
  });

  it("allows a recovery session to update the password without storing credentials", async () => {
    const user = userEvent.setup();
    authMocks.session = createSession();
    authMocks.getSession.mockResolvedValue({
      data: { session: authMocks.session },
      error: null,
    });
    renderAuthPage("/reset-password");

    await user.type(await screen.findByLabelText(/New password/), "newPassword123");
    await user.type(screen.getByLabelText(/Confirm new password/), "newPassword123");
    await user.click(screen.getByRole("button", { name: "Update password" }));

    expect(await screen.findByRole("status")).toHaveTextContent(
      "Your password has been updated.",
    );
    expect(authMocks.updateUser).toHaveBeenCalledWith({
      password: "newPassword123",
    });
  });

  it("clears an expired CAPTCHA and provides a visible retry action", async () => {
    const user = userEvent.setup();
    renderAuthPage("/login");

    await screen.findByLabelText(/Email address/);
    await user.click(screen.getByRole("button", { name: "Complete CAPTCHA" }));
    await user.click(screen.getByRole("button", { name: "Expire CAPTCHA" }));

    expect(screen.getByRole("alert")).toHaveTextContent("challenge expired");
    expect(screen.getByRole("button", { name: "Retry challenge" })).toBeInTheDocument();
  });

  it("clears rejected CAPTCHA tokens and requires solving the challenge again", async () => {
    const user = userEvent.setup();
    authMocks.signInWithPassword.mockRejectedValue(
      new Error("captcha verification failed"),
    );
    renderAuthPage("/login");

    await user.type(await screen.findByLabelText(/Email address/), "person@example.com");
    await user.type(screen.getByLabelText(/^Password/), "password123");
    await user.click(screen.getByRole("button", { name: "Complete CAPTCHA" }));
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "security challenge was rejected",
    );

    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Complete the security challenge before signing in.",
    );
  });

  it("signs out and sends the user back to the public login route", async () => {
    const user = userEvent.setup();
    authMocks.session = createSession();
    authMocks.getSession.mockResolvedValue({
      data: { session: authMocks.session },
      error: null,
    });
    renderAuthPage("/private");

    await user.click(
      await screen.findByRole("button", { name: "Test sign out" }),
    );
    expect(await screen.findByRole("heading", { name: "Welcome back" }))
      .toBeInTheDocument();
    expect(authMocks.signOut).toHaveBeenCalledOnce();
  });
});
