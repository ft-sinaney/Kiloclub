import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, getToken, setToken, setUnauthorizedHandler } from "./api";
import type { SystemInfo, User } from "./types";

interface AuthState {
  user: User | null;
  loading: boolean;
  system: SystemInfo | null;
  signIn: (email: string, password: string) => Promise<void>;
  signOut: () => void;
}

const Ctx = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [system, setSystem] = useState<SystemInfo | null>(null);
  const [loading, setLoading] = useState(true);

  const signOut = useCallback(() => {
    setToken(null);
    setUser(null);
    setSystem(null);
  }, []);

  useEffect(() => setUnauthorizedHandler(signOut), [signOut]);

  useEffect(() => {
    if (!getToken()) return setLoading(false);
    api.get<User>("/auth/me").then(setUser).catch(() => setToken(null)).finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    if (user) api.get<SystemInfo>("/system").then(setSystem).catch(() => setSystem(null));
  }, [user]);

  const signIn = async (email: string, password: string) => {
    const r = await api.login(email, password);
    setToken(r.token);
    setUser(r.user);
  };

  return <Ctx.Provider value={{ user, loading, system, signIn, signOut }}>{children}</Ctx.Provider>;
}

export function useAuth() {
  const v = useContext(Ctx);
  if (!v) throw new Error("useAuth outside AuthProvider");
  return v;
}

/** A short title for the signed-in person: Administrator, Chairperson, or their camp role(s) on papers. */
export function roleTitle(u: User): string {
  if (u.role === "admin") return "Administrator";
  if (u.role === "chairman") return "Chairperson";
  const a = u.assignments ?? [];
  if (a.length === 0) return "Teacher · waiting for assignment";
  const part = (r: string) => a.filter((x) => x.camp_role === r).map((x) => x.subject).join(", ");
  const bits = [part("chief") && `Chief · ${part("chief")}`, part("additional") && `Additional · ${part("additional")}`].filter(Boolean);
  return bits.join(" | ");
}

export const CAMP_LABEL = { chief: "Chief", additional: "Additional" } as const;
