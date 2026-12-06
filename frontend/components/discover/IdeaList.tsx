"use client";

import Link from "next/link";
import { motion } from "motion/react";
import { ExternalLink } from "lucide-react";
import { useRef } from "react";
import { GbButton, GbExternalLink, GbTag, Surface } from "@/components/gb";
import { gbTransition } from "@/lib/motion-tokens";
import type { Idea } from "@/lib/discovery-types";

/**
 * Generated gift IDEAS. These are not products and must never look like products, so this component shows no price, no
 * rating, no image, no "in stock", no rank badge and no "Visit" button. Every link is an honest retailer SEARCH page.
 * The backend returns ideas in their own field (`ideas`), separate from the real `recommendations`.
 */
export function IdeaList({
  ideas,
  hasProducts,
  busy,
  onlyRetailers = [],
  onDismiss,
  signedIn = false,
  onSave,
  onAckRepeat,
  saved = [],
  status = "",
}: {
  ideas: Idea[];
  /** True when real retailer products are shown above: the ideas are then "more to explore". */
  hasProducts: boolean;
  busy: boolean;
  /** The stores the person limited the search to. Ideas link only to these; if none has a search page we can build, an idea has no links. */
  onlyRetailers?: string[];
  onDismiss: (id: string) => void;
  /** Saving to the wishlist needs an account; anonymous visitors see a quiet pointer instead of a button. */
  signedIn?: boolean;
  onSave?: (id: string) => void;
  onAckRepeat?: (id: string) => void;
  saved?: string[];
  /** A polite status line (saved, already saved, error) announced to screen readers. */
  status?: string;
}) {
  const heading = useRef<HTMLHeadingElement>(null);
  if (ideas.length === 0) return null;

  return (
    <section aria-labelledby="ideas-heading" data-testid="ideas-section" className="space-y-6">
      <div className="flex flex-wrap items-baseline gap-x-4 gap-y-2">
        <h2
          id="ideas-heading"
          ref={heading}
          tabIndex={-1}
          className="font-editorial text-4xl font-semibold tracking-[-0.03em] text-burgundy outline-none md:text-5xl"
        >
          {hasProducts ? "More ideas to explore" : "Gift ideas"}
        </h2>
        <GbTag tone="wash" data-testid="ideas-label">Ideas, not product listings</GbTag>
      </div>
      <p className="max-w-[44rem] text-[0.9375rem] leading-relaxed text-ink">
        These are ideas drawn from your brief. They are not products: no price, stock or retailer data is attached. Each link opens that
        store&apos;s own search page, so you can see what is actually for sale.
      </p>

      <p role="status" aria-live="polite" data-testid="idea-status" className="min-h-6 text-[0.9375rem] font-semibold text-burgundy">{status}</p>
      {!signedIn && (
        <p className="text-[0.875rem] text-ink/85" data-testid="idea-signin-hint">
          Want to keep an idea for later? <Link href="/dashboard" className="font-bold text-burgundy underline underline-offset-4">Sign in</Link> to save ideas to your wishlist. Discovery works fine without an account.
        </p>
      )}

      <ul className="grid gap-6 md:grid-cols-2">
        {ideas.map((idea, i) => (
          <motion.li
            data-enter=""
            key={idea.id}
            layout
            initial={{ opacity: 0, y: 20 }}
            animate={{ opacity: 1, y: 0, transition: { ...gbTransition.standard, delay: i * 0.05 } }}
            className="list-none"
          >
            <Surface tone="sage" radius="slab" className="flex h-full flex-col gap-4 p-6 md:p-7" data-testid="idea-card">
              <div>
                <GbTag tone="sage">Idea</GbTag>
                <h3 className="mt-3 font-display text-2xl font-semibold leading-tight tracking-[-0.02em] text-burgundy">{idea.title}</h3>
              </div>

              <ul className="space-y-1.5 text-[0.9375rem] leading-relaxed text-ink">
                {idea.reasons.map((r) => (
                  <li key={r} className="flex gap-2.5">
                    <span aria-hidden className="mt-2.5 h-1.5 w-1.5 shrink-0 rounded-full bg-burgundy" />
                    {r}
                  </li>
                ))}
              </ul>

              {idea.repeat && !idea.repeat.ignored && (
                <div role="note" data-testid="repeat-note" className="space-y-2 rounded-plane bg-cream px-4 py-3 text-[0.9375rem] leading-relaxed text-ink">
                  <p><span className="font-bold text-burgundy">Looks like a repeat. </span>{idea.repeat.message}</p>
                  {onAckRepeat && (
                    <GbButton variant="quiet" size="sm" disabled={busy} onClick={() => { heading.current?.focus(); onAckRepeat(idea.id); }} aria-label={`That similar gift is fine: ${idea.title}`}>
                      That&apos;s fine
                    </GbButton>
                  )}
                </div>
              )}
              <div className="mt-auto space-y-3 pt-1">
                {idea.search_links.length === 0 ? (
                  <p className="text-[0.9375rem] leading-relaxed text-ink" data-testid="idea-no-links">
                    You limited the search to {onlyRetailers.join(", ") || "the stores you chose"}, and there is no search link we can offer for{" "}
                    {onlyRetailers.length === 1 ? "it" : "them"}. Search there for &ldquo;{idea.title}&rdquo; yourself.
                  </p>
                ) : (
                  <p className="meta text-ink/85">Search for this on</p>
                )}
                <div className="flex flex-wrap gap-2">
                  {idea.search_links.map((l) => (
                    <GbExternalLink
                      key={l.retailer}
                      href={l.url}
                      size="sm"
                      variant="secondary"
                      className="bg-cream shadow-soft hover:bg-cream/70" // the card is sage, so the default sage-wash fill would vanish into it
                      aria-label={`Search ${idea.title} on ${l.retailer} (opens in a new tab)`}
                    >
                      {l.retailer} <ExternalLink size={13} aria-hidden />
                    </GbExternalLink>
                  ))}
                </div>
                {signedIn && onSave && (
                  <GbButton
                    variant="secondary"
                    size="sm"
                    className={`mr-2 bg-cream shadow-soft hover:bg-cream/70 ${saved.includes(idea.id) ? "cursor-default" : ""}`}
                    disabled={busy}
                    aria-disabled={saved.includes(idea.id) || undefined} // stays focusable: a disabled button would drop the keyboard
                    aria-label={saved.includes(idea.id) ? `${idea.title} is saved to your wishlist` : `Save ${idea.title} to your wishlist`}
                    onClick={() => { if (!saved.includes(idea.id)) onSave(idea.id); }}
                  >
                    {saved.includes(idea.id) ? "Saved to wishlist" : "Save to wishlist"}
                  </GbButton>
                )}
                <GbButton
                  variant="quiet"
                  size="sm"
                  disabled={busy}
                  aria-label={`Not for me: ${idea.title}`}
                  onClick={() => {
                    // The card is about to be replaced: keep keyboard and screen-reader focus on the section, not on a vanished button.
                    heading.current?.focus();
                    onDismiss(idea.id);
                  }}
                >
                  Not for me
                </GbButton>
              </div>
            </Surface>
          </motion.li>
        ))}
      </ul>
    </section>
  );
}
