# Non-planar add-on for Bambu Studio

Status: PLANNING. No code yet. Waiting for go-ahead.

## Goal
- Smooth curved top surfaces. No stair steps.
- Work with Bambu Studio.

## Findings (2026-12-25)
- No Bambu Studio plugin API found. It has a post-processing script field (Process > Others).
- A forum user reports the script runs only on G-code export, not on direct send. Must test.
- OrcaSlicer 2.5 (pre-release) has Python plugins. API may still change.
- Prior work: TenTech scripts, SmoothBambu, PancakeSlicer, Curvislicer.

## Options
| Option | Works in Bambu Studio | Effort | Note |
|---|---|---|---|
| A. Python post-processor | Yes, via export | Low | Recommended |
| B. OrcaSlicer plugin | No, Orca only | Medium | Later, reuse A's core |
| C. Fork Bambu Studio | Yes, own build | High | Hard to maintain |

## Proposed V01 (option A)
1. Read exported .gcode.3mf or .gcode, plus the model STL
2. Find shallow top surfaces
3. Bend top-surface paths in Z to follow the model
4. Adjust extrusion for changed layer gap
5. Check nozzle clearance; refuse unsafe paths
6. Write new file and a before/after preview
7. Keep original file untouched

## Risks
- Nozzle or head hits the print
- Wrong flow where layer gap changes
- Printer firmware may refuse edited files
- Clearance numbers must be measured on the real printer

## Open questions
- Printer model and nozzle size?
- Real non-planar surfaces, or non-planar ironing only?
- SD card / re-opened file OK, or direct send needed?
- Own repo, or stay in demos?

## Sources
- https://forum.bambulab.com/t/post-processing-scripts/25517
- https://www.orcaslicer.com/wiki/releases/release_2_5_0_alpha
- https://hackaday.com/2025/04/23/improved-and-open-source-non-planar-infill-for-fdm
- https://hackaday.com/2026-11-15/printing-smooth-upper-surfaces-with-a-non-planar-slicer/

## Change log
| Version | Date | Change |
|---|---|---|
| V00 | 2026-12-25 | Plan started |
