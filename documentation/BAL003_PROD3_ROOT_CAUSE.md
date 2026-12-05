# BAL-003 prod3 production correction

The `bal003-prod2` FluxBox report (SHA-256
`7968782f29004ea146e33feece0c5e03a76b2117382d93efb07863cbef935462`)
recorded 27 PASS and 4 FAIL. It is historical evidence, not a passing
production acceptance.

## Confirmed causes

- Trusted commands failed before Blender started. `bubblewrap_trusted_command`
  selected the first `/sandbox-runner.py` argument, which was the destination
  of a `--ro-bind`, rather than the later executed script. The resulting
  command contained `--ro-bind /usr/bin/python3 /sandbox-runner.py --command`;
  FluxBox Bubblewrap 0.6.1 rejected `--command` as its own unknown option. A
  direct FluxBox reproduction returned the same `artifact_stream: empty file`.
- `empty file` was tarfile's receiver-side description of an empty pipe, not
  evidence that an empty regular artifact was invalid. Zero-byte regular files
  in nested directories stream successfully. The runner now validates the
  complete tree before opening the tar stream and emits a bounded
  `BAL_ARTIFACT_REJECTED <kind> ...` diagnostic for a symlink, hardlink, FIFO,
  or other special node. The parent maps this to `artifact_validation` and
  retains the log tail and execution identity.
- The descriptor probe equated enumeration of `/proc/<runner>/fd` with access.
  The corrected probe tests reopening every enumerated descriptor and reports
  only descriptor numbers and accessibility booleans, never targets or
  contents. A FluxBox component run enumerated runner descriptors 0, 1, 2 and
  3 and could reopen none of them.
- The 256 MiB memory case applied the same value to per-process `RLIMIT_AS` and
  aggregate `memory.max`. Blender exited during initialization, before the
  allocation workload. Small aggregate tests now retain a 2 GiB per-process
  virtual-address ceiling while `memory.max` remains the requested lower
  aggregate ceiling. Acceptance requires a workload-start marker plus a
  positive cgroup `memory.events:oom_kill`; a generic exit is never sufficient.
- Prod3 requires `SIGXCPU`, a positive `pids.events:max`, the exact unsafe-node
  diagnostic, and `cgroup.events` showing `populated 0` after timeout or
  cancellation. Trusted reports must state exactly 1,051/1,051 and 7/7.

The direct FluxBox reproduction is an unprivileged component reproduction in
an isolated `/tmp` fixture. Only the owner-executed complete prod3 procedure
against the installed service may be called production acceptance.
