# Wardrobe app

Status: **planning, waiting for go-ahead** | Updated: 2026-12-29

## Decided
| Topic | Decision |
|---|---|
| Platform | Web app first. Android + iOS after the web version is final |
| Adding clothes | Owner sends photos in chat. Claude tags them and updates the library |
| Features | Outfit builder, outfit suggestions, wear + laundry log, packing + shopping lists |
| Excel | Not wanted |

## Open
| Topic | Proposal |
|---|---|
| Hosting | Private claude.ai page with its own database and photo storage. This repo is public, so no clothes photos or wardrobe data go in it |

## Item fields
- Seen from photo: type, colour, pattern, fabric (guess), sleeve/fit, season, occasion
- Only owner knows: brand, size, price, purchase date (optional; price is needed for cost per wear)
- App tracks: clean / worn / in laundry, wear count, last worn

## Build phases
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
