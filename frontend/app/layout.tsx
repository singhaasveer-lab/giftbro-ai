import type { Metadata } from "next";
import { headers } from "next/headers";
import { connection } from "next/server";
import { Bodoni_Moda, IBM_Plex_Mono, Playfair_Display, Plus_Jakarta_Sans } from "next/font/google";
import "./globals.css";
import { MotionProvider } from "@/components/motion/shell";
import { GbHeader, GbFooter } from "@/components/gb";
import { THEME_BOOT_SCRIPT } from "@/lib/theme-boot";

// Stitch typography: Playfair Display (display/headlines) + Plus Jakarta Sans (UI/body), self-hosted by next/font.
const playfair = Playfair_Display({
  variable: "--font-playfair",
  subsets: ["latin"],
  style: ["normal", "italic"],
  display: "swap",
});
const jakarta = Plus_Jakarta_Sans({
  variable: "--font-jakarta",
  subsets: ["latin"],
  display: "swap",
});

// GiftBro 2.0 typography (DESIGN.md section 3): Bodoni Moda (editorial display, optical-size axis, true italic),
// Plus Jakarta Sans (interface), IBM Plex Mono (technical metadata only).
// Playfair stays loaded until every screen has migrated (removal register section 2).
const bodoni = Bodoni_Moda({
  variable: "--font-bodoni",
  subsets: ["latin"],
  style: ["normal", "italic"],
  axes: ["opsz"],
  display: "swap",
});
const plexMono = IBM_Plex_Mono({
  variable: "--font-plex-mono",
  subsets: ["latin"],
  weight: ["400", "500"],
  display: "swap",
});

export const metadata: Metadata = {
  title: "GiftBro AI",
  description: "Gift ideas ranked for the person you are buying for, with the reasoning shown.",
};

export default async function RootLayout({ children }: { children: React.ReactNode }) {
  // Render every page per request. The Content-Security-Policy carries a fresh nonce for each request (proxy.ts), and Next.js can only
  // attach that nonce to its scripts and styles while it renders the page for that request, never into a prebuilt static page.
  await connection();
  const nonce = (await headers()).get("x-nonce") ?? undefined; // set per request by proxy.ts
  return (
    // suppressHydrationWarning: the theme script sets data-theme on <html> before React arrives, on purpose
    <html lang="en" className={`${playfair.variable} ${jakarta.variable} ${bodoni.variable} ${plexMono.variable}`} suppressHydrationWarning>
      <head>
        {/* Sets the theme before the first paint. suppressHydrationWarning: browsers hide the nonce attribute from scripts. */}
        <script nonce={nonce} suppressHydrationWarning dangerouslySetInnerHTML={{ __html: THEME_BOOT_SCRIPT }} />
      </head>
      <body className="flex min-h-dvh flex-col bg-cream text-ink">
        <a href="#main" className="skip-link">
          Skip to content
        </a>
        <MotionProvider>
          <GbHeader />
          {children}
          <GbFooter />
        </MotionProvider>
      </body>
    </html>
  );
}
