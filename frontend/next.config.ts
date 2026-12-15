import path from "node:path";
import type { NextConfig } from "next";

// One .env at the repository root serves backend and frontend, locally and on the
// server. Values already in the environment (e.g. Docker build args) take precedence.
// The Docker build context has no root .env, so a missing file is expected there.
try {
  process.loadEnvFile(path.resolve(__dirname, "..", ".env"));
} catch (error) {
  if ((error as NodeJS.ErrnoException).code !== "ENOENT") throw error;
}

// Sent on every page. No other site may frame TRANSPIRE (clickjacking), and plugins, base-tag
// hijacking and cross-site form posts are refused. Script and style sources are not limited
// here: that needs per-request nonces, which would make every page dynamic.
const contentSecurityPolicy = [
  "frame-ancestors 'none'",
  "base-uri 'self'",
  "object-src 'none'",
  "form-action 'self'",
].join("; ");

const securityHeaders = [
  { key: "Content-Security-Policy", value: contentSecurityPolicy },
  { key: "X-Frame-Options", value: "DENY" },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
];

const nextConfig: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  allowedDevOrigins: ['10.90.194.156'],
  async headers() {
    return [{ source: "/:path*", headers: securityHeaders }];
  },
};


export default nextConfig;
