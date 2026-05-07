import type { Config } from "tailwindcss";

const config: Config = {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Inter", "system-ui", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "monospace"],
      },
      colors: {
        canvas: "#080810",
        surface: { 1: "#0e0e1c", 2: "#141428", 3: "#1c1c38" },
        ink: { 1: "#f0f0ff", 2: "#9090b8", 3: "#5a5a80", 4: "#32324a" },
        zone: { future: "#34c759", leverage: "#4a90e2", endangered: "#ff9f0a", commoditized: "#8e8e93" },
        ap: { blue: "#4a90e2", green: "#34c759", orange: "#ff9f0a", red: "#ff3b30", purple: "#bf5af2", teal: "#5ac8fa" },
      },
      boxShadow: {
        card: "0 0 0 1px rgba(255,255,255,0.07), 0 8px 32px rgba(0,0,0,0.5)",
        "card-hover": "0 0 0 1px rgba(255,255,255,0.14), 0 16px 48px rgba(0,0,0,0.6)",
        glow: "0 0 24px rgba(74,144,226,0.25)",
        "glow-green": "0 0 24px rgba(52,199,89,0.25)",
      },
      keyframes: {
        shimmer: {
          "0%": { backgroundPosition: "-200% 0" },
          "100%": { backgroundPosition: "200% 0" },
        },
      },
      animation: { shimmer: "shimmer 1.8s linear infinite" },
    },
  },
  plugins: [],
};

export default config;
