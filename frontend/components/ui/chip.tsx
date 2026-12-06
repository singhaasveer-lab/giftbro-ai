import { forwardRef, type ButtonHTMLAttributes } from "react";
import { cn } from "@/lib/utils";

/** Pill chip. Idle: Pale Lavender + muted gray text. Active: Deep Plum + ivory text + champagne hairline. */
export const Chip = forwardRef<
  HTMLButtonElement,
  ButtonHTMLAttributes<HTMLButtonElement> & { active?: boolean }
>(function Chip({ active = false, className, type = "button", ...props }, ref) {
  return (
    <button
      ref={ref}
      type={type}
      aria-pressed={active}
      className={cn(
        "rounded-full border px-3.5 py-1.5 text-label-lg transition-colors duration-150",
        active
          ? "border-champagne bg-primary-container text-ivory"
          : "border-transparent bg-lavender text-muted-gray hover:border-champagne/40 hover:text-primary-container",
        className,
      )}
      {...props}
    />
  );
});
