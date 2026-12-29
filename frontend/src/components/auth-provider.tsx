"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError, apiRequest } from "@/lib/api";

export type AuthUser = {
  id: number;
  username: string;
  email: string;
  first_name: string;
  last_name: string;
};

type AuthContextValue = {
  accessToken: string | null;
  user: AuthUser | undefined;
  isLoading: boolean;
  initializationError: string | null;
  signIn: (email: string, password: string) => Promise<void>;
  signUp: (username: string, email: string, password: string) => Promise<void>;
  signInWithGoogle: (credential: string) => Promise<void>;
  signOut: () => Promise<void>;
};

const AuthContext = createContext<AuthContextValue | null>(null);

async function fetchCsrfToken(): Promise<string> {
  const response = await apiRequest<{ csrf_token: string }>("/auth/csrf/");
  return response.csrf_token;
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [accessToken, setAccessToken] = useState<string | null>(null);
  const [csrfToken, setCsrfToken] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [initializationError, setInitializationError] = useState<string | null>(null);
  const initializationStarted = useRef(false);
  const queryClient = useQueryClient();

  const getCsrfToken = useCallback(async () => {
    if (csrfToken) return csrfToken;
    const token = await fetchCsrfToken();
    setCsrfToken(token);
    return token;
  }, [csrfToken]);

  const refreshSession = useCallback(async () => {
    const csrf = await getCsrfToken();
    try {
      const response = await apiRequest<{ access: string }>("/auth/refresh/", {
        method: "POST",
        csrfToken: csrf,
        body: {},
      });
      setAccessToken(response.access);
      return response.access;
    } catch (error) {
      if (error instanceof ApiError && [400, 401].includes(error.status)) {
        setAccessToken(null);
        return null;
      }
      throw error;
    }
  }, [getCsrfToken]);

  useEffect(() => {
    if (initializationStarted.current) return;
    initializationStarted.current = true;

    void (async () => {
      try {
        await refreshSession();
      } catch (error) {
        setInitializationError(
          error instanceof Error ? error.message : "Could not connect to the API.",
        );
      } finally {
        setIsLoading(false);
      }
    })();
  }, [refreshSession]);

  useEffect(() => {
    if (!accessToken) return;
    const timer = window.setTimeout(
      () => void refreshSession().catch((error: unknown) => {
        setInitializationError(
          error instanceof Error ? error.message : "Could not refresh your session.",
        );
      }),
      14 * 60 * 1000,
    );
    return () => window.clearTimeout(timer);
  }, [accessToken, refreshSession]);

  const userQuery = useQuery({
    queryKey: ["auth", "current-user", accessToken],
    queryFn: () => {
      if (!accessToken) throw new Error("An access token is required.");
      return apiRequest<AuthUser>("/auth/me/", { accessToken });
    },
    enabled: Boolean(accessToken),
    retry: false,
  });

  const signIn = useCallback(async (email: string, password: string) => {
    const csrf = await getCsrfToken();
    const response = await apiRequest<{ access: string }>("/auth/login/", {
      method: "POST",
      csrfToken: csrf,
      body: { email, password },
    });
    setInitializationError(null);
    setAccessToken(response.access);
  }, [getCsrfToken]);

  const signUp = useCallback(async (
    username: string,
    email: string,
    password: string,
  ) => {
    const csrf = await getCsrfToken();
    await apiRequest<{ detail: string }>("/auth/register/", {
      method: "POST",
      csrfToken: csrf,
      body: { username, email, password },
    });
  }, [getCsrfToken]);

  const signInWithGoogle = useCallback(async (credential: string) => {
    const csrf = await getCsrfToken();
    const response = await apiRequest<{ access: string }>("/auth/google/", {
      method: "POST",
      csrfToken: csrf,
      body: { credential },
    });
    setInitializationError(null);
    setAccessToken(response.access);
  }, [getCsrfToken]);

  const signOut = useCallback(async () => {
    const csrf = await getCsrfToken();
    await apiRequest<void>("/auth/logout/", {
      method: "POST",
      accessToken,
      csrfToken: csrf,
      body: {},
    });
    setAccessToken(null);
    setInitializationError(null);
    queryClient.clear();
  }, [accessToken, getCsrfToken, queryClient]);

  const value = useMemo<AuthContextValue>(() => ({
    accessToken,
    user: userQuery.data,
    isLoading,
    initializationError,
    signIn,
    signUp,
    signInWithGoogle,
    signOut,
  }), [
    accessToken,
    initializationError,
    isLoading,
    signIn,
    signInWithGoogle,
    signOut,
    signUp,
    userQuery.data,
  ]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const context = useContext(AuthContext);
  if (!context) throw new Error("useAuth must be used within AuthProvider.");
  return context;
}
