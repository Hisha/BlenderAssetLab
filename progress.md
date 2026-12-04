# BAL-001 Progress

- Read `assignments/BAL-001.md` and both project instruction files.
- Captured the 39-file pre-edit SHA-256 inventory in
  `documentation/IMPORT_INVENTORY.md`.
- Verified SSH access and Blender 4.5.17 LTS on FluxBox and StoryAI. The laptop
  has Blender 5.2.1, so execution evidence came from the two required workers.
- Confirmed the imported suite baseline on FluxBox before migration:
  1,032 module assertions + 19 integration assertions = 1,051 checks.
- Added `VERSION` / `assetlab.version`, repository-relative output handling,
  documentation, ignore rules and version/changelog files.
- Added `assetlab.remote` and `scripts/remote_test_runner.py`: staged source,
  unique remote workspaces, SSH `BatchMode`, rsync, timeouts, exit propagation,
  logs/reports retrieval and run manifests.
- Added laptop-side runner unit tests and a controlled remote probe fixture.
- Fixed three runner defects found during execution: OpenSSH warning parsing,
  missing `assetlab/` in the staged snapshot, and shell variable expansion for
  the acceptance Blender command.
- Ran the final suite and acceptance on both workers; both passed.
- Verified runner failure propagation (exit 7 preserved), distinct job
  directories/results, unavailable host handling (exit 255) and invalid
  configuration handling (exit 2).
- Verified the final source digest independently
  (`39b129fb...b61`, 46 files) and inspected Git status: no commits, no staged
  files, generated output and local worker config ignored.
- No commit, push, tag, release or GitHub change was performed.

Final evidence is listed in `completion_report.md`.
