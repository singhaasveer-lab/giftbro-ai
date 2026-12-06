"use client";

import { ImageOff } from "lucide-react";
import { useState } from "react";
import { cn } from "@/lib/utils";

/**
 * Retailer product image. ONLY for images returned by a retailer; always labelled with the source.
 * Brand artwork is a different thing (components/gb/Artwork) and must never be used here.
 * Missing or failed images fall back to an abstract tonal plane with an honest message.
 */
export function ProductMedia({
  src,
  alt,
  source,
  className,
}: {
  src: string | null | undefined;
  alt: string;
  /** Retailer name or "Sample data" for dev-mock listings. */
  source: string;
  className?: string;
}) {
  const [ok, setOk] = useState(true);
  const show = !!src && ok;
  return (
    <div className={cn("relative overflow-hidden bg-powder-wash", className)}>
      {show ? (
        // eslint-disable-next-line @next/next/no-img-element
        <img src={src!} alt={alt} loading="lazy" referrerPolicy="no-referrer" onError={() => setOk(false)} className="h-full w-full object-cover" />
      ) : (
        <div className="grid h-full w-full place-items-center bg-sage-wash text-ink/70">
          <span className="flex flex-col items-center gap-1 text-[0.8125rem]">
            <ImageOff size={24} aria-hidden />
            No image from {source}
          </span>
        </div>
      )}
      {show && <span className="meta absolute bottom-3 left-3 rounded-full bg-cream/90 px-2.5 py-1 text-ink">Image: {source}</span>}
    </div>
  );
}
