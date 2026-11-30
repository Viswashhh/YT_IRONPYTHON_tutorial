# -*- coding: ascii -*-
# =====================================================================
#  STAGE 2 of 3 - Planar winding as closed rings + section-cut terminals
#  ------------------------------------------------------------------
#  WHAT IT DOES
#    * Builds num_turns closed rectangular copper rings (Turn_1 ... Turn_N)
#    * Cuts each ring on the XZ plane (Y = 0) and keeps the +X cross-section (Term_1 ... Term_N)
#    * Assigns a CoilTerminal to every sheet and puts them in series in 'Winding_Series'
#  HOW TO RUN
#    Run AFTER script 01, on the same (active) design.
#  NEXT
#    03_solve_and_extract.py
#  Target: ANSYS Electronics Desktop built-in IronPython 2.7 (no pip, no PyAEDT).
#  Tested on: see README.md > 'Tested / not tested'.
# =====================================================================
import ScriptEnv
import math
import os
import csv
import time
import traceback

ScriptEnv.Initialize("Ansoft.ElectronicsDesktop")
oDesktop.RestoreWindow()

# =====================================================================
#  CONFIG BLOCK  -  EDIT ONLY THIS SECTION  (all lengths in mm)
#  Source of truth: ELP_64_Planar_Inductor_Automation_Specification.pdf
# =====================================================================
DESIGN_NAME   = "ELP64_Planar_Inductor"
OUTPUT_DIR    = ""            # "" = folder  <your home>/ELP64_Maxwell_Demo

# --- 1. Core geometry (ELP 64/10/50, TDK/EPCOS B66295) ---------------
core_len_x    = 64.0          # overall length (a)
win_span_x    = 53.6          # distance between outer legs (b)
core_depth_y  = 50.8          # depth (c)
center_leg_x  = 10.2          # center leg width (d)
half_core_z   = 10.2          # one E-core half height (h)
half_win_z    = 5.1           # leg height / window height per half (g)
air_gap_z     = 0.5           # gap between the two halves  <-- try 1.0
core_mu_r     = 2200.0        # linear relative permeability (ferrite N87)
core_sigma    = 0.1           # S/m

# --- 2. Planar winding (one closed copper ring per PCB layer) --------
num_turns     = 4             # <-- try 6
cu_thick_z    = 0.070         # 2 oz copper = 70 um
layer_pitch_z = 0.50          # centre-to-centre layer spacing
clear_in_xy   = 1.5           # clearance to centre leg (X and Y)
clear_out_x   = 1.5           # clearance to outer legs (X)

# --- 3. Solver / excitation ------------------------------------------
solver_type    = "EddyCurrent"  # auto-mapped to "AC Magnetic" on AEDT 2025 R2+
i_peak_amp     = 10.0
freq_khz       = 100.0
region_pad_pct = 100.0
max_passes     = 10
pct_err        = 1.0
pct_refine     = 30
winding_name   = "Winding_Series"
matrix_name    = "Matrix1"
setup_name     = "Setup1"
# =====================================================================
#  END OF CONFIG - nothing below needs editing
# =====================================================================

TAG = "[ELP64] "
MU0 = 4.0e-7 * math.pi
RHO_CU = 1.724e-8                      # ohm*m, copper at 20 C

# ---- derived geometry (do not edit) ---------------------------------
trace_width = (win_span_x - center_leg_x) / 2.0 - clear_in_xy - clear_out_x
outer_leg_w = (core_len_x - win_span_x) / 2.0
backplate_z = half_core_z - half_win_z
ring_in_x   = center_leg_x / 2.0 + clear_in_xy
ring_in_y   = core_depth_y / 2.0 + clear_in_xy
ring_out_x  = ring_in_x + trace_width
ring_out_y  = ring_in_y + trace_width


def log(msg, severity=0):
    """Print to the AEDT Message Manager. severity 0=info 1=warn 2=error."""
    oDesktop.AddMessage("", "", severity, TAG + str(msg))


def mm(v):
    return "%.6fmm" % v


def as_list(x):
    if x is None:
        return []
    return list(x)


def check_config():
    """Fail early, with a plain-English reason, if the inputs cannot work."""
    problems = []
    if trace_width <= 0:
        problems.append("trace_width = %.3f mm <= 0: clearances too large for the window" % trace_width)
    if num_turns < 1:
        problems.append("num_turns must be >= 1")
    if layer_pitch_z <= cu_thick_z:
        problems.append("layer_pitch_z must be larger than cu_thick_z (layers would touch)")
    stack_h = (num_turns - 1) * layer_pitch_z + cu_thick_z
    window_h = 2.0 * half_win_z + air_gap_z
    if stack_h >= window_h:
        problems.append("winding stack %.3f mm does not fit the %.3f mm window height" % (stack_h, window_h))
    if abs(outer_leg_w * 2 + win_span_x - core_len_x) > 1e-6:
        problems.append("core_len_x / win_span_x inconsistent")
    if problems:
        for p in problems:
            log("CONFIG ERROR: " + p, 2)
        raise ValueError("Invalid configuration - see messages above")


def out_dir():
    d = OUTPUT_DIR or os.path.join(os.path.expanduser("~"), "ELP64_Maxwell_Demo")
    if not os.path.isdir(d):
        os.makedirs(d)
    return d


def attrs(name, material):
    """Standard CreateBox attribute block (same order PyAEDT/AEDT use)."""
    return ["NAME:Attributes", "Name:=", name, "Flags:=", "",
            "Color:=", "(143 175 143)", "Transparency:=", 0.2,
            "PartCoordinateSystem:=", "Global", "SolveInside:=", True,
            "MaterialValue:=", '"%s"' % material, "UDMId:=", "",
            "SurfaceMaterialValue:=", '""', "ShellElement:=", False,
            "ShellElementThickness:=", "0mm", "IsMaterialEditable:=", True,
            "UseMaterialAppearance:=", False, "IsLightweight:=", False]


def make_box(oEditor, name, x0, y0, z0, dx, dy, dz, material):
    oEditor.CreateBox(
        ["NAME:BoxParameters",
         "XPosition:=", mm(x0), "YPosition:=", mm(y0), "ZPosition:=", mm(z0),
         "XSize:=", mm(dx), "YSize:=", mm(dy), "ZSize:=", mm(dz)],
        attrs(name, material))


def all_object_names(oEditor):
    names = []
    for grp in ("Solids", "Sheets", "Lines", "Unclassified"):
        try:
            names += as_list(oEditor.GetObjectsInGroup(grp))
        except Exception:
            pass
    return names


def fit_view(oEditor):
    try:
        oEditor.FitAll()
    except Exception:
        pass


def aedt_version():
    """Return (year, release) e.g. (2025, 2) for 2025 R2; (0, 0) if unknown."""
    try:
        parts = str(oDesktop.GetVersion()).split(".")
        return (int(parts[0]), int(parts[1]))
    except Exception:
        return (0, 0)


def solution_type_candidates():
    # AEDT 2025 R2 renamed "Eddy Current" to "AC Magnetic".
    if aedt_version() >= (2025, 2):
        return ["AC Magnetic", "EddyCurrent"]
    return ["EddyCurrent", "AC Magnetic"]


def first_that_works(label, attempts):
    """attempts = list of zero-argument callables. Return result of first success."""
    last = None
    for i, fn in enumerate(attempts):
        try:
            return fn()
        except Exception as e:
            last = e
            log("%s: variant %d/%d did not work (%s)" % (label, i + 1, len(attempts), e), 1)
    raise RuntimeError("%s failed in every variant. Last error: %s" % (label, last))


def get_active_design():
    oProject = oDesktop.GetActiveProject()
    if oProject is None:
        raise RuntimeError("No active project. Run script 01 first (or open a Maxwell 3D design).")
    oDesign = oProject.GetActiveDesign()
    if oDesign is None:
        raise RuntimeError("No active design. Run script 01 first.")
    if oDesign.GetDesignType() != "Maxwell 3D":
        raise RuntimeError("Active design is not Maxwell 3D.")
    oEditor = oDesign.SetActiveEditor("3D Modeler")
    return oProject, oDesign, oEditor

# ---------------------------------------------------------------------
#  STAGE 2 : planar copper rings + section-cut terminals + series winding
# ---------------------------------------------------------------------
def build_ring(oEditor, k):
    """Closed rectangular copper ring #k (outer box minus inner box)."""
    zc = (k - 1 - (num_turns - 1) / 2.0) * layer_pitch_z      # stack centred on Z=0
    z0 = zc - cu_thick_z / 2.0
    name = "Turn_%d" % k
    make_box(oEditor, name, -ring_out_x, -ring_out_y, z0,
             2 * ring_out_x, 2 * ring_out_y, cu_thick_z, "copper")
    hole = name + "_hole"
    margin = 0.01                                             # hole slightly taller -> clean cut
    make_box(oEditor, hole, -ring_in_x, -ring_in_y, z0 - margin,
             2 * ring_in_x, 2 * ring_in_y, cu_thick_z + 2 * margin, "vacuum")
    oEditor.Subtract(["NAME:Selections", "Blank Parts:=", name, "Tool Parts:=", hole],
                     ["NAME:UniteParameters", "KeepOriginals:=", False])
    return name


def sheet_centroid_x(oEditor, sheet):
    xs = []
    for vid in as_list(oEditor.GetVertexIDsFromObject(sheet)):
        xs.append(float(list(oEditor.GetVertexPosition(vid))[0]))
    return sum(xs) / len(xs)


def make_terminal(oEditor, k):
    """Section ring k on the XZ plane (Y=0), keep the +X cross-section as Term_k."""
    turn = "Turn_%d" % k
    before = set(as_list(oEditor.GetObjectsInGroup("Sheets")))
    # AEDT names the planes XY, YZ, ZX. "ZX" is the Y = 0 plane (what the spec calls "XZ").
    def cut(plane):
        oEditor.Section(["NAME:Selections", "Selections:=", turn, "NewPartsModelFlag:=", "Model"],
                        ["NAME:SectionToParameters", "CreateNewObjects:=", True,
                         "SectionPlane:=", plane, "SectionCrossObject:=", False])
    first_that_works("Section of " + turn, [lambda: cut("ZX"), lambda: cut("XZ")])
    new = sorted(set(as_list(oEditor.GetObjectsInGroup("Sheets"))) - before)
    if len(new) != 1:
        raise RuntimeError("Section of %s produced %d sheets (expected 1)" % (turn, len(new)))
    oEditor.SeparateBody(["NAME:Selections", "Selections:=", new[0], "NewPartsModelFlag:=", "Model"],
                         ["CreateGroupsForNewObjects:=", False])
    pieces = sorted(set(as_list(oEditor.GetObjectsInGroup("Sheets"))) - before)
    if len(pieces) != 2:
        raise RuntimeError("Separate bodies of %s gave %d sheets (expected 2)" % (new[0], len(pieces)))
    keep, drop = None, None
    for p in pieces:                                          # decide by position, not by name
        if sheet_centroid_x(oEditor, p) > 0:
            keep = p
        else:
            drop = p
    if keep is None or drop is None:
        raise RuntimeError("Could not tell the +X and -X section sheets apart for %s" % turn)
    oEditor.Delete(["NAME:Selections", "Selections:=", drop])
    term = "Term_%d" % k
    oEditor.ChangeProperty(["NAME:AllTabs", ["NAME:Geometry3DAttributeTab",
                            ["NAME:PropServers", keep],
                            ["NAME:ChangedProps", ["NAME:Name", "Value:=", term]]]])
    return term


def assign_winding(oDesign, terms):
    oBnd = oDesign.GetModule("BoundarySetup")
    coils = []
    for k, term in enumerate(terms):
        cname = "Coil_%d" % (k + 1)
        oBnd.AssignCoilTerminal(["NAME:" + cname, "Objects:=", [term],
                                 "Conductor number:=", "1", "Point out of terminal:=", False])
        coils.append(cname)
    base = ["NAME:" + winding_name, "Type:=", "Current", "IsSolid:=", True,
            "Current:=", "%.6gA" % i_peak_amp, "Resistance:=", "0ohm", "Inductance:=", "0nH",
            "Voltage:=", "0V", "ParallelBranchesNum:=", "1"]
    first_that_works("Winding", [lambda: oBnd.AssignWindingGroup(base + ["Phase:=", "0deg"]),
                                 lambda: oBnd.AssignWindingGroup(base)])
    first_that_works("Add coils to winding",
                     [lambda: oBnd.AddWindingTerminals(winding_name, coils),
                      lambda: oBnd.AddWindingCoils(winding_name, coils)])
    log("%s: %d terminals in series, %.3g A peak" % (winding_name, len(coils), i_peak_amp))
    return oBnd


def set_eddy_effects(oBnd, oEditor):
    """Eddy effects ON for the copper rings only. Ferrite / region are non-conductors in Maxwell
    and must have it OFF (otherwise: "Cannot set Eddy Effect for non-conductor object")."""
    solids = as_list(oEditor.GetObjectsInGroup("Solids"))

    def vec(every_object):
        v = ["NAME:EddyEffectVector"]
        for n in solids:
            is_cu = n.startswith("Turn_")
            if is_cu or every_object:
                v.append(["NAME:Data", "Object Name:=", n, "Eddy Effect:=", is_cu,
                          "Displacement Current:=", False])
        return v
    try:
        first_that_works("Eddy effects",
                         [lambda: oBnd.SetEddyEffect(["NAME:Eddy Effect Setting", vec(True)]),
                          lambda: oBnd.SetEddyEffect(["NAME:Eddy Effect Setting", vec(False)])])
        log("Eddy effects: ON for Turn_*, OFF for ferrite/region")
    except Exception as e:
        log("Could not set eddy effects (%s)" % e, 1)


def stage2(oProject=None, oDesign=None, oEditor=None):
    log("STAGE 2/3  Winding: %d planar turns, trace width %.2f mm" % (num_turns, trace_width))
    check_config()
    if oDesign is None:
        oProject, oDesign, oEditor = get_active_design()
    names = all_object_names(oEditor)
    if "Core_Top" not in names or "Core_Bot" not in names:
        raise RuntimeError("Core_Top / Core_Bot not found - run script 01 first.")
    if "Turn_1" in names:
        if "Term_1" in names:
            raise RuntimeError("Winding already built in this design - run script 01 again to start a fresh design.")
        leftovers = [n for n in names if n.startswith("Turn_")]
        log("Removing leftovers of an unfinished earlier run: " + ", ".join(leftovers), 1)
        oEditor.Delete(["NAME:Selections", "Selections:=", ",".join(leftovers)])
    terms = []
    for k in range(1, num_turns + 1):
        build_ring(oEditor, k)
        terms.append(make_terminal(oEditor, k))
        log("Turn_%d + %s ready" % (k, terms[-1]))
    oBnd = assign_winding(oDesign, terms)
    set_eddy_effects(oBnd, oEditor)
    fit_view(oEditor)
    return oProject, oDesign, oEditor

def run():
    try:
        stage2()
        log("DONE 2/3. Next: run 03_solve_and_extract.py")
    except Exception:
        log("SCRIPT FAILED:\n" + traceback.format_exc(), 2)


run()
