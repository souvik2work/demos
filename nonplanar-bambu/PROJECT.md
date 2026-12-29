# Non-planar add-on for Bambu Studio

Status: V01.4 built. Passed simulation. NOT yet printed on a real A1.

## Goal
- Smooth curved top surfaces. No stair steps.
- Work with Bambu Studio.

## Findings (2026-12-25)
- No Bambu Studio plugin API found. It has a post-processing script field (Process > Others).
- Direct send works by design: source code (2.3.1 to 2.9.2) runs the script right after slicing, on the same file that Print sends. An older forum post says export only. Not yet tried in the real app.
- Since 2.6 the preview is re-read after the script.
- OrcaSlicer 2.5 (pre-release) has Python plugins. API may still change.
- Prior work: TenTech scripts, SmoothBambu, PancakeSlicer, Curvislicer.

## Options
| Option | Works in Bambu Studio | Effort | Note |
|---|---|---|---|
| A. Python post-processor | Yes, via export | Low | Recommended |
| B. OrcaSlicer plugin | No, Orca only | Medium | Later, reuse A's core |
| C. Fork Bambu Studio | Yes, own build | High | Hard to maintain |

## Decisions
- Printer: Bambu Lab A1, 0.4 mm nozzle
- Modes: ironing, curved, or both. Picked in a window with a live preview on each slice.
- Direct print from Bambu Studio
- Option A, Python script

## How V01 works
1. Reads G-code from Bambu Studio. No STL needed.
2. Rebuilds smooth surface from outer walls of each layer
3. Keeps slopes up to 12 degrees (max 25) where the head clears the part
4. Curved: cuts normal top skin, prints curved layers in its place
5. Ironing: fills steps, irons along the curve
6. Stops with an error on unsupported files

## Test results (simulation)
Sliced with OrcaSlicer's A1 profile, because Bambu Studio could not be run in the test machine.

| Check | Result |
|---|---|
| Dome, dome on plinth, ridge, bowl, 120 mm dome | Pass |
| Flat box | Left alone, correct |
| Tall tower beside dome | Left alone, correct |
| Curved top against true dome shape | 95% of points within 0.03 mm at 12 degrees, 0.04 mm at 20 |
| Nozzle edge pressing into print | Up to 0.33 mm (limit set 0.35) |
| Head hitting print, or travel hitting print | None |
| Gaps in the changed area (dome) | 0%. V01.1 had 1.9%, found through the new preview |
| Top lines along layer boundaries (domes) | 0.9 to 1.4 degrees off on average |
| Dome with 1.8 mm holes | Holes stay open |
| Plastic amount, curved | Within 1.5% |

## Risks
- Nozzle or head hits the print
- Wrong flow where layer gap changes
- Printer firmware may refuse edited files
- Default head clearance (3.5 mm) is a guess from Bambu's 4.76 mm nozzle height. Must be measured.

## To do
- [ ] User: measure head clearance
- [ ] User: print test dome, ironing first, then curved
- [ ] User: confirm Print plate sends the changed file
- [ ] V02 idea, needs go-ahead: print curved bands during the print, not only at the end. Gets past the head gap limit on tall curves
- [ ] V02 ideas: multi-colour, print time in preview, OrcaSlicer plugin

## Sources
- https://forum.bambulab.com/t/post-processing-scripts/25517
- https://www.orcaslicer.com/wiki/releases/release_2_5_0_alpha
- https://hackaday.com/2025/04/23/improved-and-open-source-non-planar-infill-for-fdm
- https://hackaday.com/2026-11-15/printing-smooth-upper-surfaces-with-a-non-planar-slicer/

## Change log
| Version | Date | Change |
|---|---|---|
| V00 | 2026-12-25 | Plan started |
| V01 | 2026-12-25 | Script, window, checker, guide, test dome |
| V01.1 | 2026-12-27 | Windows fix: setup makes C:\nonplanar\nonplanar.bat. Cause: "script does not exist" error in Bambu Studio |
| V01.2 | 2026-12-29 | Live preview for each choice (from above + cut through layers). Fixed pinholes in curved and ironed areas |
| V01.3 | 2026-12-29 | Angle to 25, layers to 10, head gap in window. Removed false cone limit. Preview in true proportions, shows why areas are left out |
| V01.4 | 2026-12-29 | Top curved layer and ironing follow the layer boundaries. Hidden curved layers still cross at 45 degrees |
