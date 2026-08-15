import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

export default defineConfig({
  plugins: [
    react(),
    {
      name: "strip-crossorigin-for-electron",
      transformIndexHtml(html) {
        // file:// loads fail when script/link tags use crossorigin (blank window in Electron).
        return html.replace(/\s+crossorigin/g, "");
      },
    },
  ],
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: "http://127.0.0.1:8770",
        changeOrigin: true,
      },
    },
  },
  base: "./",
  build: {
    modulePreload: false,
  },
});
