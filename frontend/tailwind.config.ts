import type { Config } from 'tailwindcss';

/**
 * CharmFlow console — cool graphite surfaces, rose accent.
 * Dense, flat, hairline-bordered. No blur, no glow.
 */
const config: Config = {
  darkMode: 'class',
  content: ['./src/**/*.{js,ts,jsx,tsx,mdx}'],
  theme: {
    colors: {
      transparent: 'transparent',
      current: 'currentColor',
      white: '#ffffff',
      black: '#000000',
      bg: {
        DEFAULT: 'var(--bg)',
        rail: 'var(--bg-rail)',
        elevated: 'var(--bg-elevated)',
        input: 'var(--bg-input)',
        hover: 'var(--bg-hover)',
        active: 'var(--bg-active)',
        subtle: 'var(--bg-subtle)',
      },
      fg: {
        DEFAULT: 'var(--fg)',
        secondary: 'var(--fg-secondary)',
        tertiary: 'var(--fg-tertiary)',
        muted: 'var(--fg-muted)',
        inverted: 'var(--fg-inverted)',
      },
      border: {
        DEFAULT: 'var(--border)',
        soft: 'var(--border-soft)',
        strong: 'var(--border-strong)',
      },
      accent: {
        DEFAULT: 'var(--accent)',
        hover: 'var(--accent-hover)',
        soft: 'var(--accent-soft)',
        line: 'var(--accent-line)',
      },
      ok: { DEFAULT: 'var(--ok)', soft: 'var(--ok-soft)' },
      warn: { DEFAULT: 'var(--warn)', soft: 'var(--warn-soft)' },
      danger: { DEFAULT: 'var(--danger)', soft: 'var(--danger-soft)' },
      info: 'var(--info)',
      overlay: 'rgba(0, 0, 0, 0.66)',
    },
    extend: {
      fontFamily: {
        sans: [
          'var(--font-sans)',
          '-apple-system',
          'BlinkMacSystemFont',
          'Segoe UI',
          'Roboto',
          'sans-serif',
        ],
        mono: ['var(--font-mono)', 'ui-monospace', 'SFMono-Regular', 'Consolas', 'monospace'],
      },
      borderRadius: {
        DEFAULT: '7px',
        sm: '5px',
        md: '7px',
        lg: '10px',
        xl: '14px',
      },
      maxWidth: {
        console: '1200px',
      },
      boxShadow: {
        menu: '0 12px 32px rgba(0, 0, 0, 0.6)',
        modal: '0 24px 64px rgba(0, 0, 0, 0.7)',
      },
      keyframes: {
        'fade-in': {
          from: { opacity: '0', transform: 'translateY(3px)' },
          to: { opacity: '1', transform: 'none' },
        },
        pop: {
          from: { opacity: '0', transform: 'scale(0.97)' },
          to: { opacity: '1', transform: 'none' },
        },
        'pulse-soft': {
          '0%, 100%': { opacity: '1' },
          '50%': { opacity: '0.35' },
        },
      },
      animation: {
        'fade-in': 'fade-in 160ms ease',
        pop: 'pop 130ms ease',
        'pulse-soft': 'pulse-soft 1.8s ease-in-out infinite',
      },
    },
  },
  plugins: [],
};

export default config;
