# -*- coding: utf-8 -*-
# ==============================================================================
#  ELP 64/10/50 Planar Inductor - ANSYS Maxwell 3D (EddyCurrent) Automation
# ------------------------------------------------------------------------------
#  Runtime   : Native IronPython 2.7 inside ANSYS Electronics Desktop
#  Run with  : Tools > Run Script...  (select this file)
#  Libraries : ScriptEnv + standard 'math' only (no pyaedt / numpy / os / etc.)
#
#  Flow:
#    1. New project + Maxwell 3D design (EddyCurrent)
#    2. Ferrite material (mu_r = 2200, sigma = 0.1 S/m)
#    3. Top/bottom ELP 64/10/50 E-halves separated by the air gap
#    4. N stacked rectangular copper rings around the centre leg
#    5. Section (ZX plane, Y=0) + Separate Bodies -> one terminal sheet per ring
#    6. 100 % padded vacuum region
#    7. Coil terminals -> series winding "Winding_Series" (current-driven)
#    8. Matrix "Matrix1" + EddyCurrent setup "Setup1"
#    9. AnalyzeAll, extract L / R from Matrix1, compute Q, print summary
#
#  Coordinate system: origin = centre of the assembled core pair, Z = 0 is the
#  air-gap midplane. X = core length, Y = core depth, Z = stack height.
# ==============================================================================

import ScriptEnv
import math

# ==============================================================================
#  1. CENTRALIZED PARAMETERS  (all lengths in mm)
# ==============================================================================
core_len_x    = 64.0     # Overall core length (X)
win_span_x    = 53.6     # Window span between inner faces of outer legs (X)
core_depth_y  = 50.8     # Core depth (Y)
center_leg_x  = 10.2     # Centre-leg width (X)
half_core_z   = 10.2     # Height of one E-half (Z)
half_win_z    = 5.1      # Window (leg) height of one E-half (Z)
air_gap_z     = 0.5      # Air gap between the two halves (all legs) (Z)
num_turns     = 4        # Number of stacked planar turns
cu_thick_z    = 0.070    # Copper thickness per turn (Z)
layer_pitch_z = 0.50     # Centre-to-centre vertical pitch between turns (Z)
clear_in_xy   = 1.5      # Clearance from centre leg to inner copper edge (X and Y)
clear_out_x   = 1.5      # Clearance from outer copper edge to outer legs (X)
i_peak_amp    = 10.0     # Peak winding current (A)
freq_khz      = 100.0    # Excitation frequency (kHz)

# ---- Material / model options ------------------------------------------------
ferrite_mu_r      = 2200.0
ferrite_sigma     = 0.1          # S/m
enable_core_eddy  = False        # Set True to also solve eddy currents in the ferrite

# ---- Deterministic names -------------------------------------------------------
PROJECT_NAME  = "ELP64_10_50_Planar_Inductor"
DESIGN_NAME   = "ELP64_EddyCurrent"
FERRITE_NAME  = "Ferrite_ELP64_mu2200"
WINDING_NAME  = "Winding_Series"
MATRIX_NAME   = "Matrix1"
SETUP_NAME    = "Setup1"
REGION_NAME   = "Region"

# ==============================================================================
#  2. DERIVED GEOMETRY
# ==============================================================================
gap_half     = air_gap_z / 2.0
outer_leg_x  = (core_len_x - win_span_x) / 2.0      # 5.2 mm
win_x_in     = center_leg_x / 2.0                   # inner window edge |x|
win_x_out    = win_span_x / 2.0                     # outer window edge |x|
half_depth_y = core_depth_y / 2.0

# Planar ring: uniform trace width; inner opening clears the centre leg by
# clear_in_xy in X and Y, outer edge clears the outer legs by clear_out_x in X.
ring_in_x  = win_x_in + clear_in_xy
ring_in_y  = half_depth_y + clear_in_xy
ring_out_x = win_x_out - clear_out_x
ring_width = ring_out_x - ring_in_x
ring_out_y = ring_in_y + ring_width

TOOL_EPS = 0.1    # mm, overshoot for subtraction tools (avoids coincident faces)

# ==============================================================================
#  3. AEDT SESSION
# ==============================================================================
ScriptEnv.Initialize("Ansoft.ElectronicsDesktop")
oDesktop.RestoreWindow()

_msg_proj = [""]
_msg_dsgn = [""]


def log(text, severity=0):
    """severity: 0 = info, 1 = warning, 2 = error"""
    try:
        oDesktop.AddMessage(_msg_proj[0], _msg_dsgn[0], severity, text)
    except Exception:
        oDesktop.AddMessage("", "", severity, text)


def mm(v):
    return "%.6fmm" % v


# ==============================================================================
#  4. PARAMETER SANITY CHECKS
# ==============================================================================
def validate_parameters():
    errors = []
    if outer_leg_x <= 0.0:
        errors.append("win_span_x must be smaller than core_len_x.")
    if center_leg_x >= win_span_x:
        errors.append("center_leg_x must be smaller than win_span_x.")
    if half_win_z >= half_core_z:
        errors.append("half_win_z must be smaller than half_core_z.")
    if ring_width <= 0.0:
        errors.append("Clearances leave no room for copper (ring width <= 0).")
    if num_turns < 1:
        errors.append("num_turns must be >= 1.")
    if num_turns > 1 and layer_pitch_z <= cu_thick_z:
        errors.append("layer_pitch_z must exceed cu_thick_z (turns would overlap).")
    stack_top = (num_turns - 1) / 2.0 * layer_pitch_z + cu_thick_z / 2.0
    if stack_top >= gap_half + half_win_z:
        errors.append("Turn stack (+/-%.3f mm) does not fit in window (+/-%.3f mm)."
                      % (stack_top, gap_half + half_win_z))
    return errors


# ==============================================================================
#  5. MODELER HELPERS
# ==============================================================================
def attrs(name, material, color, transparency=0.0, flags=""):
    return ["NAME:Attributes",
            "Name:=", name,
            "Flags:=", flags,
            "Color:=", color,
            "Transparency:=", transparency,
            "PartCoordinateSystem:=", "Global",
            "UDMId:=", "",
            "MaterialValue:=", "\"" + material + "\"",
            "SurfaceMaterialValue:=", "\"\"",
            "SolveInside:=", True,
            "IsMaterialEditable:=", True,
            "UseMaterialAppearance:=", False,
            "IsLightweight:=", False]


def create_box(oEditor, name, x0, y0, z0, dx, dy, dz, material, color, transparency=0.0):
    oEditor.CreateBox(
        ["NAME:BoxParameters",
         "XPosition:=", mm(x0), "YPosition:=", mm(y0), "ZPosition:=", mm(z0),
         "XSize:=", mm(dx), "YSize:=", mm(dy), "ZSize:=", mm(dz)],
        attrs(name, material, color, transparency))
    return name


def subtract(oEditor, blank, tools):
    oEditor.Subtract(
        ["NAME:Selections",
         "Blank Parts:=", blank,
         "Tool Parts:=", ",".join(tools)],
        ["NAME:SubtractParameters", "KeepOriginals:=", False])


def rename(oEditor, old, new):
    if old == new:
        return
    oEditor.ChangeProperty(
        ["NAME:AllTabs",
         ["NAME:Geometry3DAttributeTab",
          ["NAME:PropServers", old],
          ["NAME:ChangedProps", ["NAME:Name", "Value:=", new]]]])


def delete_objs(oEditor, names):
    if names:
        oEditor.Delete(["NAME:Selections", "Selections:=", ",".join(names)])


def sheet_names(oEditor):
    try:
        return [str(s) for s in oEditor.GetObjectsInGroup("Sheets")]
    except Exception:
        return []


def sheet_center(oEditor, name):
    fids = oEditor.GetFaceIDs(name)
    c = oEditor.GetFaceCenter(int(fids[0]))
    return [float(c[0]), float(c[1]), float(c[2])]


# ==============================================================================
#  6. BUILD STEPS
# ==============================================================================
def create_ferrite(oProject):
    oDef = oProject.GetDefinitionManager()
    if not oDef.DoesMaterialExist(FERRITE_NAME):
        oDef.AddMaterial(
            ["NAME:" + FERRITE_NAME,
             "CoordinateSystemType:=", "Cartesian",
             "BulkOrSurfaceType:=", 1,
             ["NAME:PhysicsTypes", "set:=", ["Electromagnetic"]],
             "permeability:=", "%g" % ferrite_mu_r,
             "conductivity:=", "%g" % ferrite_sigma])
    log("Material '%s' ready (mu_r=%g, sigma=%g S/m)."
        % (FERRITE_NAME, ferrite_mu_r, ferrite_sigma))


def build_core_half(oEditor, name, top):
    """E-half: solid block minus the two windows. Legs face the air gap."""
    if top:
        z_block = gap_half
        z_win = gap_half - TOOL_EPS
    else:
        z_block = -gap_half - half_core_z
        z_win = -gap_half - half_win_z
    win_dz = half_win_z + TOOL_EPS

    create_box(oEditor, name,
               -core_len_x / 2.0, -half_depth_y, z_block,
               core_len_x, core_depth_y, half_core_z,
               FERRITE_NAME, "(96 96 96)", 0.6)

    win_dx = win_x_out - win_x_in
    y0 = -half_depth_y - TOOL_EPS
    dy = core_depth_y + 2.0 * TOOL_EPS
    tool_l = create_box(oEditor, name + "_WinL", -win_x_out, y0, z_win,
                        win_dx, dy, win_dz, "vacuum", "(200 200 255)")
    tool_r = create_box(oEditor, name + "_WinR", win_x_in, y0, z_win,
                        win_dx, dy, win_dz, "vacuum", "(200 200 255)")
    subtract(oEditor, name, [tool_l, tool_r])
    return name


def build_turns(oEditor):
    turns = []
    for i in range(num_turns):
        name = "Turn_%d" % (i + 1)
        zc = (i - (num_turns - 1) / 2.0) * layer_pitch_z
        z0 = zc - cu_thick_z / 2.0
        create_box(oEditor, name,
                   -ring_out_x, -ring_out_y, z0,
                   2.0 * ring_out_x, 2.0 * ring_out_y, cu_thick_z,
                   "copper", "(255 128 0)")
        hole = create_box(oEditor, name + "_Hole",
                          -ring_in_x, -ring_in_y, z0 - TOOL_EPS,
                          2.0 * ring_in_x, 2.0 * ring_in_y, cu_thick_z + 2.0 * TOOL_EPS,
                          "vacuum", "(200 200 255)")
        subtract(oEditor, name, [hole])
        turns.append(name)
        log("Created %s at Z = %.4f mm (t = %.3f mm)." % (name, zc, cu_thick_z))
    return turns


def extract_terminal(oEditor, turn, idx):
    """Section turn on ZX plane (Y=0), separate the two lumps, keep the +X one."""
    term_name = "Term_%d" % idx
    before = set(sheet_names(oEditor))

    oEditor.Section(
        ["NAME:Selections", "Selections:=", turn, "NewPartsModelFlag:=", "Model"],
        ["NAME:SectionToParameters",
         "CreateNewObjects:=", True,
         "SectionPlane:=", "ZX",
         "SectionCrossObject:=", False])

    sec = list(set(sheet_names(oEditor)) - before)
    if len(sec) != 1:
        raise Exception("Section of %s produced %d sheets (expected 1)." % (turn, len(sec)))

    oEditor.SeparateBody(
        ["NAME:Selections", "Selections:=", sec[0], "NewPartsModelFlag:=", "Model"],
        ["CreateGroupsForNewObjects:=", False])

    pieces = list(set(sheet_names(oEditor)) - before)
    if len(pieces) != 2:
        raise Exception("Separate Bodies on %s produced %d sheets (expected 2)."
                        % (sec[0], len(pieces)))

    keep = None
    discard = []
    for p in pieces:
        if sheet_center(oEditor, p)[0] > 0.0 and keep is None:
            keep = p
        else:
            discard.append(p)
    if keep is None:
        raise Exception("No +X terminal sheet found for %s." % turn)

    delete_objs(oEditor, discard)
    rename(oEditor, keep, term_name)
    log("Terminal sheet %s extracted (+X side of %s)." % (term_name, turn))
    return term_name


def set_eddy_effects(oDesign, turns, cores):
    data = []
    for t in turns:
        data.append(["NAME:Data", "Object Name:=", t,
                     "Eddy Effect:=", True, "Displacement Current:=", False])
    for c in cores:
        data.append(["NAME:Data", "Object Name:=", c,
                     "Eddy Effect:=", enable_core_eddy, "Displacement Current:=", False])
    oBnd = oDesign.GetModule("BoundarySetup")
    oBnd.SetEddyEffect(["NAME:Eddy Effect Setting", ["NAME:EddyEffectVector"] + data])
    log("Eddy effects enabled on all turns (cores: %s)." % enable_core_eddy)


def create_region(oEditor):
    params = ["NAME:RegionParameters"]
    for ax in ["+X", "-X", "+Y", "-Y", "+Z", "-Z"]:
        params += [ax + "PaddingType:=", "Percentage Offset", ax + "Padding:=", "100"]
    oEditor.CreateRegion(params,
                         attrs(REGION_NAME, "vacuum", "(143 175 143)", 0.0, "Wireframe#"))
    log("Vacuum region '%s' created (100 %% padding)." % REGION_NAME)


def assign_excitations(oDesign, terms):
    oBnd = oDesign.GetModule("BoundarySetup")
    oBnd.AssignWindingGroup(
        ["NAME:" + WINDING_NAME,
         "Type:=", "Current",
         "IsSolid:=", True,
         "Current:=", "%gA" % i_peak_amp,
         "Resistance:=", "0ohm",
         "Inductance:=", "0nH",
         "Voltage:=", "0mV",
         "ParallelBranchesNum:=", "1",
         "Phase:=", "0deg"])

    ct_names = []
    for i, t in enumerate(terms):
        ct = "CoilTerm_%d" % (i + 1)
        # All terminals lie in the same ZX plane on the +X side -> identical
        # normal; the same polarity flag keeps the current direction aligned.
        oBnd.AssignCoilTerminal(
            ["NAME:" + ct,
             "Objects:=", [t],
             "Conductor number:=", "1",
             "Point out of terminal:=", False])
        ct_names.append(ct)

    oBnd.AddWindingTerminals(WINDING_NAME, ct_names)
    log("Winding '%s': %d coil terminals in series, I = %g A peak."
        % (WINDING_NAME, len(ct_names), i_peak_amp))


def assign_matrix(oDesign):
    oPar = oDesign.GetModule("MaxwellParameterSetup")
    oPar.AssignMatrix(
        ["NAME:" + MATRIX_NAME,
         ["NAME:MatrixEntry",
          ["NAME:MatrixEntry", "Source:=", WINDING_NAME, "NumberOfTurns:=", "1"]]])
    log("Matrix '%s' assigned with source '%s'." % (MATRIX_NAME, WINDING_NAME))


def insert_setup(oDesign):
    oAna = oDesign.GetModule("AnalysisSetup")
    oAna.InsertSetup("EddyCurrent",
        ["NAME:" + SETUP_NAME,
         "Enabled:=", True,
         ["NAME:MeshLink", "ImportMesh:=", False],
         "MaximumPasses:=", 10,
         "MinimumPasses:=", 2,
         "MinimumConvergedPasses:=", 1,
         "PercentRefinement:=", 30,
         "SolveFieldOnly:=", False,
         "PercentError:=", 1.0,
         "SolveMatrixAtLast:=", True,
         "UseNonLinearIterNum:=", False,
         "UseIterativeSolver:=", False,
         "RelativeResidual:=", 1E-05,
         "ComputeForceDensity:=", False,
         "ComputePowerLoss:=", False,
         "Frequency:=", "%gkHz" % freq_khz,
         "HasSweepSetup:=", False])
    log("Setup '%s': f = %g kHz, MaxPasses = 10, Error = 1 %%, Refine = 30 %%."
        % (SETUP_NAME, freq_khz))


# ==============================================================================
#  7. RESULT EXTRACTION
# ==============================================================================
_UNIT_SCALE = {
    "h": 1.0, "mh": 1e-3, "uh": 1e-6, "nh": 1e-9, "ph": 1e-12,
    "ohm": 1.0, "mohm": 1e-3, "uohm": 1e-6, "kohm": 1e3, "megohm": 1e6,
}


def _csv_split(line):
    out, cur, inq = [], "", False
    for ch in line:
        if ch == '"':
            inq = not inq
        elif ch == ',' and not inq:
            out.append(cur.strip())
            cur = ""
        else:
            cur += ch
    out.append(cur.strip())
    return out


def _query_solution_data(oDesign, qty):
    """Try the direct solution-data API (returns SI units). None on failure."""
    oRep = oDesign.GetModule("ReportSetup")
    sol = SETUP_NAME + " : LastAdaptive"
    exprs = ["%s.%s(%s,%s)" % (MATRIX_NAME, qty, WINDING_NAME, WINDING_NAME),
             "%s(%s,%s)" % (qty, WINDING_NAME, WINDING_NAME)]
    contexts = [[], ["Context:=", MATRIX_NAME]]
    families = [["Freq:=", ["All"], "Phase:=", ["0deg"]],
                ["Freq:=", ["All"]],
                ["Phase:=", ["0deg"]],
                []]
    for ex in exprs:
        for ctx in contexts:
            for fam in families:
                try:
                    data = oRep.GetSolutionDataPerVariation(
                        "EddyCurrent", sol, ctx, fam, [ex])
                    vals = data[0].GetRealDataValues(ex, True)
                    if vals is not None and len(vals) > 0:
                        return float(vals[len(vals) - 1])
                except Exception:
                    pass
    return None


def _query_via_csv(oDesign, oProject, qty):
    """Fallback: data-table report -> CSV export -> parse (handles units)."""
    oRep = oDesign.GetModule("ReportSetup")
    sol = SETUP_NAME + " : LastAdaptive"
    rpt = "Auto_%s_Table" % qty
    ex = "%s.%s(%s,%s)" % (MATRIX_NAME, qty, WINDING_NAME, WINDING_NAME)
    path = oProject.GetPath().replace("\\", "/").rstrip("/") + "/" + rpt + ".csv"
    try:
        try:
            oRep.DeleteReports([rpt])
        except Exception:
            pass
        oRep.CreateReport(rpt, "EddyCurrent", "Data Table", sol,
                          ["Context:=", MATRIX_NAME],
                          ["Freq:=", ["All"], "Phase:=", ["0deg"]],
                          ["X Component:=", "Freq", "Y Component:=", [ex]])
        oRep.ExportToFile(rpt, path)
        f = open(path, "r")
        lines = [l for l in f.read().splitlines() if l.strip()]
        f.close()
        header = _csv_split(lines[0])
        row = _csv_split(lines[-1])
        col = len(header) - 1
        unit = ""
        h = header[col]
        if "[" in h and "]" in h:
            unit = h[h.rfind("[") + 1:h.rfind("]")].strip().lower()
        scale = _UNIT_SCALE.get(unit, 1.0)
        return float(row[col]) * scale
    except Exception as e:
        log("CSV fallback for %s failed: %s" % (qty, str(e)), 1)
        return None


def get_matrix_value(oDesign, oProject, qty):
    v = _query_solution_data(oDesign, qty)
    if v is None:
        v = _query_via_csv(oDesign, oProject, qty)
    if v is None:
        raise Exception("Could not extract %s from %s." % (qty, MATRIX_NAME))
    return v


# ==============================================================================
#  8. MAIN
# ==============================================================================
def main():
    errs = validate_parameters()
    if errs:
        for e in errs:
            log("Parameter error: " + e, 2)
        return

    # ---- Project / design -----------------------------------------------------
    oProject = oDesktop.NewProject()
    try:
        save_path = (oDesktop.GetProjectDirectory().replace("\\", "/").rstrip("/")
                     + "/" + PROJECT_NAME + ".aedt")
        oProject.SaveAs(save_path, True)
    except Exception:
        log("Could not save as '%s'; continuing with default project name." % PROJECT_NAME, 1)

    oProject.InsertDesign("Maxwell 3D", DESIGN_NAME, "EddyCurrent", "")
    oDesign = oProject.SetActiveDesign(DESIGN_NAME)
    try:
        oDesign.SetSolutionType("EddyCurrent")
    except Exception:
        pass
    _msg_proj[0] = oProject.GetName()
    _msg_dsgn[0] = DESIGN_NAME

    oEditor = oDesign.SetActiveEditor("3D Modeler")
    oEditor.SetModelUnits(["NAME:Units Parameter", "Units:=", "mm", "Rescale:=", False])
    log("Maxwell 3D design '%s' (EddyCurrent) created." % DESIGN_NAME)

    # ---- Materials & geometry ---------------------------------------------------
    create_ferrite(oProject)
    cores = [build_core_half(oEditor, "Core_Top", True),
             build_core_half(oEditor, "Core_Bottom", False)]
    log("ELP 64/10/50 core pair built: outer legs %.2f mm, centre leg %.2f mm, gap %.3f mm."
        % (outer_leg_x, center_leg_x, air_gap_z))

    log("Ring footprint: inner %.2f x %.2f mm, outer %.2f x %.2f mm, trace width %.2f mm."
        % (2 * ring_in_x, 2 * ring_in_y, 2 * ring_out_x, 2 * ring_out_y, ring_width))
    turns = build_turns(oEditor)
    set_eddy_effects(oDesign, turns, cores)

    terms = []
    for i, t in enumerate(turns):
        terms.append(extract_terminal(oEditor, t, i + 1))

    create_region(oEditor)
    try:
        oEditor.FitAll()
    except Exception:
        pass

    # ---- Excitations, matrix, setup -------------------------------------------------
    assign_excitations(oDesign, terms)
    assign_matrix(oDesign)
    insert_setup(oDesign)
    oProject.Save()

    # ---- Solve --------------------------------------------------------------------------
    log("Starting AnalyzeAll ...")
    oDesign.AnalyzeAll()
    oProject.Save()
    log("Solve finished.")

    # ---- Results ------------------------------------------------------------------------
    L_H = get_matrix_value(oDesign, oProject, "L")
    R_ohm = get_matrix_value(oDesign, oProject, "R")
    f_hz = freq_khz * 1.0e3
    L_uH = L_H * 1.0e6
    R_mohm = R_ohm * 1.0e3
    Q = (2.0 * math.pi * f_hz * L_H) / R_ohm if R_ohm > 0.0 else float("inf")

    bar = "=" * 58
    summary = [
        bar,
        " ELP 64/10/50 PLANAR INDUCTOR - RESULTS (%s)" % MATRIX_NAME,
        bar,
        " Turns (series)       : %d" % num_turns,
        " Air gap              : %.3f mm" % air_gap_z,
        " Frequency            : %.3f kHz" % freq_khz,
        " Drive current (peak) : %.3f A" % i_peak_amp,
        "----------------------------------------------------------",
        " Inductance  L        : %12.4f uH" % L_uH,
        " AC resistance R      : %12.4f mOhm" % R_mohm,
        " Quality factor Q     : %12.2f" % Q,
        bar,
    ]
    for line in summary:
        log(line)


try:
    main()
except Exception as ex:
    log("Script aborted: %s" % str(ex), 2)
    raise