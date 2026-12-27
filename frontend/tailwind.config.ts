import type { Config } from "tailwindcss";

const config: Config = {
  darkMode: ["selector", '[data-theme="dark"]'],
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        surface: "var(--bg)",
        card: "var(--panel)",
        "card-alt": "var(--panel2)",
        hairline: "var(--hair)",
        "hairline-strong": "var(--hair2)",
        primary: "var(--text)",
        muted: "var(--mut)",
        faint: "var(--faint)",
        accent: "var(--accent)",
        "accent-bg": "var(--accent-bg)",
        success: "var(--green)",
        "success-bg": "var(--green-bg)",
        danger: "var(--red)",
        "danger-bg": "var(--red-bg)",
        warning: "var(--amber)",
        "warning-bg": "var(--amber-bg)",
        chart: {
          1: "var(--c1)",
          2: "var(--c2)",
          3: "var(--c3)",
          4: "var(--c4)",
          5: "var(--c5)",
          6: "var(--c6)",
        },
      },
      textColor: {
        primary: "var(--text)",
        muted: "var(--mut)",
        faint: "var(--faint)",
        accent: "var(--accent)",
        success: "var(--green)",
        danger: "var(--red)",
        warning: "var(--amber)",
      },
      backgroundColor: {
        surface: "var(--bg)",
        card: "var(--panel)",
        "card-alt": "var(--panel2)",
        accent: "var(--accent)",
        "accent-bg": "var(--accent-bg)",
        success: "var(--green)",
        "success-bg": "var(--green-bg)",
        danger: "var(--red)",
        "danger-bg": "var(--red-bg)",
        warning: "var(--amber)",
        "warning-bg": "var(--amber-bg)",
      },
      borderColor: {
        hairline: "var(--hair)",
        "hairline-strong": "var(--hair2)",
      },
      fontFamily: {
        sans: [
          "Geist Variable",
          "system-ui",
          "-apple-system",
          "BlinkMacSystemFont",
          "sans-serif",
        ],
        mono: [
          "Geist Mono Variable",
          "ui-monospace",
          "SFMono-Regular",
          "Menlo",
          "monospace",
        ],
      },
      borderRadius: {
        card: "10px",
        modal: "14px",
      },
    },
  },
  plugins: [],
};

export default config;
