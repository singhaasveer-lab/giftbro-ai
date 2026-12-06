"use client";

import { AnimatePresence, motion, useReducedMotion } from "motion/react";
import { useCallback, useEffect, useId, useRef, useState, type ReactNode } from "react";
import { X } from "lucide-react";
import { cn } from "@/lib/utils";
import { useFinePointer } from "@/lib/use-fine-pointer";
import { hover, interaction, spring, springOptions, tap, transition, variants } from "@/lib/motion-tokens";
import { Magnetic } from "@/components/motion-primitives/magnetic";
import { Tilt } from "@/components/motion-primitives/tilt";

/* ------------------------------------------------------------------ */
/* MagneticButton: Motion-Primitives <Magnetic>. Pointer-only; skipped   */
/* for touch devices and reduced motion.                                 */
/* ------------------------------------------------------------------ */

export function MagneticButton({
  children,
  className,
}: {
  children: ReactNode;
  className?: string;
  strength?: number;
}) {
  const fine = useFinePointer();
  const reduce = useReducedMotion();
  const enabled = fine && !reduce;
  return (
    <motion.div className={cn("inline-block", className)} whileTap={tap.press}>
      {enabled ? (
        <Magnetic
          intensity={interaction.magnetic.factor}
          range={120}
          springOptions={springOptions.magnet}
        >
          {children}
        </Magnetic>
      ) : (
        children
      )}
    </motion.div>
  );
}

/* ------------------------------------------------------------------ */
/* AnimatedCard: hover lift + Motion-Primitives <Tilt>. Fine pointers    */
/* only; touch and reduced motion get a plain card.                      */
/* ------------------------------------------------------------------ */

export function AnimatedCard({
  children,
  className,
  tilt = interaction.tilt.card,
}: {
  children: ReactNode;
  className?: string;
  tilt?: number;
}) {
  const fine = useFinePointer();
  const reduce = useReducedMotion();
  const enabled = fine && !reduce;
  if (!enabled) return <div className={className}>{children}</div>;
  return (
    <motion.div className={className} whileHover={hover.lift} whileTap={{ scale: 0.99 }}>
      <Tilt rotationFactor={tilt} springOptions={springOptions.tilt} className="h-full">
        {children}
      </Tilt>
    </motion.div>
  );
}

/* ------------------------------------------------------------------ */
/* AnimatedModal: accessible dialog (Esc, focus move/restore, scroll   */
/* lock, backdrop click)                                               */
/* ------------------------------------------------------------------ */

export function AnimatedModal({
  open,
  onClose,
  title,
  children,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  children: ReactNode;
}) {
  const titleId = useId();
  const panelRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const previous = document.activeElement as HTMLElement | null;
    const prevOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    panelRef.current?.focus();

    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
      if (e.key === "Tab" && panelRef.current) {
        const f = panelRef.current.querySelectorAll<HTMLElement>(
          'button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])',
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
      }
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.body.style.overflow = prevOverflow;
      previous?.focus();
    };
  }, [open, onClose]);

  return (
    <AnimatePresence>
      {open && (
        <motion.div
          className="fixed inset-0 z-50 flex items-end justify-center p-0 sm:items-center sm:p-6"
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
            aria-labelledby={titleId}
            tabIndex={-1}
            className="relative max-h-[92dvh] w-full max-w-2xl overflow-y-auto rounded-t-3xl bg-surface-container-lowest p-6 shadow-lift outline-none sm:rounded-3xl"
            initial={{ opacity: 0, y: 32, scale: 0.98 }}
            animate={{ opacity: 1, y: 0, scale: 1, transition: spring.stitch }}
            exit={{ opacity: 0, y: 16, scale: 0.98, transition: transition.exit }}
          >
            <div className="mb-4 flex items-start justify-between gap-4">
              <h2 id={titleId} className="text-xl font-semibold text-on-surface">
                {title}
              </h2>
              <button
                onClick={onClose}
                aria-label="Close dialog"
                className="rounded-xl p-2 text-on-surface-variant transition hover:bg-lavender focus-visible:outline-2 focus-visible:outline-primary-container"
              >
                <X size={20} />
              </button>
            </div>
            {children}
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}

/* ------------------------------------------------------------------ */
/* AnimatedTabs: roving tabindex, arrow-key navigation                 */
/* ------------------------------------------------------------------ */

export type TabDef = { id: string; label: string; content: ReactNode };

export function AnimatedTabs({ tabs, className, label }: { tabs: TabDef[]; className?: string; label: string }) {
  const [active, setActive] = useState(tabs[0].id);
  const group = useId();
  const refs = useRef<Record<string, HTMLButtonElement | null>>({});

  const onKey = useCallback(
    (e: React.KeyboardEvent, i: number) => {
      let next = i;
      if (e.key === "ArrowRight") next = (i + 1) % tabs.length;
      else if (e.key === "ArrowLeft") next = (i - 1 + tabs.length) % tabs.length;
      else if (e.key === "Home") next = 0;
      else if (e.key === "End") next = tabs.length - 1;
      else return;
      e.preventDefault();
      setActive(tabs[next].id);
      refs.current[tabs[next].id]?.focus();
    },
    [tabs],
  );

  const current = tabs.find((t) => t.id === active) ?? tabs[0];

  return (
    <div className={className}>
      <div role="tablist" aria-label={label} className="flex gap-1 overflow-x-auto rounded-2xl bg-lavender p-1">
        {tabs.map((t, i) => (
          <button
            key={t.id}
            ref={(el) => {
              refs.current[t.id] = el;
            }}
            role="tab"
            id={`${group}-tab-${t.id}`}
            aria-selected={active === t.id}
            aria-controls={`${group}-panel-${t.id}`}
            tabIndex={active === t.id ? 0 : -1}
            onClick={() => setActive(t.id)}
            onKeyDown={(e) => onKey(e, i)}
            className={cn(
              "relative whitespace-nowrap rounded-xl px-4 py-2 text-sm font-medium transition-colors focus-visible:outline-2 focus-visible:outline-primary-container",
              active === t.id ? "text-primary-container" : "text-on-surface-variant hover:text-on-surface",
            )}
          >
            {active === t.id && (
              <motion.span
                layoutId={`${group}-pill`}
                className="absolute inset-0 rounded-xl bg-surface-container-lowest shadow-ambient"
                transition={spring.snappy}
              />
            )}
            <span className="relative">{t.label}</span>
          </button>
        ))}
      </div>
      <AnimatePresence mode="wait" initial={false}>
        <motion.div
          key={current.id}
          role="tabpanel"
          id={`${group}-panel-${current.id}`}
          aria-labelledby={`${group}-tab-${current.id}`}
          tabIndex={0}
          className="pt-5 outline-none"
          variants={variants.fadeUp}
          initial="hidden"
          animate="visible"
          exit="exit"
        >
          {current.content}
        </motion.div>
      </AnimatePresence>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* SmoothAccordion                                                     */
/* ------------------------------------------------------------------ */

export function SmoothAccordion({
  title,
  children,
  defaultOpen = false,
}: {
  title: string;
  children: ReactNode;
  defaultOpen?: boolean;
}) {
  const [open, setOpen] = useState(defaultOpen);
  const id = useId();
  return (
    <div className="rounded-2xl border border-outline-variant bg-surface-container-lowest">
      <h3>
        <button
          aria-expanded={open}
          aria-controls={id}
          onClick={() => setOpen((o) => !o)}
          className="flex w-full items-center justify-between px-4 py-3 text-left text-sm font-medium text-on-surface focus-visible:outline-2 focus-visible:outline-primary-container"
        >
          {title}
          <motion.span animate={{ rotate: open ? 180 : 0 }} transition={spring.snappy} aria-hidden>
            ▾
          </motion.span>
        </button>
      </h3>
      <AnimatePresence initial={false}>
        {open && (
          <motion.div
            id={id}
            role="region"
            initial={{ height: 0, opacity: 0 }}
            animate={{ height: "auto", opacity: 1, transition: transition.enter }}
            exit={{ height: 0, opacity: 0, transition: transition.exit }}
            className="overflow-hidden"
          >
            <div className="px-4 pb-4 text-sm text-on-surface-variant">{children}</div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

/* ------------------------------------------------------------------ */
/* AnimatedTooltip: hover and keyboard focus                           */
/* ------------------------------------------------------------------ */

export function AnimatedTooltip({ label, children }: { label: string; children: ReactNode }) {
  const [show, setShow] = useState(false);
  const id = useId();
  return (
    <span
      className="relative inline-flex"
      onMouseEnter={() => setShow(true)}
      onMouseLeave={() => setShow(false)}
      onFocus={() => setShow(true)}
      onBlur={() => setShow(false)}
      aria-describedby={show ? id : undefined}
    >
      {children}
      <AnimatePresence>
        {show && (
          <motion.span
            id={id}
            role="tooltip"
            initial={{ opacity: 0, y: 4 }}
            animate={{ opacity: 1, y: 0, transition: transition.enter }}
            exit={{ opacity: 0, transition: transition.exit }}
            className="pointer-events-none absolute bottom-full left-1/2 z-40 mb-2 -translate-x-1/2 whitespace-nowrap rounded-lg bg-inverse-surface px-2.5 py-1.5 text-xs text-on-primary"
          >
            {label}
          </motion.span>
        )}
      </AnimatePresence>
    </span>
  );
}
