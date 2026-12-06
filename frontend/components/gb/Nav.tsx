"use client";

import { Bookmark, Compass, Home, LayoutDashboard, Layers, Sparkles } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { AnimatedBackground } from "@/components/motion-primitives/animated-background";
import { isActive, NAV_ITEMS } from "@/components/layout/nav";
import { cn } from "@/lib/utils";
import { gb } from "@/lib/motion-tokens";
import { useWishlist } from "@/lib/wishlist";
import { GbContainer } from "./Layout";
import { ThemeCord } from "./ThemeCord";

const ICONS: Record<string, typeof Home> = { "/": Home, "/discover": Compass, "/bundler": Layers, "/studio": Sparkles, "/dashboard": LayoutDashboard };

export function GbWordmark({ className, tone = "burgundy" }: { className?: string; tone?: "burgundy" | "cream" }) {
  return (
    <Link
      href="/"
      aria-label="GiftBro, home"
      className={cn("font-editorial text-[1.75rem] font-semibold leading-none tracking-[-0.01em]", tone === "burgundy" ? "text-burgundy" : "text-cream", className)}
    >
      GiftBro
    </Link>
  );
}

/**
 * Site navigation (DESIGN.md section 6). Desktop: wordmark + pill tray (sage-wash, burgundy active pill,
 * Motion-Primitives AnimatedBackground hover plane). Mobile: a floating bottom pill bar. No borders.
 */
export function GbHeader() {
  const pathname = usePathname();
  const saved = useWishlist().length;
  return (
    <>
      <header className="sticky top-0 z-40 bg-cream/85 backdrop-blur-md">
        <GbContainer className="flex min-h-16 flex-wrap items-center justify-between gap-x-4 gap-y-2 md:min-h-20">
          <GbWordmark />
          <nav aria-label="Primary" className="hidden items-center justify-center md:flex md:flex-1">
            <div className="flex flex-wrap justify-center rounded-[1.75rem] bg-sage-wash p-1.5">
              <AnimatedBackground enableHover className="rounded-full bg-powder" transition={gb.spring}>
                {NAV_ITEMS.map((item) => {
                  const active = isActive(pathname, item.href);
                  return (
                    <Link
                      key={item.href}
                      data-id={item.href}
                      href={item.href}
                      aria-current={active ? "page" : undefined}
                      className={cn(
                        "flex min-h-10 items-center gap-2 rounded-full px-3 text-[0.875rem] font-semibold transition-colors duration-[140ms] lg:px-5",
                        active ? "bg-burgundy text-cream" : "text-ink",
                      )}
                    >
                      {item.label}
                      {item.preview && <span className="meta ml-2 opacity-80">preview</span>}
                    </Link>
                  );
                })}
              </AnimatedBackground>
            </div>
          </nav>
          {/* the saved-gifts shortcut and the theme cord share the right edge; the cord hangs from the very top of the header */}
          <div className="flex items-start gap-1 sm:gap-3">
          <Link
            href="/dashboard"
            aria-label={`Saved gifts (${saved})`}
            className="relative my-2.5 grid h-11 w-11 place-items-center rounded-full bg-sage-wash text-ink md:my-[1.125rem] transition-[background-color] duration-[140ms] hover:bg-sage/35"
          >
            <Bookmark size={19} aria-hidden />
            {saved > 0 && (
              <span className="absolute -right-0.5 -top-0.5 grid h-5 min-w-5 place-items-center rounded-full bg-burgundy px-1 text-[0.6875rem] font-bold text-cream">{saved}</span>
            )}
          </Link>
          <ThemeCord />
          </div>
        </GbContainer>
      </header>

      <nav
        aria-label="Primary (mobile)"
        className="fixed inset-x-4 bottom-4 z-40 flex justify-between rounded-full bg-sage-wash/95 p-1.5 shadow-rise backdrop-blur-md md:hidden"
      >
        {NAV_ITEMS.map((item) => {
          const active = isActive(pathname, item.href);
          const Icon = ICONS[item.href] ?? Compass;
          return (
            <Link
              key={item.href}
              href={item.href}
              aria-current={active ? "page" : undefined}
              className={cn(
                "flex min-h-12 flex-1 flex-col items-center justify-center gap-0.5 rounded-full text-[0.6875rem] font-bold transition-colors duration-[140ms]",
                active ? "bg-burgundy text-cream" : "text-ink",
              )}
            >
              <Icon size={18} aria-hidden />
              {item.label}
            </Link>
          );
        })}
      </nav>
    </>
  );
}
