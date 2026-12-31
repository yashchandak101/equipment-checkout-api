import type { NextConfig } from "next";

const config: NextConfig = {
  // Copies only the files that the server needs, for a small Docker image.
  output: "standalone",
  outputFileTracingRoot: import.meta.dirname,
  poweredByHeader: false,
  // The API's addresses end with a slash, and requests to it pass through here.
  skipTrailingSlashRedirect: true,
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
          // The map can put a place where you are.
          { key: "Permissions-Policy", value: "geolocation=(self), microphone=()" },
        ],
      },
    ];
  },
};

export default config;
