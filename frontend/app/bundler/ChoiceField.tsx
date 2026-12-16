"use client";

import { useState } from "react";
import { GbInput } from "@/components/gb";
import { Field, Select } from "@/app/dashboard/ui";

const OTHER = "__other";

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
          <Select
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
            <option value="">Not sure / skip</option>
            {options.map((o) => <option key={o} value={o}>{o}</option>)}
            <option value={OTHER}>Other (type your own)…</option>
          </Select>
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
