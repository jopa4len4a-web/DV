'use client';

import { ReactNode, useEffect, useLayoutEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { IconCheck, IconChevronDown, IconX } from '@/components/icons';

/* ------------------------------------------------------------------ Layout */

export function Page({ children, wide }: { children: ReactNode; wide?: boolean }) {
  return (
    <div
      className={[
        'animate-fade-in w-full px-4 pb-14 pt-5 md:px-7 md:pb-20',
        wide ? '' : 'mx-auto max-w-console',
      ].join(' ')}
    >
      {children}
    </div>
  );
}

export function PageHeader({
  title,
  lede,
  actions,
}: {
  title: ReactNode;
  lede?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <header className="mb-6">
      <div className="flex min-h-8 flex-wrap items-center justify-between gap-3">
        <h1 className="text-[24px] font-semibold tracking-[-0.025em] md:text-[28px]">{title}</h1>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
      {lede && (
        <p className="mt-1.5 max-w-2xl text-[14px] leading-relaxed text-fg-tertiary">{lede}</p>
      )}
    </header>
  );
}

export function Panel({
  title,
  action,
  children,
  bodyClassName,
}: {
  title?: string;
  action?: ReactNode;
  children: ReactNode;
  bodyClassName?: string;
}) {
  return (
    <div className="cf-panel bg-bg-elevated">
      {(title || action) && (
        <div className="cf-panel-head">
          {title && <h3 className="cf-panel-title">{title}</h3>}
          {action}
        </div>
      )}
      <div className={bodyClassName ?? 'p-4'}>{children}</div>
    </div>
  );
}

/* ----------------------------------------------------------------- Metrics */

export function MetricGrid({ cols = 4, children }: { cols?: 3 | 4 | 5; children: ReactNode }) {
  const cls =
    cols === 3
      ? 'grid-cols-2 md:grid-cols-3'
      : cols === 5
        ? 'grid-cols-2 md:grid-cols-3 lg:grid-cols-5'
        : 'grid-cols-2 md:grid-cols-4';
  return <div className={`cf-metrics ${cls}`}>{children}</div>;
}

export function Metric({
  label,
  value,
  foot,
  children,
}: {
  label: string;
  value: ReactNode;
  foot?: ReactNode;
  children?: ReactNode;
}) {
  return (
    <div className="cf-metric">
      <span className="cf-metric-label">{label}</span>
      <span className="cf-metric-value">{value}</span>
      {children ? (
        <div className="mt-auto pt-2.5">{children}</div>
      ) : (
        foot && <span className="cf-metric-foot">{foot}</span>
      )}
    </div>
  );
}

/* ------------------------------------------------------------------ Status */

export type Tone = 'default' | 'ok' | 'warn' | 'bad' | 'accent';

const TONE_BADGE: Record<Tone, string> = {
  default: '',
  ok: 'cf-badge-ok',
  warn: 'cf-badge-warn',
  bad: 'cf-badge-bad',
  accent: 'cf-badge-accent',
};

export function Badge({ tone = 'default', children }: { tone?: Tone; children: ReactNode }) {
  return <span className={`cf-badge ${TONE_BADGE[tone]}`}>{children}</span>;
}

export function Notice({
  tone = 'default',
  children,
}: {
  tone?: 'default' | 'warn' | 'bad' | 'accent';
  children: ReactNode;
}) {
  const cls =
    tone === 'warn'
      ? 'cf-notice-warn'
      : tone === 'bad'
        ? 'cf-notice-bad'
        : tone === 'accent'
          ? 'cf-notice-accent'
          : '';
  return <div className={`cf-notice ${cls}`}>{children}</div>;
}

export function Meter({ value, tone = 'ok' }: { value: number; tone?: Tone }) {
  const pct = Math.max(0, Math.min(100, value));
  const color =
    tone === 'bad'
      ? 'var(--danger)'
      : tone === 'warn'
        ? 'var(--warn)'
        : tone === 'accent'
          ? 'var(--accent)'
          : 'var(--ok)';
  return (
    <div className="cf-meter">
      <div className="cf-meter-fill" style={{ width: `${pct}%`, background: color }} />
    </div>
  );
}

export function Spinner({ size = 13 }: { size?: number }) {
  return (
    <span
      style={{ width: size, height: size }}
      className="inline-block animate-spin rounded-full border-[1.5px] border-current border-t-transparent"
    />
  );
}

/* ----------------------------------------------------------------- Controls */

export function Segmented<T extends string>({
  value,
  options,
  onChange,
}: {
  value: T;
  options: { id: T; label: string }[];
  onChange: (v: T) => void;
}) {
  return (
    <div className="cf-segmented">
      {options.map((o) => (
        <button
          key={o.id}
          type="button"
          data-active={value === o.id}
          onClick={() => onChange(o.id)}
          className="cf-segmented-item"
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

export function Tabs<T extends string>({
  value,
  options,
  onChange,
}: {
  value: T;
  options: { id: T; label: string; count?: number }[];
  onChange: (v: T) => void;
}) {
  return (
    <div className="cf-scroll flex gap-5 overflow-x-auto border-b border-border">
      {options.map((o) => (
        <button
          key={o.id}
          type="button"
          data-active={value === o.id}
          onClick={() => onChange(o.id)}
          className="cf-tab"
        >
          {o.label}
          {o.count != null && <span className="ml-1.5 text-fg-muted">{o.count}</span>}
        </button>
      ))}
    </div>
  );
}

export function Checkbox({
  checked,
  onChange,
  label,
}: {
  checked: boolean;
  onChange: (v: boolean) => void;
  label?: ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={() => onChange(!checked)}
      className="flex items-center gap-2 text-left text-[12.5px] text-fg-secondary transition-colors hover:text-fg"
    >
      <span className="cf-checkbox" data-checked={checked}>
        {checked && <IconCheck size={10} />}
      </span>
      {label}
    </button>
  );
}

export function Select<T extends string | number>({
  value,
  options,
  onChange,
  placeholder = 'Не выбрано',
  disabled,
  size = 'md',
  allowEmpty,
}: {
  value: T | '' | null | undefined;
  options: { value: T; label: string; hint?: string }[];
  onChange: (v: T | undefined) => void;
  placeholder?: string;
  disabled?: boolean;
  size?: 'sm' | 'md';
  allowEmpty?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const [rect, setRect] = useState<DOMRect | null>(null);
  const btnRef = useRef<HTMLButtonElement>(null);

  const selected = options.find((o) => o.value === value);
  const sm = size === 'sm';

  const place = () => {
    if (btnRef.current) setRect(btnRef.current.getBoundingClientRect());
  };

  useLayoutEffect(() => {
    if (open) place();
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onWin = () => place();
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.stopImmediatePropagation();
        setOpen(false);
      }
    };
    window.addEventListener('resize', onWin);
    window.addEventListener('scroll', onWin, true);
    document.body.dataset.cfMenu = '1';
    document.addEventListener('keydown', onKey, true);
    return () => {
      window.removeEventListener('resize', onWin);
      window.removeEventListener('scroll', onWin, true);
      document.removeEventListener('keydown', onKey, true);
      delete document.body.dataset.cfMenu;
    };
  }, [open]);

  const pick = (v: T | undefined) => {
    onChange(v);
    setOpen(false);
  };

  const menu =
    open && rect
      ? createPortal(
          <>
            <button
              type="button"
              aria-label="Закрыть список"
              className="fixed inset-0 z-[80] cursor-default bg-transparent"
              onClick={() => setOpen(false)}
            />
            <div
              className="cf-menu cf-scroll"
              style={{
                left: Math.min(rect.left, window.innerWidth - Math.max(rect.width, 220) - 8),
                width: Math.max(rect.width, 200),
                top:
                  window.innerHeight - rect.bottom < 240 && rect.top > 240
                    ? undefined
                    : rect.bottom + 4,
                bottom:
                  window.innerHeight - rect.bottom < 240 && rect.top > 240
                    ? window.innerHeight - rect.top + 4
                    : undefined,
              }}
            >
              {allowEmpty && (
                <button
                  type="button"
                  className="cf-menu-item"
                  data-active={!selected}
                  onClick={() => pick(undefined)}
                >
                  <span className="text-fg-muted">{placeholder}</span>
                </button>
              )}
              {options.length === 0 ? (
                <div className="px-3 py-2.5 text-[12.5px] text-fg-muted">Нет вариантов</div>
              ) : (
                options.map((o) => (
                  <button
                    key={String(o.value)}
                    type="button"
                    className="cf-menu-item"
                    data-active={o.value === value}
                    onClick={() => pick(o.value)}
                  >
                    <span className="min-w-0 flex-1 truncate">{o.label}</span>
                    {o.hint && (
                      <span className="shrink-0 text-[11px] text-fg-muted">{o.hint}</span>
                    )}
                    {o.value === value && <IconCheck size={12} className="shrink-0 text-accent" />}
                  </button>
                ))
              )}
            </div>
          </>,
          document.body,
        )
      : null;

  return (
    <div className="relative">
      <button
        ref={btnRef}
        type="button"
        disabled={disabled}
        onClick={() => setOpen((v) => !v)}
        className={`cf-select-btn ${sm ? 'cf-select-btn-sm' : ''}`}
        data-open={open}
      >
        <span className={`min-w-0 flex-1 truncate text-left ${selected ? '' : 'text-fg-muted'}`}>
          {selected?.label ?? placeholder}
        </span>
        <IconChevronDown
          size={13}
          className={`shrink-0 text-fg-muted transition-transform ${open ? 'rotate-180' : ''}`}
        />
      </button>
      {menu}
    </div>
  );
}

export function Field({
  label,
  hint,
  children,
  className,
}: {
  label: string;
  hint?: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <div className={className}>
      <label className="cf-label">{label}</label>
      {children}
      {hint && <p className="mt-1.5 text-[11.5px] text-fg-muted">{hint}</p>}
    </div>
  );
}

export function KV({ label, value, mono }: { label: string; value: ReactNode; mono?: boolean }) {
  return (
    <div className="flex items-baseline justify-between gap-4 py-1.5 text-[12.5px]">
      <span className="shrink-0 text-fg-muted">{label}</span>
      <span className={`text-right ${mono ? 'cf-num font-mono text-[11.5px]' : ''}`}>{value}</span>
    </div>
  );
}

/* ------------------------------------------------------------ Empty states */

export function EmptyState({
  icon,
  title,
  description,
  action,
}: {
  icon?: ReactNode;
  title: string;
  description?: string;
  action?: ReactNode;
}) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 px-6 py-16 text-center">
      {icon && (
        <div className="mb-1 grid h-9 w-9 place-items-center rounded-lg border border-border bg-bg-subtle text-fg-tertiary">
          {icon}
        </div>
      )}
      <p className="text-[13px] font-medium">{title}</p>
      {description && (
        <p className="max-w-xs text-[12px] leading-relaxed text-fg-tertiary">{description}</p>
      )}
      {action && <div className="mt-3">{action}</div>}
    </div>
  );
}

/* ------------------------------------------------------------------ Modal */

export function Modal({
  open,
  title,
  description,
  onClose,
  footer,
  children,
  width = 520,
}: {
  open: boolean;
  title: ReactNode;
  description?: string;
  onClose: () => void;
  footer?: ReactNode;
  children: ReactNode;
  width?: number;
}) {
  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape' && !document.body.dataset.cfMenu) onClose();
    };
    document.addEventListener('keydown', onKey);
    document.body.style.overflow = 'hidden';
    return () => {
      document.removeEventListener('keydown', onKey);
      document.body.style.overflow = '';
    };
  }, [open, onClose]);

  if (!open) return null;

  return (
    <div className="fixed inset-0 z-[70] flex items-end justify-center bg-overlay p-0 md:items-center md:p-6">
      <button
        type="button"
        aria-label="Закрыть"
        onClick={onClose}
        className="absolute inset-0 cursor-default"
      />
      <div
        className="animate-pop relative flex max-h-[92vh] w-full flex-col rounded-t-xl border border-border bg-bg-elevated shadow-modal md:rounded-xl"
        style={{ maxWidth: width }}
      >
        <div className="flex items-start justify-between gap-4 border-b border-border-soft px-4 py-3">
            <div className="min-w-0">
            <div className="text-[13.5px] font-semibold">{title}</div>
            {description && (
              <p className="mt-0.5 text-[11.5px] leading-relaxed text-fg-tertiary">{description}</p>
            )}
          </div>
          <button type="button" className="cf-icon-btn" onClick={onClose}>
            <IconX size={15} />
          </button>
        </div>
        <div className="cf-scroll flex-1 overflow-y-auto px-4 py-4">{children}</div>
        {footer && (
          <div className="flex flex-wrap items-center justify-end gap-2 border-t border-border-soft px-4 py-3">
            {footer}
          </div>
        )}
      </div>
    </div>
  );
}
