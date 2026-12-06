/**
 * Content-Security-Policy builder (pure functions, unit-tested). Used by proxy.ts, which generates a fresh nonce for every request.
 *
 * PRODUCTION policy: an inline script runs only if it carries this request's nonce, and external scripts only if they come from this
 * origin. There is NO 'unsafe-inline', NO 'unsafe-eval' and NO 'strict-dynamic' (strict-dynamic would trust any script that running
 * JavaScript creates and would ignore the same-origin restriction, which this application does not need). Inline event-handler
 * attributes are refused outright (`script-src-attr 'none'`), so injected markup such as <img onerror=...> cannot run even if it
 * reaches the page. <style> elements need the nonce.
 *
 * ONE DELIBERATE EXCEPTION: style="" attributes. The animation library and React emit about 90 inline style attributes across the
 * pages (measured: 92 `style-src-attr` violations without it, zero script violations). Allowing them (`style-src-attr 'unsafe-inline'`)
 * does not allow scripts or <style> elements. It is on in production and can be switched off with GIFTBRO_CSP_STYLE_ATTR=0.
 *
 * DEVELOPMENT policy differs on purpose: React's development build needs 'unsafe-eval', hot reloading needs websockets, and Next's dev
 * overlay injects styles without a nonce. Development never sets HSTS or upgrade-insecure-requests.
 */

export type CspOptions = { nonce: string; dev: boolean; https: boolean; styleAttrInline?: boolean };

/** 128 random bits from the Web Crypto CSPRNG, base64-encoded. Never derived from the clock, a counter or Math.random. */
export function newNonce(): string {
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  let bin = "";
  for (const b of bytes) bin += String.fromCharCode(b);
  return btoa(bin);
}

export function buildCsp({ nonce, dev, https, styleAttrInline = false }: CspOptions): string {
  const d: string[] = [
    "default-src 'self'",
    dev ? `script-src 'self' 'nonce-${nonce}' 'unsafe-eval'` : `script-src 'self' 'nonce-${nonce}'`,
    "script-src-attr 'none'",
    dev ? "style-src 'self' 'unsafe-inline'" : `style-src 'self' 'nonce-${nonce}'`,
    // the one deliberate exception (see the note at the top of this file); the builder default is strict, proxy.ts enables it
    ...(!dev && styleAttrInline ? ["style-src-attr 'unsafe-inline'"] : []),
    "img-src 'self' data: blob: https:", // retailer images: the backend only ever emits https image URLs
    "font-src 'self'", // next/font self-hosts the fonts
    dev ? "connect-src 'self' ws: wss:" : "connect-src 'self'",
    "media-src 'self' blob:",
    "worker-src 'self' blob:",
    "manifest-src 'self'",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ];
  if (https && !dev) d.push("upgrade-insecure-requests");
  return d.join("; ");
}

/** JSON API responses are never rendered: nothing may load or frame them. */
export const API_CSP = "default-src 'none'; frame-ancestors 'none'";

export const HSTS = "max-age=31536000; includeSubDomains";

/** HSTS and upgrade-insecure-requests only for a production deployment that has declared it serves HTTPS. */
export function httpsEnabled(env: { NODE_ENV?: string; GIFTBRO_HTTPS?: string } = process.env): boolean {
  return env.NODE_ENV === "production" && ["1", "true", "yes"].includes((env.GIFTBRO_HTTPS ?? "").toLowerCase());
}
