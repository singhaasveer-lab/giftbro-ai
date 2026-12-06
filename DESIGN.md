---
name: GiftBro Sculptural Editorial
status: approved design foundation; implementation on hold until separate approval
colors:
  cream: "#F2EBDD"          # Warm Cream Beige, canvas
  burgundy: "#592638"       # Deep Burgundy, headlines, monoliths, primary actions
  charcoal: "#29272B"       # Soft Charcoal, body text, icons
  steel: "#68747E"          # Steel Grey, large or bold text only (4.0:1 on cream)
  sage: "#A3ADA3"           # Muted Sage Grey, tinted planes, tags
  powder: "#C6D9E8"         # Powder Blue, AI activity, selection, lowest-price badge
  sage-wash: "#E3E8E0"      # derived: calm surfaces
  burgundy-wash: "#EBDDE1"  # derived: warm surfaces
  powder-wash: "#E7EFF5"    # derived: cool / AI-context surfaces
typography:
  display: { family: "Bodoni Moda", weights: [400, 500, 600, 800], italic: true, opsz: auto }
  body: { family: "Plus Jakarta Sans", weights: [400, 500, 600, 700], italic: true }
  mono: { family: "IBM Plex Mono", weights: [400, 500], use: "technical metadata only: timestamps, source/provider IDs, units, SKU" }
rounded: { card: 34px, pill: 999px, panel: 28px }
motion: { micro: 140ms, standard: 280ms, complex: 600ms, cinematic: 1800ms, ease: "cubic-bezier(0.16,1,0.3,1)", spring: { stiffness: 220, damping: 26, mass: 0.9 } }
---

# GiftBro Design System

This is the project's own design contract. The files under `design-reference/` are untouched Stitch exports and remain references only.

## 1. Brand and style
Sculptural editorial: oversized serif headlines, calm tonal planes, soft tinted shadows. Sophisticated, artistic, expressive, never technical. **No decorative lines, borders, dividers, rules, visible grids or repeated outlines.** Structure comes from colour planes, space and scale. The only permitted line is the keyboard focus ring (2px burgundy, 3px offset), because it is functional.

## 2. Colour
Six primaries plus three derived washes. Nothing else: no white, no Midnight Burgundy, no extra accents.

| Token | Hex | Use | Contrast |
|---|---|---|---|
| cream | #F2EBDD | page canvas | charcoal 12.5:1 |
| burgundy | #592638 | headlines, primary buttons, monoliths | cream 10.1:1 |
| charcoal | #29272B | all body text and icons | cream 12.5:1 |
| steel | #68747E | large (24px+) or bold (700, 18.5px+) secondary text only | 4.0:1 on cream, 3.6 to 4.1 on washes |
| sage | #A3ADA3 | tinted shapes, tags (charcoal text on top) | charcoal 6.4:1 |
| powder | #C6D9E8 | AI activity, selected state, lowest-price badge (charcoal text) | charcoal 10.2:1 |
| sage-wash | #E3E8E0 | resting cards, nav tray, inputs | charcoal 11.9:1, dE vs cream 5.6 |
| burgundy-wash | #EBDDE1 | quiet emphasis bands, warm sections | charcoal 11.3:1, dE 10.4 |
| powder-wash | #E7EFF5 | AI context, price panel | charcoal 12.7:1, dE 11.6 |

Rules: washes are surfaces only, never text or meaning on their own. Text on cream or a wash is charcoal or burgundy. Steel never carries small text. Sage and powder are never text colours on cream (1.95:1 and 1.22:1). Light text (cream) goes only on burgundy or charcoal.

## 3. Typography (decision: hybrid, one pairing)
- **Bodoni Moda** (variable, weights 400 to 900, true italic, optical size axis) for display and headlines.
- **Plus Jakarta Sans** (200 to 800 plus italic) for body, labels, buttons, numerals.
- **IBM Plex Mono** (400, 500), minimal, for technical metadata only: "checked 4 min ago" timestamps, provider/source identifiers, units, SKU or reference codes. 12 to 13px, always charcoal (12.5:1 on cream); steel is not used for mono. Never for headings, buttons, prices or running text, and never more than one mono element per card.
- **Hero watermark "GIFTBRO"** (decorative, `aria-hidden`, one continuous line at every width, translucent burgundy on cream; the only place Noto Serif Display is used):
  - **Below 1024px (phones and tablets):** Noto Serif Display 700 at `font-stretch: 62.5%`, 25.4vw, letter spacing 0, no transform. Noto Serif Display is a variable font with a real width axis (62.5 to 100) and weights 100 to 900, loaded through `next/font` (self-hosted at build, no Google request at runtime, size-adjusted fallback so there is no layout shift). The width axis redraws the letters; it is not a CSS transform. Measured honestly, it narrows stems and counters in proportion to the width (about 17%), so it is a built-in width setting, not extra stem compensation. The word spans about 97% of the viewport at every width, so it is never cropped. Opacity 8.5% below 640px and 5.5% from 640px.
  - **From 1024px (desktop):** the original Bodoni Moda 700, 24vw, letter spacing -0.04em, 5.5% opacity, centred on the hero with the slight edge crop of the G and O. Unchanged.
  - **Never:** `scaleX` or any horizontal compression, or tight negative tracking, to make the word fit. Breakpoint: below 1024px (max 1023px) is Noto, 1024px and up is Bodoni.
- **Not used:** Space Mono, Syne, Playfair.
- Kinetic typography applies to important headings and transitions only (hero, section headings, reveal titles), never to body text or live data.

Scale: display XL 160 to 226px weight 800, tracking -0.045em; italic accent 96 to 126px weight 400 to 500; headline 56 to 72px weight 600; body large 19px; body 16px; interface label 13 to 14px weight 700, uppercase, +0.06em. Italics are selective: one italic phrase per headline, used for emphasis or tone. Numerals (prices later) use Plus Jakarta Sans with `font-variant-numeric: tabular-nums`; verified in Chromium that digits are equal-width. Fonts are self-hosted through `next/font`, not hot-linked.

## 0. Authority
This file is the single source of truth for GiftBro's visual identity. Every component and screen must follow its colour tokens, typography, spacing, layout, component styles, interaction states, motion, responsive and accessibility rules. No other design system, token set or ad-hoc styling may be introduced. A change to the look is a change to this file first.

## 4. Layout
Invisible 12-column layout; asymmetric compositions; generous space (section padding 96px, gutter 72px desktop, 16 to 24px mobile). Scale contrast does the work of hierarchy.

### Spacing scale
4, 8, 12, 16, 24, 32, 48, 72, 96, 144 px. Section vertical padding 96px (desktop), 64px (tablet), 48px (mobile). Card inner padding 34px / 28px / 22px. Gap between cards 18px.

### Responsive rules
| Breakpoint | Width | Rules |
|---|---|---|
| Mobile | 360 to 767 | single column; gutter 16px; display XL scales to 25vw max 112px, italic accent 14vw; nav collapses to a bottom pill bar; composer sticks above the safe area; brief becomes a bottom sheet |
| Tablet | 768 to 1199 | 8-column; gutter 32px; two-column results; brief as a slide-over panel |
| Desktop | 1200 to 1599 | 12-column; gutter 72px; three-column discovery (history, chat, brief) |
| Wide | 1600+ | content max-width 1440px, centred; background planes extend |
No horizontal scroll at any width. Touch targets 44px minimum. Artwork crops from the right on narrow screens; it never overlaps text.

## 5. Surfaces, shape and elevation
Cards 34px radius, panels 28px, controls fully pill. Elevation is a two-layer tinted shadow (burgundy 7% plus charcoal 6%); the "lift" variant is burgundy 18%. No outlined states: hover, selected and focus are expressed by fill change, shadow, or the focus ring.

## 6. Components
Pill nav in a sage-wash tray with burgundy active pill; burgundy capsule composer with powder action button; wash cards; chips (sage-wash resting, burgundy removable, powder selected); inputs on sage-wash; band rows for price comparison (powder-wash row for lowest verified price).

### Interaction states (all components)
| State | Expression (no outlines) |
|---|---|
| Rest | wash fill or cream, resting shadow |
| Hover (fine pointer) | shadow lifts one step, fill deepens one step (sage-wash to sage 40%), 140ms |
| Pressed | scale 0.98, shadow flattens, 140ms |
| Focus-visible | 2px burgundy ring, 3px offset (the only line permitted) |
| Selected | powder fill with charcoal text, or burgundy fill with cream text |
| Disabled | 45% opacity, no shadow, `aria-disabled` |
| Loading / searching | sculpture searching state or in-place band fill; never a spinner |
| Error | burgundy-wash band with burgundy text and an icon; message in plain words |
| Empty / not connected | calm wash panel, honest explanation, one action |

## 7. Motion
Tokens: micro 140ms, standard 280ms, complex 600ms, cinematic 1800ms; ease `cubic-bezier(0.16,1,0.3,1)`; spring stiffness 220, damping 26, mass 0.9. Kinetic type: lines rise 34px with 10px blur-to-sharp, staggered 120ms, words or characters 25 to 40ms inside a line (Motion-Primitives TextEffect). `prefers-reduced-motion`: opacity fades only, 140ms, no movement or blur.

### Signature animations (all three preserved; every state is driven by real app state)
1. **Generative AI sculpture** (hero and chat companion): three layered organic forms plus one orbit trace. States: idle (slow breathing, 6s), listening (forms lean toward the composer, orbit slows), thinking (forms morph between two path sets, orbit speeds up), searching (orbit dot travels, powder halo pulses once per provider request), responding (forms settle, burgundy core brightens), error (desaturates, stops). Morphing between SVG paths, not scale/opacity toggles.
2. **Unfolding gift reveal** (paper-engineering): six steps on a sage-wash or charcoal stage (no new colours): paper folds open along fold planes, lid lifts, ribbon unties, tissue layers fall away, the verified result card rises, details settle. Built from the approved palette and washes only. Reveals a real recommendation, never a sample.
3. **Editorial live price comparison**: banded rows (no rules) fill in as each connected retailer responds; the lowest verified price row takes the powder-wash fill with a powder badge; every row shows retailer name, price as returned, and "checked N min ago". Only identical products are compared. Without connected retailers it shows the honest not-connected state; it never shows invented numbers.

No generic spinners or skeleton loaders: waiting states use the sculpture's searching state.

## 8. Imagery
Original GiftBro artwork and licensed photography only, stored locally in `frontend/public/assets/`. No hot-linked images. Brand artwork never appears inside product cards and never implies availability; retailer images appear only with the retailer named. Register and licences: `docs/GIFTBRO_IMAGE_SOURCING_AND_LICENSES.md`.

## 9. Content rules
Show only what the product actually does or verified data. Removed and prohibited: invented statistics, fictional testimonials, invented personas presented as users, unverified product claims, fake retailer integrations, delivery, order, payment or courier claims, invented prices, ratings or availability. Until live retailers work, the homepage contains no prices, ratings, retailers or product-like cards.

## 10. Accessibility
Body text 4.5:1 minimum; visible focus ring on every control; touch targets 44px; reduced-motion support; meaningful alt text (describe the picture, never the generation prompt); decorative artwork `aria-hidden`.
- **Recommendation dialog (Gift Reveal):** `role="dialog"`, `aria-modal`, named "Your gift recommendations", described by an Escape hint. Everything behind it is `inert` while it is open (not focusable, not clickable, absent from the accessibility tree); Tab and Shift+Tab are trapped and a `focusin` guard returns focus if it escapes. **Escape closes it at any time** (playing or completed): it stops the animation, never skips, restarts or navigates, and no recommendation is removed. Focus returns to the element that opened it, or to the Recommendations heading when nothing was focused. Screen readers get one polite announcement when it opens and one when it is ready, not one per stage.
- **Rate limit (HTTP 429) on Discover:** message "You're making requests a little too quickly. Please wait before trying again." with a live countdown from `Retry-After`, then a "Try again" button. The conversation, search brief and unsent text are preserved, controls are disabled while waiting, and nothing is retried automatically. Screen readers hear the message once and a polite update about every 10 seconds. HTTP 503 ("GiftBro's assistant is temporarily unavailable. Please try again later.", global AI budget) has no countdown and no reset time. The individual daily AI allowance shows "You've reached your daily GiftBro AI limit. Your allowance will reset at the displayed time." with "Resets at <time>" in the visitor's local time zone (never a time that is missing, past or implausible; then it says "Please try again later."). See `docs/RATE_LIMITING.md`.


## 11. Implementation notes (added during Phases 1 to 4)
- Token names in code: `cream`, `burgundy`, `ink` (= Soft Charcoal #29272B), `steel`, `sage`, `powder`, `sage-wash`, `burgundy-wash`, `powder-wash`; fonts `font-editorial`, `font-ui`, `font-meta`. Legacy tokens remain until the remaining screens migrate.
- The lowest verified price row uses the full **Powder** fill (not Powder Wash): Powder Wash is visually indistinguishable from Sage Wash (dE ~ 3), so it could not mark a row.
- Large display prices (hero price, budget) use Bodoni Moda with tabular figures for table cells; row prices use Bodoni at 20px. Prices appear through the PriceTicker, never counting up from zero.
- `/lab` is a development-only component page (404 in production builds).
- Sculpture states are driven by: homepage (backend health, composer focus/text, route transition) and /discover (composer focus, request in flight with or without a brief, reply arrival, request failure).
