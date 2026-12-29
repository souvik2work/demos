# Home Grid: Google Home widget (Android)

Status: step 1 done (demo app, made-up devices). Not connected to Google Home. Not yet tried on a real phone.

## Goal
- Home screen widget for lights, plugs and automations
- Own groups, any device in any group
- Each tile can present its information differently

## What works now (V02)
| Area | Detail |
|---|---|
| Groups | Add, rename, reorder, delete. Fold in the widget. Button turns off all devices in the group |
| Tile shows | Icon only, icon + state, big value, level bar (dimmable lights) |
| Tile size | Small, medium, full row |
| Tile tap | On / off, step brightness, run, nothing |
| Tile look | Own name, icon, colour, order |
| Dimmer | - and + on full row light tiles, if the widget is wide enough |
| Widgets | Each placed widget keeps its own layout |
| Themes | Light and dark, follows the phone |

## Approach
- Kotlin, Jetpack Glance (widget), Compose (editor). Android 10 or later
- `HomeSource` is the one place devices come from. `DemoHome` is the made-up one, step 2 adds the real one
- Claude app widget ruled out: found no Google Home connector for it

## Steps
1. Demo app: done
2. Connect real Google Home
3. Polish: more device types, themes, drag to reorder

## Step 2: what the owner must do
- Google Cloud project with OAuth consent screen and client
- Register package `com.homegrid` and the SHA-1 of the signing key
- Download the Home APIs SDK from the Google Home developer site. `play-services-home-types` is not on Google Maven (checked)

## Risks
- **Automations:** Google's docs say an app only gets automations made through the Home APIs. Automations made in the Google Home app probably will not show. Way around: make them again inside this app
- Device state may be old while the app is closed: test on a phone
- Signing key: the demo APK uses a throwaway debug key. Fix one key before step 2, or updates will need an uninstall

## Build
- Needs Android SDK 36 and JDK 17 or later. Open this folder in Android Studio, or run `./gradlew :app:assembleDebug`
- Tests: `./gradlew :app:testDebugUnitTest`. Pictures land in `app/build/shots`
- Icons: Material Icons by Google, Apache 2.0

## Change log
| Version | Date | Change |
|---|---|---|
| V02 | 2026-12-29 | Demo app: widget, groups, tile editor, tests. Scope set to lights, plugs, automations and own groups |
| V01 | 2026-12-29 | Project doc started |
