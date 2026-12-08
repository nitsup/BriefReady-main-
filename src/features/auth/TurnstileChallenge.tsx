import { useState, type ReactNode } from "react";
import { Turnstile } from "@marsidev/react-turnstile";
import { Button } from "../../components/ui/Button";
import { getTurnstileSiteKey } from "../../services/supabase";

interface TurnstileChallengeState {
  token: string | null;
  required: boolean;
  error: string | null;
  reset: () => void;
  widget: ReactNode;
}

export function useTurnstileChallenge(): TurnstileChallengeState {
  const siteKey = getTurnstileSiteKey();
  const [token, setToken] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [generation, setGeneration] = useState(0);

  function reset() {
    setToken(null);
    setError(null);
    setGeneration((current) => current + 1);
  }

  const widget = siteKey ? (
    <div className="space-y-2" key={generation}>
      <Turnstile
        onError={() => {
          setToken(null);
          setError("The security challenge failed to load. Please try again.");
        }}
        onExpire={() => {
          setToken(null);
          setError("The security challenge expired. Complete it again to continue.");
        }}
        onSuccess={(nextToken) => {
          setToken(nextToken);
          setError(null);
        }}
        options={{
          refreshExpired: "manual",
          refreshTimeout: "manual",
          theme: "light",
        }}
        siteKey={siteKey}
      />
      {error && (
        <div className="flex flex-wrap items-center gap-2 text-sm text-rose-800">
          <p role="alert">{error}</p>
          <Button onClick={reset} type="button" variant="secondary">
            Retry challenge
          </Button>
        </div>
      )}
    </div>
  ) : (
    <p className="text-xs leading-5 text-slate-500" role="note">
      CAPTCHA sitekey is not configured. If CAPTCHA is enabled in Supabase,
      authentication will be rejected until it is configured.
    </p>
  );

  return {
    token,
    required: Boolean(siteKey),
    error,
    reset,
    widget,
  };
}
