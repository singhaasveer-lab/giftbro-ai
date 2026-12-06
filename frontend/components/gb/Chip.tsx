import { X } from "lucide-react";
import { forwardRef, type ButtonHTMLAttributes, type HTMLAttributes } from "react";
import { cn } from "@/lib/utils";

/** Selectable chip. Rest: sage-wash. Selected: powder (AI/selection). No outlines. */
export const GbChip = forwardRef<HTMLButtonElement, ButtonHTMLAttributes<HTMLButtonElement> & { selected?: boolean }>(
  function GbChip({ selected = false, className, type = "button", ...props }, ref) {
    return (
      <button
        ref={ref}
        type={type}
        aria-pressed={selected}
        className={cn(
          "min-h-9 max-w-full rounded-full px-4 py-1.5 text-[0.875rem] font-medium text-ink [overflow-wrap:anywhere]",
          "transition-[background-color,box-shadow,transform] duration-[140ms] ease-gb active:scale-[0.98]",
          "disabled:pointer-events-none disabled:opacity-45 motion-reduce:transition-none",
          selected ? "bg-powder shadow-soft" : "bg-sage-wash hover:bg-sage/35",
          className,
        )}
        {...props}
      />
    );
  },
);

/** Removable chip (burgundy) used for brief entries. Ruled-out items use `struck`. */
export function GbRemovableChip({
  text,
  onRemove,
  struck = false,
  disabled,
  className,
}: {
  text: string;
  onRemove: () => void;
  struck?: boolean;
  disabled?: boolean;
  className?: string;
}) {
  return (
    <span
      className={cn(
        "inline-flex min-h-9 max-w-full items-center gap-1 rounded-full py-1 pl-4 pr-1.5 text-[0.875rem] font-medium",
        struck ? "bg-burgundy-wash text-ink" : "bg-burgundy text-cream",
        className,
      )}
    >
      <span className={cn("min-w-0 [overflow-wrap:anywhere]", struck && "line-through decoration-burgundy/70 decoration-2")}>{text}</span>
      <button
        type="button"
        onClick={onRemove}
        disabled={disabled}
        aria-label={`Remove ${text}`}
        className={cn(
          "grid h-7 w-7 shrink-0 place-items-center rounded-full transition-colors duration-[140ms] disabled:opacity-45",
          struck ? "hover:bg-burgundy/15" : "hover:bg-cream/20",
        )}
      >
        <X size={13} aria-hidden />
      </button>
    </span>
  );
}

/** Static tag. Technical tags may use `meta` (IBM Plex Mono). */
export function GbTag({
  tone = "sage",
  meta = false,
  className,
  ...props
}: HTMLAttributes<HTMLSpanElement> & { tone?: "sage" | "powder" | "burgundy" | "wash"; meta?: boolean }) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full px-3 py-1",
        meta ? "meta" : "label-caps text-[0.6875rem]",
        tone === "sage" && "bg-sage-wash text-ink",
        tone === "powder" && "bg-powder text-ink",
        tone === "burgundy" && "bg-burgundy text-cream",
        tone === "wash" && "bg-burgundy-wash text-ink",
        className,
      )}
      {...props}
    />
  );
}
