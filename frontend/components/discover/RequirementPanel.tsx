"use client";

import { Minus, Plus } from "lucide-react";
import { GbChip, GbRemovableChip, GbTag, PriceTicker, Surface } from "@/components/gb";
import type { ProfileSummary, Requirement, SearchBrief } from "@/lib/discovery-types";

type Patch = Partial<Requirement>;

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <p className="label-caps text-[0.6875rem] text-ink/85">{label}</p>
      <div className="mt-2 flex flex-wrap gap-1.5">{children}</div>
    </div>
  );
}

const stepBtn =
  "grid h-11 w-11 place-items-center rounded-full bg-cream text-burgundy shadow-soft transition-[box-shadow,transform] duration-[140ms] hover:shadow-rise active:scale-[0.96] disabled:pointer-events-none disabled:opacity-45";

/**
 * The search brief. Everything shown here is the backend's CURRENT effective requirement from the latest
 * response (never local state), so it cannot drift from what the search actually uses:
 *  - Interests lists `active_interests` only (an active exclusion hides a conflicting interest)
 *  - Budget uses the backend's `budget_label`
 * Every edit is sent to the server, which returns the new requirement. Ruled-out items are struck chips.
 */
export function RequirementPanel({
  req,
  brief,
  profile = null,
  busy,
  onPatch,
  onBudget,
}: {
  req: Requirement;
  brief: SearchBrief | null;
  /** The saved recipient profile in use, if any: chips that came from it are named underneath, so it is clear what is saved and what is not. */
  profile?: ProfileSummary | null;
  busy: boolean;
  onPatch: (fields: Patch) => void;
  onBudget: (max: number) => void;
}) {
  const max = req.budget_max;
  const styles = [...req.gift_style];
  const empty = !req.relationship && !req.occasion && !req.interests.length && !req.budget_label && !req.excluded_categories.length;
  const step = (d: number) => max !== null && onBudget(Math.max(100, max + d));
  const savedInterests = profile ? req.active_interests.filter((i) => profile.interests.some((p) => p.toLowerCase() === i.toLowerCase())) : [];
  const savedExclusions = profile ? req.excluded_categories.filter((e) => profile.exclusions.some((x) => x.excluded_as.toLowerCase() === e.toLowerCase())) : [];

  return (
    <div className="space-y-6" aria-busy={busy} data-testid="search-brief">
      {empty && <p className="text-[0.9375rem] leading-relaxed text-ink/85">Your search brief will build up here as you chat.</p>}

      {req.relationship && (
        <Row label="Gift for">
          <GbChip selected>{req.relationship}</GbChip>
          {req.age_min !== null && <GbChip>{req.age_min === req.age_max ? `age ${req.age_min}` : `age ${req.age_min}-${req.age_max}`}</GbChip>}
        </Row>
      )}

      {req.occasion && (
        <Row label="Occasion">
          <GbChip selected>{req.occasion}</GbChip>
        </Row>
      )}

      {req.budget_label && (
        <div>
          <p className="label-caps text-[0.6875rem] text-ink/85">Budget</p>
          <p className="mt-1 font-editorial text-3xl font-semibold leading-tight text-burgundy" data-testid="budget-label">
            <PriceTicker value={req.budget_label} />
          </p>
          {max !== null && (
            <div className="mt-3 flex items-center gap-3">
              <button onClick={() => step(-500)} disabled={busy || max <= 100} aria-label="Lower maximum budget by 500 rupees" className={stepBtn}>
                <Minus size={16} aria-hidden />
              </button>
              <span className="text-[0.8125rem] text-ink/85">adjust maximum</span>
              <button onClick={() => step(500)} disabled={busy} aria-label="Raise maximum budget by 500 rupees" className={stepBtn}>
                <Plus size={16} aria-hidden />
              </button>
            </div>
          )}
        </div>
      )}

      {req.active_interests.length > 0 && (
        <Row label="Interests">
          {req.active_interests.map((i) => (
            <GbRemovableChip key={i} text={i} disabled={busy} onRemove={() => onPatch({ interests: req.interests.filter((x) => x !== i) })} />
          ))}
          {profile && savedInterests.length > 0 && (
            <p className="meta mt-1 w-full leading-relaxed text-ink/85" data-testid="saved-interests-note">
              Saved for {profile.label}: {savedInterests.join(", ")}
            </p>
          )}
        </Row>
      )}

      {(req.excluded_categories.length > 0 || req.excluded_brands.length > 0) && (
        <Row label="Avoiding">
          {req.excluded_categories.map((i) => (
            <GbRemovableChip key={i} text={i} struck disabled={busy} onRemove={() => onPatch({ excluded_categories: req.excluded_categories.filter((x) => x !== i) })} />
          ))}
          {req.excluded_brands.map((b) => (
            <GbRemovableChip key={`brand-${b}`} text={`brand: ${b}`} struck disabled={busy} onRemove={() => onPatch({ excluded_brands: req.excluded_brands.filter((x) => x !== b) })} />
          ))}
          {profile && savedExclusions.length > 0 && (
            <p className="meta mt-1 w-full leading-relaxed text-ink/85" data-testid="saved-exclusions-note">
              Saved dislike for {profile.label}: {savedExclusions.join(", ")}
            </p>
          )}
        </Row>
      )}

      {(styles.length > 0 || req.novelty === "unusual" || req.price_preference !== "any") && (
        <Row label="Style">
          {styles.map((s) => (
            <GbRemovableChip key={s} text={s} disabled={busy} onRemove={() => onPatch({ gift_style: req.gift_style.filter((x) => x !== s) })} />
          ))}
          {req.novelty === "unusual" && <GbRemovableChip text="unusual" disabled={busy} onRemove={() => onPatch({ novelty: "usual" })} />}
          {req.price_preference !== "any" && <GbRemovableChip text={req.price_preference} disabled={busy} onRemove={() => onPatch({ price_preference: "any" })} />}
        </Row>
      )}

      {req.only_retailers.length > 0 && (
        <Row label="Only these retailers">
          {req.only_retailers.map((s) => (
            <GbRemovableChip key={s} text={s} disabled={busy} onRemove={() => onPatch({ only_retailers: req.only_retailers.filter((x) => x !== s) })} />
          ))}
        </Row>
      )}

      {brief && (
        <Surface tone="powder-wash" radius="plane" shadow={false} className="p-5">
          <div className="flex items-center justify-between gap-2">
            <p className="label-caps text-[0.6875rem] text-burgundy">Search brief</p>
            {brief.llm_used && <GbTag tone="powder">AI-assisted queries</GbTag>}
          </div>
          <p className="mt-2 text-[0.9375rem] leading-relaxed text-ink">{brief.summary}</p>
          {brief.queries.length > 0 && (
            <p className="meta mt-3 leading-relaxed text-ink" data-testid="brief-queries">
              Searching for: {brief.queries.map((q) => `“${q}”`).join(", ")}
            </p>
          )}
        </Surface>
      )}
    </div>
  );
}
