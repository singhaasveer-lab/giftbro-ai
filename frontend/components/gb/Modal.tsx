"use client";

import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { X } from "lucide-react";
import { useEffect, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { cn } from "@/lib/utils";
import { gbTransition } from "@/lib/motion-tokens";

const FOCUSABLE = 'a[href],button:not([disabled]),input:not([disabled]),textarea:not([disabled]),select:not([disabled]),[tabindex]:not([tabindex="-1"])';

/**
 * Accessible modal. role=dialog + aria-modal, Escape and backdrop close, Tab is trapped inside,
 * focus returns to the trigger, page scroll is locked. Opacity-only motion under reduced motion.
 */
export function GbModal({
  open,
  onClose,
  label,
  children,
  className,
  placement = "center",
}: {
  open: boolean;
  onClose: () => void;
  label: string;
  children: ReactNode;
  className?: string;
  /** `sheet` slides up from the bottom (mobile bottom-sheet pattern). */
  placement?: "center" | "sheet";
}) {
  const reduce = useReducedMotion();
  const panel = useRef<HTMLDivElement>(null);
  const opener = useRef<Element | null>(null);

  useEffect(() => {
    if (!open) return;
    opener.current = document.activeElement;
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const hidden: Element[] = [];
    const raf = requestAnimationFrame(() => {
      // Everything behind the dialog is inert: it cannot be clicked, tabbed to or read by a screen reader's browse mode.
      const host = panel.current?.parentElement;
      if (host) {
        for (const el of document.body.children) {
          if (el !== host && !el.hasAttribute("inert") && el.tagName !== "SCRIPT" && el.tagName !== "NEXT-ROUTE-ANNOUNCER") {
            el.setAttribute("inert", "");
            hidden.push(el);
          }
        }
      }
      (panel.current?.querySelector<HTMLElement>(FOCUSABLE) ?? panel.current)?.focus();
    });
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.stopPropagation();
        onClose();
      } else if (e.key === "Tab" && panel.current) {
        const items = [...panel.current.querySelectorAll<HTMLElement>(FOCUSABLE)];
        if (!items.length) return e.preventDefault();
        const first = items[0];
        const last = items[items.length - 1];
        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    };
    document.addEventListener("keydown", onKey);
    return () => {
      cancelAnimationFrame(raf);
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = prev;
      for (const el of hidden) el.removeAttribute("inert");
      const back = opener.current as HTMLElement | null;
      if (back && back !== document.body && back.isConnected) back.focus();
      else {
        // The control that opened the dialog has gone: land on the page's heading rather than losing the keyboard's place.
        const heading = document.querySelector<HTMLElement>("main h2[tabindex], main h1");
        if (heading) {
          if (!heading.hasAttribute("tabindex")) heading.setAttribute("tabindex", "-1");
          heading.focus();
        }
      }
    };
  }, [open, onClose]);

  if (typeof document === "undefined") return null;
  const slide = placement === "sheet" && !reduce ? { y: 48 } : reduce ? {} : { y: 16, scale: 0.98 };
  return createPortal(
    <AnimatePresence>
      {open && (
        <motion.div
          className={cn("fixed inset-0 z-[80] flex justify-center p-4", placement === "sheet" ? "items-end" : "items-center")}
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          exit={{ opacity: 0 }}
          transition={gbTransition.standard}
        >
          <div className="absolute inset-0 bg-ink/45 backdrop-blur-sm" onClick={onClose} aria-hidden />
          <motion.div
            ref={panel}
            role="dialog"
            aria-modal="true"
            aria-label={label}
            tabIndex={-1}
            initial={{ opacity: 0, ...slide }}
            animate={{ opacity: 1, y: 0, scale: 1 }}
            exit={{ opacity: 0, ...slide }}
            transition={gbTransition.standard}
            className={cn(
              "relative max-h-[88dvh] w-full max-w-xl overflow-y-auto rounded-slab bg-cream p-7 text-ink shadow-monolith",
              placement === "sheet" && "max-w-2xl rounded-b-none sm:rounded-b-[2.125rem]",
              className,
            )}
          >
            <button
              type="button"
              onClick={onClose}
              aria-label="Close"
              className="absolute right-4 top-4 grid h-10 w-10 place-items-center rounded-full bg-sage-wash text-ink transition-colors duration-[140ms] hover:bg-sage/35"
            >
              <X size={18} aria-hidden />
            </button>
            {children}
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>,
    document.body,
  );
}
