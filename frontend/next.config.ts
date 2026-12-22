import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Hide the Next.js development badge on the local dev server.
  devIndicators: false,
  // Pin the project root (a package-lock.json higher up would otherwise be picked).
  turbopack: { root: __dirname },
  // Old URLs from the previous UI.
  async redirects() {
    return [
      { source: "/dashboard", destination: "/projects", permanent: true },
      { source: "/audio-dub", destination: "/new?mode=audio", permanent: true },
      { source: "/shorts-upload", destination: "/shorts?upload=1", permanent: true },
    ];
  },
  experimental: {
    optimizePackageImports: ["lucide-react"],
  },
};

export default nextConfig;
