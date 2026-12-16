"use client";

import { useState, type SelectHTMLAttributes } from "react";
import { GbInput } from "@/components/gb";
import { Field, Select } from "@/app/dashboard/ui";

const OTHER = "__other";

/** The shared select with a visible dropdown arrow (the base select hides the browser's own). */
export function ArrowSelect(props: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <div className="relative">
      <Select {...props} />
      <svg aria-hidden="true" viewBox="0 0 20 20" className="pointer-events-none absolute right-5 top-1/2 h-4 w-4 -translate-y-1/2 text-ink/70" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
        <path d="m5 8 5 5 5-5" />
      </svg>
    </div>
  );
}

/**
 * A dropdown of common choices with an "Other" entry that reveals a text box, so people can pick quickly or still write their own.
 * A value that is not in the list (for example one filled in from the calendar) shows as "Other" with the text in the box.
 */
export function ChoiceField({ label, hint, options, value, onChange, placeholder, testId, maxLength = 60 }: {
  label: string;
  hint?: string;
  options: readonly string[];
  value: string;
  onChange: (next: string) => void;
  placeholder?: string;
  testId?: string;
  maxLength?: number;
}) {
  const [typing, setTyping] = useState(false);
  const custom = typing || (value !== "" && !options.includes(value));
  return (
    <Field label={label} hint={hint}>
      {(id, d) => (
        <div className="grid gap-2">
          <ArrowSelect
            id={id}
            aria-describedby={d}
            value={custom ? OTHER : value}
            data-testid={testId}
            onChange={(e) => {
              const v = e.target.value;
              if (v === OTHER) {
                setTyping(true);
                if (options.includes(value)) onChange("");
              } else {
                setTyping(false);
                onChange(v);
              }
            }}
          >
            <option value=""></option>
            {options.map((o) => <option key={o} value={o}>{o}</option>)}
            <option value={OTHER}>Other (type your own)…</option>
          </ArrowSelect>
          {custom && (
            <GbInput
              aria-label={`${label}, type your own`}
              value={options.includes(value) ? "" : value}
              maxLength={maxLength}
              placeholder={placeholder}
              onChange={(e) => onChange(e.target.value)}
              data-testid={testId ? `${testId}-other` : undefined}
            />
          )}
        </div>
      )}
    </Field>
  );
}

export const OCCASIONS = ["Birthday", "Anniversary", "Wedding", "Diwali", "Raksha Bandhan", "Valentine's Day", "Housewarming", "Baby shower", "Graduation", "Farewell", "Thank you", "Just because"] as const;
export const RELATIONSHIPS = ["Partner", "Mother", "Father", "Sibling", "Child", "Grandparent", "Friend", "Colleague", "Boss", "Teacher", "Neighbour"] as const;
export const STYLES = ["Practical", "Sentimental", "Luxurious", "Unusual", "Handmade", "Funny", "Minimalist"] as const;
export const BUDGETS = ["500", "1000", "2000", "3000", "5000", "10000", "20000"] as const;
