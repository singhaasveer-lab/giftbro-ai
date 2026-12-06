import Link from "next/link";
import { forwardRef, type ButtonHTMLAttributes, type ComponentProps } from "react";
import { cn } from "@/lib/utils";

/**
 * GiftBro 2.0 buttons (DESIGN.md sections 5 to 6). Fully pill. No borders or outlines:
 * hover = lift + shadow, pressed = scale .98, focus-visible = the global burgundy ring.
 *  primary    burgundy fill, cream text (main action)
 *  secondary  sage-wash fill, burgundy text
 *  ai         powder fill, charcoal text (actions that involve GiftBro's AI)
 *  quiet      transparent, burgundy text, sage-wash on hover
 */
export type GbButtonVariant = "primary" | "secondary" | "ai" | "quiet";
export type GbButtonSize = "sm" | "md" | "lg";

export function gbButton({
  variant = "primary",
  size = "md",
  className,
}: { variant?: GbButtonVariant; size?: GbButtonSize; className?: string } = {}) {
  return cn(
    "inline-flex min-h-11 items-center justify-center gap-2 rounded-full font-bold whitespace-nowrap select-none",
    "transition-[transform,box-shadow,background-color,color] duration-[140ms] ease-gb",
    "hover:-translate-y-px active:translate-y-0 active:scale-[0.98]",
    "aria-disabled:pointer-events-none aria-disabled:opacity-45 disabled:pointer-events-none disabled:opacity-45",
    "motion-reduce:transition-none motion-reduce:hover:translate-y-0 motion-reduce:active:scale-100",
    size === "sm" && "px-4 py-2 text-[0.8125rem]",
    size === "md" && "px-6 py-3 text-[0.9375rem]",
    size === "lg" && "px-8 py-4 text-base",
    variant === "primary" && "bg-burgundy text-cream shadow-soft hover:shadow-rise",
    variant === "secondary" && "bg-sage-wash text-burgundy hover:bg-sage/35",
    variant === "ai" && "bg-powder text-ink shadow-soft hover:shadow-rise",
    variant === "quiet" && "bg-transparent text-burgundy hover:bg-sage-wash",
    className,
  );
}

type Common = { variant?: GbButtonVariant; size?: GbButtonSize };

export const GbButton = forwardRef<HTMLButtonElement, ButtonHTMLAttributes<HTMLButtonElement> & Common>(
  function GbButton({ variant, size, className, type = "button", ...props }, ref) {
    return <button ref={ref} type={type} className={gbButton({ variant, size, className })} {...props} />;
  },
);

export function GbButtonLink({ variant, size, className, ...props }: ComponentProps<typeof Link> & Common) {
  return <Link className={gbButton({ variant, size, className })} {...props} />;
}

/** External retailer link: always opens safely and is marked sponsored/nofollow. */
export function GbExternalLink({
  variant,
  size,
  className,
  ...props
}: ComponentProps<"a"> & Common) {
  return (
    <a
      target="_blank"
      rel="noopener noreferrer nofollow sponsored"
      className={gbButton({ variant, size, className })}
      {...props}
    />
  );
}
