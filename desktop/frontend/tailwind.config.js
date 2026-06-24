/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,ts,jsx,tsx}"],
  theme: {
    extend: {
      colors: {
        surface: "#F5F6F8",
        card: "#FFFFFF",
        border: "#E8EAED",
        muted: "#6B7280",
        accent: "#2563EB",
      },
    },
  },
  plugins: [],
};
