import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Sign-in goes through this site so the backend's refresh cookie is first-party
  // (Vercel and the API host are different sites). See src/lib/api/session.ts.
  async rewrites() {
    if (process.env.NEXT_PUBLIC_USE_MOCKS !== "false") return [];
    const api = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
    return [{ source: "/auth/:path*", destination: `${api}/auth/:path*` }];
  },
  cacheComponents: true,
  partialPrefetching: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
