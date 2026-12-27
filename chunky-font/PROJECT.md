# Chunky 3D display font

Status: **V01 built**. Personal use for now.
Working name: **Bhondu** (placeholder, check name is free before release)

## What the references show

| Reference | Take from it |
|---|---|
| Just Forever | Heavy slab-like weight, flared angled stems, tiny counters, tight fit, deep block shadow |
| Stay Epic | Soft rounded corners, hand-cut wobble, dark outline, halftone shadow |
| Peek a Boo | Tall narrow counters, bouncy baseline, mixed sizes, thin bevel edge |

## design

- Original letters drawn from scratch. References guide the mood only, no tracing.
- One heavy weight, soft corners, slightly wonky stems, narrow slit counters.
- Caps at full height. Lowercase slots hold a second, bouncier set of caps.
- Alternates rotate automatically so double letters (EE, OO) do not look cloned.

## files

| File (OTF, TTF, WOFF2 in `fonts/`) | Use |
|---|---|
| Bhondu-Solid | Letter face, top layer |
| Bhondu-Edge | Thin rim around the face (added in V01, needed for the line in Stay Epic and the bevel in Peek a Boo) |
| Bhondu-Shadow | 3D block side, drops down and right |
| Bhondu-Outline | Border around everything, bottom layer |
| `Bhondu-fonts.zip` | OTF and TTF, for install |
| `index.html` | Tester page: type, colour, layers, dots, PNG |

Stack from bottom: Outline, Shadow, Edge, Solid. Same text, size and position. Widths and kerning match in all layers.

## Characters

- 108 glyphs. Caps in two sets, 0 to 9 in two sets, punctuation, ₹ $ € £
- Repeated letters swap sets by themselves (`calt`). `ss01` turns on the bouncy set.
- Not in V01: accents, Devanagari, < > { } | \ ^ ~ `

## Limits

- Fonts are flat shapes. Three-colour shading and halftone need layers or artwork.
- Warped words (arc, perspective) are done in the design app, not the font.

## Decisions

- Equal blend of all three references
- Two sets of caps, no real lowercase
- Personal use. One web search found no font named Bhondu. Not a trademark check.

## Rebuild

`pip install fonttools brotli shapely numpy`, then `python3 source/build.py`.
Letters: `source/glyphs.py`. Shadow depth, spacing, bounce: top of `source/build.py`.

## Change log

| Version | Date | Change |
|---|---|---|
| V00 | 2026-12-27 | Brief written from three references |
| V01 | 2026-12-27 | Font drawn and built in 4 layers, tester page added |
