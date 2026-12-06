"use client";

import { motion, useReducedMotion } from "motion/react";
import { Heart, Gift, Palette, BookOpen, Gem, Cpu, Dumbbell, Utensils, Gamepad2, Home, Music, Camera, PenLine, Plane, Briefcase, PawPrint, Sparkles, Shirt } from "lucide-react";
import type { ComponentType } from "react";
import { AnimatedCard } from "@/components/motion/interactive";
import { AnimatedTooltip } from "@/components/motion/interactive";
import { cn, formatINR } from "@/lib/utils";
import { spring, ease } from "@/lib/motion-tokens";
import { toggleWish, useWishlist } from "@/lib/wishlist";
import type { Recommendation } from "@/lib/types";

const ICONS: Record<string, ComponentType<{ size?: number; className?: string }>> = {
  Art: Palette, Books: BookOpen, Jewelry: Gem, Technology: Cpu, Fitness: Dumbbell, Food: Utensils,
  Gaming: Gamepad2, Home: Home, Music: Music, Photography: Camera, Stationery: PenLine, Travel: Plane,
  Office: Briefcase, Pets: PawPrint, Beauty: Sparkles, Accessories: Shirt,
};

/** Category art tile. The catalogue has no product photos, so this is a deliberate
 *  placeholder (gradient + category icon) and never presented as a product image. */
export function GiftVisual({ category, layoutId, className }: { category: string; layoutId?: string; className?: string }) {
  const Icon = ICONS[category] ?? Gift;
  return (
    <motion.div
      layoutId={layoutId}
      className={cn("relative grid place-items-center overflow-hidden rounded-2xl bg-gradient-to-br from-lavender to-outline-variant", className)}
      initial={{ clipPath: "inset(0 100% 0 0 round 16px)" }}
      animate={{ clipPath: "inset(0 0% 0 0 round 16px)" }}
      transition={{ duration: 0.7, ease: ease.complex }}
    >
      <Icon size={36} className="text-primary-container/70" />
    </motion.div>
  );
}

export function ScoreRing({ value, size = 52 }: { value: number; size?: number }) {
  const reduce = useReducedMotion();
  const r = (size - 8) / 2;
  const c = 2 * Math.PI * r;
  const pct = Math.max(0, Math.min(100, value)) / 100;
  return (
    <div className="relative grid place-items-center" style={{ width: size, height: size }} role="img" aria-label={`Match score ${Math.round(value)} percent`}>
      <svg width={size} height={size} className="-rotate-90" aria-hidden>
        <circle cx={size / 2} cy={size / 2} r={r} fill="none" strokeWidth="4" className="stroke-outline-variant" />
        <motion.circle
          cx={size / 2}
          cy={size / 2}
          r={r}
          fill="none"
          strokeWidth="4"
          strokeLinecap="round"
          className="stroke-primary-container"
          strokeDasharray={c}
          initial={{ strokeDashoffset: reduce ? c * (1 - pct) : c }}
          animate={{ strokeDashoffset: c * (1 - pct) }}
          transition={{ duration: 0.9, ease: ease.complex, delay: 0.15 }}
        />
      </svg>
      <span className="absolute text-xs font-semibold text-on-surface">{Math.round(value)}</span>
    </div>
  );
}

export function WishlistHeart({ item }: { item: Recommendation }) {
  const saved = useWishlist().some((w) => w.name === item.name);
  return (
    <AnimatedTooltip label={saved ? "Remove from wishlist" : "Save to wishlist"}>
      <motion.button
        aria-pressed={saved}
        aria-label={saved ? `Remove ${item.name} from wishlist` : `Save ${item.name} to wishlist`}
        onClick={(e) => {
          e.stopPropagation();
          toggleWish({ name: item.name, category: item.category, price: item.price });
        }}
        whileTap={{ scale: 0.85 }}
        className="rounded-full p-2 hover:bg-lavender focus-visible:outline-2 focus-visible:outline-primary-container"
      >
        <motion.span
          key={String(saved)}
          initial={{ scale: saved ? 0.6 : 1 }}
          animate={{ scale: 1 }}
          transition={spring.press}
          className="block"
        >
          <Heart size={20} className={saved ? "fill-primary-container text-primary-container" : "text-on-surface-variant"} />
        </motion.span>
      </motion.button>
    </AnimatedTooltip>
  );
}

export function ProductCard({ item, onOpen }: { item: Recommendation; onOpen: (r: Recommendation) => void }) {
  return (
    <AnimatedCard className="h-full">
      <article className="flex h-full flex-col gap-3 rounded-card border border-outline-variant bg-surface-container-lowest p-4 shadow-ambient">
        <GiftVisual category={item.category} layoutId={`visual-${item.name}`} className="h-32" />
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <p className="text-xs font-medium uppercase tracking-wide text-on-surface-variant">{item.category}</p>
            <h3 className="mt-0.5 line-clamp-2 font-semibold text-on-surface">{item.name}</h3>
          </div>
          <ScoreRing value={item.match_score} />
        </div>
        <p className="line-clamp-2 text-sm text-on-surface-variant">{item.why}</p>
        <div className="mt-auto flex items-center justify-between pt-1">
          <span className="font-semibold text-on-surface">{formatINR(item.price)}</span>
          <div className="flex items-center gap-1">
            <WishlistHeart item={item} />
            <button
              onClick={() => onOpen(item)}
              className="rounded-xl bg-primary-container px-3.5 py-2 text-sm font-medium text-on-primary transition-colors hover:bg-primary focus-visible:outline-2 focus-visible:outline-offset-2"
            >
              Details
            </button>
          </div>
        </div>
        <p className="text-[11px] text-on-surface-variant">Example idea from the seed catalogue. Not a live listing; price and availability are not verified.</p>
      </article>
    </AnimatedCard>
  );
}
