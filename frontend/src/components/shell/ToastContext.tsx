'use client';

import { createContext, useCallback, useContext, useMemo, useRef, useState } from 'react';
import { IconAlert, IconCheck, IconInfo, IconX } from '@/components/icons';

type ToastKind = 'success' | 'error' | 'info';

type Toast = { id: number; kind: ToastKind; text: string };

type ToastState = {
  toast: (kind: ToastKind, text: string) => void;
  success: (text: string) => void;
  error: (e: unknown, fallback?: string) => void;
  info: (text: string) => void;
};

const Ctx = createContext<ToastState | null>(null);

const LIFETIME_MS = 5000;

function messageOf(e: unknown, fallback: string): string {
  if (e instanceof Error && e.message) {
    try {
      const parsed = JSON.parse(e.message) as { detail?: unknown };
      if (typeof parsed.detail === 'string') return parsed.detail;
      if (Array.isArray(parsed.detail)) {
        return parsed.detail
          .map((item) =>
            typeof item === 'string'
              ? item
              : typeof item === 'object' && item && 'msg' in item
                ? String((item as { msg: string }).msg)
                : '',
          )
          .filter(Boolean)
          .join('. ');
      }
    } catch {
      /* не JSON */
    }
    return e.message.slice(0, 300);
  }
  if (typeof e === 'string' && e) return e;
  return fallback;
}

export function ToastProvider({ children }: { children: React.ReactNode }) {
  const [items, setItems] = useState<Toast[]>([]);
  const seq = useRef(0);

  const dismiss = useCallback((id: number) => {
    setItems((list) => list.filter((t) => t.id !== id));
  }, []);

  const toast = useCallback(
    (kind: ToastKind, text: string) => {
      seq.current += 1;
      const id = seq.current;
      setItems((list) => [...list.slice(-3), { id, kind, text }]);
      setTimeout(() => dismiss(id), LIFETIME_MS);
    },
    [dismiss],
  );

  const value = useMemo<ToastState>(
    () => ({
      toast,
      success: (text) => toast('success', text),
      info: (text) => toast('info', text),
      error: (e, fallback = 'Что-то пошло не так') => toast('error', messageOf(e, fallback)),
    }),
    [toast],
  );

  return (
    <Ctx.Provider value={value}>
      {children}
      <div className="pointer-events-none fixed bottom-4 right-4 z-[90] flex w-[min(340px,calc(100vw-2rem))] flex-col gap-2">
        {items.map((t) => (
          <div
            key={t.id}
            className={`animate-pop pointer-events-auto flex items-start gap-2.5 rounded-lg border px-3 py-2.5 shadow-menu ${
              t.kind === 'error'
                ? 'border-danger bg-danger-soft text-fg'
                : t.kind === 'success'
                  ? 'border-ok bg-ok-soft text-fg'
                  : 'border-border bg-bg-elevated text-fg'
            }`}
          >
            <span
              className={`mt-px shrink-0 ${
                t.kind === 'error' ? 'text-danger' : t.kind === 'success' ? 'text-ok' : 'text-fg-muted'
              }`}
            >
              {t.kind === 'error' ? (
                <IconAlert size={15} />
              ) : t.kind === 'success' ? (
                <IconCheck size={15} />
              ) : (
                <IconInfo size={15} />
              )}
            </span>
            <p className="min-w-0 flex-1 break-words text-[12.5px] leading-snug">{t.text}</p>
            <button
              type="button"
              onClick={() => dismiss(t.id)}
              className="-mr-1 -mt-0.5 shrink-0 rounded p-1 text-fg-muted transition-colors hover:text-fg"
            >
              <IconX size={12} />
            </button>
          </div>
        ))}
      </div>
    </Ctx.Provider>
  );
}

export function useToast(): ToastState {
  const v = useContext(Ctx);
  if (!v) throw new Error('useToast must be used inside ToastProvider');
  return v;
}
