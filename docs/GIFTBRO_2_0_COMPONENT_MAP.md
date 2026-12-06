# GiftBro 2.0 — Component Map

Status: PLAN. Maps every reusable element found in the Stitch exports to a React component, its motion behaviour, its data source and its status relative to the existing `frontend/`.

Legend. Status: **EXISTS** (already in `frontend/`, needs restyle), **REWORK** (exists but must change substantially), **NEW**. Data: **API** (backend endpoint exists today), **PLAN** (needs backend work), **STATIC** (copy/content), **LOCAL** (browser only).

## 1. Layers

```
components/
  ui/        primitives, no motion logic (Button, Chip, Input, Badge, Card, Avatar, Icon, Skeleton)
  motion/    reusable animation wrappers (framework of the motion system)
  layout/    Shell, Header, MobileNav, Footer, CommandSearch, PageSection
  features/  product, assistant, reveal, studio, dashboard, recipients, occasions
app/         routes (server components; client islands only where needed)
```

## 2. Motion layer (`components/motion/`)

| Component | In Stitch as | Behaviour (Stitch spec) | Status |
|---|---|---|---|
| `PageTransition` | none (static pages) | enter-only fade/slide, 300 ms standard curve, via `template.tsx` | EXISTS (retune) |
| `FadeIn`, `SlideIn` | hover/entrance utilities | 300 ms standard, y 12 px | EXISTS |
| `StaggerContainer` / `StaggerItem` | card cascades | stagger ~60 ms; "complex" 750 ms for card cascade | EXISTS |
| `RevealOnScroll` | none (not in export) | once, margin -80 px | EXISTS |
| `AnimatedCard` (tilt) | "3D Tilt & Glare" | perspective 600, ±14°, scale 1.04, glare overlay following cursor; pointer-fine only | EXISTS (retune from ±6°, **add glare**) |
| `MagneticButton` | "Magnetic Pull" | factor 0.35, clamp ±18 px; pointer-fine only | EXISTS (add clamp) |
| `AnimatedModal` | Studio ritual modal, dossier modals | 300 ms standard, focus trap, Esc, scroll lock | EXISTS (restyle to plum panel with champagne inner border) |
| `AnimatedTabs` | Studio 4-step tab bar, playground tabs | shared-layout pill, roving tabindex | EXISTS (restyle) |
| `SmoothAccordion` | "AI Rationale Accordion" | whisper-quiet expand | EXISTS |
| `AnimatedTooltip` | hover hints | micro 150 ms | EXISTS |
| `AnimatedCounter` | affinity %, budget, stats | count-up, aria-label final value | EXISTS |
| `TextReveal` | hero headline (display italic accent) | per-word mask reveal | EXISTS |
| `ChatMessageAnimation`, `TypingIndicator`, `StreamedText`, `SuggestionChips` | assistant thread, "synthesizing" strip, refine chips | entrance, dots, progressive text, staggered chips | EXISTS (restyle) |
| `VoiceWaveform` | playground waveform / voice note | 10 bars; real mic level only on user action; static under reduced motion | EXISTS |
| `Shimmer` (AI thinking) | `animate-[shimmer…]` (keyframe missing in export) | 1.5 to 2.2 s loop, off for reduced motion | NEW |
| `GiftReveal` | Cinematic Spatial Unboxing Engine | 5 stages over 2400 ms (see section 4); data-gated; skippable | REWORK |
| `Glare` | tilt glare | radial gradient follows pointer | NEW |
| `LoadingAnimation` | "Simulating tactile sequence…" spinner | transform only | EXISTS |
| `AnimatedNavigation` | header nav with active pill | shared-layout pill; mobile drawer | REWORK |
| `ParallaxGlow` | blurred gradient blobs | tiny parallax, off for reduced motion | EXISTS (inside Hero) → extract |

Motion-Primitives candidates (after install docs are verified): text effects, tilt, magnetic, spotlight, animated background, in-view, morphing dialog/popover/transition panel. Each is adopted only where it replaces one of the components above without adding weight.

## 3. Layout components

| Component | Source | Notes | Status |
|---|---|---|---|
| `Header` | all screens | fixed 80 px, blurred ivory, wordmark, nav, `CommandSearch`, notifications, wishlist, profile chip | NEW |
| `MobileNav` | **missing in Stitch** (`hidden xl:flex`) | drawer with focus trap | NEW |
| `NavLink` + `LiveBadge` | "AI Assistant · Live" | badge only if the assistant is truly live | NEW |
| `CommandSearch` (⌘K) | header search | search gifts, recipients, occasions; keyboard accessible | NEW |
| `Footer` | all screens | columns, newsletter field, legal links; **text must be true** | NEW |
| `PageSection` | section headers with eyebrow | eyebrow label + Playfair headline | NEW |
| `AmbientGlow` | blurred blobs | decorative, `aria-hidden` | NEW |

## 4. Feature components

### 4.1 Product and recommendation
| Component | Stitch source | Data | Status |
|---|---|---|---|
| `ProductCard` (variants: grid, chat-inline, stage) | homepage, assistant, reveal, dashboard | API: `name, category, price, match_score, why, personalization` | REWORK |
| `AffinityBadge` / `AffinityGauge` | "98% Affinity", radial dial | API: `match_score` (label "Match", not "Resonance") | REWORK (`ScoreRing` exists) |
| `PriceTag` | ₹ values | API | NEW (formatINR exists) |
| `RationaleBox` | "Why Priya will love it" | API: `why` | NEW |
| `TagChips` | "Olive Wood Collar", "Tactile Ceramic" | API: category / interests | NEW |
| `ConceptBadge` | n/a (Stitch implies live products) | **required**: marks seed-catalogue items as "Example idea" | EXISTS (inline text) → component |
| `ProductVisual` | product photo area | placeholder tile for concept items; real image only when a provider supplies one | EXISTS (`GiftVisual`) |
| `WishlistHeart` / `SaveButton` | "Save to Wishlist" | LOCAL now, PLAN (server) later | EXISTS |
| `SelectForBox` | "Select for Box" | adds to bundle draft (a planning list, not a cart) | PLAN |
| `RetailerLink` | "Shop this gift", "Order…" in Stitch | **Replaces all commerce buttons.** Renders "View at <store>" only for `kind = product` with a fresh `verified_at`; otherwise "Search on <store>". Includes `rel`, disclosure for affiliate links | NEW |
| `CompareTray` + `CompareTable` | "Compare with…" | PLAN (compare endpoint) | NEW |
| `FilterBar` / `SortSelect` | results controls | client-side today | EXISTS |
| `ResultsBoard` | missing in Stitch | grid with layout animation | EXISTS (inside DiscoverFlow) → extract |

### 4.2 Gift reveal
| Component | Description | Status |
|---|---|---|
| `RevealStage` | dark plum stage, champagne inner border | REWORK |
| `RevealChoreography` | 5 stages: ribbon untie, wax-seal snap, lid lift, vapour mist, 3D float | REWORK |
| `RevealStepRail` | the five "Choreography 0X" tiles tracking progress | NEW |
| `PedestalCards` | three cards, centre lifted ("Prime Emotional Anchor") | NEW |
| `BudgetCapPill` | "Hamper total ₹X / ₹Y cap" with exact arithmetic | NEW (needs bundler logic) |
| `ReplayButton`, `SkipButton` | replay and skip | NEW |
| `SoundToggle` | "Spatial Foley" | **deferred**; opt-in only, off by default |

### 4.3 Assistant
| Component | Source | Data | Status |
|---|---|---|---|
| `ConversationList` | left rail ("Today", "Previous conversations") | PLAN (conversations) | EXISTS (preview) |
| `SessionButton` | "New Gifting Session ⌘N" | PLAN | NEW |
| `RecipientMemoryChips` | "Priya, Elena Vance…" | PLAN (recipients, consent) | NEW |
| `TasteScore` | "Tier 3 Concierge" | **remove or redefine**; no tier system exists | REMOVE |
| `ChatHeader` + `BudgetStepper` | "Curating for Priya", budget −/+ | PLAN/API | NEW |
| `MessageBubble` (user / assistant, editorial italic quote) | thread | PLAN (SSE) | EXISTS (restyle) |
| `InlineRecommendation` | product card inside thread | API | NEW |
| `ThinkingStrip` | "Synthesizing taste graph…" | streaming state | NEW |
| `RefineChips` | "Show more under ₹2,000", "+ Add handwritten card" | PLAN (refine API) | EXISTS (SuggestionChips) |
| `Composer` | text, attach, image, voice, send | PLAN | NEW |
| `TasteGraphPanel` | right rail: aesthetic vectors, distribution bars, memory note | PLAN (derived from profile) | NEW |
| `ConciergeActions` | Open Bundler, Send to Surprise Me, Save to Memory | PLAN | NEW |

### 4.4 Studio
| Component | Source | Data | Status |
|---|---|---|---|
| `StudioTabs` | 4 numbered steps | none | EXISTS (AnimatedTabs) |
| `BundleCoffer` + `BundleSlot` | 3 slots, remove | PLAN (bundler) | NEW |
| `BudgetTracker` | allocated vs target, remaining hint | PLAN; arithmetic in integer paise | NEW |
| `OptionCardGroup` | cushioning, wrap, seal, lettering | STATIC options | NEW |
| `ToneSelector` | emotional temperature | STATIC | NEW |
| `CardPreview` + `RegenerateButton` | poetic card prose | PLAN (message generator via Gemini) | NEW |
| `UnboxingTimeline` | 4 acts | STATIC | NEW |
| `ActionBar` | Preview Ritual / Save Spec / ~~Order~~ | Order, checkout, courier and delivery are **excluded** (owner decision); keep Preview, Save, Export bundle list | NEW (Order removed) |
| `RitualPreviewModal` | modal preview | AnimatedModal | NEW |

### 4.5 Dashboard and recipients
| Component | Source | Data | Status |
|---|---|---|---|
| `GreetingHero` | "Good evening, Elena…" | PLAN (user, occasions) | NEW |
| `IntelligencePulse` | dark panel with ring and stats | PLAN; **only real metrics** | NEW |
| `MilestoneCard` / `OccasionTimeline` | upcoming occasions | PLAN (occasions) | EXISTS (calendar preview) → rework |
| `CurationThreadCard` | live in-flight curations | PLAN | NEW |
| `RecipientDossierCard` | tastes, aversions, quirks | PLAN (recipients, consent) | NEW |
| `WishlistGrid` | saved gifts | LOCAL now → PLAN | EXISTS |
| `ActivityTimeline` | activity, deliveries, voice notes | PLAN (activity); delivery and voice are excluded | EXISTS (sample) → rework |

### 4.6 Marketing (home)
`HeroHeadline` (Playfair display with italic accent), `ConciergePrompt` (input, voice, shortcut chips), `HowItWorks` (3 cards), `ConversationDemo`, `CategoryTiles`, `StudioTeaser`, `OccasionStrip`, `Testimonials` (**only real ones**), `NewsletterCta` (needs a real backend and consent text).

## 5. UI primitives (`components/ui/`)

`Button` (primary plum pill, secondary champagne outline, ghost lavender hover), `Chip` (lavender; active plum + champagne border), `Input` (capsule, rose aura on focus, italic placeholder), `Select`, `Checkbox/Radio` ("gift ribbon" circular, animated fill), `Badge`, `Card`, `Avatar`, `Icon` (Material Symbols subset or Lucide), `Skeleton`, `ProgressBar`, `Toast`.

## 6. Reuse matrix

| Primitive | Home | Assistant | Reveal | Studio | Dashboard |
|---|---|---|---|---|---|
| Header/Footer | x | x | x | x | x |
| ProductCard | x | x | x | x (slots) | x |
| AffinityBadge | x | x | x | | x |
| Chip | x | x | | x | x |
| AnimatedModal | | | | x | x |
| AnimatedTabs | | | | x | x |
| Budget bar | | x | x | x | x |
| Timeline | | | x (steps) | x (acts) | x |
| Stagger/FadeIn | x | x | x | x | x |

## 7. Content and honesty rules per component
- `AffinityBadge` label is **"Match"** and shows `match_score` only. "Resonance", "Taste Match" and "Affinity" imply a measured emotional model that does not exist.
- `IntelligencePulse`, `Testimonials`, `Footer` claims and any counter show **real data or are omitted**.
- Privacy statements (encryption, "100% private", "zero-data resale") appear only once verified true; until then use neutral wording.
- No component renders a price, availability or product photo that the data source did not supply.

## 8. Accessibility requirements by component
Dialogs: role, label, focus trap, Esc, restore focus. Tabs: roving tabindex and arrow keys. Chat log: `role="log"`, polite live region, no animation that blocks input. Icons: decorative `aria-hidden` or labelled. Images: real `alt` (the exports' `data-alt` text is a starting point). Minimum text size 12 px. Touch targets at least 44 px. Every motion component honours reduced motion.
