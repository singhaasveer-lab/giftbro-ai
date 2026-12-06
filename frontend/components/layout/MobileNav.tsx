"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { AnimatePresence, motion } from "motion/react";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { Bookmark, Search, X } from "lucide-react";
import { Badge } from "@/components/ui";
import { NAV_ITEMS, isActive } from "./nav";
import { cn } from "@/lib/utils";
import { spring, transition, variants } from "@/lib/motion-tokens";
import { useWishlist } from "@/lib/wishlist";

/**
 * Mobile navigation drawer (the Stitch export has none below 1280px).
 * Dialog semantics, focus moves in and is restored, Tab is trapped, Esc and backdrop close,
 * body scroll is locked, and links close the drawer.
 */
export function MobileNav({ open, onClose }: { open: boolean; onClose: () => void }) {
  const pathname = usePathname();
  const router = useRouter();
  const panelRef = useRef<HTMLDivElement>(null);
  const [q, setQ] = useState("");
  const saved = useWishlist().length;

  useEffect(() => {
    if (!open) return;
    const previous = document.activeElement as HTMLElement | null;
    const overflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    panelRef.current?.focus();

    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
      if (e.key !== "Tab" || !panelRef.current) return;
      const f = panelRef.current.querySelectorAll<HTMLElement>(
        'a[href], button, input, [tabindex]:not([tabindex="-1"])',
      );
      if (!f.length) return;
      const first = f[0];
      const last = f[f.length - 1];
      if (e.shiftKey && document.activeElement === first) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && document.activeElement === last) {
        e.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = overflow;
      previous?.focus();
    };
  }, [open, onClose]);

  function onSearch(e: FormEvent) {
    e.preventDefault();
    const term = q.trim().slice(0, 200);
    onClose();
    router.push(term ? `/discover?q=${encodeURIComponent(term)}` : "/discover");
  }

  return (
    <AnimatePresence>
      {open && (
        <motion.div
          id="mobile-nav"
          className="fixed inset-0 z-50 lg:hidden"
          variants={variants.fade}
          initial="hidden"
          animate="visible"
          exit="exit"
        >
          <div className="absolute inset-0 bg-primary-container/50 backdrop-blur-sm" onClick={onClose} aria-hidden />
          <motion.div
            ref={panelRef}
            role="dialog"
            aria-modal="true"
            aria-label="Menu"
            tabIndex={-1}
            className="absolute right-0 top-0 flex h-full w-[min(22rem,88vw)] flex-col gap-6 overflow-y-auto bg-surface p-margin-mobile shadow-lift outline-none"
            initial={{ x: "100%" }}
            animate={{ x: 0, transition: spring.stitch }}
            exit={{ x: "100%", transition: transition.exit }}
          >
            <div className="flex items-center justify-between">
              <span className="font-display text-headline-sm text-primary-container">Menu</span>
              <button
                onClick={onClose}
                aria-label="Close menu"
                className="rounded-full p-2.5 text-on-surface-variant hover:bg-surface-container-high"
              >
                <X size={22} aria-hidden />
              </button>
            </div>

            <form
              role="search"
              onSubmit={onSearch}
              className="flex items-center gap-2 rounded-full border border-lavender-edge bg-surface-container-lowest px-4 py-2.5 focus-within:border-champagne focus-within:shadow-[0_0_0_4px_rgb(216_164_127/0.3)]"
            >
              <Search size={18} className="text-outline" aria-hidden />
              <input
                value={q}
                onChange={(e) => setQ(e.target.value)}
                maxLength={200}
                aria-label="Search by interest"
                placeholder="Search by interest…"
                className="min-w-0 flex-1 bg-transparent text-body-lg italic placeholder:text-muted-gray focus:outline-none"
              />
            </form>

            <nav aria-label="Mobile" className="flex flex-col gap-1">
              {NAV_ITEMS.map((item) => {
                const active = isActive(pathname, item.href);
                return (
                  <Link
                    key={item.href}
                    href={item.href}
                    onClick={onClose}
                    aria-current={active ? "page" : undefined}
                    className={cn(
                      "flex min-h-12 items-center justify-between rounded-full px-5 text-title-md transition-colors",
                      active
                        ? "bg-primary-container text-ivory"
                        : "text-on-surface hover:bg-surface-container-high",
                    )}
                  >
                    {item.label}
                    {item.preview && <Badge tone={active ? "gold" : "preview"}>Preview</Badge>}
                  </Link>
                );
              })}
            </nav>

            <Link
              href="/dashboard"
              onClick={onClose}
              className="mt-auto flex min-h-12 items-center gap-3 rounded-full border border-outline-variant px-5 text-label-lg text-on-surface-variant hover:bg-surface-container-high"
            >
              <Bookmark size={18} aria-hidden /> Saved gifts
              <span className="ml-auto rounded-full bg-lavender px-2 py-0.5 text-label-md">{saved}</span>
            </Link>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
