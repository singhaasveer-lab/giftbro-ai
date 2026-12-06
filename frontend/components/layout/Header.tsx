"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Bookmark, Gift, Menu, Search } from "lucide-react";
import { AnimatedBackground } from "@/components/motion-primitives/animated-background";
import { Badge } from "@/components/ui";
import { MobileNav } from "./MobileNav";
import { NAV_ITEMS, isActive } from "./nav";
import { cn } from "@/lib/utils";
import { spring } from "@/lib/motion-tokens";
import { useWishlist } from "@/lib/wishlist";

export function Wordmark({ className }: { className?: string }) {
  return (
    <Link
      href="/"
      className={cn("group flex items-center gap-2.5", className)}
      aria-label="GiftBro AI, home"
    >
      <span className="grid h-9 w-9 place-items-center rounded-full bg-primary-container text-champagne transition-transform duration-300 group-hover:scale-105 motion-reduce:transition-none">
        <Gift size={18} aria-hidden />
      </span>
      <span className="flex flex-col leading-none">
        <span className="font-display text-headline-sm text-primary-container">GiftBro AI</span>
        <span className="mt-0.5 text-label-sm uppercase tracking-wider text-secondary">Gift recommender</span>
      </span>
    </Link>
  );
}

export function Header() {
  const pathname = usePathname();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const searchRef = useRef<HTMLInputElement>(null);
  const saved = useWishlist().length;

  // Cmd/Ctrl+K focuses the search field (the shortcut shown in the field is real).
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        searchRef.current?.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  function onSearch(e: FormEvent) {
    e.preventDefault();
    const term = q.trim().slice(0, 200);
    router.push(term ? `/discover?q=${encodeURIComponent(term)}` : "/discover");
  }

  return (
    <header className="glass sticky top-0 z-40 border-b border-outline-variant/60 shadow-header">
      <div className="mx-auto flex h-16 w-full max-w-[1440px] items-center justify-between gap-4 px-margin-mobile md:h-20 md:px-gutter">
        <Wordmark />

        {/* Desktop navigation: Motion-Primitives <AnimatedBackground> hover indicator */}
        <nav aria-label="Primary" className="hidden items-center lg:flex">
          <AnimatedBackground
            enableHover
            className="rounded-full bg-surface-container-high"
            transition={spring.stitch}
          >
            {NAV_ITEMS.map((item) => {
              const active = isActive(pathname, item.href);
              return (
                <Link
                  key={item.href}
                  data-id={item.href}
                  href={item.href}
                  aria-current={active ? "page" : undefined}
                  className={cn(
                    "flex items-center gap-1.5 rounded-full px-3.5 py-2 text-label-lg transition-colors duration-150",
                    active
                      ? "bg-primary-container text-ivory shadow-ambient-sm"
                      : "text-on-surface-variant hover:text-on-surface",
                  )}
                >
                  {item.label}
                  {item.preview && (
                    <Badge tone={active ? "gold" : "preview"} className="px-1.5 py-0 text-[0.6875rem] normal-case tracking-normal">
                      Preview
                    </Badge>
                  )}
                </Link>
              );
            })}
          </AnimatedBackground>
        </nav>

        <div className="flex items-center gap-2">
          <form
            role="search"
            onSubmit={onSearch}
            className="hidden items-center gap-2 rounded-full border border-outline-variant/80 bg-surface-container-lowest/80 px-3 py-1.5 shadow-ambient-sm focus-within:border-champagne focus-within:shadow-[0_0_0_4px_rgb(216_164_127/0.3)] xl:flex"
          >
            <Search size={16} className="text-outline" aria-hidden />
            <input
              ref={searchRef}
              value={q}
              onChange={(e) => setQ(e.target.value)}
              maxLength={200}
              aria-label="Search by interest, e.g. painting"
              placeholder="Search by interest…"
              className="w-44 bg-transparent text-body-md italic text-on-surface placeholder:text-muted-gray focus:outline-none"
            />
            <kbd className="rounded bg-surface-container-high px-1.5 py-0.5 font-mono text-[0.6875rem] text-on-surface-variant">
              ⌘K
            </kbd>
          </form>

          <Link
            href="/dashboard"
            aria-label={`Saved gifts (${saved})`}
            className="relative rounded-full p-2.5 text-on-surface-variant transition-colors hover:bg-surface-container-high hover:text-on-surface"
          >
            <Bookmark size={20} aria-hidden />
            {saved > 0 && (
              <span className="absolute right-1 top-1 grid h-4 min-w-4 place-items-center rounded-full bg-primary-container px-1 text-[0.6875rem] font-semibold text-ivory">
                {saved}
              </span>
            )}
          </Link>

          <button
            aria-label="Open menu"
            aria-expanded={open}
            aria-controls="mobile-nav"
            onClick={() => setOpen(true)}
            className="rounded-full p-2.5 text-on-surface hover:bg-surface-container-high lg:hidden"
          >
            <Menu size={22} aria-hidden />
          </button>
        </div>
      </div>

      <MobileNav open={open} onClose={() => setOpen(false)} />
    </header>
  );
}
