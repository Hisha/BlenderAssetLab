# Worker HTTP API v1

The worker exposes JSON under `/api/v1`. Every API operation requires
`Authorization: Bearer <token>`; only `/healthz` is unauthenticated and returns
no worker details. Requests are bounded by `max_request_bytes`. The server binds
only to a configured loopback or private IP and refuses public addresses.

Bearer authentication does not encrypt traffic. Keep the default loopback bind
and use an SSH tunnel, or place a reviewed TLS 1.2+ reverse proxy in front of the
private listener. Never expose the built-in HTTP listener directly to an
untrusted network. Rotate the root-created token by replacing the mode-0600
token file and restarting the service.

Errors have this stable form:

```json
{"error":{"code":"invalid_job_type","message":"unsupported job_type","status":400}}
```

## Operations

| Method and path | Result |
| --- | --- |
| `GET /healthz` | Minimal liveness check. |
| `GET /api/v1/status` | Worker ID, queue depth, active jobs and concurrency. |
| `GET /api/v1/capabilities` | Blender, isolation availability, job types and limits. |
| `GET /api/v1/toolkits` | Installed exact versions with integrity status. |
| `POST /api/v1/jobs` | Validate and durably queue a job; returns 202 and `Location`. |
| `GET /api/v1/jobs?state=queued&limit=100` | List jobs. |
| `GET /api/v1/jobs/<id>` | Retrieve one durable record. |
| `POST /api/v1/jobs/<id>/cancel` | Cancel queued/running job; terminal jobs return 409. |
| `GET /api/v1/jobs/<id>/logs` | Retrieve the last 4 MiB of execution log. |
| `GET /api/v1/jobs/<id>/artifacts` | Recorded output inventory. |
| `GET /api/v1/jobs/<id>/artifacts/<name>` | Download and revalidate one recorded artifact. |

Useful status codes are 200, 202, 400, 401, 404, 409, 411, 413, 415 and 500.
Unknown fields and malformed UTF-8/JSON are rejected.

Toolkit discovery returns an object with `current`, `prefix`, and a `releases`
array. Job listing returns an object with a `jobs` array; neither endpoint
returns a bare array. Capabilities include sanitized readiness evidence:
`bubblewrap_diagnostic` contains availability, exit status and bounded stderr;
`cgroup_v2_diagnostic` contains availability plus enabled controllers or a
bounded initialization error. These fields never include the bearer token or
configuration file contents.

## Submission schemas

All jobs require an exact semantic `toolkit_version` such as `1.0.0`; `current`
is invalid. `timeout_seconds`, `cpu_seconds`, `memory_bytes`, `process_limit`
and `output_bytes` are optional. A client may only request values at or below
the administrator ceilings; it cannot enlarge a limit. This supports bounded
acceptance probes without a privileged test mode.

`storage_reserve_bytes` is administrator-only configuration. Artifact streaming
fails before consuming that reserved host free space; clients cannot reduce it.

```json
{"job_type":"reference_suite","toolkit_version":"1.0.0","timeout_seconds":3600}
```

```json
{"job_type":"hardware_acceptance","toolkit_version":"1.0.0"}
```

Asset scripts use UTF-8 source plus optional base64 inputs. Input names are
POSIX relative paths and cannot be absolute, contain traversal or duplicate
`script.py`.

```json
{
  "job_type":"asset_script",
  "toolkit_version":"1.0.0",
  "timeout_seconds":1800,
  "script":"import os\nprint(os.environ['BAL_OUTPUT_DIR'])\n",
  "inputs":[{"name":"profiles/example.json","content_base64":"e30K"}]
}
```

The script contract is:

- `/toolkit` and `BAL_TOOLKIT_ROOT`: exact verified read-only release;
- `/job/input` and `BAL_INPUT_DIR`: read-only submitted inputs;
- `/job/output` and `BAL_OUTPUT_DIR`: artifacts inside a size-capped tmpfs,
  validated and streamed to persistent storage only after execution;
- `/job/tmp` and `TMPDIR`/`HOME`: job-private temporary storage;
- headless `blender --background --factory-startup --python-exit-code 1`;
- an empty network namespace, no host home/admin/shared storage mounts and no shell
  command field.

Each public job record contains timestamps, state, worker/type, exact requested
version, limits, exit status, failure code/message, verified toolkit identity,
Blender version, checksummed artifacts, and bounded `resource_usage` cgroup
counters captured before cleanup. The counters include available
`memory.events`, `pids.events`, maxima, peaks and final `cgroup.events`;
kernel-version-specific unavailable files are omitted. Submitted script/input contents are
not returned by the API.

## Lifecycle

Allowed transitions are `queued -> running -> {succeeded, failed, cancelled,
timed_out, interrupted}` and `queued -> cancelled`. An accepted cancellation
wins a concurrent completion. On startup, every leftover `running` record is
marked `interrupted`; it is never automatically rerun. Queued records remain
queued. SQLite WAL mode and atomic claims support concurrent clients.
