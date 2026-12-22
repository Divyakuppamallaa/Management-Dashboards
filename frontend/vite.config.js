import react from '@vitejs/plugin-react'
import { defineConfig, loadEnv } from 'vite'

export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), ["API_PROXY_", "VITE_API_"]);
  const apiUrl = env.VITE_API_URL?.trim();
  if (apiUrl) {
    const url = URL.parse(apiUrl);
    if (!url || !["http:", "https:"].includes(url.protocol) || url.username || url.password ||
        url.pathname !== "/" || url.search || url.hash) {
      throw new Error("VITE_API_URL must be an HTTP(S) origin with no credentials or path.");
    }
  }

  return {
    server: {
      port: 5174,
      strictPort: true,
      proxy: {
        "/api": {
          target: env.API_PROXY_TARGET || "http://localhost:8001",
          configure(proxy) {
            proxy.on("error", (_error, _request, response) => {
              if (typeof response?.writeHead === "function" && !response.headersSent && !response.writableEnded) {
                response.writeHead(502, { "Content-Type": "application/json" }).end(JSON.stringify({
                  detail: "HireFlow cannot reach the API. Start the backend or check API_PROXY_TARGET.",
                }));
              }
            });
          },
        },
      },
    },
    plugins: [react()],
  };
});
