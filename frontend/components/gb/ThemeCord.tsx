"use client";

import { Check, ChevronDown, Monitor, Moon, Sun } from "lucide-react";
import { useEffect, useId, useRef, useState, type KeyboardEvent, type PointerEvent } from "react";
import { setPreference, useTheme } from "@/lib/theme";
import type { ThemePreference } from "@/lib/theme-boot";
import { cn } from "@/lib/utils";

const OPTIONS: { value: ThemePreference; label: string; Icon: typeof Sun }[] = [
  { value: "dark", label: "Dark Mode", Icon: Moon },
  { value: "light", label: "Light Mode", Icon: Sun },
  { value: "system", label: "System (Auto)", Icon: Monitor },
];
const MAX_DRAG = 12;

/** A tiny Edison bulb: brass screw cap above a pear of glass with a looped filament. Lit or unlit follows `data-theme` in CSS. */
function Bulb() {
  const id = useId().replace(/:/g, "");
  return (
    <svg className="gb-bulb" width="18" height="29" viewBox="0 0 18 29" aria-hidden focusable="false" data-testid="theme-bulb">
      <defs>
        <linearGradient id={`${id}-brass`} x1="0" x2="1">
          <stop offset="0" stopColor="#6f5016" />
          <stop offset="0.38" stopColor="#f3dc95" />
          <stop offset="0.62" stopColor="#c59b3f" />
          <stop offset="1" stopColor="#624612" />
        </linearGradient>
        <radialGradient id={`${id}-glow`} cx="0.5" cy="0.58" r="0.62">
          <stop offset="0" stopColor="#fff6cf" />
          <stop offset="0.45" stopColor="#ffd470" stopOpacity="0.95" />
          <stop offset="1" stopColor="#e99a2c" stopOpacity="0.55" />
        </radialGradient>
      </defs>
      {/* eyelet and cap */}
      <circle cx="9" cy="1.6" r="1.4" fill={`url(#${id}-brass)`} />
      <rect x="6.6" y="2.6" width="4.8" height="2" rx="0.9" fill={`url(#${id}-brass)`} />
      <rect x="5.1" y="4.4" width="7.8" height="6.2" rx="1.1" fill={`url(#${id}-brass)`} />
      <path d="M5.2 6.2h7.6M5.2 8h7.6M5.2 9.7h7.6" stroke="#5d4110" strokeWidth="0.55" opacity="0.75" fill="none" />
      {/* glass */}
      <path className="gb-bulb-glass" d="M6 10.4h6c0 2.2 4.3 4.6 4.3 9.4A7.3 7.6 0 0 1 9 27.8a7.3 7.6 0 0 1-7.3-8C1.7 15 6 12.6 6 10.4Z" />
      <path className="gb-bulb-lit" fill={`url(#${id}-glow)`} d="M6 10.4h6c0 2.2 4.3 4.6 4.3 9.4A7.3 7.6 0 0 1 9 27.8a7.3 7.6 0 0 1-7.3-8C1.7 15 6 12.6 6 10.4Z" />
      {/* support wires and filament */}
      <path d="M7.4 11v5.4M10.6 11v5.4" stroke="#8a7a58" strokeWidth="0.5" fill="none" />
      <path className="gb-bulb-filament" d="M7.4 16.4c-2.2 1.6-1.6 5.2 0 5.2s.4-3.8 1.6-3.8.2 3.8 1.6 3.8 2.2-3.6 0-5.2" fill="none" strokeWidth="0.85" strokeLinecap="round" />
      {/* a fine reflection on the glass */}
      <path d="M4.4 17.2c-1 1.8-.9 4.2.3 5.8" stroke="#fff" strokeWidth="0.8" strokeLinecap="round" opacity="0.65" fill="none" />
    </svg>
  );
}

/**
 * The pull-cord light switch. A fine brass bead chain hangs from the top of the header with a tiny bulb at its end. Pressing it (click, tap,
 * Enter, Space, or a short downward drag) tugs the chain and switches between Light and Dark; from "System" it switches to the opposite of
 * what is showing. The small control beside it opens the three-way menu. The two work independently.
 */
export function ThemeCord({ className }: { className?: string }) {
  const { preference, resolved } = useTheme();
  const [open, setOpen] = useState(false);
  const [announcement, setAnnouncement] = useState("");
  const root = useRef<HTMLDivElement>(null);
  const cord = useRef<HTMLSpanElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const dragFrom = useRef<number | null>(null);
  const menuId = useId();
  const current = OPTIONS.find((o) => o.value === preference);
  const TriggerIcon = current?.Icon ?? Monitor;

  function choose(next: ThemePreference) {
    setPreference(next);
    const shown = document.documentElement.dataset.theme === "dark" ? "dark" : "light";
    setAnnouncement(next === "system" ? `Theme follows your device. ${shown === "dark" ? "Dark" : "Light"} mode on.` : `${next === "dark" ? "Dark" : "Light"} mode on.`);
  }
  function tug() {
    const el = cord.current;
    if (!el || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    el.getAnimations().forEach((a) => a.cancel());
    el.animate(
      [
        { transform: "translateY(0) rotate(0deg)" },
        { transform: "translateY(8px) rotate(0.6deg)", offset: 0.28 },
        { transform: "translateY(-2px) rotate(-2.2deg)", offset: 0.55 },
        { transform: "translateY(1px) rotate(1.1deg)", offset: 0.76 },
        { transform: "translateY(0) rotate(0deg)" },
      ],
      { duration: 620, easing: "cubic-bezier(0.3, 0.7, 0.3, 1)" },
    );
  }
  function pull() {
    // read what is showing now, not a possibly stale render
    const showing = document.documentElement.dataset.theme === "dark" ? "dark" : "light";
    setOpen(false); // the cord and the menu work independently: pulling puts the menu away
    tug();
    choose(showing === "dark" ? "light" : "dark");
  }

  // Dragging is an extra: the chain follows the pointer a little. The click that ends the gesture does the switching, once.
  const dragStart = (e: PointerEvent<HTMLButtonElement>) => {
    dragFrom.current = e.clientY;
    e.currentTarget.setPointerCapture(e.pointerId);
  };
  const dragMove = (e: PointerEvent) => {
    if (dragFrom.current === null || !cord.current) return;
    const dy = Math.min(Math.max(e.clientY - dragFrom.current, 0), MAX_DRAG);
    cord.current.style.transform = dy ? `translateY(${dy}px)` : "";
  };
  const dragEnd = () => {
    dragFrom.current = null;
    if (cord.current) cord.current.style.transform = "";
  };

  // The menu: focus the current choice on opening; close on Escape, outside press, or leaving it.
  useEffect(() => {
    if (!open) return;
    (menu.current?.querySelector<HTMLElement>('[aria-checked="true"]') ?? menu.current?.querySelector<HTMLElement>('[role="menuitemradio"]'))?.focus();
    const outside = (e: Event) => {
      if (!root.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", outside);
    document.addEventListener("focusin", outside);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("focusin", outside);
    };
  }, [open]);
  const close = () => {
    setOpen(false);
    trigger.current?.focus();
  };
  const menuKeys = (e: KeyboardEvent) => {
    const items = [...(menu.current?.querySelectorAll<HTMLElement>('[role="menuitemradio"]') ?? [])];
    const at = items.indexOf(document.activeElement as HTMLElement);
    const to = e.key === "ArrowDown" ? (at + 1) % items.length : e.key === "ArrowUp" ? (at - 1 + items.length) % items.length : e.key === "Home" ? 0 : e.key === "End" ? items.length - 1 : -1;
    if (to >= 0) {
      e.preventDefault();
      items[to].focus();
    } else if (e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      close();
    } else if (e.key === "Tab") close(); // focus returns to the menu button, then Tab moves on from there
  };

  return (
    <div ref={root} className={cn("gb-cord relative flex h-16 items-start gap-0.5 md:h-20", className)} data-testid="theme-control">
      <div className="relative self-center">
        <button
          ref={trigger}
          type="button"
          aria-haspopup="menu"
          aria-expanded={open}
          aria-controls={open ? menuId : undefined}
          aria-label={current ? `Theme: ${current.label}` : "Theme"}
          title={current ? `Theme: ${current.label}` : "Theme"}
          onClick={() => setOpen((o) => !o)}
          onKeyDown={(e) => {
            if (e.key === "ArrowDown") {
              e.preventDefault();
              setOpen(true);
            }
          }}
          data-testid="theme-menu-button"
          className="flex h-9 min-w-9 items-center justify-center gap-0.5 rounded-full px-1.5 text-ink transition-colors duration-[140ms] hover:bg-sage-wash"
        >
          <TriggerIcon size={15} aria-hidden />
          <ChevronDown size={12} aria-hidden />
        </button>
        {open && (
          <div ref={menu} id={menuId} role="menu" aria-label="Theme" onKeyDown={menuKeys} data-testid="theme-menu" className="gb-theme-menu absolute right-0 top-[calc(100%+0.5rem)] z-50 w-52 max-w-[calc(100vw-2rem)] rounded-[1.1rem] p-1.5">
            {OPTIONS.map(({ value, label, Icon }) => (
              <button
                key={value}
                type="button"
                role="menuitemradio"
                aria-checked={preference === value}
                tabIndex={-1}
                onClick={() => {
                  choose(value);
                  close();
                }}
                data-testid={`theme-option-${value}`}
                className={cn("flex min-h-11 w-full items-center gap-3 rounded-[0.8rem] px-3 text-left text-[0.9375rem] font-semibold text-ink hover:bg-sage-wash focus-visible:bg-sage-wash", preference === value && "bg-powder-wash text-burgundy")}
              >
                <Icon size={16} aria-hidden />
                <span className="flex-1">{label}</span>
                {preference === value && <Check size={15} aria-hidden />}
              </button>
            ))}
          </div>
        )}
      </div>
      <button
        type="button"
        aria-label="Dark mode pull cord"
        aria-pressed={resolved === null ? undefined : resolved === "dark"}
        title="Pull to switch between light and dark"
        onClick={pull}
        onPointerDown={dragStart}
        onPointerMove={dragMove}
        onPointerUp={dragEnd}
        onPointerCancel={dragEnd}
        data-testid="theme-cord"
        className="gb-cord-button relative flex h-full w-11 touch-none justify-center rounded-b-full"
      >
        <span ref={cord} className="gb-cord-hanging flex h-full flex-col items-center pb-1 md:pb-2" data-testid="theme-chain">
          <span className="gb-cord-chain w-[5px] flex-1" aria-hidden />
          <Bulb />
        </span>
      </button>
      <span role="status" aria-live="polite" className="sr-only" data-testid="theme-status">
        {announcement}
      </span>
    </div>
  );
}
