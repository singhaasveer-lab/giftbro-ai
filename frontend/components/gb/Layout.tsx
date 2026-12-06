import type { ElementType, HTMLAttributes } from "react";
import { cn } from "@/lib/utils";

/**
 * Responsive layout primitives (DESIGN.md section 4):
 *  mobile 360-767: 16px gutter, tablet 768-1199: 32px, desktop 1200+: 72px, content capped at 1440px.
 * The layout grid is invisible; nothing here draws a line.
 */
export function GbContainer({
  as: Tag = "div",
  className,
  ...props
}: HTMLAttributes<HTMLElement> & { as?: ElementType }) {
  return <Tag className={cn("mx-auto w-full max-w-[1440px] px-4 md:px-8 xl:px-[72px]", className)} {...props} />;
}

/** Vertical rhythm: 48px mobile, 64px tablet, 96px desktop. */
export function GbSection({
  as: Tag = "section",
  className,
  ...props
}: HTMLAttributes<HTMLElement> & { as?: ElementType }) {
  return <Tag className={cn("py-12 md:py-16 xl:py-24", className)} {...props} />;
}

/** Small uppercase label above a headline. */
export function Eyebrow({ className, ...props }: HTMLAttributes<HTMLParagraphElement>) {
  return <p className={cn("label-caps text-burgundy", className)} {...props} />;
}
