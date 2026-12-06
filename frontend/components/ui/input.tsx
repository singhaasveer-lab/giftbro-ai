import { forwardRef, type InputHTMLAttributes, type SelectHTMLAttributes } from "react";
import { cn } from "@/lib/utils";

/** Capsule field on an ivory canvas; focus adds a Warm Rose aura and a champagne border. */
export const fieldStyles =
  "w-full rounded-full border border-lavender-edge bg-surface-container-lowest px-5 py-2.5 text-body-lg text-on-surface " +
  "placeholder:text-muted-gray placeholder:italic transition-[box-shadow,border-color] duration-150 " +
  "focus-visible:border-champagne focus-visible:shadow-[0_0_0_4px_rgb(216_164_127/0.3)] focus-visible:outline-none";

export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(
  function Input({ className, ...props }, ref) {
    return <input ref={ref} className={cn(fieldStyles, className)} {...props} />;
  },
);

export const Select = forwardRef<HTMLSelectElement, SelectHTMLAttributes<HTMLSelectElement>>(
  function Select({ className, ...props }, ref) {
    return <select ref={ref} className={cn(fieldStyles, "pr-10", className)} {...props} />;
  },
);
