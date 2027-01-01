import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// In development the API runs on :8000 (uvicorn). In production CloudFront serves both
// the built app and /api from one domain, so the app always calls relative /api URLs.
export default defineConfig({
  plugins: [react(), tailwindcss()],
  test: { environment: "jsdom" },
  server: {
    port: 5173,
    proxy: { "/api": "http://127.0.0.1:8000", "/media": "http://127.0.0.1:8000" },
  },
});
