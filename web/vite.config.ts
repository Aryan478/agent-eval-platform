import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// `npm run build` writes into ../agenteval/static, which `python3 -m agenteval serve` serves.
// `npm run dev` proxies API calls to a running `serve` on port 8000.
export default defineConfig({
  plugins: [react()],
  base: "./",
  build: { outDir: "../agenteval/static", emptyOutDir: true },
  server: { proxy: { "/api": "http://127.0.0.1:8000" } },
});
