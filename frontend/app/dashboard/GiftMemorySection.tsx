"use client";

import { useEffect, useState } from "react";
import { GbButton, GbTag, Surface } from "@/components/gb";
import { MEMORY_KINDS, account, type Recipient } from "@/lib/account-client";
import { Notice, errorText } from "./ui";

const kindLabel = (k: string) => MEMORY_KINDS.find(([v]) => v === k)?.[1] ?? k;

/**
 * Gift memory at a glance: what GiftBro has been told to remember, per person, and where each piece came from. Managing it (editing, forgetting,
 * adding) happens on the recipient itself, so there is one place to do it. Nothing here is learned silently: memories exist only because you
 * approved or typed them, and traits from a quiz are shown separately and never called memories.
 */
export function GiftMemorySection({ memoryConsent, onOpen }: { memoryConsent: boolean; onOpen: (section: "recipients" | "history" | "privacy", recipientId?: string) => void }) {
  const [list, setList] = useState<Recipient[] | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let live = true;
    void (async () => {
      try {
        const { recipients } = await account.recipients();
        const full = await Promise.all(recipients.map((r) => account.recipient(r.id)));
        if (live) setList(full);
      } catch (e) {
        if (live) {
          setError(errorText(e));
          setList([]);
        }
      }
    })();
    return () => {
      live = false;
    };
  }, []);

  return (
    <section aria-labelledby="memory-h" className="space-y-6" data-testid="memory-section">
      <div>
        <h2 id="memory-h" className="font-editorial text-3xl font-semibold text-burgundy">Gift memory</h2>
        <p className="mt-1 max-w-[42rem] text-[0.9375rem] text-ink">
          Reusable things about the people you buy for, such as what they like or already own. GiftBro only remembers what you approve or type, only while memory is on for both your account and that person, and you can edit or forget any of it. It is never sent to an AI model.
        </p>
      </div>
      <Notice kind="error">{error}</Notice>
      {!memoryConsent && (
        <Surface tone="powder-wash" radius="slab" className="space-y-3 p-5 text-ink" data-testid="memory-off">
          <p>Memory is off for your account, so nothing is remembered or used. You can turn it on under Privacy.</p>
          <GbButton size="sm" variant="secondary" className="bg-cream" onClick={() => onOpen("privacy")}>Open Privacy</GbButton>
        </Surface>
      )}
      {list === null ? <p role="status" className="text-ink">Loading…</p> : list.length === 0 ? (
        <Surface tone="powder-wash" radius="slab" className="p-5 text-ink" data-testid="memory-empty">Add a recipient first. Then, while you chat in Discover, GiftBro can offer to remember things you say about them.</Surface>
      ) : (
        <ul className="grid gap-4 md:grid-cols-2">
          {list.map((r) => {
            const traits = Object.keys(r.traits ?? {});
            const on = memoryConsent && r.memory_enabled;
            return (
              <li key={r.id}>
                <Surface tone="sage" radius="slab" className="flex h-full flex-col gap-3 p-5" data-testid="memory-card">
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="text-lg font-bold text-ink">{r.name}</h3>
                    <GbTag tone={on ? "powder" : "wash"}>{on ? "Memory on" : "Memory off"}</GbTag>
                  </div>
                  {on ? (
                    r.memories?.length ? (
                      <ul className="space-y-1.5 text-[0.9375rem] text-ink" data-testid="memory-items">
                        {r.memories.map((m) => <li key={m.id}><strong>{kindLabel(m.kind)}:</strong> {m.text}</li>)}
                      </ul>
                    ) : <p className="text-[0.9375rem] text-ink/85">Nothing remembered yet.</p>
                  ) : <p className="text-[0.9375rem] text-ink/85">Nothing is remembered or used for {r.name}.</p>}
                  {traits.length > 0 && <p className="text-[0.875rem] text-ink/85" data-testid="memory-traits">From their profile (not memories): {traits.join(", ")}.</p>}
                  <div className="mt-auto flex flex-wrap gap-2">
                    <GbButton size="sm" variant="secondary" className="bg-cream" onClick={() => onOpen("recipients", r.id)} aria-label={`Manage what GiftBro remembers about ${r.name}`}>Manage</GbButton>
                    <GbButton size="sm" variant="quiet" onClick={() => onOpen("history", r.id)} aria-label={`See gifts for ${r.name}`}>Gift history</GbButton>
                  </div>
                </Surface>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
