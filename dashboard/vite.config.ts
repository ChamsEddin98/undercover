import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/api": {
        target: process.env.UNDERCOVER_API ?? "http://127.0.0.1:8000",
        // When the backend drops, end the browser's response too, with a 502 if
        // nothing was sent yet, so nothing waits on a dead stream.
        configure: (proxy) => {
          proxy.on("error", (_error, _request, response) => {
            if ("headersSent" in response && !response.headersSent) {
              response.statusCode = 502;
            }
            response.end();
          });
        },
      },
    },
  },
  test: {
    environment: "jsdom",
    coverage: {
      include: ["src/**"],
      exclude: ["src/main.tsx"],
      thresholds: { statements: 80 },
    },
  },
});
