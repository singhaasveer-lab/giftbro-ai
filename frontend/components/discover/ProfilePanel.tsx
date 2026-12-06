"use client";

import { AnimatePresence, motion } from "motion/react";
import Link from "next/link";
import { useCallback, useState } from "react";
import { UserRound } from "lucide-react";
import { GbButton, GbChip, GbTag, Surface } from "@/components/gb";
import { gbTransition } from "@/lib/motion-tokens";
import type { ProfileSummary } from "@/lib/discovery-types";

export type RecipientChip = { id: string; name: string; relationship: string | null };

const traitWord = (t: ProfileSummary["traits"][number]) => (t.source === "user" ? t.name : t.source === "quiz" ? `${t.name} (from a quiz)` : `${t.name} (inferred)`);

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <p className="label-caps text-[0.6875rem] text-ink/85">{label}</p>
      <div className="mt-2 flex flex-wrap gap-1.5">{children}</div>
    </div>
  );
}

/** The saved details a conversation uses, exactly as the server reports them. Used for the preview and for the active summary. */
function Details({ p, active }: { p: ProfileSummary; active: boolean }) {
  const none = !p.interests.length && !p.exclusions.length && !p.already_owns.length && !p.traits.length;
  // The active summary sits on a sage plane, so a sage-wash tag would vanish into it: give those tags a cream fill there.
  const plain = active ? "bg-cream" : undefined;
  return (
    <div className="space-y-4" data-testid={active ? "profile-active-details" : "profile-preview-details"}>
      <Row label="For">
        <GbTag tone="burgundy">{p.label}</GbTag>
        {p.relationship && <GbTag className={plain}>{p.relationship}</GbTag>}
      </Row>
      {p.traits.length > 0 && (
        <Row label="Leans towards">
          {p.traits.map((t) => (
            <GbTag key={t.name} tone="powder">{traitWord(t)}</GbTag>
          ))}
        </Row>
      )}
      {p.styles.filter((s) => !p.traits.some((t) => t.used_as === s)).length > 0 && (
        <Row label="Saved gift style">
          {p.styles.filter((s) => !p.traits.some((t) => t.used_as === s)).map((s) => (
            <GbTag key={s} tone="sage" className={plain} data-testid="saved-style">{s}</GbTag>
          ))}
        </Row>
      )}
      {p.interests.length > 0 && (
        <Row label="Saved likes">
          {p.interests.map((i) => (
            <GbTag key={i} tone="sage" className={plain}>{i}</GbTag>
          ))}
        </Row>
      )}
      {p.exclusions.length > 0 && (
        <Row label="Will avoid">
          {p.exclusions.map((e) => (
            <GbTag key={`${e.kind}-${e.saved_text}`} tone="wash" data-testid="saved-exclusion">
              {e.kind === "allergy" ? "Allergy: " : ""}
              {e.saved_text}
              {e.saved_text.toLowerCase() !== e.excluded_as ? ` → ${e.excluded_as}` : ""}
            </GbTag>
          ))}
        </Row>
      )}
      {p.already_owns.length > 0 && (
        <Row label="Already owns (not suggested again)">
          {p.already_owns.map((i) => (
            <GbTag key={i} tone="sage" className={plain}>{i}</GbTag>
          ))}
        </Row>
      )}
      {none && <p className="text-[0.9375rem] leading-relaxed text-ink">Nothing in this profile can shape a gift search yet.</p>}
      {p.not_used.length > 0 && (
        <ul className="space-y-1 text-[0.875rem] leading-relaxed text-ink/90" aria-label="Saved items that are not used">
          {p.not_used.map((n) => (
            <li key={n.text}>
              <span className="font-semibold">Not used:</span> “{n.text}”. {n.reason}
            </li>
          ))}
        </ul>
      )}
      {p.memory_note && (
        <p className="rounded-plane bg-cream/70 px-4 py-3 text-[0.875rem] leading-relaxed text-ink" data-testid="profile-memory-note">
          {p.memory_note}{" "}
          <Link href="/dashboard" className="font-semibold text-burgundy underline underline-offset-2">
            Manage memory in your dashboard
          </Link>
          .
        </p>
      )}
      {active && p.overridden.length > 0 && (
        <p className="text-[0.875rem] leading-relaxed text-ink" data-testid="profile-overridden">
          <span className="font-semibold">Your request this time comes first.</span> A saved preference was set aside for this conversation: {p.overridden.join(", ")}. Ask for it again to bring it back.
        </p>
      )}
      {active && p.dropped.length > 0 && (
        <p className="text-[0.875rem] leading-relaxed text-ink/90" data-testid="profile-dropped">
          You have removed from this brief: {p.dropped.join(", ")}.
        </p>
      )}
    </div>
  );
}

/**
 * Recipient intelligence, inside the conversation. Three states, no modals:
 *  1. chips: "Gifting for someone you've saved?" (only for a signed-in person who has recipients; nothing is read until they choose one);
 *  2. preview: exactly what that profile would contribute, with the consent boundaries stated, to use or dismiss;
 *  3. active: what the conversation is using, with "Remove profile" and "Choose someone else".
 * Everything shown here comes from the server's response and lives only in this component's memory: nothing is written to browser storage.
 */
export function ProfilePanel({
  recipients,
  active,
  busy,
  ready,
  onPreview,
  onUse,
  onRemove,
}: {
  recipients: RecipientChip[];
  active: ProfileSummary | null;
  busy: boolean;
  /** A conversation exists and can take a profile. */
  ready: boolean;
  onPreview: (recipientId: string) => Promise<ProfileSummary>;
  onUse: (recipientId: string) => void;
  onRemove: () => void;
}) {
  const [preview, setPreview] = useState<ProfileSummary | null>(null);
  const [choosing, setChoosing] = useState(false);
  const [loading, setLoading] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  // Move focus to a heading the moment it appears (the review, then the "using" summary), for keyboard and screen-reader users. A ref
  // callback with a stable identity runs once, when the element mounts, which is after the previous content has animated out.
  const focusOnMount = useCallback((el: HTMLElement | null) => {
    el?.focus();
  }, []);

  if (recipients.length === 0 && !active) return null;

  async function choose(id: string) {
    setError(null);
    setLoading(id);
    try {
      setPreview(await onPreview(id));
    } catch (e) {
      setError(e instanceof Error ? e.message : "We couldn't load that profile. Please try again.");
    } finally {
      setLoading(null);
    }
  }

  const chips = (
    <div role="group" aria-label="Your saved recipients" className="flex flex-wrap gap-2">
      {recipients.map((r) => (
        <GbChip
          key={r.id}
          selected={active?.recipient_id === r.id || preview?.recipient_id === r.id}
          className={active?.recipient_id === r.id || preview?.recipient_id === r.id ? undefined : "bg-cream shadow-soft hover:bg-cream/70"} // on a sage plane the default sage-wash chip would vanish
          disabled={!ready || busy || loading !== null}
          onClick={() => void choose(r.id)}
          data-testid="recipient-chip"
        >
          {loading === r.id ? "Opening…" : r.name}
          {r.relationship ? <span className="ml-1.5 text-ink/80">· {r.relationship}</span> : null}
        </GbChip>
      ))}
    </div>
  );

  return (
    <section aria-label="Saved recipient profile" data-testid="profile-panel">
      <AnimatePresence mode="wait" initial={false}>
        {preview ? (
          <motion.div data-enter="" key="preview" initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0, transition: gbTransition.standard }} exit={{ opacity: 0, transition: gbTransition.micro }}>
            <Surface tone="powder-wash" radius="slab" className="space-y-5 p-6 md:p-7" role="region" aria-labelledby="profile-preview-heading" data-testid="profile-preview">
              <div>
                <p className="label-caps text-[0.6875rem] text-burgundy">Review before using</p>
                <h2 id="profile-preview-heading" ref={focusOnMount} tabIndex={-1} className="mt-1 font-editorial text-3xl font-semibold leading-tight tracking-[-0.02em] text-burgundy outline-none">
                  {preview.label}&apos;s saved profile
                </h2>
              </div>
              <Details p={preview} active={false} />
              <p className="text-[0.875rem] leading-relaxed text-ink">
                This information is used for <strong>this gifting conversation only</strong>. It stays on the server while the conversation lasts (up to two hours), is not saved in your browser, and you can edit the brief or remove the profile at any time. Your occasion and budget are asked for fresh.
              </p>
              <div className="flex flex-wrap gap-2">
                <GbButton variant="primary" size="sm" disabled={busy} onClick={() => { const id = preview.recipient_id; setPreview(null); setChoosing(false); onUse(id); }} data-testid="profile-use">
                  Use this profile
                </GbButton>
                <GbButton variant="quiet" size="sm" onClick={() => setPreview(null)}>
                  Not this one
                </GbButton>
              </div>
            </Surface>
          </motion.div>
        ) : active ? (
          <motion.div data-enter="" key="active" initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0, transition: gbTransition.standard }} exit={{ opacity: 0, transition: gbTransition.micro }}>
            <Surface tone="sage" radius="slab" className="space-y-4 p-6 md:p-7" role="region" aria-labelledby="profile-active-heading" data-testid="profile-active">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <p className="label-caps flex items-center gap-1.5 text-[0.6875rem] text-burgundy">
                    <UserRound size={13} aria-hidden /> Using a saved profile
                  </p>
                  <h2 id="profile-active-heading" ref={focusOnMount} tabIndex={-1} className="mt-1 font-editorial text-3xl font-semibold leading-tight tracking-[-0.02em] text-burgundy outline-none">
                    {active.label}&apos;s saved profile
                  </h2>
                </div>
                <div className="flex flex-wrap gap-2">
                  <GbButton variant="secondary" size="sm" className="bg-cream shadow-soft hover:bg-cream/70" disabled={busy} onClick={() => setChoosing((c) => !c)} aria-expanded={choosing}>
                    Choose someone else
                  </GbButton>
                  <GbButton variant="quiet" size="sm" disabled={busy} onClick={onRemove} data-testid="profile-remove">
                    Remove profile
                  </GbButton>
                </div>
              </div>
              <Details p={active} active />
              {choosing && recipients.length > 0 && <div className="pt-1">{chips}</div>}
              <p className="text-[0.8125rem] leading-relaxed text-ink/85">Used for this conversation only. Edit anything in the search brief; removing the profile keeps what you added yourself.</p>
            </Surface>
          </motion.div>
        ) : (
          <motion.div data-enter="" key="chips" initial={{ opacity: 0 }} animate={{ opacity: 1, transition: gbTransition.standard }} exit={{ opacity: 0, transition: gbTransition.micro }}>
            <Surface tone="sage" radius="plane" shadow={false} className="space-y-3 px-5 py-4 md:px-6" data-testid="profile-chooser">
              <p className="text-[0.9375rem] font-semibold text-burgundy">Gifting for someone you&apos;ve saved?</p>
              {chips}
              <p className="text-[0.8125rem] leading-relaxed text-ink/85">Optional. Nothing about a saved person is used until you choose them and review what will be used.</p>
            </Surface>
          </motion.div>
        )}
      </AnimatePresence>
      {error && (
        <p role="alert" className="mt-3 rounded-plane bg-burgundy-wash px-4 py-3 text-[0.9375rem] text-ink" data-testid="profile-error">
          {error}
        </p>
      )}
    </section>
  );
}
