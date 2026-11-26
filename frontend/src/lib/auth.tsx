import { createContext, useContext, type ReactNode } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, ApiError } from "../api/client";
import type { User } from "../api/types";

interface AuthState {
  user: User | null;
  loading: boolean;
  setUser: (u: User | null) => void;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const qc = useQueryClient();
  const me = useQuery({
    queryKey: ["me"],
    queryFn: async () => {
      try { return await api.me(); }
      catch (e) { if (e instanceof ApiError && e.status === 401) return null; throw e; }
    },
    staleTime: 5 * 60_000,
    retry: false,
  });
  // Drop every cached query except "me" (the observer above stays subscribed to it;
  // clearing the whole cache would orphan that observer and the UI would never update).
  const dropUserData = () => qc.removeQueries({ predicate: (q) => q.queryKey[0] !== "me" });
  const value: AuthState = {
    user: me.data ?? null,
    loading: me.isLoading,
    setUser: (u) => {
      dropUserData();
      qc.setQueryData(["me"], u);
    },
    logout: async () => {
      await api.logout().catch(() => undefined);
      dropUserData();
      qc.setQueryData(["me"], null);
    },
  };
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside AuthProvider");
  return ctx;
}

/** The signed-in user's id. Only use inside routes that require login. */
export function useUserId(): number {
  const { user } = useAuth();
  if (!user) throw new Error("not signed in");
  return user.id;
}
