# BAL-003 production correction evidence

## Root causes

FluxBox runs Bubblewrap 0.6.1. The `bal003-prod1` readiness and execution
commands used `--size` before `--tmpfs`; 0.6.1 exits 1 with
`bwrap: Unknown option --size`. The readiness probe discarded stderr, reducing
this actionable incompatibility to `bubblewrap_available: false`.

`RestrictNamespaces=~cgroup` was not the cause. The worker requested user, PID
and network namespaces in the probe and user, mount (implicit), PID, IPC, UTS
and network namespaces for jobs. It never passed `--unshare-cgroup`. FluxBox's
effective allowed namespace list was `ipc net mnt pid user uts`, exactly the
set the corrected command needs.

The delegated service cgroup had `memory` and `pids` available, but
`cgroup.subtree_control` was empty and the API PID was in the service root.
The old probe only created and removed a directory, so it could report a
delegation as usable without proving controller activation or limit writes.
Creating per-job domain cgroups under that state violates cgroup v2's
no-internal-process/controller rules.

## Corrective design

The corrected worker uses `unshare --user --map-root-user --mount` to establish
an outer private namespace, mounts a tmpfs with the requested byte ceiling, and
then executes Bubblewrap 0.6.1 with that mount bound at `/job`. Bubblewrap still
provides the job-facing filesystem/PID/IPC/UTS/network boundary, capability
drop, gate descriptor and seccomp filter. No host mount is created and no
cgroup namespace is requested.

At service initialization, the API PID moves to an `api` child before the
delegated root enables `+memory +pids`. Each job is a sibling child with
`memory.max`, `memory.swap.max=0`, and `pids.max`. The launcher is gated until
attached; timeout/cancellation uses process-group termination followed by
`cgroup.kill`, and cleanup must remove the empty child.

## Evidence collected without production mutation

Read-only FluxBox inspection on 2026-12-05 established:

- Bubblewrap 0.6.1, systemd 249, kernel 5.15 and active service PID 32228;
- `Delegate=yes`, `DelegateControllers=memory pids`, service `memory.max=40G`
  and `pids.max=512`;
- empty `cgroup.subtree_control` and PID 32228 in root `cgroup.procs`;
- effective `RestrictNamespaces=ipc net mnt pid user uts`;
- no relevant denial in the accessible service journal.

Safe unprivileged disposable FluxBox tests then demonstrated:

- the prod1-style command fails both outside systemd and in a transient user
  service with `Unknown option --size`;
- the corrected outer tmpfs plus nested Bubblewrap command reports exactly
  1,048,576 bytes both directly and in a transient systemd user service with
  `RestrictNamespaces=~cgroup`;
- a nested user namespace can mount the bounded tmpfs with `NoNewPrivs: 1`,
  demonstrating that the empty host capability set does not require weakening;
- a transient delegated systemd cgroup exposed `memory pids`, accepted
  `+memory +pids`, accepted child memory/swap/PID limits, attached a child,
  killed it with `cgroup.kill`, and removed the child successfully.

The final 18-file `bal003-prod2` snapshot (archive SHA-256
`8034b0c5c8676782542aaadd2617375e1894f9a25d7598cb2b03affc680e5f82`)
was then transferred to the existing FluxBox staging directory, independently
verified and extracted. Its real `bubblewrap_readiness()` returned
`available=true`, exit status 0 and empty stderr both directly and in a
transient systemd user service with `RestrictNamespaces=~cgroup`. Its real
`initialize_cgroup_v2()` returned `available=true`, API child placement and
enabled `memory pids` in a transient delegated service with 1 GiB/64-task
parent limits.

These are production-equivalent component tests on FluxBox's real kernel,
systemd and Bubblewrap, but they are not a test of the installed production
service. `PrivateDevices`, `PrivateTmp`, `ProtectSystem`, `ProtectHome`,
`ProtectProc`, `ProcSubset`, the empty capability sets and the remaining unit
hardening stay unchanged. Their combined effect must be confirmed by the
corrected readiness probe after the owner deploys `bal003-prod2`.

StoryAI was inspected read-only: it has systemd 249 and kernel 5.15 but does not
yet have `/usr/bin/bwrap` or the worker service. No StoryAI production
acceptance is claimed.

## Acceptance client defects

The client treated the toolkit response object as a list; iteration therefore
produced strings such as `current`, causing `.get()` to fail. It now reads the
`releases` list and separately validates the `jobs` envelope. Infrastructure
readiness gates all dependent submissions. Tests record PASS, FAIL or BLOCKED
with an infrastructure/execution/assertion category, initialization failures
cannot satisfy enforcement probes, cancellation is sent only after a trusted
runner start marker is visible, and handled failures still finalize a non-PASS
JSON report. Toolkit identity comparison remains in finalization.

BAL-003 production acceptance remains pending until `bal003-prod2` is deployed
and every required check passes on both workers.
