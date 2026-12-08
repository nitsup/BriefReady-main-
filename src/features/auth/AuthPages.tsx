import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import {
  Link,
  Navigate,
  useLocation,
  useNavigate,
  useSearchParams,
  Outlet,
} from "react-router-dom";
import {
  getSafeReturnPath,
  useAuthSession,
} from "../../app/AuthSession";
import { Button, ButtonLink } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { FormField, inputStyles } from "../../components/ui/FormField";
import { useTurnstileChallenge } from "./TurnstileChallenge";

function AuthLayout({
  eyebrow = "Brief Ready",
  title,
  description,
  children,
}: {
  eyebrow?: string;
  title: string;
  description: string;
  children: ReactNode;
}) {
  return (
    <main className="min-h-screen bg-[#f5f7f9] px-4 py-10 sm:px-6 sm:py-16">
      <div className="mx-auto max-w-md">
        <Link
          className="mb-6 inline-flex items-center gap-2 rounded-md font-semibold text-slate-900 focus-visible:outline focus-visible:outline-2 focus-visible:outline-sky-700"
          to="/"
        >
          <span className="grid h-9 w-9 place-items-center rounded-lg bg-slate-950 text-xs font-bold text-white">
            BR
          </span>
          Brief Ready
        </Link>
        <Card className="p-5 sm:p-8">
          <p className="text-sm font-semibold text-sky-800">{eyebrow}</p>
          <h1 className="mt-2 text-2xl font-semibold tracking-tight text-slate-950">
            {title}
          </h1>
          <p className="mt-2 text-sm leading-6 text-slate-600">{description}</p>
          <div className="mt-6">{children}</div>
        </Card>
      </div>
    </main>
  );
}

function ErrorMessage({ children }: { children: ReactNode }) {
  return (
    <p
      aria-live="assertive"
      className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm leading-6 text-rose-800"
      role="alert"
    >
      {children}
    </p>
  );
}

function getErrorMessage(error: unknown): string {
  return error instanceof Error
    ? error.message
    : "The request could not be completed. Please try again.";
}

function isCaptchaError(error: unknown): boolean {
  return error instanceof Error && /captcha|turnstile|challenge/i.test(error.message);
}

function getReturnPath(state: unknown): string {
  if (
    typeof state === "object" &&
    state !== null &&
    "from" in state &&
    typeof state.from === "object" &&
    state.from !== null &&
    "pathname" in state.from &&
    typeof state.from.pathname === "string" &&
    state.from.pathname.startsWith("/") &&
    !state.from.pathname.startsWith("//")
  ) {
    return getSafeReturnPath(state.from.pathname);
  }
  return "/";
}

export function LoginPage() {
  const { signIn, signInWithGoogle, session, isLoading, configurationError, sessionError } =
    useAuthSession();
  const location = useLocation();
  const navigate = useNavigate();
  const captcha = useTurnstileChallenge();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(configurationError);
  const returnPath = getReturnPath(location.state);

  useEffect(() => {
    if (!isLoading && session) {
      navigate(returnPath, { replace: true });
    }
  }, [isLoading, navigate, returnPath, session]);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (captcha.required && !captcha.token) {
      setError("Complete the security challenge before signing in.");
      return;
    }
    setIsSubmitting(true);
    try {
      await signIn(email.trim(), password, captcha.token ?? undefined);
      navigate(returnPath, { replace: true });
    } catch (caughtError) {
      if (isCaptchaError(caughtError)) {
        captcha.reset();
        setError("The security challenge was rejected. Complete it again and retry.");
      } else {
        setError(getErrorMessage(caughtError));
      }
    } finally {
      setIsSubmitting(false);
    }
  }

  async function handleGoogleSignIn() {
    setError(null);
    if (captcha.required && !captcha.token) {
      setError("Complete the security challenge before continuing with Google.");
      return;
    }
    setIsSubmitting(true);
    try {
      await signInWithGoogle(captcha.token ?? undefined, returnPath);
    } catch (caughtError) {
      if (isCaptchaError(caughtError)) {
        captcha.reset();
        setError("The security challenge was rejected. Complete it again and retry.");
      } else {
        setError(getErrorMessage(caughtError));
      }
      setIsSubmitting(false);
    }
  }

  if (isLoading) {
    return <AuthLoading />;
  }

  return (
    <AuthLayout
      title="Welcome back"
      description="Sign in to continue to your saved projects."
    >
      <form className="space-y-5" onSubmit={handleSubmit}>
        <FormField id="login-email" label="Email address" required>
          <input
            autoComplete="email"
            className={inputStyles}
            id="login-email"
            onChange={(event) => setEmail(event.currentTarget.value)}
            required
            type="email"
            value={email}
          />
        </FormField>
        <FormField id="login-password" label="Password" required>
          <input
            autoComplete="current-password"
            className={inputStyles}
            id="login-password"
            onChange={(event) => setPassword(event.currentTarget.value)}
            required
            type="password"
            value={password}
          />
        </FormField>
        <div className="flex justify-end">
          <Link className="text-sm font-medium text-sky-800 hover:underline" to="/forgot-password">
            Forgot password?
          </Link>
        </div>
        {captcha.widget}
        {sessionError && !error && !configurationError && (
          <ErrorMessage>
            Your previous session could not be restored. Sign in again to continue.
          </ErrorMessage>
        )}
        {(error || configurationError) && (
          <ErrorMessage>{error ?? configurationError}</ErrorMessage>
        )}
        <Button
          className="w-full"
          disabled={isSubmitting || Boolean(configurationError) || !email || !password}
          type="submit"
        >
          {isSubmitting ? "Signing in…" : "Sign in"}
        </Button>
      </form>
      <div className="my-5 flex items-center gap-3 text-xs text-slate-400">
        <span className="h-px flex-1 bg-slate-200" />
        or
        <span className="h-px flex-1 bg-slate-200" />
      </div>
      <Button
        className="w-full"
        disabled={isSubmitting || Boolean(configurationError)}
        onClick={() => void handleGoogleSignIn()}
        type="button"
        variant="secondary"
      >
        Continue with Google
      </Button>
      <p className="mt-5 text-center text-sm text-slate-600">
        New to Brief Ready?{" "}
        <Link className="font-semibold text-sky-800 hover:underline" to="/signup" state={location.state}>
          Create an account
        </Link>
      </p>
    </AuthLayout>
  );
}

export function SignupPage() {
  const {
    signUp,
    resendSignupVerification,
    isLoading,
    session,
    configurationError,
    sessionError,
  } = useAuthSession();
  const location = useLocation();
  const navigate = useNavigate();
  const captcha = useTurnstileChallenge();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(configurationError);
  const [message, setMessage] = useState<string | null>(null);
  const [verificationPending, setVerificationPending] = useState(false);
  const [isResending, setIsResending] = useState(false);

  useEffect(() => {
    if (!isLoading && session) {
      navigate(getReturnPath(location.state), { replace: true });
    }
  }, [isLoading, location.state, navigate, session]);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setMessage(null);
    if (password !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }
    if (captcha.required && !captcha.token) {
      setError("Complete the security challenge before creating your account.");
      return;
    }
    setIsSubmitting(true);
    try {
      const needsVerification = await signUp(
        email.trim(),
        password,
        captcha.token ?? undefined,
      );
      if (needsVerification) {
        setMessage("Check your email for a verification link to finish creating your account.");
        setVerificationPending(true);
        captcha.reset();
      } else {
        navigate(getReturnPath(location.state), { replace: true });
      }

    } catch (caughtError) {
      if (isCaptchaError(caughtError)) {
        captcha.reset();
        setError("The security challenge was rejected. Complete it again and retry.");
      } else {
        setError(getErrorMessage(caughtError));
      }
    } finally {
      setIsSubmitting(false);
    }
  }

  async function handleResendVerification() {
    setError(null);
    if (captcha.required && !captcha.token) {
      setError("Complete the security challenge before resending the verification email.");
      return;
    }
    setIsResending(true);
    try {
      await resendSignupVerification(email.trim(), captcha.token ?? undefined);
      setMessage("If this address needs verification, a new link is on its way.");
      captcha.reset();
    } catch (caughtError) {
      if (isCaptchaError(caughtError)) {
        captcha.reset();
        setError("The security challenge was rejected. Complete it again and retry.");
      } else {
        setError(getErrorMessage(caughtError));
      }
    } finally {
      setIsResending(false);
    }
  }

  if (isLoading) {
    return <AuthLoading />;
  }

  return (
    <AuthLayout
      title="Create your account"
      description="Save project briefs and return to them whenever you need."
    >
      <form className="space-y-5" onSubmit={handleSubmit}>
        <FormField id="signup-email" label="Email address" required>
          <input
            autoComplete="email"
            className={inputStyles}
            id="signup-email"
            onChange={(event) => setEmail(event.currentTarget.value)}
            required
            type="email"
            value={email}
          />
        </FormField>
        <FormField id="signup-password" label="Password" required>
          <input
            autoComplete="new-password"
            className={inputStyles}
            id="signup-password"
            minLength={8}
            onChange={(event) => setPassword(event.currentTarget.value)}
            required
            type="password"
            value={password}
          />
        </FormField>
        <FormField id="signup-confirm-password" label="Confirm password" required>
          <input
            autoComplete="new-password"
            className={inputStyles}
            id="signup-confirm-password"
            minLength={8}
            onChange={(event) => setConfirmPassword(event.currentTarget.value)}
            required
            type="password"
            value={confirmPassword}
          />
        </FormField>
        {captcha.widget}
        {sessionError && !error && !configurationError && (
          <ErrorMessage>
            Your previous session could not be restored. You can continue by signing in.
          </ErrorMessage>
        )}
        {error && <ErrorMessage>{error}</ErrorMessage>}
        {message && (
          <p className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm leading-6 text-emerald-900" role="status">
            {message}
          </p>
        )}
        <Button
          className="w-full"
          disabled={
            isSubmitting ||
            Boolean(configurationError) ||
            !email ||
            !password ||
            !confirmPassword
          }
          type="submit"
        >
          {isSubmitting ? "Creating account…" : "Create account"}
        </Button>
        {verificationPending && (
          <Button
            className="w-full"
            disabled={isResending || Boolean(configurationError)}
            onClick={() => void handleResendVerification()}
            type="button"
            variant="secondary"
          >
            {isResending ? "Resending…" : "Resend verification email"}
          </Button>
        )}
      </form>
      <p className="mt-5 text-center text-sm text-slate-600">
        Already have an account?{" "}
        <Link className="font-semibold text-sky-800 hover:underline" to="/login" state={location.state}>
          Sign in
        </Link>
      </p>
    </AuthLayout>
  );
}

export function ForgotPasswordPage() {
  const { requestPasswordReset, configurationError } = useAuthSession();
  const captcha = useTurnstileChallenge();
  const [email, setEmail] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(configurationError);
  const [sent, setSent] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (captcha.required && !captcha.token) {
      setError("Complete the security challenge before requesting a reset link.");
      return;
    }
    setIsSubmitting(true);
    try {
      await requestPasswordReset(email.trim(), captcha.token ?? undefined);
      setSent(true);
    } catch (caughtError) {
      if (isCaptchaError(caughtError)) {
        captcha.reset();
        setError("The security challenge was rejected. Complete it again and retry.");
      } else {
        setError(getErrorMessage(caughtError));
      }
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <AuthLayout
      title="Reset your password"
      description="We’ll send a reset link if an account exists for that email."
    >
      {sent ? (
        <div className="space-y-5">
          <p className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-3 text-sm leading-6 text-emerald-900" role="status">
            If an account exists for that address, a password reset email is on its way.
          </p>
          <ButtonLink className="w-full" to="/login" variant="secondary">
            Return to sign in
          </ButtonLink>
        </div>
      ) : (
        <form className="space-y-5" onSubmit={handleSubmit}>
          <FormField id="reset-email" label="Email address" required>
            <input
              autoComplete="email"
              className={inputStyles}
              id="reset-email"
              onChange={(event) => setEmail(event.currentTarget.value)}
              required
              type="email"
              value={email}
            />
          </FormField>
          {captcha.widget}
          {error && <ErrorMessage>{error}</ErrorMessage>}
          <Button
            className="w-full"
            disabled={isSubmitting || Boolean(configurationError) || !email}
            type="submit"
          >
            {isSubmitting ? "Sending…" : "Send reset link"}
          </Button>
          <Link className="block text-center text-sm font-medium text-sky-800 hover:underline" to="/login">
            Back to sign in
          </Link>
        </form>
      )}
    </AuthLayout>
  );
}

export function ResetPasswordPage() {
  const { session, isLoading, updatePassword } = useAuthSession();
  const navigate = useNavigate();
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [updated, setUpdated] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    if (password !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }
    setIsSubmitting(true);
    try {
      await updatePassword(password);
      setUpdated(true);
    } catch (caughtError) {
      setError(getErrorMessage(caughtError));
    } finally {
      setIsSubmitting(false);
    }
  }

  if (isLoading) {
    return <AuthLoading />;
  }

  if (!session) {
    return (
      <AuthLayout
        title="Reset link unavailable"
        description="Open the password reset link from your email, or request a new one."
      >
        <ButtonLink className="w-full" to="/forgot-password">
          Request another reset link
        </ButtonLink>
      </AuthLayout>
    );
  }

  return (
    <AuthLayout
      title="Choose a new password"
      description="Use a strong password that you do not use elsewhere."
    >
      {updated ? (
        <div className="space-y-4">
          <p className="text-sm text-emerald-800" role="status">
            Your password has been updated.
          </p>
          <Button className="w-full" onClick={() => navigate("/", { replace: true })} type="button">
            Continue to Brief Ready
          </Button>
        </div>
      ) : (
        <form className="space-y-5" onSubmit={handleSubmit}>
          <FormField id="new-password" label="New password" required>
            <input
              autoComplete="new-password"
              className={inputStyles}
              id="new-password"
              minLength={8}
              onChange={(event) => setPassword(event.currentTarget.value)}
              required
              type="password"
              value={password}
            />
          </FormField>
          <FormField id="confirm-new-password" label="Confirm new password" required>
            <input
              autoComplete="new-password"
              className={inputStyles}
              id="confirm-new-password"
              minLength={8}
              onChange={(event) => setConfirmPassword(event.currentTarget.value)}
              required
              type="password"
              value={confirmPassword}
            />
          </FormField>
          {error && <ErrorMessage>{error}</ErrorMessage>}
          <Button className="w-full" disabled={isSubmitting || !password || !confirmPassword} type="submit">
            {isSubmitting ? "Updating…" : "Update password"}
          </Button>
        </form>
      )}
    </AuthLayout>
  );
}

export function AuthCallbackPage() {
  const { session, isLoading, configurationError, sessionError } = useAuthSession();
  const [searchParams] = useSearchParams();
  const location = useLocation();
  const navigate = useNavigate();
  const nextPath = getSafeReturnPath(searchParams.get("next"));
  const hashParams = new URLSearchParams(location.hash.replace(/^#/, ""));
  const providerErrorCode =
    searchParams.get("error") ??
    searchParams.get("error_code") ??
    hashParams.get("error");
  const providerErrorDescription =
    searchParams.get("error_description") ??
    hashParams.get("error_description");
  const providerError =
    providerErrorDescription ??
    (providerErrorCode === "access_denied"
      ? "Google sign-in was cancelled. You can try again whenever you are ready."
      : providerErrorCode
        ? "The identity provider could not complete sign-in. Please try again."
        : null);

  useEffect(() => {
    if (!isLoading && session && !providerError) {
      navigate(nextPath, { replace: true });
    }
  }, [isLoading, navigate, nextPath, providerError, session]);

  if (isLoading) {
    return <AuthLoading message="Completing your sign-in…" />;
  }

  return (
    <AuthLayout
      title={providerError || configurationError || sessionError || !session ? "Sign-in could not be completed" : "Signed in"}
      description={
        providerError ??
        configurationError ??
        (sessionError
          ? "Your sign-in could not be verified. Please try again."
          : null) ??
        (!session
          ? "Sign-in was cancelled or the link expired. Return to sign in and try again."
          : "Taking you to your projects.")
      }
    >
      <ButtonLink className="w-full" to="/login">
        Return to sign in
      </ButtonLink>
    </AuthLayout>
  );
}

export function AuthLoading({ message = "Restoring your secure session…" }: { message?: string }) {
  return (
    <main className="grid min-h-screen place-items-center bg-[#f5f7f9] px-4">
      <p aria-live="polite" className="text-sm text-slate-600" role="status">
        {message}
      </p>
    </main>
  );
}

export function RequireAuth() {
  const { session, isLoading } = useAuthSession();
  const location = useLocation();
  if (isLoading) {
    return <AuthLoading />;
  }
  if (!session) {
    return <Navigate replace state={{ from: location }} to="/login" />;
  }
  return <Outlet />;
}
