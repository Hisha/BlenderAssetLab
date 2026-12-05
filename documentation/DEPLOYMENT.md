# Deployment and Rollback

This document covers protected installation of an approved BlenderAssetLab
release on a worker. Packaging and verification are unprivileged; installation,
activation and rollback in `/opt/blenderassetlab` require the owner to run
reviewed commands with root privileges.

Nothing here publishes a release, creates a Git tag, or changes GitHub.

## Trust model

A release package has three separate integrity layers:

1. **Git identity.** The builder resolves an approved commit/tag and reads
   allowlisted payloads from that commit with `git cat-file`. The working tree is
   not packaged. `v1.0.0` is pinned to
   `254e1e5859570ebec1c48be3711a76ae45fae308`.
2. **Content inventory.** `RELEASE_MANIFEST.json` records every file path,
   SHA-256, size and mode, plus the archive SHA-256, file count and a content
   digest.
3. **Owner trust anchor.** The installer requires
   `--trusted-manifest-sha256` for production. A manifest and its checksums are
   self-consistent even when an attacker supplies both; only a digest obtained
   from a trusted local build or trusted transfer authenticates them. The owner
   must compare that digest out of band before installing.

The installed tree is verified again before and after every installed job.
Checksums protect toolkit integrity. They do not make arbitrary Python code safe,
isolate host resources, or protect the laptop development checkout from an agent
running as its owner.

## Current approved artifact

Built from annotated tag `v1.0.0` at commit
`254e1e5859570ebec1c48be3711a76ae45fae308`:

| Field | Value |
| --- | --- |
| Files | 56 |
| Payload bytes | 523,729 |
| Archive | `blenderassetlab-1.0.0.tar.gz` |
| Archive SHA-256 | `0550d77c226e8e3f974d1a83cc1bd637884c545ea033c19d2f45bec45975625c` |
| Manifest SHA-256 | `09cd00c28a87a1f267e23442d1fcf3b8e682a9ab59ace829111c71361585819f` |
| Content digest | `872982d2221b091b14c3c76ecdb29b9de639dccbf8d6e335e34664631a921cb3` |
| Required Blender | 4.5.17 LTS |

These values describe the immutable `v1.0.0` baseline. BAL-002 tooling and
documentation are unreleased working-tree changes and are not part of this
package.

## Build and verify (laptop, unprivileged)

```bash
cd /home/smithkt/git/BlenderAssetLab

git rev-parse v1.0.0^{}
# 254e1e5859570ebec1c48be3711a76ae45fae308

python3 scripts/bal_release.py build \
  --tag v1.0.0 --version 1.0.0 --output-dir output/releases

sha256sum output/releases/blenderassetlab-1.0.0.tar.gz \
          output/releases/blenderassetlab-1.0.0.manifest.json

python3 scripts/bal_release.py verify \
  --archive output/releases/blenderassetlab-1.0.0.tar.gz \
  --manifest output/releases/blenderassetlab-1.0.0.manifest.json \
  --expected-manifest-sha256 09cd00c28a87a1f267e23442d1fcf3b8e682a9ab59ace829111c71361585819f
```

The builder refuses to overwrite an existing artifact with different bytes.
Repeating the build from the same commit produces the same archive and manifest
bytes. Outputs under `output/` are ignored by Git.

## Production layout (both workers)

The production deployment on FluxBox and StoryAI uses this layout:

| Path | Owner | Mode | Purpose |
| --- | --- | --- | --- |
| `/opt/blender/4.5.17/blender` | root | 0755 | Blender 4.5.17 LTS executable |
| `/opt/blenderassetlab/versions/1.0.0/` | root | 0755 | Installed toolkit release |
| `/opt/blenderassetlab/current` | root | symlink | Active release (`versions/1.0.0`) |
| `/opt/blenderassetlab/admin/` | root | 0700 | Root-only administration tooling |
| `/usr/local/lib/blenderassetlab/runtime_probe.py` | root | 0644 | Readable runtime probe |
| `/opt/blenderassetlab/probe-fixture/` | root | 0755 | Disposable root-owned probe fixture |
| `/var/lib/blenderassetlab/` | root:baljobs | 0750 | Runtime parent directory |
| `/var/lib/blenderassetlab/jobs/` | bal:baljobs | 0750 | Writable job output |
| `/var/lib/blenderassetlab/cache/` | bal:baljobs | 0750 | Writable cache |

The dedicated runtime identity is `bal` (UID 997, GID 998 `baljobs`), a system
account with no sudo privileges and no deployment credentials. It is not a
member of any sudoers group and has no SSH keys.

## Owner deployment: both workers

Run these commands as the owner. They do not grant the runtime identity any
deployment rights.

### 1. Stage reviewed files and verify the digest

On the laptop, select the SSH target (use the configured host, not a guessed
alias):

```bash
TARGET=smithkt@192.168.10.26   # FluxBox
# TARGET=smithkt@192.168.10.23 # StoryAI
```

Create a unique staging directory on the worker, transfer the release artifacts,
the reviewed admin code and the non-destructive probe, and exclude Python
bytecode caches. The staging path is assigned on the worker; local shell
variables do not survive SSH login, so the path is echoed back and assigned
locally:

```bash
STAGING=$(ssh -o BatchMode=yes "$TARGET" 'STAGING=$(mktemp -d "$HOME/bal-staging.XXXXXX") && echo "$STAGING"')
rsync -a -R -e "ssh -o BatchMode=yes" \
  --exclude='__pycache__/' --exclude='*.pyc' --exclude='*.pyo' \
  VERSION assetlab scripts/baladmin.py tests/runtime_probe.py \
  output/releases/blenderassetlab-1.0.0.tar.gz \
  output/releases/blenderassetlab-1.0.0.manifest.json \
  "$TARGET:$STAGING/"
```

`rsync -R` preserves the relative path structure so the staged tree mirrors the
repository layout. The `--exclude` flags keep `__pycache__` and bytecode out of
the staged tree.

Review `assetlab/deployment.py`, `assetlab/release.py` and
`scripts/baladmin.py` before granting root. Then, on the worker, install the
staged tree into the root-only admin directory. The staging path is assigned
on the worker and passed explicitly to the privileged shell; local shell
variables do not survive SSH login:

```bash
ssh "$TARGET" "sudo install -d -m 0700 -o root -g root /opt/blenderassetlab/admin && \
  sudo cp -a '$STAGING/.' /opt/blenderassetlab/admin/ && \
  sudo chown -R root:root /opt/blenderassetlab/admin && \
  sudo chmod -R go-w /opt/blenderassetlab/admin"
```

Admin commands that require a working directory must be run from inside the
admin directory inside a privileged shell:

```bash
ssh "$TARGET" "sudo -i -c 'cd /opt/blenderassetlab/admin && sha256sum output/releases/blenderassetlab-1.0.0.tar.gz output/releases/blenderassetlab-1.0.0.manifest.json'"
```

Require exactly:

```text
0550d77c226e8e3f974d1a83cc1bd637884c545ea033c19d2f45bec45975625c  output/releases/blenderassetlab-1.0.0.tar.gz
09cd00c28a87a1f267e23442d1fcf3b8e682a9ab59ace829111c71361585819f  output/releases/blenderassetlab-1.0.0.manifest.json
```

Stop if either value differs.

### 2. Install v1.0.0

```bash
sudo -i
cd /opt/blenderassetlab/admin
sudo python3 scripts/baladmin.py install \
  --archive output/releases/blenderassetlab-1.0.0.tar.gz \
  --manifest output/releases/blenderassetlab-1.0.0.manifest.json \
  --trusted-manifest-sha256 09cd00c28a87a1f267e23442d1fcf3b8e682a9ab59ace829111c71361585819f

sudo python3 scripts/baladmin.py activate --version 1.0.0
sudo python3 scripts/baladmin.py verify-prefix --version 1.0.0
sudo python3 scripts/baladmin.py list
```

Expected layout:

```text
/opt/blenderassetlab/            root:root 0755
/opt/blenderassetlab/versions/   root:root 0755
/opt/blenderassetlab/versions/1.0.0/   root-owned, no runtime write access
/opt/blenderassetlab/current -> versions/1.0.0   root-owned symlink
```

Installation validates the archive, extracts into a staging directory, verifies
the installed inventory, then publishes with an atomic rename. It refuses to
replace an existing version, even with identical contents. Activation only
selects an exactly named, verified release and replaces `current` atomically.

### 3. Verify exact pinning

```bash
sudo -i
cd /opt/blenderassetlab/admin
sudo python3 scripts/baladmin.py path --version 1.0.0
# exact path, independent of whatever "current" points at
sudo python3 scripts/baladmin.py verify-release --version 1.0.0
```

`--version current` is rejected for pinning and installed jobs. Tests and jobs
address `versions/1.0.0` directly.

## Dedicated runtime identity

### Blender accessibility for the runtime identity

The `bal` user must be able to execute Blender 4.5.17 LTS and read its data
files, but it must not depend on a path inside any user's home directory.
Blender is installed at `/opt/blender/4.5.17/blender`, owned by root, with no
write access for `bal`. Do not point `BLENDER` at a path inside `/home/<user>`;
the runtime identity must not traverse or read another user's home directory.

Verify the path before running the suite:

```bash
sudo -u bal test -x /opt/blender/4.5.17/blender && echo OK
sudo -u bal /opt/blender/4.5.17/blender --version
```

The suite resolves Blender from `--blender`, `BLENDER` or `PATH`; set `BLENDER`
to the accessible path in the runtime environment below.

The runtime identity is deliberately unable to deploy, sudo or authenticate to
other hosts. It was created once per worker:

```bash
sudo groupadd --system baljobs || true
sudo useradd --system \
  --gid baljobs \
  --home-dir /var/lib/blenderassetlab \
  --create-home \
  --shell /usr/sbin/nologin \
  bal
sudo install -d -m 0750 -o root -g baljobs /var/lib/blenderassetlab
sudo install -d -m 0750 -o bal -g baljobs /var/lib/blenderassetlab/jobs
sudo install -d -m 0750 -o bal -g baljobs /var/lib/blenderassetlab/cache
```

Do not add `bal` to `sudoers`, do not install SSH keys for `bal`, and do not
place deployment credentials in its home. Add the retrieval account to the
`baljobs` group only if job-output retrieval is required.

The runtime can read the release and write only its job output:

```bash
sudo -u bal mkdir -p /var/lib/blenderassetlab/jobs/<run-id>
sudo -u bal env \
  HOME=/var/lib/blenderassetlab \
  PYTHONDONTWRITEBYTECODE=1 \
  PYTHONPYCACHEPREFIX=/var/lib/blenderassetlab/cache/<run-id>/pycache \
  BAL_OUTPUT_DIR=/var/lib/blenderassetlab/jobs/<run-id>/output \
  BLENDER=/opt/blender/4.5.17/blender \
  python3 -B /opt/blenderassetlab/versions/1.0.0/tests/run_reference_suite.py
```

The suite must run from `/opt/blenderassetlab/versions/1.0.0`, not from a
writable copy. Bytecode caches are redirected to the writable cache directory;
the installed tree is verified unchanged before and after.

### Runtime protection probe

Install a readable copy of the probe outside the root-only admin directory,
create a disposable root-owned fixture, then run the probe as `bal`:

```bash
sudo install -d -m 0755 -o root -g root /usr/local/lib/blenderassetlab
sudo install -m 0644 -o root -g root \
  /opt/blenderassetlab/admin/tests/runtime_probe.py \
  /usr/local/lib/blenderassetlab/runtime_probe.py

sudo install -d -m 0755 -o root -g root /opt/blenderassetlab/probe-fixture
sudo install -m 0444 -o root -g root /dev/null \
  /opt/blenderassetlab/probe-fixture/probe-file
sudo install -d -m 0555 -o root -g root /opt/blenderassetlab/probe-fixture/probe-dir
sudo ln -s probe-file /opt/blenderassetlab/probe-fixture/current
sudo chmod -R a-w /opt/blenderassetlab/probe-fixture

sudo -u bal mkdir -p /var/lib/blenderassetlab/jobs/probe
sudo -u bal python3 -B /usr/local/lib/blenderassetlab/runtime_probe.py \
  --release /opt/blenderassetlab/versions/1.0.0 \
  --prefix /opt/blenderassetlab \
  --probe-root /opt/blenderassetlab/probe-fixture \
  --output /var/lib/blenderassetlab/jobs/probe
```

The probe expects every edit, create, rename, delete and `current` replacement
to be denied, expects the release inventory unchanged, and expects a job-output
write to succeed. It is non-destructive. Remove the fixture only after reviewing
the report.

### Production permission probe (verified)

The production runtime permission probe was executed as `bal` on both workers
and passed 13/13 denial checks on each:

| Worker | Result | Details |
| --- | --- | --- |
| FluxBox | PASS | 13/13 denial checks, inventory unchanged, output write allowed |
| StoryAI | PASS | 13/13 denial checks, inventory unchanged, output write allowed |

The probe report is written to
`/var/lib/blenderassetlab/jobs/probe/runtime_probe_report.json` on each worker.
The report records the schema `blenderassetlab.runtime-probe.v1`, timestamp,
hostname, uid, user, release before/after verification, per-check outcomes,
probe state, job-output result and overall status.

### Installed acceptance procedures (verified)

The installed acceptance procedures were executed as `bal` on both workers:

| Worker | Suite | Acceptance | Integrity |
| --- | --- | --- | --- |
| FluxBox | 1,051/1,051 | 7/7 | PASS before and after |
| StoryAI | 1,051/1,051 | 7/7 | PASS before and after |

The suite runs from `/opt/blenderassetlab/versions/1.0.0` and writes only to
`/var/lib/blenderassetlab/jobs/<run-id>/output`. The acceptance suite runs the
seven hardware checks (Geometry Creation, Boolean Operations (MANIFOLD), Material
Assignment, FBX Export, GLB Export, Blender Project Save, Cycles CPU Render).

## Installed jobs from the laptop

After owner deployment, the runner can execute the installed release on either
worker. `--release-version` must be exact; the runner verifies the remote tree
against the trusted local manifest before and after the job.

```bash
python3 scripts/remote_test_runner.py \
  --worker fluxbox --job suite-installed \
  --release-version 1.0.0 \
  --release-manifest output/releases/blenderassetlab-1.0.0.manifest.json \
  --output-dir output/remote

python3 scripts/remote_test_runner.py \
  --worker fluxbox --job acceptance-installed \
  --release-version 1.0.0 \
  --release-manifest output/releases/blenderassetlab-1.0.0.manifest.json \
  --output-dir output/remote
```

Repeat with `--worker storyai`. The manifest records release commit, manifest
digest, content digest, file count, Blender version, integrity-before/after and
the exact exit code. Successful runs report 1,051 assertions and seven
acceptance checks. These jobs run as the configured SSH user, not as `bal`; use
the owner-run `sudo -u bal` commands above for runtime-identity evidence.

## Collecting production evidence (administrator)

The production JSON reports live on the workers under
`/var/lib/blenderassetlab/jobs/`. They are not accessible to the laptop agent
and must be collected by the administrator. To collect them into local evidence
directories:

```bash
# FluxBox
ssh smithkt@192.168.10.26 'sudo cat /var/lib/blenderassetlab/jobs/probe/runtime_probe_report.json' \
  > output/evidence/runtime_probe_fluxbox_production.json
ssh smithkt@192.168.10.26 'sudo cat /var/lib/blenderassetlab/jobs/<run-id>/output/reference_suite/suite_report.json' \
  > output/evidence/suite_fluxbox_production.json
ssh smithkt@192.168.10.26 'sudo cat /var/lib/blenderassetlab/jobs/<run-id>/output/acceptance/acceptance_report.json' \
  > output/evidence/acceptance_fluxbox_production.json

# StoryAI
ssh smithkt@192.168.10.23 'sudo cat /var/lib/blenderassetlab/jobs/probe/runtime_probe_report.json' \
  > output/evidence/runtime_probe_storyai_production.json
ssh smithkt@192.168.10.23 'sudo cat /var/lib/blenderassetlab/jobs/<run-id>/output/reference_suite/suite_report.json' \
  > output/evidence/suite_storyai_production.json
ssh smithkt@192.168.10.23 'sudo cat /var/lib/blenderassetlab/jobs/<run-id>/output/acceptance/acceptance_report.json' \
  > output/evidence/acceptance_storyai_production.json
```

Replace `<run-id>` with the actual job directory name on each worker. The
reports are not fabricated; they are copied from the workers by the
administrator. Do not claim production evidence until these files exist locally.

## Rollback

Rollback selects an already installed and independently verified release.

```bash
sudo -i
cd /opt/blenderassetlab/admin
sudo python3 scripts/baladmin.py list
sudo python3 scripts/baladmin.py rollback              # previous verified release
sudo python3 scripts/baladmin.py rollback --to 1.0.0   # explicit verified target
sudo python3 scripts/baladmin.py verify-prefix
```

`rollback` refuses a target that is not installed, not verified, or already
current. It preserves the previous verified release and atomically replaces only
the `current` symlink. Test multi-version rollback in a disposable fixture prefix
before performing it in production; do not invent official tags for fixtures.

Example isolated fixture (unprivileged, never `/opt`):

```bash
python3 scripts/baladmin.py install \
  --prefix /tmp/bal-fixture --allow-unprivileged-fixture \
  --archive /path/to/fixture.tar.gz --manifest /path/to/fixture.manifest.json
python3 scripts/baladmin.py activate \
  --prefix /tmp/bal-fixture --allow-unprivileged-fixture --version 9.8.2
```

Fixture mode is rejected for `/opt/blenderassetlab` and is not production
evidence. A fixture tree remains writable by the fixture owner; only root
ownership plus read-only permissions provide deployment protection.

## Security boundaries and limits

- The installer requires an effective uid of 0 and a trusted manifest digest.
  It never invokes `sudo` itself.
- `/opt`, the prefix, `versions/`, each release, and `current` must be root-owned
  and not group/world-writable. Verification checks the parent directory too.
- Archive extraction rejects absolute paths, `..`, duplicate entries, symlinks,
  hardlinks, special files, unexpected files and unexpected directories.
- Release payloads come only from committed Git objects in the allowlist;
  `config/`, `scripts/`, `assignments/`, Git metadata and generated output are
  excluded.
- The runtime identity has no deployment credentials and no sudo rights. It can
  still execute readable Python and read any other file its uid can access;
  read-only release permissions are not a sandbox.
- Remote job transfer, service isolation and worker sandboxing are BAL-003.
- Production acceptance is claimed for both workers based on the owner-run
  evidence recorded above. Filesystem permissions provide deployment protection,
  not complete execution isolation; full worker isolation remains BAL-003.
