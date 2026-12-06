"use client";

import { useState } from "react";
import {
  BandSkeleton,
  Eyebrow,
  GbButton,
  GbChip,
  GbContainer,
  GbInput,
  GbModal,
  GbRemovableChip,
  GbSection,
  GbTag,
  KineticHeading,
  PriceTicker,
  Rise,
  Sculpture,
  SculptureStatus,
  Surface,
  type SculptureState,
} from "@/components/gb";

const STATES: SculptureState[] = ["idle", "listening", "thinking", "searching", "responding", "error"];

export function Lab() {
  const [state, setState] = useState<SculptureState>("idle");
  const [open, setOpen] = useState(false);
  const [sel, setSel] = useState(false);
  const [price, setPrice] = useState("₹1,499");
  return (
    <GbContainer as="div">
      <GbSection>
        <Eyebrow>Component lab (development only)</Eyebrow>
        <KineticHeading as="h1" className="mt-3" lines={[{ text: "Design", className: "font-editorial text-7xl font-extrabold tracking-[-0.04em] text-ink" }, { text: "foundation", className: "font-editorial text-6xl italic text-burgundy" }]} />
      </GbSection>

      <GbSection className="grid gap-8 md:grid-cols-2">
        <Surface tone="sage" className="space-y-5 p-8">
          <h2 className="font-editorial text-3xl font-semibold text-burgundy">Buttons and chips</h2>
          <div className="flex flex-wrap gap-3">
            <GbButton>Primary</GbButton>
            <GbButton variant="secondary">Secondary</GbButton>
            <GbButton variant="ai">AI action</GbButton>
            <GbButton variant="quiet">Quiet</GbButton>
            <GbButton disabled>Disabled</GbButton>
          </div>
          <div className="flex flex-wrap items-center gap-3">
            <GbChip>Resting</GbChip>
            <GbChip selected={sel} onClick={() => setSel((s) => !s)}>Toggle me</GbChip>
            <GbRemovableChip text="painting" onRemove={() => undefined} />
            <GbRemovableChip text="jewellery" struck onRemove={() => undefined} />
            <GbTag tone="powder">Lowest</GbTag>
            <GbTag meta tone="wash">checked 4 min ago</GbTag>
          </div>
          <GbInput placeholder="Tell me who it's for…" aria-label="Demo input" />
        </Surface>

        <Surface tone="burgundy-wash" className="space-y-4 p-8">
          <h2 className="font-editorial text-3xl font-semibold text-burgundy">Surfaces and modal</h2>
          <div className="grid grid-cols-2 gap-3">
            <Surface tone="powder-wash" radius="plane" lift className="p-5">Powder wash, lifts</Surface>
            <Surface tone="cream" radius="plane" lift className="p-5">Cream, lifts</Surface>
            <Surface tone="burgundy" radius="plane" className="p-5">Burgundy</Surface>
            <Surface tone="powder" radius="plane" className="p-5">Powder</Surface>
          </div>
          <GbButton onClick={() => setOpen(true)}>Open modal</GbButton>
          <p className="text-sm">
            Price ticker: <PriceTicker value={price} className="font-editorial text-2xl font-semibold text-burgundy" />{" "}
            <button className="underline" onClick={() => setPrice((p) => (p === "₹1,499" ? "₹1,349" : "₹1,499"))}>change (dev)</button>
          </p>
        </Surface>
      </GbSection>

      <GbSection className="grid items-center gap-8 md:grid-cols-[1fr_1.2fr]">
        <div>
          <Eyebrow>Sculpture states</Eyebrow>
          <div className="mt-4 flex flex-wrap gap-2">
            {STATES.map((s) => (
              <GbChip key={s} selected={state === s} onClick={() => setState(s)}>{s}</GbChip>
            ))}
          </div>
          <div className="mt-6 space-y-3">
            <SculptureStatus state="thinking" />
            <SculptureStatus state="searching" text="Checking the connected retailers…" />
            <BandSkeleton rows={3} />
          </div>
        </div>
        <Rise>
          <Sculpture state={state} className="mx-auto max-w-[560px]" />
        </Rise>
      </GbSection>

      <GbModal open={open} onClose={() => setOpen(false)} label="Demo modal">
        <h2 className="font-editorial text-3xl font-semibold text-burgundy">A modal</h2>
        <p className="mt-3">Escape, the backdrop and the close button all dismiss it. Focus is trapped inside.</p>
        <GbButton className="mt-5" onClick={() => setOpen(false)}>Done</GbButton>
      </GbModal>
    </GbContainer>
  );
}
