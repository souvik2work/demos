# Non-planar for Bambu Studio (V01.1)

For Bambu Lab A1, 0.4 mm nozzle. Smooths shallow curved tops.

**Not yet printed on a real printer.** Checked by simulation only. Do the first print steps below.

![Before and after](preview.png)

## Install (once)
1. Install Python 3.10 or newer from python.org. On Windows, tick "Add python.exe to PATH".
2. Put `nonplanar.py` in a folder that stays there.
3. Open a terminal in that folder:

| System | Commands |
|---|---|
| Windows | `python -m pip install numpy scipy contourpy pillow` then `python nonplanar.py --setup` |
| Mac / Linux | `python3 -m pip install numpy scipy contourpy pillow` then `python3 nonplanar.py --setup` |

4. Setup prints one line. On Windows it is `C:\nonplanar\nonplanar.bat`. Clear the box, then paste that line in Bambu Studio: Process > Others > Post-processing scripts. (Turn on Advanced to see it.)
5. Set Top shell layers to 6 or more. Save the process preset.

## Use, with direct print
1. Slice. If Bambu Studio asks about the script, choose **Execute**.
2. Small window opens. Pick a mode. OK.
3. Check the preview. It shows the changed paths (Bambu Studio 2.6 and newer).
4. Click **Print plate** as usual.

If the preview looks unchanged, read `.nonplanar-bambu/last-run.txt` in your user folder.

| Mode | What it does | Note |
|---|---|---|
| Normal | Nothing | |
| Non-planar ironing | Fills steps, then irons along the curve | Safest. Top grows about 0.15 mm |
| Curved top layers | Replaces top skin with 1 to 5 curved layers | True shape |
| Curved + ironing | Both | Slowest |

## First print
1. **Measure the head.** Printer off and cold. Measure from nozzle tip up to the lowest part around it (silicone sock, fan duct). If less than 3.5 mm, add `--head-clear <your number>` to the end of the pasted line.
2. Print `test-dome.stl` in PLA, ironing mode.
3. Stay at the printer for the last part. Be ready to stop.
4. Good? Then try curved mode.

## Error: "The configured post-processing script does not exist"
Bambu Studio cannot find the first path in the box. Run setup again on this computer. Then the box must hold only the line it prints, on one line.

## Limits
- One colour, print sequence "By layer", no vase mode
- Only slopes up to 12 degrees (window allows up to 20)
- Anything much taller than the curve within 73 mm blocks it, also other parts on the plate. Then the file stays normal.
- Bambu Studio's time does not include the extra moves. See the log for minutes.
- If it cannot work safely, slicing shows an error. Remove the script line to slice normally.

## Check a file
`python tests/verify.py original.gcode changed.gcode`
