import type { NextConfig } from "next";

const API = process.env.DOCSENSE_API_URL ?? "http://127.0.0.1:8000";

const config: NextConfig = {
  output: "standalone", // self-contained server for the container image
  // Same-origin proxy to the FastAPI backend, so the session cookie stays first-party.
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API}/api/:path*` }];
  },
  // keep streamed answers flowing through the dev proxy
  compress: false,
};

export default config;
