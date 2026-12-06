"use client";

import { AnimatePresence, LayoutGroup, motion } from "motion/react";
import { useSearchParams } from "next/navigation";
import { useMemo, useRef, useState, type FormEvent } from "react";
import { ArrowUpDown } from "lucide-react";
import { GiftReveal } from "@/components/gift/GiftReveal";
import { GiftVisual, ProductCard, ScoreRing, WishlistHeart } from "@/components/gift/ProductCard";
import { FadeIn, AnimatedCounter } from "@/components/motion/primitives";
import { AnimatedModal, MagneticButton, SmoothAccordion } from "@/components/motion/interactive";
import { LoadingAnimation } from "@/components/motion/shell";
import { cn, formatINR } from "@/lib/utils";
import { spring, transition } from "@/lib/motion-tokens";
import {
  OCCASIONS, PERSONALITIES, RELATIONSHIPS,
  type Recommendation, type RecommendResponse,
} from "@/lib/types";

type Stage = "form" | "reveal" | "results";
type Sort = "match" | "price-asc" | "price-desc";

const field =
  "w-full rounded-xl border border-outline-variant bg-surface-container-lowest px-3.5 py-2.5 text-on-surface placeholder:text-on-surface-variant/70 focus-visible:outline-2 focus-visible:outline-primary-container";

export function DiscoverFlow() {
  const params = useSearchParams();
  const [stage, setStage] = useState<Stage>("form");
  const [ready, setReady] = useState(false);
  const [data, setData] = useState<RecommendResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [personality, setPersonality] = useState<string[]>(["Creative", "Sentimental"]);
  const [budget, setBudget] = useState(3000);
  const [sort, setSort] = useState<Sort>("match");
  const [category, setCategory] = useState<string>("All");
  const [open, setOpen] = useState<Recommendation | null>(null);
  const [formKey, setFormKey] = useState(0);
  const pending = useRef<RecommendResponse | null>(null);

  const initialQ = (params.get("q") ?? "").slice(0, 500);

  async function onSubmit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    const payload = {
      recipient: String(f.get("recipient") ?? "").trim(),
      age: Number(f.get("age")),
      relationship: f.get("relationship"),
      occasion: f.get("occasion"),
      interests: String(f.get("interests") ?? "").trim(),
      personality,
      budget,
    };
    if (!payload.recipient || !payload.interests) {
      setError("Please tell us who the gift is for and a few interests.");
      return;
    }
    setError(null);
    setReady(false);
    setData(null);
    pending.current = null;
    setStage("reveal");

    try {
      const res = await fetch("/api/recommend", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(payload),
      });
      const json = await res.json();
      if (!res.ok) throw new Error(json.detail ?? "Something went wrong.");
      pending.current = json as RecommendResponse;
      setData(json as RecommendResponse);
      setReady(true);
    } catch (err) {
      setStage("form");
      setError(err instanceof Error ? err.message : "Something went wrong.");
    }
  }

  const categories = useMemo(
    () => ["All", ...Array.from(new Set((data?.recommendations ?? []).map((r) => r.category)))],
    [data],
  );

  const shown = useMemo(() => {
    const list = (data?.recommendations ?? []).filter((r) => category === "All" || r.category === category);
    const sorted = [...list];
    if (sort === "match") sorted.sort((a, b) => b.match_score - a.match_score);
    if (sort === "price-asc") sorted.sort((a, b) => a.price - b.price);
    if (sort === "price-desc") sorted.sort((a, b) => b.price - a.price);
    return sorted;
  }, [data, sort, category]);

  return (
    <div className="mx-auto w-full max-w-6xl px-4 py-10">
      <GiftReveal active={stage === "reveal"} ready={ready} onDone={() => setStage("results")} />

      {stage === "form" && (
        <section aria-labelledby="discover-title" className="mx-auto max-w-2xl">
          <FadeIn>
            <h1 id="discover-title" className="text-3xl font-semibold tracking-tight text-on-surface">
              Who are we buying for?
            </h1>
            <p className="mt-2 text-on-surface-variant">A few details are enough. GiftBro ranks the catalogue for you.</p>
          </FadeIn>

          <form key={formKey} onSubmit={onSubmit} className="mt-8 space-y-6 rounded-3xl border border-outline-variant bg-surface-container-lowest p-6 shadow-ambient">
            <div className="grid gap-4 sm:grid-cols-3">
              <label className="sm:col-span-2">
                <span className="mb-1.5 block text-sm font-medium">Name / role</span>
                <input name="recipient" maxLength={100} required placeholder="e.g. Girlfriend, Dad" className={field} />
              </label>
              <label>
                <span className="mb-1.5 block text-sm font-medium">Age</span>
                <input name="age" type="number" min={5} max={100} defaultValue={21} required className={field} />
              </label>
              <label>
                <span className="mb-1.5 block text-sm font-medium">Relationship</span>
                <select name="relationship" defaultValue="Partner" className={field}>
                  {RELATIONSHIPS.map((r) => <option key={r}>{r}</option>)}
                </select>
              </label>
              <label>
                <span className="mb-1.5 block text-sm font-medium">Occasion</span>
                <select name="occasion" defaultValue="Birthday" className={field}>
                  {OCCASIONS.map((o) => <option key={o}>{o}</option>)}
                </select>
              </label>
              <label className="sm:col-span-3">
                <span className="mb-1.5 block text-sm font-medium">Interests</span>
                <input name="interests" maxLength={500} required defaultValue={initialQ} placeholder="e.g. painting, reading, handmade" className={field} />
              </label>
            </div>

            <fieldset>
              <legend className="mb-2 text-sm font-medium">Personality</legend>
              <div className="flex flex-wrap gap-2">
                {PERSONALITIES.map((p) => {
                  const on = personality.includes(p);
                  return (
                    <motion.button
                      type="button"
                      key={p}
                      aria-pressed={on}
                      whileTap={{ scale: 0.95 }}
                      onClick={() => setPersonality((cur) => (on ? cur.filter((x) => x !== p) : [...cur, p]))}
                      className={cn(
                        "rounded-full border px-3.5 py-1.5 text-sm transition-colors",
                        on ? "border-primary-container bg-primary-container text-on-primary" : "border-outline-variant bg-surface-container-lowest text-on-surface hover:border-primary-container",
                      )}
                    >
                      {p}
                    </motion.button>
                  );
                })}
              </div>
            </fieldset>

            <label className="block">
              <span className="mb-1.5 flex items-center justify-between text-sm font-medium">
                Maximum budget <span className="text-primary-container">{formatINR(budget)}</span>
              </span>
              <input
                type="range" min={300} max={20000} step={100} value={budget}
                onChange={(e) => setBudget(Number(e.target.value))}
                className="w-full accent-[var(--color-primary-container)]"
              />
            </label>

            <AnimatePresence>
              {error && (
                <motion.p
                  role="alert"
                  initial={{ opacity: 0, y: -6 }} animate={{ opacity: 1, y: 0 }} exit={{ opacity: 0 }}
                  className="rounded-xl bg-error-container px-3.5 py-2.5 text-sm text-on-error-container"
                >
                  {error}
                </motion.p>
              )}
            </AnimatePresence>

            <MagneticButton className="w-full">
              <button type="submit" className="w-full rounded-2xl bg-primary-container px-5 py-3.5 font-semibold text-on-primary shadow-ambient transition-colors hover:bg-primary focus-visible:outline-2 focus-visible:outline-offset-2">
                Find gift ideas
              </button>
            </MagneticButton>
          </form>
        </section>
      )}

      {stage === "reveal" && !ready && (
        <div className="sr-only"><LoadingAnimation label="Ranking gifts" /></div>
      )}

      {stage === "results" && data && (
        <LayoutGroup>
          <section aria-labelledby="results-title">
            <FadeIn>
              <div className="flex flex-wrap items-end justify-between gap-4">
                <div>
                  <h1 id="results-title" className="text-3xl font-semibold tracking-tight text-on-surface">Your shortlist</h1>
                  <p className="mt-1 max-w-2xl text-on-surface-variant">{data.coach.opening}</p>
                </div>
                <div className="rounded-2xl bg-surface-container-lowest px-5 py-3 text-center shadow-ambient">
                  <AnimatedCounter value={data.recommendations.length} className="text-2xl font-semibold text-primary-container" />
                  <p className="text-xs text-on-surface-variant">gift ideas</p>
                </div>
              </div>
            </FadeIn>

            {data.recommendations.length === 0 ? (
              <p role="status" className="mt-10 rounded-2xl bg-surface-container-lowest p-6 text-on-surface-variant shadow-ambient">
                No gifts fit that budget. Try raising it a little.
              </p>
            ) : (
              <>
                <div className="mt-6 flex flex-wrap items-center gap-3">
                  <div role="group" aria-label="Filter by category" className="flex flex-wrap gap-2">
                    {categories.map((c) => (
                      <button
                        key={c}
                        aria-pressed={category === c}
                        onClick={() => setCategory(c)}
                        className={cn(
                          "rounded-full border px-3 py-1.5 text-sm transition-colors",
                          category === c ? "border-primary-container bg-primary-container text-on-primary" : "border-outline-variant bg-surface-container-lowest hover:border-primary-container",
                        )}
                      >
                        {c}
                      </button>
                    ))}
                  </div>
                  <label className="ml-auto flex items-center gap-2 text-sm text-on-surface-variant">
                    <ArrowUpDown size={16} aria-hidden /> Sort
                    <select value={sort} onChange={(e) => setSort(e.target.value as Sort)} className="rounded-xl border border-outline-variant bg-surface-container-lowest px-2.5 py-1.5 text-on-surface">
                      <option value="match">Best match</option>
                      <option value="price-asc">Price: low to high</option>
                      <option value="price-desc">Price: high to low</option>
                    </select>
                  </label>
                </div>

                <div className="mt-6 grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
                  <AnimatePresence mode="popLayout">
                    {shown.map((item, i) => (
                      <motion.div
                        key={item.name}
                        layout
                        initial={{ opacity: 0, scale: 0.96 }}
                        animate={{ opacity: 1, scale: 1, transition: { ...spring.stitch, delay: i * 0.07 } }}
                        exit={{ opacity: 0, scale: 0.96, transition: transition.exit }}
                      >
                        <ProductCard item={item} onOpen={setOpen} />
                      </motion.div>
                    ))}
                  </AnimatePresence>
                </div>

                {data.coach.warning && (
                  <FadeIn delay={0.3} className="mt-8">
                    <SmoothAccordion title="A note from the AI coach">{data.coach.warning}</SmoothAccordion>
                  </FadeIn>
                )}
              </>
            )}

            <div className="mt-10">
              <button
                onClick={() => { setStage("form"); setData(null); setCategory("All"); setSort("match"); setFormKey((k) => k + 1); }}
                className="rounded-xl border border-outline-variant bg-surface-container-lowest px-4 py-2.5 text-sm font-medium hover:border-primary-container"
              >
                Start a new search
              </button>
            </div>
          </section>

          <AnimatedModal open={!!open} onClose={() => setOpen(null)} title={open?.name ?? ""}>
            {open && (
              <div className="space-y-4">
                <div className="flex items-center gap-4">
                  <GiftVisual category={open.category} layoutId={`visual-${open.name}`} className="h-24 w-24 shrink-0" />
                  <div>
                    <p className="text-sm text-on-surface-variant">{open.category} · {open.match_label}</p>
                    <p className="text-lg font-semibold">{formatINR(open.price)}</p>
                  </div>
                  <div className="ml-auto flex items-center gap-1">
                    <ScoreRing value={open.match_score} size={60} />
                    <WishlistHeart item={open} />
                  </div>
                </div>
                <p className="text-on-surface">{open.description}</p>
                <div className="rounded-2xl bg-lavender p-4">
                  <h3 className="text-sm font-semibold">Why this fits</h3>
                  <p className="mt-1 text-sm text-on-surface">{open.why}</p>
                </div>
                <div className="rounded-2xl bg-lavender p-4">
                  <h3 className="text-sm font-semibold">Personal touch</h3>
                  <p className="mt-1 text-sm text-on-surface">{open.personalization}</p>
                </div>
                <dl className="grid grid-cols-2 gap-3 text-sm sm:grid-cols-3">
                  {([
                    ["Interests", open.interest_match], ["Occasion", open.occasion_match],
                    ["Relationship", open.relationship_match], ["Personality", open.personality_match],
                    ["Budget fit", open.budget_fit],
                  ] as const).map(([k, v]) => (
                    <div key={k} className="rounded-xl border border-outline-variant p-3">
                      <dt className="text-on-surface-variant">{k}</dt>
                      <dd className="font-semibold">
                        <AnimatedCounter value={v * 100} format={(n) => `${Math.round(n)}%`} />
                      </dd>
                    </div>
                  ))}
                </dl>
                <p className="text-xs text-on-surface-variant">Example idea from the seed catalogue. Price and availability are not verified.</p>
              </div>
            )}
          </AnimatedModal>
        </LayoutGroup>
      )}
    </div>
  );
}
