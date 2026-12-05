# Release Procedure

`v1.0.0` is the immutable approved baseline at commit
`254e1e5859570ebec1c48be3711a76ae45fae308`. BAL-002 adds unreleased packaging
and deployment tooling on top of that baseline. Creating a new tag, committing,
pushing or publishing requires explicit owner approval.

## Version semantics

`VERSION` is the single authoritative version source. It contains exactly one
`major.minor.patch` line. Do not duplicate it in Python source; `assetlab.version`
reads it. An installed release is addressed by its exact version; `current` is a
convenience link, never a version identity for pinned jobs.

## Build a package

Packages are built from committed Git objects, not the working tree:

```bash
python3 scripts/bal_release.py build \
  --tag v1.0.0 --version 1.0.0 --output-dir output/releases
```

The allowlist is `VERSION`, `README.md`, `AGENTS.md`, `CHANGELOG.md`, `assetlab/`,
`references/`, `tests/` and `documentation/`. Local configuration, deployment
scripts, assignments, generated output, caches and Git metadata are excluded.
Symlinks, submodules and special entries anywhere in the allowlist are rejected.

The archive is deterministic:

- entries are sorted and use the commit timestamp;
- tar metadata has uid/gid 0, empty user/group names and normalized modes;
- gzip has `mtime=0`;
- `RELEASE_MANIFEST.json` is a sidecar, not an archive member.

Rebuilding the same commit produces identical archive and manifest bytes. The
builder refuses to replace an existing artifact with different bytes.

The manifest records the schema, version, tag, commit and commit time, required
Blender version, allowlist, archive filename/SHA-256/size, and a sorted per-file
inventory with path, SHA-256, size and mode. `content_digest_sha256` hashes the
sorted path/hash inventory so independent verifiers agree without depending on
JSON formatting.

## Verify a package

```bash
python3 scripts/bal_release.py verify \
  --archive output/releases/blenderassetlab-1.0.0.tar.gz \
  --manifest output/releases/blenderassetlab-1.0.0.manifest.json \
  --expected-manifest-sha256 <trusted-digest>
```

Verification checks the manifest digest (the trust anchor), archive digest and
size, exact file inventory, per-file hashes and sizes, directory inventory, and
rejects links, special entries, absolute paths, traversal, duplicates and
unexpected files. Checksums alone do not authenticate an untrusted manifest;
the expected digest must come from a trusted build or transfer.

Record the values in the run report and compare them out of band before
installing. The current `v1.0.0` values are in
[DEPLOYMENT.md](DEPLOYMENT.md#current-approved-artifact).

## Release checklist

1. Confirm `VERSION` and `CHANGELOG.md` are correct and the working tree contains
   no unintended changes. Keep `v1.0.0` untouched.
2. Build and verify twice; require byte-identical archive and manifest hashes.
3. Run the local unit suite and the installed fixture tests.
4. Require owner review of deployment code, trust-anchor digest and security
   implications.
5. Only after owner approval: commit, tag a new version and publish.
6. Deploy with the owner-run commands in
   [DEPLOYMENT.md](DEPLOYMENT.md). Production acceptance is claimed for both
   workers based on owner-run evidence: runtime permission probe 13/13, installed
   suite 1,051/1,051, acceptance 7/7, release integrity PASS before and after.

No release step silently publishes, tags, pushes or changes GitHub settings.
