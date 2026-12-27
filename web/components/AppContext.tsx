"use client";

import { createContext, useCallback, useContext, useEffect, useState } from "react";
import { api, auth, type Client, type User } from "@/lib/api";

type Ctx = {
  user: User;
  clients: Client[];
  client: Client | null;
  setClientId: (id: number) => void;
  reloadClients: () => Promise<void>;
  reloadUser: () => Promise<void>;
  isAdmin: boolean;
};

const AppCtx = createContext<Ctx | null>(null);
const CLIENT_KEY = "abr_client";

export function AppProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [clients, setClients] = useState<Client[]>([]);
  const [clientId, setClientIdState] = useState<number | null>(null);
  const [ready, setReady] = useState(false);

  const reloadClients = useCallback(async () => {
    const list = await api<Client[]>("/clients");
    setClients(list);
    setClientIdState((cur) => {
      const fromUrl = Number(new URLSearchParams(window.location.search).get("client")) || null;
      const stored = Number(localStorage.getItem(CLIENT_KEY)) || null;
      const pick = [fromUrl, cur, stored].find((id) => id && list.some((c) => c.id === id));
      return pick ?? list[0]?.id ?? null;
    });
  }, []);

  const reloadUser = useCallback(async () => {
    setUser(await api<User>("/auth/me"));
  }, []);

  useEffect(() => {
    if (!auth.token) {
      window.location.href = "/login";
      return;
    }
    Promise.all([reloadUser(), reloadClients()]).finally(() => setReady(true));
  }, [reloadUser, reloadClients]);

  useEffect(() => {
    if (user?.organization.brand_color) document.documentElement.style.setProperty("--brand", user.organization.brand_color);
  }, [user]);

  const setClientId = (id: number) => {
    localStorage.setItem(CLIENT_KEY, String(id));
    setClientIdState(id);
  };

  if (!ready || !user) {
    return <div className="flex min-h-screen items-center justify-center text-sm text-slate-400">Loading…</div>;
  }
  const client = clients.find((c) => c.id === clientId) ?? null;
  return (
    <AppCtx.Provider value={{ user, clients, client, setClientId, reloadClients, reloadUser, isAdmin: user.role === "admin" }}>
      {children}
    </AppCtx.Provider>
  );
}

export function useApp(): Ctx {
  const v = useContext(AppCtx);
  if (!v) throw new Error("useApp outside AppProvider");
  return v;
}
