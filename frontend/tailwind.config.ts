import type { Config } from "tailwindcss";

const config: Config = {
  darkMode: "class",
  content: [
    "./app/**/*.{js,ts,jsx,tsx,mdx}",
    "./components/**/*.{js,ts,jsx,tsx,mdx}",
    "./lib/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        severity: {
          high: "#ef4444",      // RED for HIGH severity
          medium: "#f59e0b",    // YELLOW for MEDIUM severity
          low: "#3b82f6",       // BLUE for LOW severity
          healthy: "#10b981",   // GREEN for healthy status
        },
        surface: {
          bg: "#090d16",
          card: "#0f172a",
          border: "#1e293b",
          hover: "#1e293b",
          muted: "#94a3b8",
        },
      },
    },
  },
  plugins: [],
};

export default config;
