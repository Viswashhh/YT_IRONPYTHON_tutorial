# Specification Addendum (v1.1) - lessons from real Maxwell runs

Apply these on top of `ELP64_Planar_Inductor_Automation_Specification.pdf`. No dimension or value in the PDF changes.

1. **Section plane name.** The PDF says "XZ plane (Y = 0)". In the AEDT scripting API the plane is called **`ZX`**
   (valid names: XY, YZ, ZX). Using "XZ" fails with `Plane does not exist`.
2. **Eddy effects.** Enable them only on the copper turns. Ferrite (sigma = 0.1 S/m) and the vacuum region are
   non-conductors in Maxwell; enabling eddy effects on them stops the solver.
3. **Material definition.** Define the linear ferrite with only `permittivity`, `permeability`, `conductivity`.
4. **Solver naming.** AEDT 2025 R2+ calls "Eddy Current" **"AC Magnetic"**. Older versions (e.g. 2024 R1.1) use "Eddy Current".
5. **Frequency unit.** Section 3 lists `freq_hz`; the scripts and prompts use `freq_khz = 100.0`.
6. **Convergence.** 1 % in 10 passes may not be reached; 10 % is a sensible first-look setting.
7. **Quality factor.** Q = 2*pi*f*L / R covers the winding only; core loss is not included.
