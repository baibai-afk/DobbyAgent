/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        surface: "#0c0e14",
        card: "#151820",
        "card-elevated": "#1c2030",
        border: "#2a3040",
        muted: "#8b93a7",
        accent: "#4f8cff",
        "accent-dim": "#3a6fd6",
        foreground: "#e8ecf4",
        "foreground-muted": "#a3adc2",
      },
      boxShadow: {
        panel: "0 1px 0 rgba(255,255,255,0.04) inset, 0 8px 32px rgba(0,0,0,0.35)",
      },
    },
  },
  plugins: [],
};
