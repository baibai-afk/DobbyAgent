/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        surface: "#0b0e14",
        card: "#12161d",
        "card-elevated": "#191e27",
        border: "rgba(255,255,255,0.08)",
        muted: "rgba(255,255,255,0.42)",
        accent: "#26c485",
        "accent-dim": "#1fa872",
        "state-active": "#3b82f6",
        "state-running": "#f59e0b",
        foreground: "rgba(255,255,255,0.92)",
        "foreground-muted": "rgba(255,255,255,0.65)",
      },
      borderRadius: {
        card: "10px",
        control: "8px",
        pill: "9999px",
      },
      boxShadow: {
        float: "0 8px 24px rgba(0,0,0,0.25)",
        panel: "0 8px 24px rgba(0,0,0,0.25)",
        "panel-header": "inset 0 1px 0 rgba(255,255,255,0.05)",
      },
    },
  },
  plugins: [],
};
