"use client";

import { useState, type FormEvent } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useAuth } from "@/components/auth-provider";
import { GoogleSignInButton } from "@/components/google-sign-in-button";
import { ApiError } from "@/lib/api";

export function AuthCard({ mode }: { mode: "login" | "register" }) {
  const router = useRouter();
  const { signIn, signUp, signInWithGoogle, initializationError } = useAuth();
  const [username, setUsername] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  async function handleGoogleCredential(credential: string) {
    setError(null);
    await signInWithGoogle(credential);
    router.replace(mode === "register" ? "/setup" : "/");
  }

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setIsSubmitting(true);
    try {
      if (mode === "register") {
        await signUp(username, email, password);
        router.replace("/verify-email");
        return;
      }
      await signIn(email, password);
      router.replace("/");
    } catch (caughtError) {
      if (mode === "register" && caughtError instanceof ApiError && caughtError.status === 503) {
        router.replace("/verify-email?delivery=retry");
        return;
      }
      setError(
        caughtError instanceof Error
          ? caughtError.message
          : "We could not complete that request.",
      );
    } finally {
      setIsSubmitting(false);
    }
  }

  return (
    <main className="auth-page">
      <section className="auth-story">
        <Link className="auth-brand" href="/">
          <span className="brand-mark">C</span>
          <span>Career Intelligence</span>
        </Link>
        <div className="auth-story-content">
          <span className="auth-overline">YOUR CAREER, WITH CLARITY</span>
          <h1>Find the work that moves you forward.</h1>
          <p>Bring your experience, goals, and next opportunity together in one place.</p>
          <div className="auth-story-card">
            <div className="auth-story-stars">✦ ✦ ✦</div>
            <p>“A clearer path to work that feels like the right next step.”</p>
            <span>CAREER INTELLIGENCE</span>
          </div>
        </div>
        <span className="auth-story-footer">Find. Match. Apply. Succeed.</span>
      </section>

      <section className="auth-form-side">
        <div className="auth-form-wrap">
          <span className="auth-mobile-brand"><span className="brand-mark">C</span> Career Intelligence</span>
          <span className="auth-form-eyebrow">{mode === "login" ? "WELCOME BACK" : "GET STARTED"}</span>
          <h2>{mode === "login" ? "Sign in to your account" : "Create your account"}</h2>
          <p className="auth-form-intro">
            {mode === "login"
              ? "Pick up where your career journey left off."
              : "Your next chapter starts with a few details."}
          </p>

          {(error || initializationError) && (
            <div className="auth-error" role="alert">{error ?? initializationError}</div>
          )}

          <GoogleSignInButton
            mode={mode}
            onCredential={handleGoogleCredential}
            onError={setError}
          />
          <div className="auth-divider"><span>or continue with email</span></div>

          <form className="auth-form" onSubmit={handleSubmit}>
            {mode === "register" && (
              <label>
                Username
                <input
                  autoComplete="username"
                  name="username"
                  onChange={(event) => setUsername(event.target.value)}
                  required
                  value={username}
                />
              </label>
            )}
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
            <label>
              Password
              <span className="auth-password-field">
                <input
                  autoComplete={mode === "login" ? "current-password" : "new-password"}
                  minLength={mode === "register" ? 12 : undefined}
                  name="password"
                  onChange={(event) => setPassword(event.target.value)}
                  required
                  type={showPassword ? "text" : "password"}
                  value={password}
                />
                <button
                  aria-label={showPassword ? "Hide password" : "Show password"}
                  aria-pressed={showPassword}
                  className="auth-password-toggle"
                  onClick={() => setShowPassword((visible) => !visible)}
                  type="button"
                >
                  {showPassword ? "Hide" : "Show"}
                </button>
              </span>
              {mode === "register" && (
                <small aria-live="polite" className="auth-field-hint">
                  {password.length >= 12
                    ? "Length requirement met. Avoid common passwords and personal details."
                    : `Use at least 12 characters (${password.length}/12). Avoid common passwords and personal details.`}
                </small>
              )}
            </label>
            <button className="auth-submit" disabled={isSubmitting} type="submit">
              {isSubmitting
                ? "Please wait…"
                : mode === "login" ? "Sign in" : "Create account"}
            </button>
          </form>

          <p className="auth-switch">
            {mode === "login" ? "New to Career Intelligence?" : "Already have an account?"}{" "}
            <a href={mode === "login" ? "/register" : "/login"}>
              {mode === "login" ? "Create an account" : "Sign in"}
            </a>
          </p>
          <p className="auth-privacy">Your information stays private and secure.</p>
        </div>
      </section>
    </main>
  );
}
