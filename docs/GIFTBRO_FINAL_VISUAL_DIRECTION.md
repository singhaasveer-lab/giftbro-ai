# FINAL DECISIONS (supersede anything below that conflicts)

Status: design foundation APPROVED by the owner (typography, DESIGN.md contract, removal register, Stitch briefs); implementation on HOLD pending separate approval. Companion docs: `GIFTBRO_REMOVAL_REGISTER.md`, `GIFTBRO_STITCH_BRIEFS.md`. The authoritative design contract is the root `DESIGN.md`.

| Topic | Decision |
|---|---|
| Typography | Neither option as written. Hybrid: **Bodoni Moda** (display, italic accents) + **Plus Jakarta Sans** (body, UI, numerals, tabular-nums verified). Plus a minimal IBM Plex Mono for technical metadata only (timestamps, source IDs); no Space Mono, Syne or Playfair. Kinetic type for key headings and transitions Oversized serif headlines, selective italics, kinetic word/character reveals, controlled size contrast |
| Colour | Six approved primaries plus three washes: Sage Wash #E3E8E0, Burgundy Wash #EBDDE1, Powder Blue Wash #E7EFF5. No white, no Midnight Burgundy (#3D1825) |
| Lines | None. Only the functional keyboard focus ring. Stitch's `focus:outline-none` is not carried over |
| Imagery | Original artwork and licensed photography in `frontend/public/assets/`; no hot-links; register in `GIFTBRO_IMAGE_SOURCING_AND_LICENSES.md`; brand art kept separate from retailer product images |
| Homepage | No prices, retailers, ratings, availability or product-like cards until live retailers work. Original still-life artwork replaces the sample cards |
| Signature animations | All three preserved, each driven by real state (see DESIGN.md section 7) |
| Missing screens | Designed in Stitch from this system and the canonical references, then built in Next.js; see the screen map |
| Removal | See the removal register in `GIFTBRO_STITCH_SCREEN_MAP.md` section 7 |

# GiftBro: Final Visual Direction (recommendation)

Status: RECOMMENDATION awaiting approval. Nothing here has been implemented. The working frontend was not modified. Evidence for every claim is in `docs/STITCH_EXPORT_INVENTORY.md`.

## 1. The recommendation in one paragraph

Adopt **one canonical direction, "Sculptural Editorial"**: the *composition, typography and palette* of `the_gifting_edit_avant_garde_sculptural_homepage`, built on the *structural rules* (rounded surfaces, tinted ambient shadows, borderless layering, components) of `kinetic_editorial_gifting/DESIGN.md`, and driven by the *motion specification* `giftbro_ai_2.0_design.md_motion_specification.md`. Behavioural references come from the two GiftBro 2.0 exports (orb, price engine, assistant dossier). The still-life photograph is the art-direction brief for imagery. This is not a blend of two systems: the sculptural homepage already **is** this hybrid (Bodoni/Syne/Space Mono type, approved palette, rounded, shadowed, zero borders), and it contradicts only the older neo-brutalist DESIGN.md it descended from.

## 2. Why this direction

| Your requirement | How the direction meets it | Evidence |
|---|---|---|
| Sophisticated, artistic, distinctive, premium, expressive | Monumental Bodoni display type with italic contrast, ghosted glyph watermark, burgundy monolith panels, authored editorial voice | sculptural homepage screenshot and source |
| Approved six colours only | Sculptural homepage is the only export whose config contains all six | Inventory §6.1 |
| **No decorative lines, grids, dividers, repeated borders** | Sculptural homepage has **0** border utilities and **0** dividers; the bordered magazine version and the neo-brutalist DESIGN.md are rejected for this reason | Inventory §5 |
| Sculptural visual elements | Layered organic SVG forms (cream, powder blue, burgundy at low opacity), giant ghost "G", capsule cards | sculptural homepage |
| Beautiful still-life imagery | Still-life reference defines subject, light, surface and prop rules (§8) | still-life image |
| Asymmetric compositions | Staggered hero (text left, offset image right), featured-plus-stack "Curated Spread", offset monolith | sculptural homepage |
| Kinetic typography | Word/character staggered reveal from the motion spec; `heroFadeUp` staged entrance as precedent; Motion-Primitives `TextEffect` already installed | spec §3, magazine export |
| Interactive surfaces | Tilt, magnetic pull, spotlight on cards and buttons (Motion-Primitives `Tilt`, `Magnetic` already installed) | spec §5 |
| Motion-rich | Three signature animations plus tokens (§6) | motion spec |

Why **not** the alternatives:
- **Neo-brutalist Gifting Edit (magazine, console, DESIGN.md):** its identity is lines, grids, sharp frames and zero shadow. It cannot satisfy the no-lines rule without ceasing to be itself.
- **Original plum/champagne set:** palette is not the approved one; rounded gold-edged luxury reads more conventional than "avant-garde".
- **Kinetic 2.0 exports used as the visual canon:** closest to the motion goals and also borderless, but their surface (`#FFF9EE`) is not the approved Warm Cream, they use Playfair + Jakarta (more conventional than Bodoni), and their layouts are denser and less sculptural. They are the best *behaviour and layout* references for the assistant, not the visual canon.

## 3. Colour system (the six approved colours, with usage rules)

| Role | Colour | Use | Never |
|---|---|---|---|
| Canvas | Warm Cream Beige `#F2EBDD` | page background, large planes | pure white page backgrounds |
| Primary / monolith | Deep Burgundy `#592638` | headlines, primary buttons, full-bleed monolith panels, key focus | thin hairlines |
| Ink | Soft Charcoal `#29272B` | body copy, icons, text on powder blue | pure black |
| Metadata | Steel Grey `#68747E` | secondary text on **white or cream at 18 px+ / bold only** | small text on cream (4.03:1 fails AA) |
| Soft surface | Muted Sage Grey `#A3ADA3` | tinted planes at 20 to 30 % opacity, tag fills, resting tiles | text on cream (1.95:1), borders |
| Spark | Powder Blue `#C6D9E8` | AI activity, live-state badge, "lowest price" fill, selection highlight, orb glow | passive washes, text colour, edges |

**Derived tokens (need approval, because they are outside the six):** the sculptural export uses cream tints `#FAF4EA`, `#E8DECB`, `#E1D7C7`; the motion spec adds `#FFFFFF` (card paper) and **Midnight Burgundy `#3D1825`** (reveal theatre; cream on it is 13.06:1). Recommend allowing only *tints and shades of the six* (cream-50/200/300, burgundy-900) plus white, documented as derived, and nothing else.

## 4. Typography

Recommended (Option A): **Bodoni Moda** (display, italic for emphasis), **Syne** (UI and body), **Space Mono** (micro-metadata only).

| Role | Face | Rules |
|---|---|---|
| Display / hero / section titles | Bodoni Moda 600 to 700, tight tracking, uppercase and italic juxtaposition | display sizes only; high stroke contrast fails at small sizes |
| Body, UI, navigation, chat | Syne 400 to 500, 14 to 17 px | verify legibility in long chat text |
| Metadata, indexes, timestamps | Space Mono 12 px minimum (the exports use 10 px) | uppercase, letter-spaced, never for paragraphs |
| Prices and tables | Space Mono or tabular numerals | aligned columns; **verify Syne's numeral support** before relying on it |

**Option B (conservative):** keep Playfair Display + Plus Jakarta Sans. It matches the kinetic 2.0 exports and the frontend already built in Phase A (it would need only a palette change). Trade-off: less distinctive than Option A, which better serves "artistic, distinctive, expressive". **This is a decision for you** (§11).

Kinetic typography: hero headline revealed word by word (blur and rise, per spec 140 to 600 ms tokens), one italic accent word, scroll-triggered section titles, and a price count-up. Under reduced motion, all of it becomes an instant opacity fade.

## 5. Layout, shape and depth without lines

Rules for the **homepage** (and recommended app-wide):

- **No** decorative lines, `<hr>`, dividers, grid rules, boxed frames, repeated card borders, or underline rules.
- Separate content with **tonal planes** (cream, sage tint, white card, burgundy monolith), **scale contrast**, **generous space** and **soft tinted shadows**, not strokes.
- Asymmetric composition: offset columns (for example 7:5), elements overlapping planes, a ghost glyph or wordmark behind content, one oversized image bleeding off an edge.
- Shapes: large radii (pill for controls; 1.5 to 3 rem for surfaces) and organic SVG forms. No sharp-cornered boxes.
- Elevation: two-layer tinted shadow (burgundy 6 % + charcoal 4 %), frosted overlays for dialogs. No grey drop shadows.
- Data tables (price matrix) keep correct table semantics but are **visually** unruled: banded rows (cream/white tint), a powder-blue fill for the lowest price, spacing instead of rules.
- Allowed exceptions: **focus indicators** (functional, required for accessibility) and form-field affordance where an input must be visible; no decorative use.
- Verification: an automated check counts `border`/`divide`/`hr` on the homepage (target 0 decorative) plus a visual review.

## 6. The three signature animations (design plan; no export implements them fully)

### 6.1 Generative AI sculpture (the "orb")
- **Form:** a layered organic sculpture (three translucent SVG forms in cream, powder blue and burgundy, taken from the sculptural homepage) that morphs continuously and responds to state. Implementation: Motion path/transform animation of SVG forms with `spring-tactile` (220/26/0.9). Not WebGL; transform/opacity and path interpolation only.
- **States, mapped to real application states** (not simulated):

| Spec state | Visual | Real trigger in GiftBro |
|---|---|---|
| Idle | slow breathing, 4 s loop, 1.02 scale | no request in flight |
| Listening | 8 micro-bars reacting to input level | user is dictating (existing local mic meter) |
| Thinking | counter-rotating dual rings with chromatic drift (dossier references the rings) | message sent, requirement being parsed |
| Searching | expanding powder-blue sonar rings | the response says a retailer search ran (`searched = true`) |
| Responding | rhythmic glow synced to streamed text | reply being revealed |
| Error / offline | desaturation with amber pulse | request failed, **or no retailer integration connected** |

- Reference files: states from `giftbro_ai_2.0_kinetic_homepage_live_price_engine` (script), rings from `giftbro_ai_2.0_ai_gift_assistant_live_price_dossier`, form from `the_gifting_edit_avant_garde_sculptural_homepage`. **Original implementation required.**
- Reduced motion: a static sculpture with a state-coloured glow, no loops.

### 6.2 Unfolding gift reveal
- Follow the spec's six steps in a Midnight Burgundy theatre (about 1800 ms): dim to theatre, box slides in, ribbon de-tensions, lid elevates with a soft luminescence burst, three product pedestals float up (120 ms offset), affinity and price cards lock in.
- "Unfolding": wrapping paper opens as folded planes (CSS 3D transforms, transform and opacity only), art-directed from the still-life image: satin burgundy ribbon, kraft and cream paper.
- **Rules from the product:** it is data-gated (never delays results beyond data arrival), skippable with Escape, and the cards it reveals are **real results only**. With no results (for example no retailer connected) it must not run.
- Reference: choreography logic from the **original** `giftbro_ai_signature_gift_reveal_motion_experience` script (the only working timeline); the new exports describe but do not implement it. Visuals rebuilt.

### 6.3 Editorial live price comparison
- Layout: the sculptural "matrix" as the dedicated view and the kinetic "arbitrage" panel as the in-card expansion. Columns come from real offer data only (retailer, variant, listed price, offer price, shipping, availability, last checked, link).
- Motion: rows rank-shift on update (complex 600 ms), the lowest verified price carries a powder-blue badge and an animated savings count, timestamps show real "checked N min ago" with a stale state.
- **Content rules:** no invented retailers (the exports show Tata CliQ Luxury, Studio Direct and others that are not integrated), no "polling 120 s", "14 marketplaces" or "−12.5 %" figures unless computed from real data, and "cheapest" only between exact matches (existing backend rule).

## 7. Interactive surfaces
Card tilt with glare, magnetic primary buttons, spotlight following the pointer on feature planes, nav indicator that slides between items, chips that snap with a small elastic bounce. Pointer-only effects are skipped on touch and under reduced motion (already how the current motion layer behaves).

## 8. Imagery: "beautiful still-life" art direction
From the reference photograph: soft raking daylight on a cream plaster surface; layered gifts in kraft, cream and one dark green paper; flowing **burgundy satin ribbon** as the sculptural line; botanical accents (orchid, eucalyptus), a weathered stone vessel, cloth-bound books; shallow depth, matte textures.
- Palette harmony: strong for cream and burgundy; **missing the cool accents** (Powder Blue, Steel Grey). Grade or style some shots with a powder-blue backdrop or cool shadow to bring the palette in.
- Off-palette props (gold jewellery, emerald paper) should be used sparingly or avoided.
- Product cards never use mock or invented photography; imagery of real retailer products comes only from the retailer data. Marketing imagery needs **owned, commissioned or properly licensed** photography. The reference image's rights are unknown and it must not be shipped as an asset.

## 9. What must be removed or rewritten from the exports before use
Invented metrics (affinity, savings, resonance, delight rate), named personas and portraits, testimonials, "verified across N marketplaces", retailers not integrated, pseudo-technical filler ("neural", "arbitrage", "SHA-256", "ISSN", "protocol"), commerce actions (courier, dispatch, order, lock price), and the "© 2025 … Inc." line. Copy should state only what the product does.

## 10. Consequences for the existing frontend (not started)
Phase A tokens (plum, ivory, champagne; Playfair + Plus Jakarta) would be **replaced** by the approved palette and chosen type pairing. Component logic, the motion layer, the discovery flow and the proxy remain. Estimated change surface: tokens, fonts, homepage, reveal, orb (new), price comparison table, footer and nav styling. Phases and tests would be agreed after approval.

## 11. Decisions needed from you
1. **Typography:** Option A (Bodoni Moda + Syne + Space Mono) or Option B (Playfair Display + Plus Jakarta Sans)?
2. **Derived colours:** approve tints/shades of the six, white, and Midnight Burgundy `#3D1825` for the reveal theatre?
3. **Photography:** how will still-life imagery be sourced (commissioned, licensed, or AI-generated with confirmed rights)?
4. **Missing screens:** who designs Studio, Dashboard, recipient profiles, wishlist, auth, error/empty states and all mobile layouts in the chosen family?
5. **Copy:** confirm that invented metrics, personas and non-integrated retailer names are removed rather than kept as mock content.
