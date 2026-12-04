import type { NextConfig } from "next";

import packageJson from "./package.json";
import { legacyRedirects } from "./src/config/legacy-redirects";

const nextConfig: NextConfig = {
  // The release reported to Sentry (same SemVer as the backend).
  env: { NEXT_PUBLIC_APP_VERSION: packageJson.version },
  // The dev server trusts only `localhost`; opened as 127.0.0.1 it blocks HMR and dev
  // chunks, so the page never hydrates and no button works. Dev-only setting.
  allowedDevOrigins: ["127.0.0.1"],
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
  // Old site URLs → new pages (301). They run before `src/proxy.ts`.
  async redirects() {
    return legacyRedirects();
  },
};

export default nextConfig;
