"use client";

import { AnimatePresence, motion } from "motion/react";
import { useState } from "react";
import { ChevronLeft, ChevronRight, Trash2 } from "lucide-react";
import { PreviewBanner } from "@/components/gift/PreviewBanner";
import { AnimatedCounter, FadeIn, StaggerContainer, StaggerItem } from "@/components/motion/primitives";
import { AnimatedModal, AnimatedTabs, type TabDef } from "@/components/motion/interactive";
import { formatINR } from "@/lib/utils";
import { toggleWish, useWishlist } from "@/lib/wishlist";
import { transition } from "@/lib/motion-tokens";

const SAMPLE_RECIPIENTS = [
  { name: "Sample: Partner", traits: "Creative · Sentimental" },
  { name: "Sample: Parent", traits: "Practical · Classic" },
];
const SAMPLE_ACTIVITY = ["Sample: searched for a birthday gift", "Sample: saved an idea to the wishlist", "Sample: created a recipient profile"];
const MONTHS = ["January","February","March","April","May","June","July","August","September","October","November","December"];

function Calendar() {
  const [i, setI] = useState(new Date().getMonth());
  const [dir, setDir] = useState(1);
  const go = (d: number) => { setDir(d); setI((m) => (m + d + 12) % 12); };
  return (
    <div className="rounded-2xl border border-outline-variant bg-surface-container-lowest p-5 shadow-ambient">
      <div className="flex items-center justify-between">
        <button aria-label="Previous month" onClick={() => go(-1)} className="rounded-xl p-2 hover:bg-lavender"><ChevronLeft size={18} /></button>
        <div className="relative h-7 w-40 overflow-hidden text-center font-semibold" aria-live="polite">
          <AnimatePresence mode="popLayout" custom={dir} initial={false}>
            <motion.span
              key={i}
              custom={dir}
              initial={{ opacity: 0, x: dir * 24 }}
              animate={{ opacity: 1, x: 0, transition: transition.enter }}
              exit={{ opacity: 0, x: dir * -24, transition: transition.exit }}
              className="absolute inset-0"
            >
              {MONTHS[i]}
            </motion.span>
          </AnimatePresence>
        </div>
        <button aria-label="Next month" onClick={() => go(1)} className="rounded-xl p-2 hover:bg-lavender"><ChevronRight size={18} /></button>
      </div>
      <p className="mt-4 text-sm text-on-surface-variant">No occasions yet. Occasion tracking and reminders are planned and need accounts and consent first.</p>
    </div>
  );
}

function WishlistTab() {
  const items = useWishlist();
  if (!items.length)
    return <p className="rounded-2xl bg-surface-container-lowest p-6 text-on-surface-variant shadow-ambient">Nothing saved yet. Tap the heart on any gift idea. Saved items live in this browser only.</p>;
  return (
    <ul className="grid gap-3 sm:grid-cols-2">
      <AnimatePresence initial={false}>
        {items.map((w) => (
          <motion.li
            key={w.name}
            layout
            initial={{ opacity: 0, scale: 0.96 }}
            animate={{ opacity: 1, scale: 1 }}
            exit={{ opacity: 0, scale: 0.96 }}
            className="flex items-center justify-between rounded-2xl border border-outline-variant bg-surface-container-lowest p-4 shadow-ambient"
          >
            <div className="min-w-0">
              <p className="truncate font-medium text-on-surface">{w.name}</p>
              <p className="text-sm text-on-surface-variant">{w.category} · {formatINR(w.price)}</p>
            </div>
            <button aria-label={`Remove ${w.name}`} onClick={() => toggleWish(w)} className="rounded-xl p-2 text-on-surface-variant hover:bg-lavender hover:text-on-surface"><Trash2 size={18} /></button>
          </motion.li>
        ))}
      </AnimatePresence>
    </ul>
  );
}

export function DashboardPreview() {
  const wishlist = useWishlist();
  const [modal, setModal] = useState<string | null>(null);

  const tabs: TabDef[] = [
    {
      id: "overview", label: "Overview",
      content: (
        <div className="space-y-6">
          <StaggerContainer className="grid gap-4 sm:grid-cols-3">
            <StaggerItem><Stat label="Saved gifts (real, this browser)" value={wishlist.length} /></StaggerItem>
            <StaggerItem><Stat label="Recipients (sample)" value={SAMPLE_RECIPIENTS.length} /></StaggerItem>
            <StaggerItem><Stat label="Upcoming occasions (sample)" value={0} /></StaggerItem>
          </StaggerContainer>
          <div>
            <h2 className="mb-3 font-semibold text-on-surface">Activity (sample)</h2>
            <StaggerContainer>
              <ol className="relative space-y-3 border-l border-outline-variant pl-5">
                {SAMPLE_ACTIVITY.map((a) => (
                  <StaggerItem key={a}><li className="relative text-sm text-on-surface"><span className="absolute -left-[26px] top-1.5 h-2 w-2 rounded-full bg-primary-container" aria-hidden />{a}</li></StaggerItem>
                ))}
              </ol>
            </StaggerContainer>
          </div>
        </div>
      ),
    },
    {
      id: "recipients", label: "Recipients",
      content: (
        <StaggerContainer className="grid gap-4 sm:grid-cols-2">
          {SAMPLE_RECIPIENTS.map((r) => (
            <StaggerItem key={r.name}>
              <button onClick={() => setModal(r.name)} className="w-full rounded-2xl border border-outline-variant bg-surface-container-lowest p-5 text-left shadow-ambient transition-colors hover:border-primary-container">
                <p className="font-semibold text-on-surface">{r.name}</p>
                <p className="text-sm text-on-surface-variant">{r.traits}</p>
              </button>
            </StaggerItem>
          ))}
        </StaggerContainer>
      ),
    },
    { id: "calendar", label: "Calendar", content: <Calendar /> },
    { id: "wishlist", label: "Wishlist", content: <WishlistTab /> },
  ];

  return (
    <div className="mx-auto w-full max-w-4xl px-4 py-10">
      <FadeIn>
        <h1 className="text-3xl font-semibold tracking-tight text-on-surface">Dashboard</h1>
      </FadeIn>
      <div className="mt-4"><PreviewBanner>Interface preview. Accounts do not exist yet, so recipients, activity and occasions are <strong>sample data</strong>. The wishlist is real but stored only in this browser.</PreviewBanner></div>
      <AnimatedTabs label="Dashboard sections" tabs={tabs} className="mt-6" />
      <AnimatedModal open={!!modal} onClose={() => setModal(null)} title={modal ?? ""}>
        <p className="text-on-surface-variant">Recipient profiles will be editable here once accounts and consent controls exist. This is a sample modal to demonstrate the transition.</p>
      </AnimatedModal>
    </div>
  );
}

function Stat({ label, value }: { label: string; value: number }) {
  return (
    <div className="rounded-2xl border border-outline-variant bg-surface-container-lowest p-5 shadow-ambient">
      <AnimatedCounter value={value} className="text-3xl font-semibold text-primary-container" />
      <p className="mt-1 text-sm text-on-surface-variant">{label}</p>
    </div>
  );
}
