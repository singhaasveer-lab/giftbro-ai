# Accessibility: manual testing guide

**Status: none of this has been performed.** No screen reader, real browser zoom or text setting, Windows contrast theme, or user of assistive
technology has tested GiftBro. The automated checks (`frontend/e2e/accessibility*.spec.ts`) **simulate** some of these conditions and support an
engineering goal of WCAG 2.2 AA. They are not a certification or a conformance claim. The older, longer NVDA script for the discovery pages is
`docs/NVDA_MANUAL_TEST_CHECKLIST.md`.

## 0. Before you start (about 10 minutes)

1. Use a throw-away account database so real data is never touched. In PowerShell, from the project folder:
   ```powershell
   $env:GIFTBRO_ACCOUNTS_DB = "$env:TEMP\giftbro-manual-test.db"
   .\venv\Scripts\python.exe -m uvicorn api:app --host 127.0.0.1 --port 8000
   ```
2. In a second window: `cd frontend; npm run build; npm run start`, then open `http://127.0.0.1:3000`.
3. Create an account. Turn on memory and reminders under Dashboard, Privacy.
4. Add: a recipient "Mum" with a birthday five days from now and memory on; one gift in history; one wishlist item (save an idea about Mum from Discover so it has explanations); one bundle (build it in the Bundler
   and save); in the calendar use Mum's birthday with a 7-day reminder.

For every line record **Pass / Fail / Note**, with date, tester, and the versions of Windows, Chrome and NVDA. A fail needs: page, steps, what
happened, what was expected.

## Screens to cover in each section

Home · Dashboard (overview and reminders) · Recipients · Gift memory · Gift history · Wishlist · Bundles · Calendar (all four views and both
dialogs) · Privacy · Discover (recipient selection, profile preview, chat, ideas, memory proposals, plan offer, gift reveal) · Bundler · Studio
(both tabs) · sign-in.

## 1. NVDA with Chrome

Start NVDA (Ctrl+Alt+N). Keys: H headings, D landmarks, F form fields, B buttons, Tab, Insert+Space toggles browse/focus mode, Insert+F7 lists elements.

| # | Do | Expect |
|---|---|---|
| 1 | H through each page | one level-1 heading; no skipped levels; names make sense out of context |
| 2 | D through landmarks | banner, navigation, main, footer |
| 3 | Insert+F7, list buttons and links | no unnamed items; repeated actions say what they act on ("Edit Mum") |
| 4 | Dashboard section buttons | current one announced as current page; moving between them is understandable |
| 5 | Calendar and Studio tabs | "tab, selected, 1 of 4"; arrows switch; panel content follows |
| 6 | Month grid | entered in focus mode; a day reads full date, "today" and occasion names; month change and selected day announced once |
| 7 | Occasion, gift, wishlist, move-to-history forms | label, hint and error read; focus goes to the first invalid field |
| 8 | Any dialog | name announced; browse mode cannot reach the page behind; Escape closes; focus returns, or lands on the page heading |
| 9 | Save, snooze, dismiss, delete, replace a gift, save an idea | the result is announced **once** (check carefully for none, or twice) |
| 10 | Two-step delete | question and "Yes"/"No" understandable; focus starts on "No" |
| 11 | After a delete, status change or removed card | NVDA reads a sensible heading or item, not the top of the page |
| 12 | Bundler | price fields name their gift; invalid price explains itself; totals updates are useful, not chatty |
| 13 | Studio | component fields give number and amount; removal announced; message draft is editable |
| 14 | Discover recipient selection and preview | chips, preview content and consent explanation read before the "use" button |
| 15 | Discover chat | new replies announced; typing animation not read letter by letter |
| 16 | Memory proposals | quote, kind and actions in order; after Save or Dismiss focus returns to the section heading |
| 17 | Rate-limit notice (send many messages quickly) | message once; time announced about every ten seconds; "You can try again now" |
| 18 | Privacy page | each consent reads its title and full explanation with the checkbox; the storage explainer opens and reads, including the Backups entry |
| 19 | Delete a recipient (use a spare one) | the dialog announces its name; every count is read with its type; the backup notice is read; the delete button is announced unavailable until the box is ticked |
| 20 | In that dialog, add a wishlist item for them in another tab, then confirm | the "records changed" error is announced, new counts can be read, the box is unticked |
| 21 | After deleting | the result is announced once; focus is on the Recipients heading |

## 2. Keyboard only (unplug or ignore the mouse)

| # | Do | Expect |
|---|---|---|
| 1 | Tab from the address bar | "Skip to content" first, and it works |
| 2 | Tab through every screen | order matches what you see; **focus ring always visible**, also on burgundy panels and in dialogs |
| 3 | Complete the ten-step birthday plan (calendar to recorded gift) | possible without the mouse |
| 4 | Date fields, selects, checkboxes, radio buttons | usable with arrows and Space |
| 5 | Dialogs | focus stays inside; Escape closes; focus returns |
| 6 | Tabs and month grid | arrows, Home, End, Page Up and Down as described on screen |
| 7 | After deleting, dismissing, saving, moving | focus is somewhere sensible and visible |
| 8 | Sticky header and bottom bar (narrow window) | the focused control is never hidden behind them |
| 9 | Delete a recipient: open, tick, cancel, then delete | all possible by keyboard; cancel returns to the Delete button; deleting leaves focus on the heading |

## 3. Browser zoom, 200% and 400%

Window 1280 px wide; Ctrl and plus to 200%, then 400% (Ctrl+0 resets).

| # | Expect |
|---|---|
| 1 | no sideways scrolling on any screen |
| 2 | nothing clipped, overlapping or unreachable; the header and bottom bar do not cover content |
| 3 | dialogs scroll and Close stays reachable |
| 4 | month grid: numbers and occasion markers legible at 400% |
| 5 | filters, tables of totals and long names wrap cleanly |
| 6 | the delete-recipient dialog: counts, notice, tick box and both buttons reachable by scrolling at 400% |

## 4. Text-only enlargement

Chrome: Settings, Appearance, Font size "Very large"; then also Settings, Appearance, Customise fonts, font size 32. Zoom stays 100%.

| # | Expect |
|---|---|
| 1 | text actually grows (report any that stays the same size) |
| 2 | no overlap, clipping or sideways scrolling; buttons grow with their labels |
| 3 | the top navigation wraps or switches to the bottom bar and stays usable |

The automated test only enlarges the root font size to 200%; Chrome's own setting also changes layout breakpoints, so check it by hand.

## 5. Reduced motion

Windows: Settings, Accessibility, Visual effects, **Animation effects off**. Reload.

| # | Expect |
|---|---|
| 1 | page transitions, cards and tabs do not move |
| 2 | the home sculpture, Discover sculpture and gift reveal are still or instant; nothing essential is lost |
| 3 | chat replies appear without a long typing effect; countdowns still update |

## 6. Windows high contrast

Windows: Settings, Accessibility, **Contrast themes**; try "Aquatic" and "Desert". Reload.

| # | Expect |
|---|---|
| 1 | all text readable; no text lost on images or gradients |
| 2 | buttons and fields have visible edges |
| 3 | current dashboard section, selected tab, selected day, today and pressed chips are distinguishable |
| 4 | focus ring visible everywhere |
| 5 | checkboxes, radios, selected recipient and disabled controls are distinguishable |
| 6 | icons that carry meaning are visible |

The automated test uses Chrome's forced-colours emulation, which differs from real themes.

## Gaps found by the pre-launch audit (not yet checked by a person)

| Area | Check |
|---|---|
| Speech input (Voice Access) | some buttons have a spoken name that does not contain their visible words ("Gift history" is named "See gifts for ..."; "Mark handled" is named "Mark ... as handled"); say the visible words and see whether each works. Automated rule `label-content-name-mismatch`: bundler, calendar, gift memory, overview, wishlist |
| Real contrast theme | the decorative GiftBro lettering must not appear over text (it is now removed in forced colours) |
| Expired session | with NVDA, "Your session has ended. Please sign in again." is announced and focus is somewhere sensible |
| Chat transcript | it can be focused and scrolled with the keyboard |
| Long names | a very long name or title wraps without becoming hard to read, at 320px and 400% zoom |
| Page not found | heading and both links are announced |
| Non-English text | Hindi or other scripts typed into names, notes and titles are read and displayed correctly (the chat itself understands English only) |

## Added by launch hardening (not yet checked by a person)

| Check with | Expect |
|---|---|
| NVDA, Chrome | when the service is busy, "temporarily unavailable" and the wait are announced once, and the typed message is still in the box |
| Keyboard only | `/discover/legacy` lands on Discover with focus in a sensible place |
| 200% and 400% zoom | sign-up, sign-in and reset forms need no sideways scrolling |
| Sign-up | there is no privacy notice or terms link yet; check its wording and position when added |

## Known open questions for a human

- Whether success messages announce once with NVDA (they sit in an always-present polite region).
- Disabled controls rely on reduced opacity; saved-idea buttons are marked unavailable but stay focusable: is that clear?
- Contrast of non-text elements (focus rings, field edges, icons) and of text over images is not measured automatically.
- WCAG 2.2 items judged by inspection only: focus not obscured, dragging, consistent help, redundant entry, accessible sign-in.
- Plain-language review of the consent wording (`docs/ACCOUNTS.md` section 9e).
- Testing with people who use assistive technology.
