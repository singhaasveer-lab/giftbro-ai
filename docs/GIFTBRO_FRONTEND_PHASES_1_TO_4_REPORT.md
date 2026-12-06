# Frontend transformation: Phases 1 to 4 report

Scope: frontend only. Python backend, SQLite and `design-reference/` untouched. No commits, no remote changes.

## Phase 1: tokens and typography
`app/globals.css` (new `@theme static` block), `app/layout.tsx` (Bodoni Moda with optical-size axis, IBM Plex Mono added; Playfair still loaded), `lib/motion-tokens.ts` (`gb` tokens). Legacy tokens kept; `--font-display` now resolves to Bodoni Moda. Verified in browser: all nine colour tokens, motion variables, Bodoni and Jakarta loaded, Plex Mono loaded on use.

## Phase 2: components (`frontend/components/gb/`)
Button, Chip (+removable, tag), Field, Surface (+lift), Modal (focus trap, Esc, return focus), motion wrappers (Rise, Stagger, KineticHeading, PriceTicker), Loading (SculptureStatus, BandSkeleton), Layout, ProductMedia (retailer images only, source-labelled), Artwork (brand art), Sculpture, Nav (pill tray + mobile bottom bar), Footer. Motion-Primitives used: TextEffect, InView, Magnetic, Tilt, AnimatedBackground.

## Phase 3: homepage
`app/HomeHero.tsx`, `HomeSections.tsx`, `ArtworkTilt.tsx`. No prices, retailers, ratings or product-like cards. Sculpture states on the homepage are real (backend health via new `GET /api/discover`, composer focus, route transition).

## Phase 4: /discover and price comparison
`ChatDiscover.tsx`, `RequirementPanel.tsx`, `ProductResultCard.tsx`, new `PriceBands.tsx`. All working behaviour preserved (existing suites pass). Prices appear only from backend offers.

## Not done / deferred
- Signature animation 2 (unfolding gift reveal) is NOT rebuilt yet; `components/gift/GiftReveal.tsx` is still the old version.
- Old files kept, unused: Header, Footer, MobileNav, Hero, Features, ui kit, old previews (`/chat`, `/studio`, `/dashboard`).
- `/studio` and `/dashboard` still show the old sample-data previews (Phase 5).
- Removed on purpose: header interest search with Ctrl+K (the homepage composer replaces it); `/chat` link in navigation.
