# BAL-003 prod4 final acceptance corrections

## Production evidence and scope

The retrieved FluxBox prod3 report has SHA-256
`1349638ff852eee42a61a42a693034311d884ff3356d66b4641739d0e4a3d477`,
matching the owner-provided identity. It records 29 PASS, 2 FAIL, 0 BLOCKED,
31 total mandatory checks, 84.330854 seconds, and exit status 1. The toolkit
identity before and after is byte-identical
(`adad3b2fddd96e37300bba092021ff7ba7982d5470a04768f0f390c35d0fd1a3`).
No production state was changed during diagnosis.

The client contains 31 real mandatory checks. Earlier prose suggesting 32 was
incorrect; no artificial check is added.

## Hardware report defect

The reference suite and hardware acceptance have different report schemas.
The reference report has a top-level `status`; the hardware report does not.
Prod3 used one validator for both and therefore rejected the successful report
for job `job_0d0fd5d6f24b404dab7faef3d52d3d9e` solely because
`document.get("status")` was null. The retrieved artifact's recorded and
downloaded SHA-256 both equal
`105c204951f8ef428819a9968eb88e6e2a3435fe170a5afc4cc337470aa1c899`.

Prod4 keeps the existing reference requirement (`status=PASS` and exactly
1,051 assertions) and adds a hardware-specific validator. It requires a
successful, actually started hardware job with exit status zero; a size- and
SHA-256-verified report artifact; integer counts of exactly seven passed and
zero failed; the exact seven expected names; `PASS` for every test; a valid
non-negative duration; and exact Blender 4.5.17 report identity. Missing,
extra, malformed, incomplete, or contradictory content fails closed.

## PID enforcement defect

Linux applies `RLIMIT_NPROC` to all tasks/threads owned by the process's real
UID, while a job cgroup's `pids.max` counts only tasks in that cgroup. Prod3 set
both to the submitted per-job value. During the 64-task workload, Blender and
the namespace/runner pipeline already occupied most of the UID allowance, and
API tasks outside the job cgroup consumed more. Child creation stopped after
eight children, but the job's `pids.events:max` remained zero. The service-level
systemd limit was not involved: read-only diagnostics showed `TasksMax=512`,
`TasksCurrent=2` when idle, `LimitNPROC=1031106`, a dedicated `balworker` real
UID, and the API process with two threads.

A bounded unprivileged FluxBox fixture independently reproduced the accounting:
22 real-UID tasks, `RLIMIT_NPROC=30`, eight children started, then `EAGAIN`
(errno 11); all children were reaped. This establishes the competing UID-wide
RLIMIT as the cause rather than inferring it from a generic job exit.

Prod4 leaves the requested job `pids.max` unchanged and authoritative. The
inherited `RLIMIT_NPROC` is now the administrator's fixed
`service_process_limit` (512 in production), so it remains a bounded secondary
safeguard without preempting a smaller per-job cgroup. Configuration still
requires all concurrent job ceilings plus the API reserve to fit within the
unchanged service ceiling; clients may only lower job ceilings. Mandatory
cgroup setup, Bubblewrap isolation, systemd `TasksMax`, and cleanup behavior are
unchanged.

The process probe now records attempts, children started, denial exception,
errno/`EAGAIN`, visible task snapshots, inherited RLIMIT, and complete child
reaping. Acceptance requires the requested `pids.max`, positive
`pids.events:max`, errno 11, a bounded partial start, and cleanup evidence.

## Verification

- Local automated tests: 106/106 PASS in 7.509 seconds.
- FluxBox protected suite: 1,051 assertions, PASS; hardware: 7/7, 0 failed.
- StoryAI protected suite: 1,051 assertions, PASS; hardware: 7/7, 0 failed.
- Both workers used Blender 4.5.17 LTS and retained exact v1.0.0 integrity.
- Ubuntu 22.04.5 / Bubblewrap 0.6.1 component: prod4 snapshot verification
  PASS and the full namespace/size-bounded-tmpfs readiness probe exited zero.

These are regression and component results. Prod4 production acceptance
remains owner-executed and must not be claimed until the installed service
returns all 31 mandatory checks as PASS.
