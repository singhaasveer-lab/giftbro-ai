# GiftBro: Image Sourcing and Licences

Status: strategy approved in principle; no assets shipped yet. `frontend/public/assets/` will be created with the first approved asset (it is web-served, so it stays empty until then).

## Rules
1. No hot-linked images, ever. The Stitch exports reference `lh3.googleusercontent.com` URLs; none of them are used.
2. Only: (a) original GiftBro artwork, (b) properly licensed photography, (c) retailer product images returned by a connected retailer API, shown only with the retailer named and under that retailer's terms.
3. Brand artwork and retailer product imagery are visually and structurally separate. Brand artwork is decorative (`aria-hidden`, no price, no buy action, never inside a product card). Retailer imagery lives only inside product cards, with a visible source line.
4. Decorative photography must not imply that an item exists or is available.
5. Every asset has a register row below before it is committed.

## Sourcing tiers
| Tier | Source | Licence | Status |
|---|---|---|---|
| 1 | Original artwork drawn in code (SVG) in the approved palette | Owned by the project | Direction sketch exists in the design specimen (scratchpad only) |
| 2 | Commissioned or self-shot still-life photography | Owned, with a signed release if commissioned | Not started |
| 3 | Stock photography (Unsplash, Pexels, or paid stock) | Unsplash/Pexels licence permits commercial use without attribution; record the photo URL, author and licence text at download | Candidate only; confirm each photo individually |
| 4 | AI-generated images | Only with a tool whose terms grant commercial rights; record tool, prompt and terms | Optional; the Stitch export image prompts must not be reused as alt text |
| 5 | Retailer product images | Retailer API terms; fetched at runtime, never stored in the repo | Blocked until a retailer adapter is live |

## Art direction
Sculptural still life: wrapped forms, satin ribbon, weathered ceramics, dried flowers, paper textures, soft directional light, palette from the six colours. Reference brief: `design-reference/award_winning_luxury_fashion_still_life_campaign_photography_for_high_end/` (art direction only, not an asset).

## Asset register
| File | Type | Source | Author | Licence | Date added | Used on |
|---|---|---|---|---|---|---|
| (none yet) | | | | | | |

Fill one row per asset: path under `frontend/public/assets/`, tier, source URL or "original", author, licence, date, and where it appears. Alt text describes the picture; decorative images use empty alt.

## Gift Reveal artwork (added with the reveal visual QA)

The Unfolding Gift Reveal uses six small SVG files in `frontend/public/reveal/`:
`ribbon-bow.svg`, `gift-box-lid.svg`, `paper-grain.svg`, `petal-sage.svg`, `petal-powder.svg`, `petal-cream.svg`.

- **Origin:** written by hand for GiftBro in this repository as plain SVG paths, gradients and one noise filter. No third-party image, stock asset, font or generated image is used, so there is no external licence to track.
- **Colours:** only the approved palette and its washes.
- **Purpose:** decorative packaging artwork. None of them depicts a product and none is ever used as a product image.
- **Delivery:** served locally by Next.js from `/reveal/...`. No hot-linking.

## Demo fixtures (visual testing only)

`frontend/lib/demo/revealFixtures.ts` holds three fixtures titled "DEMO gift idea A/B/C". They have no offers, prices, links or images. They are used only by `/demo/reveal`, which returns 404 unless the server is started with `GIFTBRO_DEMO_FIXTURES=1`. Every tile, the stage and the result cards carry a visible DEMO DATA label. The real discovery flow never imports them.
