# ELP 64/10/50 Planar Inductor - ANSYS Maxwell 3D Automation With Python

Build, solve and read out a planar inductor in ANSYS Maxwell 3D with **one script and zero manual drawing**,
using the IronPython that is already built into ANSYS Electronics Desktop (no pip, no PyAEDT).

## Folder map

| Folder | What is inside | Use it for |
|---|---|---|
| `scripts/` | `01_create_elp64_core.py`, `02_create_planar_winding.py`, `03_solve_and_extract.py`, `run_all_elp64.py`, `claudecode.py` | Run these in Maxwell. `claudecode.py` is the script Claude wrote from prompt `01` |
| `docs/` | Specification PDF + `Spec_Addendum.md` | The "single source of truth" you give to an AI. Read the addendum too: it lists three fixes found in real runs |
| `prompts/` | `01_prompt_original_spec_only.txt`, `02_prompt_v2_spec_plus_api_cheatsheet.txt` | Generate your own script with Claude or another LLM |

## Quick start (2 minutes)

1. Open ANSYS Electronics Desktop. An empty project is fine.
2. **Tools > Run Script**, pick `scripts/run_all_elp64.py`.
3. Watch the **Message Manager**. Lines starting with `[ELP64]` show progress and, at the end, L, R, XL and Q.

Prefer step by step? Run `01`, then `02`, then `03` on the same design.

## Change the design

The scripts start at `air_gap_z = 0.5` and `num_turns = 4`. Open `run_all_elp64.py` in any editor and edit only the **CONFIG BLOCK** at the top, e.g.
`air_gap_z = 1.0` and `num_turns = 6`. Save, run again. Each run creates a new design, and
`elp64_runs_log.csv` (in `~/ELP64_Maxwell_Demo` unless you set `OUTPUT_DIR`) collects one row per run.

**Convergence note:** the scripts and the video use a 1 % target and 10 passes. With these settings Maxwell may stop with the warning
"Adaptive Passes did not converge"
because the mesh is automatic and coarse. Setting `pct_err = 10.0` lets the demo finish and is a **workaround for quick test runs only**.
Numbers from a 10 % run are not design-grade. For serious work, set the mesh properly (see Homework below) and go back to 1 %.

## How the winding is modelled

Each PCB layer is a **closed rectangular copper ring** around the centre leg. Maxwell needs a cross-section to
inject current, so each ring is cut on the Y = 0 plane (called `ZX` in the AEDT API), the +X cross-section becomes a coil terminal,
and all terminals are put in **series** in one winding (`Winding_Series`).

## Version notes

- AEDT **2025 R2 and later** call the solver **AC Magnetic**; older versions call it **Eddy Current**. The scripts try both.
- Result tables are exported to CSV and parsed; units (H/uH, ohm/mOhm) are read from the header.
- Q here is **winding only** (no core loss).

## Homework: mesh settings for a real design

The scripts deliberately leave the mesh automatic. A serious design needs a mesh matched to the geometry. Try adding it yourself:

1. **Know the numbers.** Copper skin depth at 100 kHz is about 0.21 mm (about 0.066 mm at 1 MHz). The copper layers are only 0.07 mm thick, so the mesh in `Turn_*` is what controls the AC resistance.
2. **Add mesh operations** (Maxwell 3D > Mesh Operations > Assign > Inside Selection > Length Based), for example:
   - fine on `Turn_1 ... Turn_N` (a few elements across the 0.07 mm thickness, and a limit along the ring);
   - medium in the air-gap region of the core;
   - coarse on the rest of the ferrite and the vacuum region.
3. **Script it.** Do it once by hand with Tools > Record Script To File, then copy the recorded call (typically `MeshSetup.AssignLengthOp`) into a new function in the script. Put the target lengths in the CONFIG BLOCK so they scale with `cu_thick_z` and `air_gap_z`.
4. **Check.** Restore `pct_err = 1.0`, raise `max_passes` if needed, and confirm L and R stop changing between the last two passes. Then compare with the hand estimates the script prints.

Share your solution as a pull request or a comment and it may be featured in a follow-up video.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `SCRIPT FAILED` with a traceback | Copy the text into your LLM and ask it to fix the IronPython script |
| "Core_Top / Core_Bot not found" | Run script 01 first, on the active design |
| "Could not read L" after the solve | Open Results > Solution Data > Matrix; Q = 2*pi*f*L/R |
| Red messages about a "variant" | The script tried an alternative call; fine if results appear |
| Unsure of the exact syntax for your version | Tools > Record Script To File, do the step once by hand, compare |
| `Plane does not exist` at the section step | AEDT names planes `XY`, `YZ`, `ZX`. `ZX` is the Y = 0 plane (fixed in the scripts) |
| `Cannot set Eddy Effect for non-conductor object` | Eddy effects must be ON only for the copper rings; ferrite and region must be OFF (fixed in the scripts) |
| `... is not a defined variable name` on "Simple"/"None" | Extra `*Type` keys in the material definition; use only permittivity / permeability / conductivity (fixed) |

## Tested / not tested

| AEDT version | Scripts | Result |
|---|---|---|
| 2024 R1.1 (solution type "Eddy Current") | 01, 02, 03 in sequence, `run_all_elp64.py`, and `claudecode.py` | All ran fine. The video runs used `pct_err = 1.0` with 10 passes and gave the convergence warning |
| 2025 R2 or newer ("AC Magnetic") | any | **Not yet tested.** The code handles the rename; please report your result |

Not yet verified by the author: the v2 prompt on a live LLM.
Three bugs were found and fixed during real runs (see Troubleshooting). If you hit a new one, paste the Message Manager text into an LLM or open an issue.

Spec data: TDK/EPCOS ELP 64/10/50 (B66295, IEC 63093-9). Scripts are provided as-is for learning.

## License

MIT, see [LICENSE](LICENSE). ANSYS, Maxwell and AEDT are trademarks of ANSYS, Inc.; this project is independent and not affiliated with or endorsed by ANSYS. The ELP 64/10/50 data comes from the TDK/EPCOS datasheet.

