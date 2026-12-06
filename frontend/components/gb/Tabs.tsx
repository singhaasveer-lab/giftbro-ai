"use client";

import { useRef, type KeyboardEvent } from "react";
import { cn } from "@/lib/utils";

/**
 * An accessible tab list (the WAI-ARIA tabs pattern): one tab stop, Left/Right/Home/End move and select, and each tab names the panel it
 * controls. The caller renders the panel with `tabPanelProps`.
 */
export function GbTabs<T extends string>({ label, tabs, value, onChange, idPrefix, className }: {
  label: string;
  tabs: readonly (readonly [T, string])[];
  value: T;
  onChange: (id: T) => void;
  idPrefix: string;
  className?: string;
}) {
  const list = useRef<HTMLDivElement>(null);
  const onKey = (e: KeyboardEvent) => {
    const at = tabs.findIndex(([id]) => id === value);
    const next = e.key === "ArrowRight" ? (at + 1) % tabs.length : e.key === "ArrowLeft" ? (at - 1 + tabs.length) % tabs.length : e.key === "Home" ? 0 : e.key === "End" ? tabs.length - 1 : -1;
    if (next < 0) return;
    e.preventDefault();
    onChange(tabs[next][0]);
    list.current?.querySelectorAll<HTMLButtonElement>('[role="tab"]')[next]?.focus();
  };
  return (
    <div ref={list} role="tablist" aria-label={label} onKeyDown={onKey} className={cn("flex flex-wrap gap-2", className)}>
      {tabs.map(([id, text]) => (
        <button
          key={id}
          type="button"
          role="tab"
          id={`${idPrefix}-tab-${id}`}
          aria-selected={value === id}
          aria-controls={`${idPrefix}-panel`}
          tabIndex={value === id ? 0 : -1}
          data-testid={`${idPrefix}-tab-${id}`}
          onClick={() => onChange(id)}
          className={cn("min-h-11 rounded-full px-5 py-2 text-[0.9375rem] font-bold transition-colors", value === id ? "bg-burgundy text-cream underline underline-offset-4" : "bg-sage-wash text-burgundy hover:bg-sage/35")}
        >
          {text}
        </button>
      ))}
    </div>
  );
}

export const tabPanelProps = (idPrefix: string, value: string) => ({ role: "tabpanel", id: `${idPrefix}-panel`, "aria-labelledby": `${idPrefix}-tab-${value}`, tabIndex: 0 });
