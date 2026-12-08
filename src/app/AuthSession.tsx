import {
  createContext,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import type { Session } from "@supabase/supabase-js";
import { getAuthRedirectUrl, getSupabaseClient } from "../services/supabase";

interface AuthSessionValue {
  session: Session | null;
  isLoading: boolean;
  configurationError: string | null;
  sessionError: string | null;
  signUp: (email: string, password: string, captchaToken?: string) => Promise<boolean>;
  signIn: (email: string, password: string, captchaToken?: string) => Promise<void>;
  signInWithGoogle: (captchaToken?: string, nextPath?: string) => Promise<void>;
  resendSignupVerification: (email: string, captchaToken?: string) => Promise<void>;
  requestPasswordReset: (email: string, captchaToken?: string) => Promise<void>;
  updatePassword: (password: string) => Promise<void>;
  signOut: () => Promise<void>;
}

const AuthSessionContext = createContext<AuthSessionValue | null>(null);

interface AuthSessionProviderProps {
  children: ReactNode;
}

export function getSafeReturnPath(value: string | null | undefined): string {
  if (!value?.startsWith("/") || value.startsWith("//")) {
    return "/";
  }

  try {
    const url = new URL(value, window.location.origin);
    if (
      url.origin !== window.location.origin ||
      url.pathname === "/auth/callback"
    ) {
      return "/";
    }
    return `${url.pathname}${url.search}${url.hash}`;
  } catch {
    return "/";
  }
}

export function AuthSessionProvider({ children }: AuthSessionProviderProps) {
  const [session, setSession] = useState<Session | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [configurationError, setConfigurationError] = useState<string | null>(null);
  const [sessionError, setSessionError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    let authEventObserved = false;
    let unsubscribe: (() => void) | undefined;

    try {
      const supabase = getSupabaseClient();
      const { data } = supabase.auth.onAuthStateChange((_event, nextSession) => {
        if (active) {
          authEventObserved = true;
          setSession(nextSession);
          setIsLoading(false);
          setConfigurationError(null);
          setSessionError(null);
        }
      });
      unsubscribe = () => data.subscription.unsubscribe();

      void supabase.auth
        .getSession()
        .then(({ data: sessionData, error }) => {
          if (!active || authEventObserved) {
            return;
          }
          if (error) {
            setSession(null);
            setSessionError(error.message);
          } else {
            setSession(sessionData.session);
          }
          setIsLoading(false);
        })
        .catch((error: unknown) => {
          if (active && !authEventObserved) {
            setSession(null);
            setSessionError(
              error instanceof Error
                ? error.message
                : "Your session could not be restored.",
            );
            setIsLoading(false);
          }
        });
    } catch (error) {
      setConfigurationError(
        error instanceof Error ? error.message : "Authentication is not configured.",
      );
      setIsLoading(false);
    }

    return () => {
      active = false;
      unsubscribe?.();
    };
  }, []);

  async function signUp(
    email: string,
    password: string,
    captchaToken?: string,
  ): Promise<boolean> {
    const { data, error } = await getSupabaseClient().auth.signUp({
      email,
      password,
      options: {
        emailRedirectTo: getAuthRedirectUrl(),
        ...(captchaToken ? { captchaToken } : {}),
      },
    });
    if (error) {
      throw error;
    }
    return data.session === null;
  }

  async function signIn(
    email: string,
    password: string,
    captchaToken?: string,
  ): Promise<void> {
    const { error } = await getSupabaseClient().auth.signInWithPassword({
      email,
      password,
      options: captchaToken ? { captchaToken } : undefined,
    });
    if (error) {
      if (error.code === "email_not_confirmed") {
        throw new Error("Please verify your email address before signing in.");
      }
      throw error;
    }
  }

  async function signInWithGoogle(
    captchaToken?: string,
    nextPath?: string,
  ): Promise<void> {
    const safeNextPath = getSafeReturnPath(nextPath);
    const callback = new URL("/auth/callback", window.location.origin);
    callback.searchParams.set("next", safeNextPath);
    const { error } = await getSupabaseClient().auth.signInWithOAuth({
      provider: "google",
      options: {
        redirectTo: callback.toString(),
        ...(captchaToken ? { captchaToken } : {}),
      },
    });
    if (error) {
      throw error;
    }
  }

  async function resendSignupVerification(
    email: string,
    captchaToken?: string,
  ): Promise<void> {
    const { error } = await getSupabaseClient().auth.resend({
      type: "signup",
      email,
      options: {
        emailRedirectTo: getAuthRedirectUrl(),
        ...(captchaToken ? { captchaToken } : {}),
      },
    });
    if (error) {
      throw error;
    }
  }

  async function requestPasswordReset(
    email: string,
    captchaToken?: string,
  ): Promise<void> {
    const { error } = await getSupabaseClient().auth.resetPasswordForEmail(email, {
      redirectTo: getAuthRedirectUrl("/reset-password"),
      ...(captchaToken ? { captchaToken } : {}),
    });
    if (error) {
      throw error;
    }
  }

  async function updatePassword(password: string): Promise<void> {
    const { error } = await getSupabaseClient().auth.updateUser({ password });
    if (error) {
      throw error;
    }
  }

  async function signOut(): Promise<void> {
    const { error } = await getSupabaseClient().auth.signOut();
    if (error) {
      throw error;
    }
    setSession(null);
  }

  return (
    <AuthSessionContext.Provider
      value={{
        session,
        isLoading,
        configurationError,
        sessionError,
        signUp,
        signIn,
        signInWithGoogle,
        resendSignupVerification,
        requestPasswordReset,
        updatePassword,
        signOut,
      }}
    >
      {children}
    </AuthSessionContext.Provider>
  );
}

export function useAuthSession(): AuthSessionValue {
  const value = useContext(AuthSessionContext);
  if (!value) {
    throw new Error("useAuthSession must be used within AuthSessionProvider.");
  }
  return value;
}
