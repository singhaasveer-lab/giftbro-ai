import Link from "next/link";
import { forwardRef, type ButtonHTMLAttributes, type ComponentProps } from "react";
import { cn } from "@/lib/utils";

/**
 * Stitch button rules (DESIGN.md):
 *  - primary:   Deep Plum fill, ivory text, full pill, subtle lift on hover
 *  - secondary: translucent champagne surface, 1px champagne border, plum text, soft gold glow on focus
 *  - ghost:     plum text, lavender pill on hover
 */
export type ButtonVariant = "primary" | "secondary" | "ghost";
export type ButtonSize = "sm" | "md" | "lg";

export function buttonStyles({
  variant = "primary",
  size = "md",
  className,
}: { variant?: ButtonVariant; size?: ButtonSize; className?: string } = {}) {
  return cn(
    "inline-flex items-center justify-center gap-2 rounded-full font-semibold whitespace-nowrap",
    "transition-[transform,box-shadow,background-color,color] duration-150 ease-out",
    "hover:-translate-y-px active:translate-y-0 active:scale-[0.98]",
    "disabled:pointer-events-none disabled:opacity-50 motion-reduce:transition-none motion-reduce:hover:translate-y-0",
    size === "sm" && "px-4 py-2 text-label-md",
    size === "md" && "px-5 py-2.5 text-label-lg",
    size === "lg" && "px-7 py-3.5 text-title-md",
    variant === "primary" &&
      "bg-primary-container text-ivory shadow-ambient-sm hover:bg-primary hover:shadow-ambient",
    variant === "secondary" &&
      "border border-champagne bg-champagne/15 text-primary-container hover:bg-champagne/25 focus-visible:shadow-gold",
    variant === "ghost" && "border border-transparent text-primary-container hover:bg-lavender",
    className,
  );
}

type Common = { variant?: ButtonVariant; size?: ButtonSize };

export const Button = forwardRef<HTMLButtonElement, ButtonHTMLAttributes<HTMLButtonElement> & Common>(
  function Button({ variant, size, className, type = "button", ...props }, ref) {
    return <button ref={ref} type={type} className={buttonStyles({ variant, size, className })} {...props} />;
  },
);

export function ButtonLink({
  variant,
  size,
  className,
  ...props
}: ComponentProps<typeof Link> & Common) {
  return <Link className={buttonStyles({ variant, size, className })} {...props} />;
}
