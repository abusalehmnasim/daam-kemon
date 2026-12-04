import { NextRequest, NextResponse } from "next/server";

export function middleware(request: NextRequest) {
  const requestHeaders = new Headers(request.headers);

  // Never trust client-supplied proxy headers.
  requestHeaders.delete("x-dk-client-ip");
  requestHeaders.delete("x-dk-proxy-secret");

  const secret = process.env.PROXY_SHARED_SECRET?.trim();
  const clientIp =
    request.headers.get("x-vercel-forwarded-for")?.split(",")[0]?.trim() ||
    request.headers.get("x-forwarded-for")?.split(",")[0]?.trim() ||
    request.headers.get("x-real-ip")?.trim();

  if (secret && clientIp) {
    requestHeaders.set("x-dk-client-ip", clientIp);
    requestHeaders.set("x-dk-proxy-secret", secret);
  }

  return NextResponse.next({
    request: {
      headers: requestHeaders,
    },
  });
}

export const config = {
  matcher: ["/api/:path*"],
};
