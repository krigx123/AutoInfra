import type { NextConfig } from "next";

// The browser talks to /api/*; Next.js forwards it to FastAPI, so no CORS setup is needed.
const API = process.env.AUTOINFRA_API_URL ?? "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  devIndicators: false,
  // Self-contained server bundle for the Docker image (web/Dockerfile sets NEXT_OUTPUT=standalone).
  // Local `next dev` / `next start` are unchanged.
  output: process.env.NEXT_OUTPUT === "standalone" ? "standalone" : undefined,
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API}/:path*` }];
  },
};

export default nextConfig;
