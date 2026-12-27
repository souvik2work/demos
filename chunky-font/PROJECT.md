# Chunky 3D display font

Status: **brief, waiting for go-ahead**. No glyphs drawn yet.
Working name: **Bhondu** (placeholder, check name is free before release)

## What the references show

| Reference | Take from it |
|---|---|
| Just Forever | Heavy slab-like weight, flared angled stems, tiny counters, tight fit, deep block shadow |
| Stay Epic | Soft rounded corners, hand-cut wobble, dark outline, halftone shadow |
| Peek a Boo | Tall narrow counters, bouncy baseline, mixed sizes, thin bevel edge |

## Proposed design

- Original letters drawn from scratch. References guide the mood only, no tracing.
- One heavy weight, soft corners, slightly wonky stems, narrow slit counters.
- Caps at full height. Lowercase slots hold a second, bouncier set of caps.
- Alternates rotate automatically so double letters (EE, OO) do not look cloned.

## Proposed files

| File | Use |
|---|---|
| Solid (OTF, TTF, WOFF2) | Main font, one colour |
| Shadow (OTF, TTF, WOFF2) | 3D block side, sits behind Solid in second colour |
| Outline (OTF, TTF, WOFF2) | Comic border layer |
| Tester page | Type text, pick colours, see layers |

Same spacing in all layers, so they stack exactly.

## Proposed characters

- A to Z in two sets, 0 to 9, common punctuation, ₹ $ € £ &
- Not in V01: accents, Devanagari

## Limits

- Fonts are flat shapes. Three-colour shading and halftone need layers or artwork.
- Warped words (arc, perspective) are done in the design app, not the font.

## Open questions

1. Style mix: blend of all three, or one leads?
2. True lowercase, or two sets of caps?
3. Use: personal, client or for sale?

## Change log

| Version | Date | Change |
|---|---|---|
| V00 | 2026-12-27 | Brief written from three references |
