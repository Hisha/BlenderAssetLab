# Worker Security Model

Submitted Blender Python is arbitrary native code. Python filtering is not a
security boundary, and Bubblewrap is not a complete defense against kernel
vulnerabilities. Production jobs run only when both Bubblewrap namespaces and a
delegated cgroup-v2 subtree are usable; otherwise execution fails closed.

## Enforced job boundary

Every production job, including immutable toolkit suite jobs, receives:

- an outer private user/mount namespace that mounts a per-job tmpfs with an
  explicit byte size, followed by Bubblewrap user, mount, PID, IPC, UTS and
  network namespaces; all capabilities dropped,
  `no_new_privs` inherited, a new session, and an x86-64 seccomp filter denying
  further namespace creation plus mount/ptrace/module/BPF/keyring escalation
  syscalls while retaining ordinary process/thread creation;
- an explicit read-only mount allowlist: system runtime libraries, selected
  non-secret `/etc` runtime data, exact Blender, exact verified toolkit and job
  input; service configuration, token, host homes, other jobs and shared storage
  are not mounted;
- a single explicitly size-mounted tmpfs at `/job` containing every path writable by
  job code (`output`, `tmp`, `HOME`, `TMPDIR`, and `/tmp`). This is the hard
  aggregate in-flight storage limit. Output is validated inside the namespace
  and streamed to the parent as regular files only; the job never receives a
  descriptor or mount for persistent host output;
- a delegated cgroup-v2 child with `memory.max`, `memory.swap.max=0` and
  `pids.max`. Bubblewrap is held on a gate descriptor until it is placed in the
  child, closing the pre-attachment race. tmpfs pages count against the job
  memory cgroup. At startup the API process moves into an `api` child, then
  enables `memory` and `pids` in the now-empty delegated service root. Job
  cgroups are siblings of `api`, satisfying cgroup v2's no-internal-process
  rule;
- wall timeout/cancellation that sends TERM/KILL to the process group and then
  uses `cgroup.kill`. systemd `KillMode=control-group` covers service shutdown.

The service launches children with a minimal environment and `close_fds=True`.
Blender stdout/stderr goes to a file inside the capped tmpfs; only a 4 MiB tail
is replayed by the trusted runner. The runner is non-dumpable, so the child
cannot reopen its artifact pipe or host log descriptor through `/proc`.
Descriptor numbers can still be enumerable. Acceptance attempts to reopen each
enumerated runner descriptor and reports only numbers and accessibility
booleans, never descriptor targets or contents.
The bearer token is held by the API process only and is neither an environment
variable nor a command argument. Artifact download opens with `O_NOFOLLOW`,
checks type/link count/path/size/SHA-256 on the same descriptor, and streams that
descriptor, preventing a validation/open race. Inputs use exclusive no-follow
creation; output symlinks, hardlinks and special files are rejected.

## Limit semantics

| Control | Actual Linux scope | Security role |
| --- | --- | --- |
| cgroup `memory.max` | Complete job cgroup/process tree | Hard aggregate resident/page-cache/tmpfs memory ceiling; protects API and other job cgroups. |
| cgroup `pids.max` | Complete job cgroup/process tree | Hard aggregate task/process ceiling; protects API and other jobs. |
| size-mounted tmpfs | All job-writable filesystem paths | Hard aggregate in-flight byte/block ceiling. Artifact total is checked again while streaming. |
| `RLIMIT_CPU` | CPU time per process, inherited but independently accounted | Defense in depth only; it is not a tree-wide CPU-time budget. Wall timeout bounds the tree's elapsed lifetime. |
| `RLIMIT_AS` | Virtual address space per process | Defense in depth; cgroup memory is the tree-wide guarantee. |
| `RLIMIT_NPROC` | All Linux tasks/threads for the real Unix identity | Fixed at the administrator's service process ceiling as defense in depth; never derived from a smaller submitted job ceiling. `pids.max` is authoritative per job. |
| `RLIMIT_FSIZE` | Size of each regular file written by a process | Defense in depth only; tmpfs size is the aggregate guarantee. |

systemd `MemoryMax=40G` and `TasksMax=512` bound the complete service as a last
resort. Production concurrency defaults to one; per-job cgroups prevent one job
from consuming limits reserved for the API or a sibling job. CPU bandwidth is
not partitioned between concurrent jobs; keep concurrency conservative.
Configuration validation requires the worst-case sum of every concurrent job
memory/pid ceiling plus explicit API reserves to fit below the matching service
ceilings. `service_memory_bytes=40 GiB` and `service_process_limit=512` must stay
aligned with the systemd unit if an owner changes either; mismatched ceilings
invalidate the documented exhaustion guarantee.
The dedicated service UID must not host unrelated processes. `RLIMIT_NPROC`
counts that UID's tasks across cgroups and user namespaces, so using the
submitted per-job value would let API or sibling-job threads preempt the job
cgroup. The fixed service-wide RLIMIT is only a secondary guard; per-job
`pids.max` and systemd `TasksMax` provide the scoped aggregate boundaries.
For an aggregate ceiling below 2 GiB, per-process `RLIMIT_AS` remains 2 GiB (or
the lower configured service ceiling). This permits Blender's loader and
virtual mappings to initialize; the requested lower cgroup `memory.max` still
authoritatively limits aggregate resident, page-cache and tmpfs memory.
Persistent artifact streaming serializes free-space checks and refuses writes
that would cross `storage_reserve_bytes` (4 GiB by default), preserving room for
the API database/logs and unrelated jobs. This is separate from the in-sandbox
hard tmpfs limit and does not replace host capacity monitoring.

## Fail-closed and remaining limits

Capabilities report separate `bubblewrap_available`, `cgroup_v2_available`,
`hard_aggregate_job_storage`, and `asset_script_enabled` fields. Sanitized
`bubblewrap_diagnostic` and `cgroup_v2_diagnostic` objects expose probe exit
status/stderr or controller initialization errors without credentials or
configuration contents. Availability requires a real namespace/size-bound
tmpfs probe and writable child cgroup limits, not mere file presence.
Production acceptance requires all to pass. A blocked mandatory probe makes
the acceptance report fail.

Ubuntu 22.04's Bubblewrap 0.6.1 does not implement the newer `--size` option.
The worker therefore creates the bounded tmpfs in the outer private namespace
and bind-mounts it at `/job`; readiness verifies its measured capacity. The
Bubblewrap command never requests a cgroup namespace, so
`RestrictNamespaces=~cgroup` remains enforced. The seccomp program uses
Bubblewrap's long-supported `--seccomp` interface and does not require the newer
`--disable-userns` option. Non-x86-64 hosts fail the architecture check; the two
production workers are x86-64.

The API unit combines `ProtectProc=invisible` with `ProcSubset=all`. On Ubuntu
22.04, `ProcSubset=pid` hid `/proc/sys/kernel/overflowuid` and `overflowgid`
from Bubblewrap and prevented user-namespace setup. `ProcSubset=all` grants the
API service read visibility of non-process proc entries. It does not remove
`ProtectKernelTunables=yes`, `NoNewPrivileges=yes`, empty capability sets, or
the remaining namespace/system-call restrictions. Submitted jobs still receive
a new PID namespace and a new Bubblewrap `--proc /proc` mount; production
acceptance verifies that host/service processes are hidden and runner
descriptors cannot be reopened.

The boundary does not replace kernel security updates, transport encryption,
reviewed configuration, or physical/administrator trust. The built-in API is
plain HTTP and must remain loopback-only behind SSH tunnels (or a separately
reviewed TLS proxy). The service identity has no sudo rights. Delegation grants
it control only of its systemd cgroup subtree, not arbitrary host cgroups.

Worker restart marks running database records `interrupted`; systemd kills the
old service cgroup, and jobs are never automatically rerun. Persistent artifacts
remain owner-managed under the retention policy; cleanup is dry-run unless the
administrator explicitly supplies `--delete`.
