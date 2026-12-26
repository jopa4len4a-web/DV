'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useEffect, useState } from 'react';
import { IconApp, IconChevronLeft, IconChevronRight, IconPause, IconPlay } from '@/components/icons';
import { Spinner } from '@/components/ui/Primitives';
import { LiveProvider, useLive } from './LiveContext';
import { ToastProvider } from './ToastContext';
import { MOBILE_TABS, NAV, NAV_GROUPS, isActive, navTitle } from './nav';

const RAIL_KEY = 'cf.rail.collapsed';

function WorkerControl() {
  const { running, online, busy, activeAccounts, toggleWorker } = useLive();

  if (online === false) {
    return <span className="cf-badge cf-badge-bad">Сервер недоступен</span>;
  }

  return (
    <div className="flex items-center gap-2">
      <span className={`cf-badge ${running ? 'cf-badge-ok' : ''}`}>
        <span
          className={`h-1.5 w-1.5 rounded-full ${running ? 'animate-pulse-soft bg-current' : 'bg-fg-muted'}`}
        />
        {running ? `Работает · ${activeAccounts}` : 'Остановлен'}
      </span>
      <button
        type="button"
        onClick={toggleWorker}
        disabled={busy}
        className={running ? 'cf-btn-secondary cf-btn-sm' : 'cf-btn-accent cf-btn-sm'}
      >
        {busy ? <Spinner size={12} /> : running ? <IconPause size={12} /> : <IconPlay size={12} />}
        <span className="hidden sm:inline">{running ? 'Стоп' : 'Запустить'}</span>
      </button>
    </div>
  );
}

function Rail({
  collapsed,
  onToggle,
  pathname,
}: {
  collapsed: boolean;
  onToggle: () => void;
  pathname: string;
}) {
  return (
    <aside
      className="relative z-30 hidden shrink-0 flex-col border-r border-border bg-bg-rail transition-[width] duration-150 md:flex"
      style={{ width: collapsed ? 64 : 'var(--rail-w)' }}
    >
      <div
        className={`flex h-[var(--topbar-h)] items-center border-b border-border ${collapsed ? 'justify-center px-0' : 'gap-2.5 px-4'}`}
      >
        <span className="cf-mark">
          <IconApp size={14} />
        </span>
        {!collapsed && (
          <div className="truncate text-[15px] font-semibold tracking-[-0.02em]">Manager</div>
        )}
      </div>

      <nav className="cf-scroll flex-1 overflow-y-auto px-2.5 pb-3">
        {NAV_GROUPS.map((group) => {
          const items = NAV.filter((n) => n.group === group);
          if (!items.length) return null;
          return (
            <div key={group}>
              {collapsed ? (
                <div className="mx-auto my-2.5 h-px w-5 bg-border-soft" />
              ) : (
                <div className="cf-nav-section">{group}</div>
              )}
              <div className="space-y-px">
                {items.map(({ href, label, icon: Icon }) => (
                  <Link
                    key={href}
                    href={href}
                    title={collapsed ? label : undefined}
                    data-active={isActive(pathname, href)}
                    className={`cf-nav-item ${collapsed ? 'justify-center px-0' : ''}`}
                  >
                    <Icon size={17} className="shrink-0" />
                    {!collapsed && <span className="truncate">{label}</span>}
                  </Link>
                ))}
              </div>
            </div>
          );
        })}
      </nav>

      <div className="border-t border-border p-2.5">
        <button
          type="button"
          onClick={onToggle}
          title={collapsed ? 'Развернуть' : 'Свернуть'}
          className={`flex items-center gap-2 rounded-md px-2 py-1.5 text-[13.5px] text-fg-muted transition-colors hover:bg-bg-hover hover:text-fg ${collapsed ? 'mx-auto' : 'w-full'}`}
        >
          {collapsed ? <IconChevronRight size={16} /> : <IconChevronLeft size={16} />}
          {!collapsed && 'Свернуть'}
        </button>
      </div>
    </aside>
  );
}

function TopBar({ pathname }: { pathname: string }) {
  return (
    <header className="sticky top-0 z-20 flex h-[var(--topbar-h)] shrink-0 items-center justify-between gap-3 border-b border-border bg-bg px-4 md:px-7">
      <div className="flex min-w-0 items-center gap-2.5">
        <span className="cf-mark md:hidden">
          <IconApp size={14} />
        </span>
        <h2 className="truncate text-[16px] font-semibold tracking-[-0.015em]">
          {navTitle(pathname)}
        </h2>
      </div>
      <WorkerControl />
    </header>
  );
}

function TabBar({ pathname }: { pathname: string }) {
  const tabs = MOBILE_TABS.map((href) => NAV.find((n) => n.href === href)).filter(
    (n): n is (typeof NAV)[number] => Boolean(n),
  );
  return (
    <nav className="cf-tabbar md:hidden">
      {tabs.map(({ href, short, icon: Icon }) => (
        <Link
          key={href}
          href={href}
          className="cf-tabbar-item"
          data-active={isActive(pathname, href)}
        >
          <Icon size={20} />
          <span className="truncate">{short}</span>
        </Link>
      ))}
    </nav>
  );
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const [collapsed, setCollapsed] = useState(false);
  const isMessenger = pathname === '/leads' || pathname.startsWith('/leads/');

  useEffect(() => {
    setCollapsed(localStorage.getItem(RAIL_KEY) === '1');
  }, []);

  const toggleRail = () => {
    setCollapsed((c) => {
      localStorage.setItem(RAIL_KEY, c ? '0' : '1');
      return !c;
    });
  };

  return (
    <ToastProvider>
      <LiveProvider>
        <div className="flex h-[100dvh] overflow-hidden md:h-screen">
          <Rail collapsed={collapsed} onToggle={toggleRail} pathname={pathname} />
          <div className="flex min-w-0 flex-1 flex-col">
            <TopBar pathname={pathname} />
            <main
              className={
                isMessenger
                  ? 'flex min-h-0 flex-1 flex-col overflow-hidden'
                  : 'cf-scroll cf-main-mobile flex-1 overflow-y-auto'
              }
            >
              {children}
            </main>
          </div>
          <TabBar pathname={pathname} />
        </div>
      </LiveProvider>
    </ToastProvider>
  );
}
