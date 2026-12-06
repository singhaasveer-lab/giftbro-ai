"use client";

import { AnimatePresence, motion } from "motion/react";
import Link from "next/link";
import { useState, type FormEvent } from "react";
import { GbButton, GbTag, Surface } from "@/components/gb";
import { gbTransition } from "@/lib/motion-tokens";
import type { MemoryCandidate, MemoryKind, MemoryReview } from "@/lib/discovery-types";

const KIND_LABEL: Record<string, string> = { likes: "Likes", dislikes: "Dislikes", style: "Gift style", owns: "Already owns" };
const INPUT = "min-w-0 flex-1 rounded-full bg-cream px-5 py-3 text-base text-ink shadow-soft placeholder:italic placeholder:text-ink/70 focus-visible:outline-burgundy";

function Card({
  c,
  label,
  busy,
  onSave,
  onDismiss,
}: {
  c: MemoryCandidate;
  label: string;
  busy: boolean;
  onSave: (kind: MemoryKind, text: string, id?: string) => Promise<void>;
  onDismiss: (id: string) => Promise<void>;
}) {
  // A card the server could not reduce to a short clean phrase starts in edit mode: the person writes it, nothing is guessed.
  const [editing, setEditing] = useState(c.needs_edit);
  const [text, setText] = useState(c.text);
  const [working, setWorking] = useState(false);
  const [error, setError] = useState<string | null>(null);

  /** The card goes once it is saved or dismissed: keep the keyboard on the section's heading. */
  const focusPrompt = (from: HTMLElement) => from.closest('[data-testid="memory-prompt"]')?.querySelector<HTMLElement>("#memory-heading")?.focus();
  async function run(fn: () => Promise<void>) {
    setWorking(true);
    setError(null);
    try {
      await fn();
    } catch (e) {
      setError(e instanceof Error ? e.message : "That didn't work. Please try again.");
      setWorking(false);
    }
  }
  const approve = () => run(() => onSave(c.kind, text.trim(), c.id));

  return (
    <motion.li data-enter="" layout initial={{ opacity: 0, y: 12 }} animate={{ opacity: 1, y: 0, transition: gbTransition.standard }} exit={{ opacity: 0, transition: gbTransition.micro }} className="list-none">
      <Surface tone="cream" radius="plane" shadow={false} className="space-y-3 p-5" data-testid="memory-candidate" data-kind={c.kind}>
        <div className="flex flex-wrap items-center gap-2">
          <GbTag tone="powder">{KIND_LABEL[c.kind]}</GbTag>
          <GbTag tone="wash">New</GbTag>
        </div>
        {editing ? (
          <form
            onSubmit={(e: FormEvent) => {
              e.preventDefault();
              void approve();
            }}
            className="flex flex-wrap items-center gap-2"
          >
            <input value={text} onChange={(e) => setText(e.target.value)} maxLength={120} aria-label={`${KIND_LABEL[c.kind]}: what to remember about ${label}`} className={INPUT} data-testid="memory-edit-input" />
          </form>
        ) : (
          <p className="font-display text-2xl font-semibold leading-tight text-burgundy" data-testid="memory-candidate-text">
            {c.text}
          </p>
        )}
        <p className="text-[0.875rem] leading-relaxed text-ink/90">
          {c.needs_edit ? "You mentioned this, but it's too long to save as it is. Shorten it to a few words. " : ""}
          {c.source === "answered" ? c.evidence : <>You said: &ldquo;{c.evidence}&rdquo;</>}
        </p>
        <div className="flex flex-wrap gap-2">
          <GbButton variant="primary" size="sm" disabled={busy || working || !text.trim()} onClick={(e) => { focusPrompt(e.currentTarget); void approve(); }} data-testid="memory-approve">
            Save to {label}&apos;s profile
          </GbButton>
          {editing ? (
            !c.needs_edit && (
              <GbButton variant="quiet" size="sm" disabled={working} onClick={() => { setText(c.text); setEditing(false); setError(null); }}>
                Cancel edit
              </GbButton>
            )
          ) : (
            <GbButton variant="secondary" size="sm" className="bg-sage-wash" disabled={busy || working} onClick={() => setEditing(true)} data-testid="memory-edit">
              Edit
            </GbButton>
          )}
          <GbButton variant="quiet" size="sm" disabled={busy || working} onClick={(e) => { focusPrompt(e.currentTarget); void run(() => onDismiss(c.id)); }} aria-label={`Dismiss: ${c.text}`} data-testid="memory-dismiss">
            Dismiss
          </GbButton>
        </div>
        {error && (
          <p role="alert" className="rounded-plane bg-burgundy-wash px-4 py-2.5 text-[0.875rem] text-ink" data-testid="memory-error">
            {error}
          </p>
        )}
      </Surface>
    </motion.li>
  );
}

/**
 * "Anything worth remembering for Mum?" Preferences the person SAID about the recipient in this conversation, proposed for review. Three kinds
 * of information are kept visibly apart: NEW proposals (each must be approved), what is ALREADY saved, and what this conversation asks
 * for THIS time (shown, never saved). Everything comes from the server's response and lives only in memory: nothing is written to browser storage.
 */
export function MemoryPrompt({
  review,
  busy,
  status,
  onSave,
  onDismiss,
  onDismissAll,
}: {
  review: MemoryReview | null;
  busy: boolean;
  /** Announced politely after a save, e.g. "Saved to Mum's profile: gardening". */
  status: string;
  onSave: (kind: MemoryKind, text: string, id?: string) => Promise<void>;
  onDismiss: (id: string) => Promise<void>;
  onDismissAll: () => Promise<void>;
}) {
  const [adding, setAdding] = useState(false);
  const [addError, setAddError] = useState<string | null>(null);
  const [addBusy, setAddBusy] = useState(false);
  if (!review || !review.available || review.dismissed) return null;
  const off = !review.memory.enabled;
  const nothing = review.candidates.length === 0 && review.conflicts.length === 0;
  if (!off && nothing && !status) return null; // nothing worth saying: stay out of the way
  const label = review.label;

  async function addOwn(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const kind = String(f.get("kind")) as MemoryKind;
    const text = String(f.get("text") ?? "").trim();
    if (!text) return;
    setAddBusy(true);
    setAddError(null);
    try {
      await onSave(kind, text);
      setAdding(false);
    } catch (err) {
      setAddError(err instanceof Error ? err.message : "That didn't work. Please try again.");
    } finally {
      setAddBusy(false);
    }
  }

  return (
    <section aria-labelledby="memory-heading" data-testid="memory-prompt">
      <Surface tone="powder-wash" radius="slab" className="space-y-5 p-6 md:p-7">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="label-caps text-[0.6875rem] text-burgundy">Gift memory</p>
            <h2 id="memory-heading" tabIndex={-1} className="mt-1 font-editorial text-3xl font-semibold leading-tight tracking-[-0.02em] text-burgundy">
              Anything worth remembering for {label}?
            </h2>
          </div>
          <GbButton variant="quiet" size="sm" disabled={busy} onClick={() => void onDismissAll()} data-testid="memory-not-now">
            Not now
          </GbButton>
        </div>

        {off ? (
          <p className="rounded-plane bg-cream/70 px-4 py-3 text-[0.9375rem] leading-relaxed text-ink" data-testid="memory-off">
            {review.note}{" "}
            <Link href="/dashboard" className="font-semibold text-burgundy underline underline-offset-2">
              Manage memory in your dashboard
            </Link>
            .
          </p>
        ) : (
          <>
            <p className="max-w-[44rem] text-[0.9375rem] leading-relaxed text-ink">
              Here is what you&apos;ve said about {label} that could help next time. <strong>Nothing is saved unless you approve it</strong>, and you can edit each one first.
            </p>
            <p role="status" aria-live="polite" className="text-[0.9375rem] font-semibold text-burgundy" data-testid="memory-status">
              {status}
            </p>
            <ul className="grid gap-3 md:grid-cols-2" aria-label="Proposed preferences">
              <AnimatePresence initial={false}>
                {review.candidates.map((c) => (
                  <Card key={c.id} c={c} label={label} busy={busy} onSave={onSave} onDismiss={onDismiss} />
                ))}
              </AnimatePresence>
            </ul>
            {review.conflicts.length > 0 && (
              <p className="text-[0.875rem] leading-relaxed text-ink/90" data-testid="memory-conflicts">
                Not suggested, because it contradicts something already saved:{" "}
                {review.conflicts.map((x) => `${x.text} (saved as ${KIND_LABEL[x.saved_kind]?.toLowerCase() ?? x.saved_kind})`).join(", ")}. Change it in your dashboard if it is no longer true.
              </p>
            )}
            {review.skipped_sensitive > 0 && (
              <p className="text-[0.875rem] leading-relaxed text-ink/90" data-testid="memory-sensitive">
                Health and allergy details are never saved from a conversation. If you want one kept, add it yourself in your dashboard.
              </p>
            )}
            {adding ? (
              <form onSubmit={addOwn} className="space-y-2" data-testid="memory-add-form">
                <div className="flex flex-wrap gap-2">
                  <select name="kind" aria-label="Kind of detail" className="rounded-full bg-cream px-4 py-3 text-base text-ink shadow-soft" defaultValue="likes">
                    {(["likes", "dislikes", "style", "owns"] as const).map((k) => (
                      <option key={k} value={k}>
                        {KIND_LABEL[k]}
                      </option>
                    ))}
                  </select>
                  <input name="text" aria-label={`What to remember about ${label}`} maxLength={120} required placeholder="e.g. loves green tea" className={INPUT} />
                  <GbButton type="submit" variant="primary" size="sm" disabled={addBusy}>
                    Save
                  </GbButton>
                  <GbButton variant="quiet" size="sm" onClick={() => { setAdding(false); setAddError(null); }}>
                    Cancel
                  </GbButton>
                </div>
                {addError && (
                  <p role="alert" className="rounded-plane bg-burgundy-wash px-4 py-2.5 text-[0.875rem] text-ink">
                    {addError}
                  </p>
                )}
              </form>
            ) : (
              <GbButton variant="quiet" size="sm" onClick={() => setAdding(true)} data-testid="memory-add">
                Add something yourself
              </GbButton>
            )}
          </>
        )}

        {review.already_saved.length > 0 && (
          <div>
            <p className="label-caps text-[0.6875rem] text-ink/85">Already saved for {label}</p>
            <div className="mt-2 flex flex-wrap gap-1.5" data-testid="memory-already-saved">
              {review.already_saved.map((m) => (
                <GbTag key={`${m.kind}-${m.text}`} tone="sage">
                  {KIND_LABEL[m.kind] ?? m.kind}: {m.text}
                </GbTag>
              ))}
            </div>
          </div>
        )}
        {review.temporary.length > 0 && (
          <div>
            <p className="label-caps text-[0.6875rem] text-ink/85">For this gift only (not saved)</p>
            <div className="mt-2 flex flex-wrap gap-1.5" data-testid="memory-temporary">
              {review.temporary.map((t) => (
                <GbTag key={t} tone="wash">
                  {t}
                </GbTag>
              ))}
            </div>
          </div>
        )}
      </Surface>
    </section>
  );
}
