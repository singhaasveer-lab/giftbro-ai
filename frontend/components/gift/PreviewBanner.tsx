import { Info } from "lucide-react";

/** Honest label for screens whose backend does not exist yet. */
export function PreviewBanner({ children }: { children: React.ReactNode }) {
  return (
    <p role="note" className="flex items-start gap-2 rounded-2xl border border-outline-variant bg-lavender px-4 py-3 text-sm text-on-surface">
      <Info size={18} className="mt-0.5 shrink-0 text-primary-container" aria-hidden />
      <span>{children}</span>
    </p>
  );
}
