# BAL-003 Progress

**Status: COMPLETE — 2026-12-05**

- Implemented the persistent authenticated remote Blender worker service.
- Added immutable service deployment, exact toolkit pinning and integrity checks.
- Implemented Bubblewrap isolation, bounded tmpfs and cgroup-v2 enforcement.
- Added automated production acceptance and independent artifact validation.
- Corrected production defects through bal003-prod4.
- Corrected the final acceptance-client and local process-control test fixtures.
- Final local regression: 107/107 PASS in 7.567 seconds.
- FluxBox production acceptance: 31/31 PASS, exit 0.
- StoryAI production acceptance: 31/31 PASS, exit 0.
- Both workers passed 1051 reference assertions and all seven hardware checks.
- All mandatory isolation and resource-enforcement checks passed.
- Both production services are active and enabled at boot.
- Both APIs remain bound exclusively to 127.0.0.1:8765.
- Production evidence collected and checksum-verified on Nitro5Laptop.
- Original toolkit VERSION, references, tests and v1.0.0 tag preserved.
- Remaining limitations are documented in completion_report.md.
- BAL-004 is the next assignment.

# BAL-002 Progress

- Read `assignments/BAL-002.md`, `AGENTS.md`, existing release/remote/testing
  documentation and the baseline implementation.
- Confirmed annotated `v1.0.0` resolves to
  `254e1e5859570ebec1c48be3711a76ae45fae308` and did not modify the tag.
- Identified baseline gaps: rsync lacked the configured SSH options, transferred
  trees were not digest-verified, staging followed symlinks, Blender 4.5.17 was
  not enforced, and bytecode caches could be written into the toolkit.
- Added `assetlab/environment.py`, `assetlab/release.py`,
  `assetlab/deployment.py`, `scripts/bal_release.py` and `scripts/baladmin.py`.
  Packaging reads allowlisted committed Git objects only; installation requires
  root plus a trusted manifest digest, validates staging, publishes atomically,
  and keeps exact-version pinning separate from `current`.
- Hardened `assetlab/remote.py` with installed-job modes (`suite-installed`,
  `acceptance-installed`, `command-installed`), shared SSH/rsync options,
  post-transfer digest verification, symlink/special-file rejection, strict
  Blender enforcement, before/after release verification, release metadata and
  `PYTHONPYCACHEPREFIX` under job output.
- Added `tests/test_release_tooling.py`, `tests/runtime_probe.py` and expanded
  runner tests. Local suite: `Ran 55 tests ... OK`, exit 0.
- Built `v1.0.0` twice with byte-identical output:
  - archive `0550d77c...625c`
  - manifest `09cd00c2...819f`
  - content digest `872982d2...1cb3`
  - 56 files, 523,729 payload bytes.
- Installed v1.0.0 into read-only unprivileged fixture prefixes on FluxBox and
  StoryAI, activated `current`, and verified exact inventories.
- Ran installed fixture suite on both workers against the installed release:
  1,051 assertions each, 0 failures, Blender 4.5.17 LTS, integrity `PASS`
  before and after.
- Ran installed fixture acceptance on both workers: 7/7 checks each, including
  Cycles CPU render; integrity `PASS` before and after.
- Ran the runtime probe against read-only fixture releases on both workers:
  all edit/create/rename/delete/`current`-replace attempts denied, release
  inventory unchanged, job-output write allowed. These runs used `smithkt` and
  filesystem modes, so they are fixture tests, not `bal`-identity evidence.
- Fixed the known `KeyError: 'manifest_sha256'` defect: the remote release
  verifier now computes the manifest digest independently from the actual remote
  `RELEASE_MANIFEST.json` and returns it; the runner validates required fields
  and compares the digest against the trusted local expected value. Added a
  regression test class (`RemoteVerifyManifestDigestTests`).
- Re-ran the installed fixture suite on both workers after the fix: 1,051
  assertions each, 0 failures, integrity PASS before and after.
- Re-ran the installed fixture acceptance on both workers after the fix: 7/7
  checks each, integrity PASS before and after.
- Re-ran the runtime probe on both workers after the fix: 13/13 denial checks
  each, inventory unchanged, output write allowed.
- Local suite: 55 tests, OK, exit 0.
- An initial installed suite run correctly failed integrity verification because
  Blender wrote `__pycache__` into the fixture release. Redirecting
  `PYTHONPYCACHEPREFIX` to job output fixed the runner; subsequent runs passed
  with unchanged release digests.
- Wrote deployment/rollback/security documentation and owner commands. No
  production `/opt` install, `bal` user creation, sudo, commit, push, tag or
  publication was performed by the agent.
- Reviewed `documentation/DEPLOYMENT.md` and fixed a real issue: the runtime
  identity section used a hardcoded `BLENDER=/home/smithkt/.local/bin/blender`
  path inside a user's home directory. The documentation now requires Blender
  4.5.17 LTS to be installed in a location readable and executable by `bal`
  (for example `/opt/blender/4.5.17/blender`), owned by root, with no write
  access for `bal`, and explicitly forbids pointing `BLENDER` at a path inside
  any user's home directory. The runtime command now uses
  `BLENDER=/opt/blender/4.5.17/blender`.
- Corrected `documentation/DEPLOYMENT.md` to the actual production layout:
  Blender at `/opt/blender/4.5.17/blender`, toolkit at
  `/opt/blenderassetlab/versions/1.0.0`, active symlink
  `/opt/blenderassetlab/current`, root-only admin at
  `/opt/blenderassetlab/admin` (mode 0700), runtime probe at
  `/usr/local/lib/blenderassetlab/runtime_probe.py`, protected disposable fixture
  at `/opt/blenderassetlab/probe-fixture`, writable jobs at
  `/var/lib/blenderassetlab/jobs` and writable cache at
  `/var/lib/blenderassetlab/cache`.
- Fixed staging instructions to use unique `mktemp` directories, preserve
  relative paths with `rsync -R`, and exclude Python bytecode caches.
- Documented the admin directory root-owned mode 0700 and that admin commands
  requiring a working directory must enter it inside a privileged shell.
- Documented the successful production permission probe (13/13 on both workers)
  and installed acceptance procedures (1,051/1,051 suite and 7/7 acceptance on
  both workers, executed as `bal`).
- Provided administrator commands to collect actual production JSON reports
  from both workers into local `output/evidence/` directories. These reports are
  not fabricated; they must be copied from the workers by the administrator.

**Production deployment is complete on both workers.** The dedicated `bal`
runtime identity (UID 997, GID 998 `baljobs`) was created by the owner with no
sudo privileges and no deployment credentials. The production runtime permission
probe passed 13/13 on both workers, and the installed acceptance procedures
passed 1,051/1,051 suite and 7/7 acceptance on both workers, with release
integrity `PASS` before and after. Earlier fixture testing (unprivileged,
`smithkt`, uid 1000) is clearly distinguished from actual production testing.

Production evidence was collected from both workers and retained under
`output/evidence/BAL-002/FluxBox/` and
`output/evidence/BAL-002/StoryAI/`. All ten JSON reports passed SHA-256
verification. Generated evidence remains excluded from Git.

Final local regression testing passed 55/55 tests in 1.978 seconds.
The original VERSION, reference modules, reference tests and v1.0.0
tag remain unchanged.

**BAL-002 implementation and production acceptance: COMPLETE.**
Full worker execution isolation remains within BAL-003.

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
