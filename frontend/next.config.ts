import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Pin the project root (a package-lock.json higher up would otherwise be picked).
  turbopack: { root: __dirname },
  experimental: {
    optimizePackageImports: ["lucide-react", "framer-motion"],
  },
};

export default nextConfig;
