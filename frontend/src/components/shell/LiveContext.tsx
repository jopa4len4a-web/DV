'use client';

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from 'react';
import { api, DashboardStats, TgAccount } from '@/lib/api';

export type LiveAccount = Pick<
  TgAccount,
  | 'id'
  | 'label'
  | 'status'
  | 'likes_sent_today'
  | 'likes_received_today'
  | 'mutual_today'
  | 'shadow_score'
  | 'last_error'
>;

type Snapshot = {
  stats: DashboardStats;
  worker: { running: boolean; active_accounts: number[]; last_tick: string | null };
  accounts: LiveAccount[];
};

type LiveState = {
  stats: DashboardStats | null;
  accounts: LiveAccount[];
  running: boolean;
  activeAccounts: number;
  /** null — ещё не знаем, true/false — бэкенд доступен или нет */
  online: boolean | null;
  /** true, когда данные идут по WebSocket, а не по REST-опросу */
  live: boolean;
  busy: boolean;
  toggleWorker: () => Promise<void>;
  refresh: () => Promise<void>;
};

const Ctx = createContext<LiveState | null>(null);

const WS_URL = (() => {
  const env = process.env.NEXT_PUBLIC_API_URL;
  if (env) return env.replace(/^http/, 'ws').replace(/\/$/, '');
  if (typeof window !== 'undefined') {
    const p = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    return `${p}//${window.location.host}`;
  }
  return 'ws://127.0.0.1:8000';
})();

const POLL_MS = 8000;
const RECONNECT_MS = 5000;

export function LiveProvider({ children }: { children: React.ReactNode }) {
  const [stats, setStats] = useState<DashboardStats | null>(null);
  const [accounts, setAccounts] = useState<LiveAccount[]>([]);
  const [running, setRunning] = useState(false);
  const [activeAccounts, setActiveAccounts] = useState(0);
  const [online, setOnline] = useState<boolean | null>(null);
  const [live, setLive] = useState(false);
  const [busy, setBusy] = useState(false);

  const alive = useRef(true);
  const socket = useRef<WebSocket | null>(null);
  const reconnect = useRef<ReturnType<typeof setTimeout> | null>(null);

  const applySnapshot = useCallback((s: Snapshot) => {
    setStats(s.stats);
    setAccounts(s.accounts ?? []);
    setRunning(s.worker?.running ?? false);
    setActiveAccounts(s.worker?.active_accounts?.length ?? 0);
    setOnline(true);
  }, []);

  const refresh = useCallback(async () => {
    try {
      const [s, w, acc] = await Promise.all([api.stats(), api.workerStatus(), api.accounts()]);
      if (!alive.current) return;
      setStats(s);
      setRunning(w.running);
      setAccounts(acc);
      setActiveAccounts(w.active_accounts?.length ?? 0);
      setOnline(true);
    } catch {
      if (alive.current) setOnline(false);
    }
  }, []);

  useEffect(() => {
    alive.current = true;

    const open = () => {
      if (!alive.current) return;
      let ws: WebSocket;
      try {
        ws = new WebSocket(`${WS_URL}/api/ws`);
      } catch {
        setLive(false);
        return;
      }
      socket.current = ws;

      ws.onmessage = (ev) => {
        if (!alive.current) return;
        try {
          const data = JSON.parse(ev.data) as Snapshot & { type?: string };
          if (data.stats) applySnapshot(data);
          setLive(true);
        } catch {
          /* игнорируем битый кадр, следующий придёт через 5 секунд */
        }
      };

      ws.onerror = () => setLive(false);

      ws.onclose = () => {
        if (!alive.current) return;
        setLive(false);
        socket.current = null;
        reconnect.current = setTimeout(open, RECONNECT_MS);
      };
    };

    refresh();
    open();

    // Пока сокет не подключился (или упал) — держим REST-опрос как страховку.
    const poll = setInterval(() => {
      if (!socket.current || socket.current.readyState !== WebSocket.OPEN) refresh();
    }, POLL_MS);

    return () => {
      alive.current = false;
      clearInterval(poll);
      if (reconnect.current) clearTimeout(reconnect.current);
      socket.current?.close();
      socket.current = null;
    };
  }, [applySnapshot, refresh]);

  const toggleWorker = useCallback(async () => {
    setBusy(true);
    // Оптимистично переключаем, снимок от сокета подтвердит или откатит.
    const next = !running;
    setRunning(next);
    try {
      if (next) await api.workerStart();
      else await api.workerStop();
      await refresh();
    } catch {
      setRunning(!next);
      setOnline(false);
    } finally {
      setBusy(false);
    }
  }, [running, refresh]);

  const value = useMemo(
    () => ({
      stats,
      accounts,
      running,
      activeAccounts,
      online,
      live,
      busy,
      toggleWorker,
      refresh,
    }),
    [stats, accounts, running, activeAccounts, online, live, busy, toggleWorker, refresh],
  );

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useLive(): LiveState {
  const v = useContext(Ctx);
  if (!v) throw new Error('useLive must be used inside LiveProvider');
  return v;
}
