/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        ink: { 950: '#070d19', 900: '#0b1220', 800: '#0f1a2e', 700: '#15233b', 600: '#1d2b45', 500: '#2a3b5c' },
        mute: { DEFAULT: '#7b8aa6', light: '#a3b0c8' },
        accent: { DEFAULT: '#22d3ee', dim: '#0e7490' },
        ok: '#34d399', warn: '#fbbf24', bad: '#f87171', info: '#60a5fa',
      },
      fontFamily: { mono: ['"JetBrains Mono"', 'ui-monospace', 'SFMono-Regular', 'Menlo', 'Consolas', 'monospace'], sans: ['Inter', 'system-ui', 'Segoe UI', 'Roboto', 'sans-serif'] },
    },
  },
  plugins: [],
}
