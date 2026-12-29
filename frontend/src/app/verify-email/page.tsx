"use client";

import { Suspense, useEffect, useState, type FormEvent } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { ApiError, apiRequest } from "@/lib/api";

type VerificationState = "waiting" | "verified" | "failed";

async function postAuthRequest<T>(path: string, body: unknown): Promise<T> {
  const csrf = await apiRequest<{ csrf_token: string }>("/auth/csrf/");
  return apiRequest<T>(path, {
    method: "POST",
    csrfToken: csrf.csrf_token,
    body,
  });
}

export default function VerifyEmailPage() {
  return (
    <Suspense fallback={<main className="auth-page" />}>
      <VerifyEmailContent />
    </Suspense>
  );
}

function VerifyEmailContent() {
  const searchParams = useSearchParams();
  const token = searchParams.get("token");
  const deliveryFailed = searchParams.get("delivery") === "retry";
  const [verificationState, setVerificationState] =
    useState<VerificationState>("waiting");
  const [email, setEmail] = useState("");
  const [resending, setResending] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    if (!token) return;

    window.history.replaceState(null, "", "/verify-email");
    void postAuthRequest<{ detail: string }>("/auth/verify-email/", { token })
      .then((response) => {
        setMessage(response.detail);
        setVerificationState("verified");
      })
      .catch((caughtError: unknown) => {
        setError(
          caughtError instanceof Error
            ? caughtError.message
            : "We could not verify that email address.",
        );
        setVerificationState("failed");
      });
  }, [token]);

  async function handleResend(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setMessage("");
    setResending(true);
    try {
      const response = await postAuthRequest<{ detail: string }>(
        "/auth/resend-verification/",
        { email },
      );
      setMessage(response.detail);
    } catch (caughtError) {
      setError(
        caughtError instanceof ApiError
          ? caughtError.message
          : caughtError instanceof Error
            ? caughtError.message
            : "We could not send a verification email.",
      );
    } finally {
      setResending(false);
    }
  }

  const title = verificationState === "verified"
    ? "Email verified"
    : "Check your inbox";

  return (
    <main className="auth-page">
      <section className="auth-story">
        <Link className="auth-brand" href="/">
          <span className="brand-mark">C</span>
          <span>Career Intelligence</span>
        </Link>
        <div className="auth-story-content">
          <span className="auth-overline">ONE LAST STEP</span>
          <h1>Your next chapter starts with a verified email.</h1>
          <p>Confirm your address to keep your account secure and continue building your career profile.</p>
        </div>
        <span className="auth-story-footer">Find. Match. Apply. Succeed.</span>
      </section>

      <section className="auth-form-side">
        <div className="auth-form-wrap">
          <span className="auth-mobile-brand"><span className="brand-mark">C</span> Career Intelligence</span>
          <span className="auth-form-eyebrow">EMAIL VERIFICATION</span>
          <h2>{title}</h2>
          <p className="auth-form-intro">
            {verificationState === "verified"
              ? "Your account is ready. Sign in to continue."
              : "Open the verification link we sent to your email. If it has expired or did not arrive, request another below."}
          </p>

          {error && <div className="auth-error" role="alert">{error}</div>}
          {deliveryFailed && (
            <div className="auth-error" role="alert">
              Your account was created, but the verification email could not be sent. Try again below.
            </div>
          )}
          {message && <div className="auth-success" role="status">{message}</div>}

          {verificationState === "verified" ? (
            <Link className="auth-submit auth-submit-link" href="/login">
              Continue to sign in
            </Link>
          ) : (
            <form className="auth-form" onSubmit={handleResend}>
              <label>
                Email address
                <input
                  autoComplete="email"
                  name="email"
                  onChange={(event) => setEmail(event.target.value)}
                  required
                  type="email"
                  value={email}
                />
              </label>
              <button className="auth-submit" disabled={resending} type="submit">
                {resending ? "Sending…" : "Resend verification link"}
              </button>
            </form>
          )}

          <p className="auth-switch">
            Already verified? <Link href="/login">Sign in</Link>
          </p>
          <p className="auth-privacy">Your information stays private and secure.</p>
        </div>
      </section>
    </main>
  );
}
