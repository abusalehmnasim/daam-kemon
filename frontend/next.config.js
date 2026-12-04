/** @type {import('next').NextConfig} */
// INTERNAL_API_URL is read at server start (runtime) — distinct from the
// NEXT_PUBLIC_* family, which Next.js inlines at build time. Use this for the
// rewrite destination so changing it in compose doesn't require a rebuild.
const apiBase = (process.env.INTERNAL_API_URL || "http://localhost:8000").replace(/\/+$/, "");
const isProd = process.env.NODE_ENV === "production";
const scriptSrc = isProd
  ? "script-src 'self' 'unsafe-inline'"
  : "script-src 'self' 'unsafe-inline' 'unsafe-eval'";

let publicApiOrigin = "";
if (process.env.NEXT_PUBLIC_API_URL) {
  try {
    const parsed = new URL(process.env.NEXT_PUBLIC_API_URL);
    if (parsed.protocol === "https:" || parsed.protocol === "http:") {
      publicApiOrigin = parsed.origin;
    }
  } catch {
    // Relative path (e.g. "/api") is already permitted by 'self'.
  }
}

const nextConfig = {
  reactStrictMode: true,
  images: { unoptimized: true },
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "X-Frame-Options", value: "DENY" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
          {
            key: "Permissions-Policy",
            value: "camera=(), microphone=(), geolocation=(), interest-cohort=()",
          },
          {
            key: "Content-Security-Policy",
            value: [
              "default-src 'self'",
              scriptSrc,
              "style-src 'self' 'unsafe-inline'",
              "img-src 'self' https: data:",
              "font-src 'self' data:",
              `connect-src 'self'${publicApiOrigin ? ` ${publicApiOrigin}` : ""}`,
              "frame-ancestors 'none'",
              "base-uri 'self'",
              "form-action 'self'",
              "object-src 'none'",
            ].join("; "),
          },
        ],
      },
    ];
  },
  async rewrites() {
    return [
      { source: "/api/search", destination: `${apiBase}/search` },
      { source: "/api/categories", destination: `${apiBase}/categories` },
      { source: "/api/stores", destination: `${apiBase}/stores` },
      { source: "/api/basket/optimize", destination: `${apiBase}/basket/optimize` },
      { source: "/api/click/:id", destination: `${apiBase}/click/:id` },
      { source: "/api/healthz", destination: `${apiBase}/healthz` },
    ];
  },
};

module.exports = nextConfig;
