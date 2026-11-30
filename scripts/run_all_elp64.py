# -*- coding: ascii -*-
# =====================================================================
#  ALL-IN-ONE - core + winding + solve + results in one click
#  ------------------------------------------------------------------
#  WHAT IT DOES
#    Stages 1, 2 and 3 back to back. Edit the CONFIG BLOCK, save, run again:
#    every run creates a brand-new design, so you can compare variants side by side.
#  HOW TO RUN
#    Maxwell 3D > Tools > Run Script > select this file.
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
air_gap_z     = 1           # gap between the two halves  <-- try 1.0
core_mu_r     = 2200.0        # linear relative permeability (ferrite N87)
core_sigma    = 0.1           # S/m

# --- 2. Planar winding (one closed copper ring per PCB layer) --------
num_turns     = 6             # <-- try 6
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

# ---------------------------------------------------------------------
#  STAGE 3 : region, matrix, setup, solve, extract L / R / Q
# ---------------------------------------------------------------------
def build_region(oEditor):
    if "Region" in all_object_names(oEditor):
        return
    a = ["NAME:RegionParameters"]
    for side in ("+X", "-X", "+Y", "-Y", "+Z", "-Z"):
        a += [side + "PaddingType:=", "Percentage Offset", side + "Padding:=", "%g" % region_pad_pct]
    oEditor.CreateRegion(a, ["NAME:Attributes", "Name:=", "Region", "Flags:=", "Wireframe#",
                             "Color:=", "(143 175 143)", "Transparency:=", 0.75,
                             "PartCoordinateSystem:=", "Global", "UDMId:=", "",
                             "MaterialValue:=", '"vacuum"', "SurfaceMaterialValue:=", '""',
                             "SolveInside:=", True, "IsMaterialEditable:=", True,
                             "UseMaterialAppearance:=", False, "IsLightweight:=", False])
    log("Vacuum region created (%g%% padding)" % region_pad_pct)


def assign_matrix(oDesign):
    oPar = oDesign.GetModule("MaxwellParameterSetup")
    first_that_works("Matrix", [
        lambda: oPar.AssignMatrix(["NAME:" + matrix_name, ["NAME:MatrixEntry",
                                   ["NAME:MatrixEntry", "Source:=", winding_name]]]),
        lambda: oPar.AssignMatrix(["NAME:" + matrix_name, ["NAME:MatrixEntry",
                                   ["NAME:MatrixEntry", "Source:=", winding_name, "NumberOfTurns:=", "1"]]])])
    log("%s created with %s" % (matrix_name, winding_name))


def insert_setup(oDesign):
    oSetup = oDesign.GetModule("AnalysisSetup")
    full = ["NAME:" + setup_name, "Enabled:=", True, ["NAME:MeshLink", "ImportMesh:=", False],
            "MaximumPasses:=", int(max_passes), "MinimumPasses:=", 2, "MinimumConvergedPasses:=", 1,
            "PercentRefinement:=", int(pct_refine), "SolveFieldOnly:=", False,
            "PercentError:=", float(pct_err), "SolveMatrixAtLast:=", True,
            "UseIterativeSolver:=", False, "RelativeResidual:=", 1e-05, "NonLinearResidual:=", 0.001,
            "SmoothBHCurve:=", False, "Frequency:=", "%.6gkHz" % freq_khz, "HasSweepSetup:=", False,
            "UseHighOrderShapeFunc:=", False, "UseMuLink:=", False]
    types = []
    try:
        types.append(str(oDesign.GetSolutionType()))
    except Exception:
        pass
    for t in solution_type_candidates():
        if t not in types:
            types.append(t)
    first_that_works("Analysis setup", [(lambda t=t: oSetup.InsertSetup(t, full)) for t in types])
    log("%s: %.6g kHz, max %d passes, %.2f%% error, %d%% refinement"
        % (setup_name, freq_khz, max_passes, pct_err, pct_refine))


def save_project(oProject):
    """AEDT wants a saved project before solving."""
    try:
        path = oProject.GetPath()
        if path and os.path.exists(os.path.join(path, oProject.GetName() + ".aedt")):
            oProject.Save()
            return
    except Exception:
        pass
    target = os.path.join(out_dir(), "ELP64_Planar_Inductor_demo.aedt")
    try:
        oProject.SaveAs(target, True)
        log("Project saved to " + target)
    except Exception as e:
        log("Could not save project (%s) - continuing" % e, 1)


# ---- result extraction ----------------------------------------------
_UNIT = {"h": 1.0, "mh": 1e-3, "uh": 1e-6, "nh": 1e-9, "ph": 1e-12,
         "ohm": 1.0, "mohm": 1e-3, "uohm": 1e-6, "kohm": 1e3}


def to_si(value, unit):
    u = (unit or "").strip().lower().replace("\xb5", "u").replace("\xc2\xb5", "u").replace("\xce\xa9", "ohm")
    u = u.replace("milliohm", "mohm").replace("microohm", "uohm")
    if u in _UNIT:
        return value * _UNIT[u]
    if u:
        log("Unknown unit '%s' in result table - assuming SI" % unit, 1)
    return value


def read_first_value(path):
    """First numeric value in the last column of an exported data-table CSV (+ its unit)."""
    f = open(path, "rb")
    try:
        rows = [r for r in csv.reader(f) if r]
    finally:
        f.close()
    header, unit = None, ""
    for r in rows:
        try:
            return to_si(float(r[-1]), unit), unit
        except ValueError:
            header = r[-1]
            if "[" in header and "]" in header:
                unit = header[header.index("[") + 1:header.index("]")]
    raise ValueError("No numeric value found in " + path)


def fetch_matrix_quantity(oDesign, kind):
    """kind = 'L' or 'R'. Create a data-table report, export CSV, parse. Returns SI value."""
    oRep = oDesign.GetModule("ReportSetup")
    cats = ["AC Magnetic", "EddyCurrent"] if aedt_version() >= (2025, 2) else ["EddyCurrent", "AC Magnetic"]
    full = "%s.%s(%s,%s)" % (matrix_name, kind, winding_name, winding_name)
    short = "%s(%s,%s)" % (kind, winding_name, winding_name)
    ctxs = [([], full), (["Context:=", matrix_name], short), (["Context:=", matrix_name], full)]
    stamp = time.strftime("%H%M%S")
    path = os.path.join(out_dir(), "elp64_%s_%s.csv" % (kind, stamp))
    last = None
    for cat in cats:
        for ctx, expr in ctxs:
            rname = "ELP64_%s_%s" % (kind, stamp)
            try:
                oRep.CreateReport(rname, cat, "Data Table", setup_name + " : LastAdaptive", ctx,
                                  ["Freq:=", ["All"]], ["X Component:=", "Freq", "Y Component:=", [expr]])
                oRep.ExportToFile(rname, path)
                val, unit = read_first_value(path)
                log("Read %s from report '%s' (%s, unit %s)" % (kind, rname, cat, unit or "SI"))
                return val
            except Exception as e:
                last = e
    raise RuntimeError("Could not read %s from the solution: %s" % (kind, last))


# ---- sanity-check estimates -----------------------------------------
def estimate_rdc_mohm():
    p_in = 2.0 * (2 * ring_in_x + 2 * ring_in_y)
    p_out = 2.0 * (2 * ring_out_x + 2 * ring_out_y)
    rs = RHO_CU / (cu_thick_z * 1e-3)                          # ohm / square
    r_turn = rs * (p_out - p_in) / (trace_width * math.log(p_out / p_in))
    return num_turns * r_turn * 1e3


def estimate_l_uh():
    """Air-gap-only reluctance model (centre gap in series with two outer-leg gaps)."""
    ac = center_leg_x * core_depth_y * 1e-6
    ao = outer_leg_w * core_depth_y * 1e-6
    g = air_gap_z * 1e-3
    rel = g / (MU0 * ac) + g / (MU0 * 2.0 * ao)
    return (num_turns ** 2) / rel * 1e6


def skin_depth_mm(f_hz):
    return math.sqrt(RHO_CU / (math.pi * f_hz * MU0)) * 1e3


def report(L_h, R_ohm):
    f = freq_khz * 1e3
    L_uh = L_h * 1e6
    R_mohm = R_ohm * 1e3
    XL = 2.0 * math.pi * f * L_h
    Q = XL / R_ohm if R_ohm > 0 else float("nan")
    est_l, est_r = estimate_l_uh(), estimate_rdc_mohm()
    log("=============== ELP 64/10/50 PLANAR INDUCTOR RESULTS ===============")
    log("Turns = %d | Air gap = %.3f mm | Cu = %.0f um | f = %.6g kHz | I = %.3g A peak"
        % (num_turns, air_gap_z, cu_thick_z * 1000, freq_khz, i_peak_amp))
    log("Inductance          L  = %.3f uH" % L_uh)
    log("AC resistance       R  = %.3f mOhm" % R_mohm)
    log("Reactance           XL = %.4f Ohm" % XL)
    log("Quality factor      Q  = %.1f   (winding only - core loss NOT included)" % Q)
    log("--- sanity check ---")
    log("Rough air-gap estimate of L   : %.2f uH  (FEA includes fringing + leakage)" % est_l)
    log("Rough DC estimate of R        : %.2f mOhm  (skin depth at %.6g kHz = %.3f mm vs Cu %.3f mm)"
        % (est_r, freq_khz, skin_depth_mm(f), cu_thick_z))
    log("====================================================================")
    try:
        p = os.path.join(out_dir(), "elp64_runs_log.csv")
        new = not os.path.exists(p)
        fh = open(p, "ab")
        try:
            w = csv.writer(fh)
            if new:
                w.writerow(["time", "turns", "air_gap_mm", "cu_um", "freq_kHz", "I_A",
                            "L_uH", "R_mOhm", "XL_Ohm", "Q"])
            w.writerow([time.strftime("%Y-%m-%d %H:%M:%S"), num_turns, air_gap_z, cu_thick_z * 1000,
                        freq_khz, i_peak_amp, "%.4f" % L_uh, "%.4f" % R_mohm, "%.5f" % XL, "%.2f" % Q])
        finally:
            fh.close()
        log("Run appended to " + p)
    except Exception as e:
        log("Could not write CSV log (%s)" % e, 1)


def stage3(oProject=None, oDesign=None, oEditor=None):
    log("STAGE 3/3  Region + matrix + %.6g kHz Eddy Current solve" % freq_khz)
    if oDesign is None:
        oProject, oDesign, oEditor = get_active_design()
    names = all_object_names(oEditor)
    if "Term_1" not in names:
        raise RuntimeError("Term_1 not found - run script 02 first.")
    build_region(oEditor)
    try:
        prior = setup_name in [str(x) for x in as_list(oDesign.GetSetups())]
    except Exception:
        prior = False
    if prior:      # re-run on the same design: drop the earlier setup + matrix first
        log("Removing %s / %s from an earlier run" % (setup_name, matrix_name), 1)
        for mod, fn, arg in (("AnalysisSetup", "DeleteSetups", setup_name),
                             ("MaxwellParameterSetup", "DeleteParameters", matrix_name)):
            try:
                getattr(oDesign.GetModule(mod), fn)([arg])
            except Exception as e:
                log("Could not delete %s (%s)" % (arg, e), 1)
    assign_matrix(oDesign)
    insert_setup(oDesign)
    save_project(oProject)
    set_eddy_effects(oDesign.GetModule("BoundarySetup"), oEditor)
    log("Solving ... (adaptive passes are shown in the Progress window)")
    oDesign.AnalyzeAll()
    log("Solve finished - reading Matrix results")
    try:
        L = fetch_matrix_quantity(oDesign, "L")
        R = fetch_matrix_quantity(oDesign, "R")
    except Exception as e:
        log(str(e), 2)
        log("Fallback: Maxwell 3D > Results > Solution Data > Matrix tab shows L and R. "
            "Then compute Q = 2*pi*f*L/R by hand.", 1)
        return
    report(L, R)

def run():
    t0 = time.time()
    try:
        oProject, oDesign, oEditor = stage1()
        stage2(oProject, oDesign, oEditor)
        stage3(oProject, oDesign, oEditor)
        log("ALL STAGES DONE in %.0f s" % (time.time() - t0))
    except Exception:
        log("SCRIPT FAILED:\n" + traceback.format_exc(), 2)


run()
