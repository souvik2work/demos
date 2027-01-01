# Wardrobe app

Status: **web app V04 live (private), waiting for clothes photos** | Updated: 2026-12-29

## Decided
| Topic | Decision |
|---|---|
| Platform | Web app first. Android + iOS after the web version is final |
| Adding clothes | Owner sends photos in chat. Claude tags them and updates the library |
| Features | Outfit builder, outfit suggestions, wear + laundry log, packing + shopping lists |
| Excel | Not wanted |
| People | Men and Women, plus items for both. Filter at the top |
| Accessories | Own section inside Wardrobe, for men and women |
| Hosting | Private claude.ai page (slug `e6d0fd5d-b97c-4a81-a1a6-98a2042b880d`) with its own database and photo storage. This repo is public: code only, no clothes photos or wardrobe data |

## Open
- Real clothes photos, then clear the samples
- Go-ahead for Android + iOS once web is final

## NFC tags (chosen, not built yet)
- Sew-in PPS laundry buttons with NTAG213 chip, 15 mm, one per piece. Not paper or PVC stickers
- Wash: fine up to the tag's rating. Iron: go around the button, never on it
- Plan: each tag holds a private app link with a tag number (like `#tag-01`). Phone tap opens that piece, then one tap for Worn or Laundry. App maps tag number to item
- To test first: does a phone tap open the right piece in the claude.ai page
- RFID basket reader: not chosen. Needs own backend

## Data (database collections)
| Collection | Holds |
|---|---|
| `items` | name, type, who (Men / Women / Unisex), colour, hex, pattern, fabric, occasions[], seasons[], brand, size, price, bought, notes, photo (asset id), wears[] (dates), since (wears since wash), status (clean / laundry), iron, repair, at (milliseconds, used for "unused"), sample |
| `looks` | name, occasion, who, items[] |
| `plans` | date, name, who, items[], worn |
| `trips` | name, from, to, who, items[{id, packed}], extras[{name, packed}] |
| `shop` | name, price, done, at |

## Look
- Chic and minimal: black on white, serif titles, thin lines
- Today: a body sketch. Swipe the top or the bottom to change it. Shoes, layers and accessories sit at the sides, tap to put on or take off

## Symbols on each piece
| Symbol | Means | Set by |
|---|---|---|
| Wash tub | In laundry | Auto after enough wears, or by hand |
| Iron | Needs ironing | Auto after washing (shirts, kurtas, trousers, sarees, dresses...), or by hand |
| Number in circle | Days worn since last wash | Auto |
| Needle | Needs repair, never suggested | By hand |
| Clock | Not worn in 60 days | Auto |

Tapping a symbol above the wardrobe grid filters by it.

## Behaviour
- Wears before laundry: shirts and tops 1, trousers 3, jeans 5, jackets 5 to 6. Shoes and most accessories never
- Suggestions use clean items only, match occasion + season + colour, prefer items not worn lately
- Season is automatic by month: Mar to May summer, Jun to Sep monsoon, Oct to Feb winter
- Item types live in `T` in `index.html`

## Item fields
- Seen from photo: type, colour, pattern, fabric (guess), sleeve/fit, season, occasion
- Only owner knows: brand, size, price, purchase date (optional; price is needed for cost per wear)
- App tracks: clean / worn / in laundry, wear count, last worn

## Build phases
Phases 1 to 5 done in V01. Phase 6 not started.

1. Library: browse, filter, search, item page, edit tags
2. Wear + laundry log, cost per wear, unused clothes
3. Outfit builder + calendar
4. Suggestions by occasion, season, clean items, not recently worn
5. Packing + shopping lists
6. Android + iOS (needs own backend, data moved from the web version)

## Rules
- Clothes photos and wardrobe data never go in the public repo
- Update this file with every project change

## Change log
- 2026-12-29: Project started, requirements captured
- 2026-12-29: V01 built: phases 1 to 5, Accessories section, Men / Women filter, 28 sample items
- 2026-12-29: V02 (`index.html`, V01 kept in `versions/index_V01.html`)
  - New minimal look
  - Removed: season picker and Keep button on Today, sample banner, summary figures, cost bars, item counts, wear counts on cards
  - Tucked away: filters, extra item fields, wardrobe gaps
  - Fixed: Looks page opened half-scrolled
- 2026-12-29: V03 (V02 kept in `versions/index_V02.html`)
  - Removed the Wear section
  - Added symbols on each piece: laundry, ironing, days worn, repair, unused
  - Cost per wear stays on each item's page
  - Fixed: undo message vanished when an item sheet refreshed
- 2026-12-29: V04 (V03 kept in `versions/index_V03.html`)
  - Today shows the outfit on a generic body sketch (`HALF`, `POS` and `worn` in `index.html` place each type)
  - Swipe or use arrows for top and bottom. Dresses, sarees and sets are in the top row and hide the bottom
  - Tap shoes, layers and accessories at the sides. One of each type at a time
  - A belt tucks the top in
  - Added "Any occasion"
  - Later idea: real photo of the owner in place of the sketch. Clothes photos need cut-out backgrounds to sit well on the body
- 2027-01-01: Chose NFC tags for quicker wear and laundry logging. App support not built yet
