import { forwardRef, type InputHTMLAttributes, type TextareaHTMLAttributes } from "react";
import { cn } from "@/lib/utils";

/** Sage-wash pill field. Placeholder is charcoal at 70% (5:1 on the wash). Focus = global burgundy ring. */
export const gbField =
  "w-full rounded-full bg-sage-wash px-6 py-3.5 text-base text-ink placeholder:italic placeholder:text-ink/70 " +
  "transition-shadow duration-[140ms] ease-gb focus-visible:shadow-soft disabled:opacity-45";

export const GbInput = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(function GbInput(
  { className, ...props },
  ref,
) {
  return <input ref={ref} className={cn(gbField, className)} {...props} />;
});

export const GbTextarea = forwardRef<HTMLTextAreaElement, TextareaHTMLAttributes<HTMLTextAreaElement>>(
  function GbTextarea({ className, ...props }, ref) {
    return <textarea ref={ref} className={cn(gbField, "min-h-28 rounded-plane py-4", className)} {...props} />;
  },
);
