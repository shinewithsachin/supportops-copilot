import { useQuery, useQueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useMemo, type ReactNode } from "react";
import { api, getToken, setToken } from "./api";
import type { Me } from "./types";

interface AuthState {
  me: Me | undefined;
  loading: boolean;
  signIn: (token: string) => Promise<void>;
  signOut: () => void;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const hasToken = Boolean(getToken());
  const meQuery = useQuery({
    queryKey: ["me"],
    queryFn: () => api.get<Me>("/auth/me"),
    enabled: hasToken,
    retry: false,
  });

  const signIn = useCallback(
    async (token: string) => {
      setToken(token);
      await queryClient.invalidateQueries();
      await queryClient.fetchQuery({ queryKey: ["me"], queryFn: () => api.get<Me>("/auth/me") });
    },
    [queryClient],
  );

  const signOut = useCallback(() => {
    setToken(null);
    queryClient.clear();
    window.location.assign("/login");
  }, [queryClient]);

  const value = useMemo(
    () => ({ me: meQuery.data, loading: hasToken && meQuery.isLoading, signIn, signOut }),
    [meQuery.data, meQuery.isLoading, hasToken, signIn, signOut],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

// eslint-disable-next-line react-refresh/only-export-components
export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}
