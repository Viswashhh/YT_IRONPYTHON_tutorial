# -*- coding: ascii -*-
# =====================================================================
#  STAGE 1 of 3 - Create the ELP 64/10/50 ferrite core pair
#  ------------------------------------------------------------------
#  WHAT IT DOES
#    * Inserts a NEW Maxwell 3D design (Eddy Current / AC Magnetic solver)
#    * Defines a linear ferrite material (mu_r = 2200, sigma = 0.1 S/m)
#    * Builds Core_Top and Core_Bot, centred on the origin, separated by air_gap_z
#  HOW TO RUN
#    Maxwell 3D > Tools > Run Script > select this file.
#  NEXT
#    02_create_planar_winding.py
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
#  STAGE 1 : new Maxwell 3D design + ELP 64/10/50 core pair
# ---------------------------------------------------------------------
def create_design():
    oProject = oDesktop.GetActiveProject()
    if oProject is None:
        oProject = oDesktop.NewProject()
    last = None
    for st in solution_type_candidates():
        try:
            oDesign = oProject.InsertDesign("Maxwell 3D", DESIGN_NAME, st, "")
            sol = str(oDesign.GetSolutionType())
            if ("eddy" in sol.lower()) or ("ac magnetic" in sol.lower()):
                log("Design '%s' created, solution type = %s" % (oDesign.GetName(), sol))
                return oProject, oDesign
            last = "got solution type '%s'" % sol
        except Exception as e:
            last = e
    raise RuntimeError("Could not create an Eddy Current / AC Magnetic design: %s" % last)


def ensure_ferrite(oProject):
    """Linear ferrite (mu_r, sigma). Falls back to the library 'ferrite'."""
    name = "Ferrite_N87_lin"
    mgr = oProject.GetDefinitionManager()
    try:
        if name.lower() in [n.lower() for n in as_list(mgr.GetProjectMaterialNames())]:
            return name
    except Exception:
        pass

    def variant(lower_keys):
        # Plain property keys only. Extra *Type keys with "Simple"/"None" values are parsed
        # as expressions by real AEDT ("not a defined variable name" errors).
        k = (lambda s: s.lower()) if lower_keys else (lambda s: s)
        mgr.AddMaterial(["NAME:" + name,
                         k("Permittivity") + ":=", "1",
                         k("Permeability") + ":=", str(core_mu_r),
                         k("Conductivity") + ":=", str(core_sigma)])
        return name
    try:
        return first_that_works("Ferrite material", [lambda: variant(True), lambda: variant(False)])
    except Exception:
        log("Using library material 'ferrite' instead of %s" % name, 1)
        return "ferrite"


def build_core(oEditor, core_mat):
    g = air_gap_z / 2.0
    d = core_depth_y

    def slab(sign, z_in, z_out):
        """z-start and height of a slab between z_in..z_out away from midplane."""
        if sign > 0:
            return z_in, z_out - z_in
        return -z_out, z_out - z_in

    for tag, sign in (("Core_Top", 1.0), ("Core_Bot", -1.0)):
        z0, h = slab(sign, g + half_win_z, g + half_core_z)          # back plate
        make_box(oEditor, tag, -core_len_x / 2.0, -d / 2.0, z0, core_len_x, d, h, core_mat)
        z0, h = slab(sign, g, g + half_win_z)                        # legs
        make_box(oEditor, tag + "_c", -center_leg_x / 2.0, -d / 2.0, z0, center_leg_x, d, h, core_mat)
        make_box(oEditor, tag + "_o1", win_span_x / 2.0, -d / 2.0, z0, outer_leg_w, d, h, core_mat)
        make_box(oEditor, tag + "_o2", -core_len_x / 2.0, -d / 2.0, z0, outer_leg_w, d, h, core_mat)
        oEditor.Unite(["NAME:Selections", "Selections:=",
                       "%s,%s_c,%s_o1,%s_o2" % (tag, tag, tag, tag)],
                      ["NAME:UniteParameters", "KeepOriginals:=", False])
        log("%s built (4 boxes united)" % tag)


def stage1():
    log("STAGE 1/3  Core: ELP 64/10/50, air gap %.3f mm" % air_gap_z)
    check_config()
    oProject, oDesign = create_design()
    oEditor = oDesign.SetActiveEditor("3D Modeler")
    try:
        oEditor.SetModelUnits(["NAME:Units Parameter", "Units:=", "mm", "Rescale:=", False])
    except Exception as e:
        log("SetModelUnits skipped (%s) - model units are mm by default" % e, 1)
    mat = ensure_ferrite(oProject)
    build_core(oEditor, mat)
    fit_view(oEditor)
    log("Core done: Ae(center leg) = %.1f mm2 (datasheet 519), stack height = %.2f mm"
        % (center_leg_x * core_depth_y, 2 * half_core_z + air_gap_z))
    return oProject, oDesign, oEditor

def run():
    try:
        stage1()
        log("DONE 1/3. Next: run 02_create_planar_winding.py")
    except Exception:
        log("SCRIPT FAILED:\n" + traceback.format_exc(), 2)


run()
