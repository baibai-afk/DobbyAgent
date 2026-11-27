import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import pkg from "../package.json";

/** Dev UI port (override with VITE_DEV_PORT). Keep in sync with electron/main.ts and root package.json wait-on. */
export const DEV_UI_PORT = Number(process.env.VITE_DEV_PORT || 8780);

export default defineConfig({
  define: {
    __APP_VERSION__: JSON.stringify(pkg.version),
  },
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
    port: DEV_UI_PORT,
    strictPort: true,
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
