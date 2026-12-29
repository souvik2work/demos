# Google Home widget (Android)

Status: planning. No app code yet.

## Goal
- Home screen widget that controls Google Home devices
- Tiles in groups
- Each tile can present its information differently

## Approach
- Native Android app: Kotlin, Jetpack Glance widget, Google Home APIs
- Claude app widget ruled out: found no Google Home connector for it

## Proposed features (not confirmed)
| Area | Proposal |
|---|---|
| Groups | By room (from Google Home), or custom groups |
| Tile styles | Icon only, icon + state, big value, level bar |
| Tile options | Name, icon, colour, size, what a tap does |
| Setup | Editor screen in the app, settings per widget |

## Phases
1. Demo app: sample devices, grouping, tile editor, widget
2. Connect real Google Home
3. Polish: more device types, themes

## Needed for phase 2 (owner)
- Google Cloud project with OAuth consent screen and client
- App package name and SHA-1 registered there
- Home APIs SDK. Reported as a download from the Google Home developer site. `play-services-home-types` is not on Google Maven (checked)

## Open points
- Device types to support
- How fresh device state stays while the app is closed: to test
- Minimum Android version of the Home APIs: to check

## Change log
| Version | Date | Change |
|---|---|---|
| V01 | 2026-12-29 | Project doc started |
