import { NextRequest, NextResponse } from "next/server";
import { API_CSP, HSTS, buildCsp, httpsEnabled, newNonce } from "@/lib/csp";

// Runs before every page and API request. For pages it creates a NEW nonce, puts the Content-Security-Policy on the REQUEST (so Next.js
// attaches the nonce to its own scripts and styles while rendering) and on the RESPONSE (so the browser enforces it).
// Pages are therefore rendered per request (app/layout.tsx calls connection()); static assets are excluded by the matcher.
const dev = process.env.NODE_ENV !== "production";

export function proxy(request: NextRequest) {
  const isApi = request.nextUrl.pathname.startsWith("/api/");
  const https = httpsEnabled();
  const headers = new Headers(request.headers);
  let policy = API_CSP;
  if (!isApi) {
    const nonce = newNonce();
    policy = buildCsp({ nonce, dev, https, styleAttrInline: process.env.GIFTBRO_CSP_STYLE_ATTR !== "0" });
    headers.set("x-nonce", nonce);
    headers.set("Content-Security-Policy", policy);
  }
  const response = NextResponse.next({ request: { headers } });
  response.headers.set("Content-Security-Policy", policy);
  if (https) response.headers.set("Strict-Transport-Security", HSTS); // never in local HTTP development
  return response;
}

export const config = {
  matcher: [
    {
      // everything except Next's static assets and files served from /public
      source: "/((?!_next/static|_next/image|favicon.ico|reveal/|.*\\.(?:svg|png|jpg|jpeg|gif|webp|ico|woff2?)$).*)",
      missing: [
        { type: "header", key: "next-router-prefetch" },
        { type: "header", key: "purpose", value: "prefetch" },
      ],
    },
  ],
};
