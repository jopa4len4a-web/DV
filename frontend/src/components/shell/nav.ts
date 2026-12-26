import type { ComponentType, SVGProps } from 'react';
import {
  IconCard,
  IconDashboard,
  IconDevice,
  IconHeart,
  IconList,
  IconShield,
  IconSliders,
} from '@/components/icons';

export type NavItem = {
  href: string;
  label: string;
  short: string;
  icon: ComponentType<SVGProps<SVGSVGElement> & { size?: number }>;
  group: 'Работа' | 'Настройка' | 'Контроль';
};

export const NAV: NavItem[] = [
  { href: '/', label: 'Обзор', short: 'Обзор', icon: IconDashboard, group: 'Работа' },
  { href: '/accounts', label: 'Аккаунты', short: 'Акк.', icon: IconDevice, group: 'Работа' },
  { href: '/leads', label: 'Лиды', short: 'Лиды', icon: IconHeart, group: 'Работа' },
  { href: '/templates', label: 'Анкеты', short: 'Анкеты', icon: IconCard, group: 'Настройка' },
  { href: '/filters', label: 'Фильтры', short: 'Фильтры', icon: IconSliders, group: 'Настройка' },
  { href: '/settings', label: 'Анти-бан', short: 'Анти-бан', icon: IconShield, group: 'Настройка' },
  { href: '/logs', label: 'Журнал', short: 'Журнал', icon: IconList, group: 'Контроль' },
];

export const NAV_GROUPS = ['Работа', 'Настройка', 'Контроль'] as const;

export const MOBILE_TABS = ['/', '/accounts', '/leads', '/settings', '/logs'];

export function isActive(pathname: string, href: string) {
  return href === '/' ? pathname === '/' : pathname.startsWith(href);
}

export function navTitle(pathname: string) {
  const match = [...NAV]
    .sort((a, b) => b.href.length - a.href.length)
    .find((n) => isActive(pathname, n.href));
  return match?.label ?? 'Manager';
}
