"use client";

import Script from "next/script";
import { useCallback, useRef, useState } from "react";

type GoogleCredentialResponse = {
  credential: string;
};

type GoogleButtonOptions = {
  theme: "outline";
  size: "large";
  text: "signup_with" | "signin_with";
  shape: "rectangular";
  logo_alignment: "left";
  width: number;
};

declare global {
  interface Window {
    google?: {
      accounts: {
        id: {
          initialize: (options: {
            client_id: string;
            callback: (response: GoogleCredentialResponse) => void;
          }) => void;
          renderButton: (
            parent: HTMLElement,
            options: GoogleButtonOptions,
          ) => void;
        };
      };
    };
  }
}

const GOOGLE_CLIENT_ID = process.env.NEXT_PUBLIC_GOOGLE_CLIENT_ID?.trim() ?? "";

export function GoogleSignInButton({
  mode,
  onCredential,
  onError,
}: {
  mode: "login" | "register";
  onCredential: (credential: string) => Promise<void>;
  onError: (message: string) => void;
}) {
  const buttonRef = useRef<HTMLDivElement>(null);
  const initialized = useRef(false);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const initializeGoogleButton = useCallback(() => {
    const google = window.google;
    const button = buttonRef.current;
    if (!GOOGLE_CLIENT_ID || !google || !button || initialized.current) return;

    initialized.current = true;
    google.accounts.id.initialize({
      client_id: GOOGLE_CLIENT_ID,
      callback: (response) => {
        if (!response.credential) {
          onError("Google did not return a sign-in credential.");
          return;
        }
        setIsSubmitting(true);
        void onCredential(response.credential)
          .catch((error: unknown) => {
            onError(
              error instanceof Error
                ? error.message
                : "Google sign-in could not be completed.",
            );
          })
          .finally(() => setIsSubmitting(false));
      },
    });
    google.accounts.id.renderButton(button, {
      theme: "outline",
      size: "large",
      text: mode === "register" ? "signup_with" : "signin_with",
      shape: "rectangular",
      logo_alignment: "left",
      width: Math.min(Math.floor(button.getBoundingClientRect().width), 400),
    });
  }, [mode, onCredential, onError]);

  return (
    <div className="google-sign-in">
      {GOOGLE_CLIENT_ID ? (
        <>
          <Script
            src="https://accounts.google.com/gsi/client"
            strategy="afterInteractive"
            onError={() => onError("Google sign-in could not be loaded.")}
            onReady={initializeGoogleButton}
          />
          <div
            aria-busy={isSubmitting}
            className={`google-button-container${isSubmitting ? " submitting" : ""}`}
            ref={buttonRef}
          />
        </>
      ) : (
        <>
          <button className="google-fallback-button" disabled type="button">
            <GoogleMark />
            {mode === "register" ? "Sign up with Google" : "Continue with Google"}
          </button>
          <p className="google-setup-note">
            Add a Google OAuth client ID to enable Google sign-in.
          </p>
        </>
      )}
    </div>
  );
}

function GoogleMark() {
  return (
    <svg aria-hidden="true" className="google-mark" viewBox="0 0 48 48">
      <path fill="#4285F4" d="M43.6 24.5c0-1.4-.1-2.8-.4-4.1H24v7.8h11a9.4 9.4 0 0 1-4.1 6.2v5.1h6.6c3.9-3.6 6.1-8.8 6.1-15Z" />
      <path fill="#34A853" d="M24 44c5.5 0 10.2-1.8 13.6-4.8L31 34.1c-1.8 1.2-4.1 1.9-7 1.9-5.3 0-9.8-3.6-11.4-8.4H5.8v5.2A20.5 20.5 0 0 0 24 44Z" />
      <path fill="#FBBC05" d="M12.6 27.6a12.3 12.3 0 0 1 0-7.2v-5.2H5.8a20.5 20.5 0 0 0 0 17.6l6.8-5.2Z" />
      <path fill="#EA4335" d="M24 12c3 0 5.7 1 7.8 3.1l5.9-5.9A19.7 19.7 0 0 0 24 4 20.5 20.5 0 0 0 5.8 15.2l6.8 5.2C14.2 15.6 18.7 12 24 12Z" />
    </svg>
  );
}
