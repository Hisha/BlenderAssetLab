# BlenderAssetLab Project Instructions

These instructions apply to every OpenCode session working in this workspace.

## Environment

- Repository root: the checkout containing this file (no user-home path is
  required by toolkit source).
- Blender executable: selectable with `--blender`, the `BLENDER` environment
  variable, or `PATH`. Remote workers use the configured worker entry.
- Required Blender version: **4.5.17 LTS** (verify with `blender --version`).
- Execution is **headless** only: `blender --background --python <script.py>`.
- Never require a graphical Blender session.
- Rendering uses **CPU Cycles** only. Configure explicit CPU threads; there is
  no supported GPU rendering device.
- Use meters internally in all modeling code.
- Generated output belongs under `output/` (or `BAL_OUTPUT_DIR`). Do not rely
  on host-specific absolute output paths.
- Do not install software or modify operating-system configuration.
- Do not modify files outside this checkout except the isolated remote job
  workspace created by the explicit remote test runner. Never modify an
  original SpaceAssetLab installation or shared storage.
- Preserve existing experiments, assets, tests and reports.

## Boolean Solver Policy (mandatory)

- **Never use the EXACT Boolean solver.** It has produced reproducible geometry
  corruption on this hardware.
- Use the **MANIFOLD** solver for closed manifold operands.
- Validate both operands before a Boolean and validate the result afterwards
  (finiteness, manifoldness, signed volume, dimensions).

## Reference Library Usage

- Before implementing Blender operations, consult `references/README.md` for the
  indexed list of verified reference modules.
- Read only the reference files relevant to the task. Do not load the entire
  library unnecessarily; context is limited.
- Reuse verified functions from `references/` where appropriate instead of
  re-deriving Blender API calls.
- Each module is asset-category independent. Do not add spaceship-, station-,
  or other predetermined asset generators to the reference library.
- Reference modules must not modify the scene when imported; demonstrations run
  only under `if __name__ == "__main__":` or through their documented functions.

## Implementation Requirements

- Use Blender 4.5.17-compatible Python APIs.
- Prefer direct data APIs and `bmesh`; use operators only with correct context.
- Keep functions small, documented and reusable. Include practical examples.
- Assign meaningful object names and validate results with measured values.
- Do not introduce unnecessary dependencies. `bpy`, `bmesh`, `mathutils` and the
  Blender-bundled `numpy` are available.

## Independent Validation

- Every reference module has an independent test under `tests/references/`.
- Tests must execute the real implementation inside the installed Blender.
  Mocked Blender APIs are not acceptable substitutes.
- Negative tests must demonstrate that validation rejects invalid geometry.
- Image validation must reject blank, uniform or completely transparent renders.
- Reports must contain actual measured values, expected values, pass/fail status
  and failure explanations.
- Closed-solid validation must fail on unexpected non-manifold edges, non-finite
  coordinates, degenerate geometry, or invalid signed volume.
- Never use absolute volume to hide incorrect face winding.

## Render Verification

- Do not use image-reading tools to inspect renders.
- Verify renders programmatically: dimensions, file integrity, pixel statistics.
- A render is only valid when it contains non-uniform, non-transparent geometry.

## Editable Project and Export Requirements

- Deliver an editable `.blend` project for every generated asset.
- Export selected assets to FBX and GLB and verify the files exist and reimport.
- Preserve material assignments where the format supports them.
- Document scale/orientation explicitly. Internal units are meters; Unreal Engine
  consumes centimeters (1 m = 100 cm). Do not claim Unreal compatibility was
  independently verified unless an actual Unreal import test was performed.

## Reporting Integrity

- Never report a test as passing unless its assertions actually ran and passed.
- Do not weaken acceptance criteria to accommodate implementation defects.
- Do not ignore non-zero exit codes.
- Distinguish implemented, verified by inspection, and verified by execution.
- Record actual execution times in test reports.

## Verification Commands

Run the complete suite (Blender 4.5.17 LTS required):

```bash
python3 tests/run_reference_suite.py --blender /path/to/blender-4.5.17
```

Run one test directly:

```bash
/path/to/blender --background --factory-startup --python-exit-code 1 \
  --python tests/references/test_primitives.py
```

Remote execution uses staged snapshots and isolated workspaces; see
`documentation/REMOTE_EXECUTION.md`. Original SpaceAssetLab directories are
never used as the staged source.

## Temporary storage and generated artifacts

- Never create temporary staging directories directly in the user's home directory.
- Use /tmp for short-lived temporary storage.
- Use /var/tmp when temporary storage must survive a reboot.
- Use mktemp to create unique temporary directories.
- Store persistent development artifacts, generated assets, renders,
  logs and test evidence under the repository's output/ directory.
- Clean up temporary directories created during an assignment when
  they are no longer required.
- Never delete unrelated user files or temporary directories.
- Never write generated artifacts into protected toolkit installations.
