# Worker Production Deployment

These are owner-executed commands. Development did not install packages, create
accounts, start services, or alter protected toolkit/Blender installations.
Use a new service-code version such as `bal003-prod1`; never reuse a version.

## BAL-003 final acceptance correction: bal003-prod4

Prod4 changes worker execution policy and the production acceptance client. It
does not change the systemd unit, configured service ceilings, worker JSON,
token, state/database/job history, toolkit, Blender, identities, or firewall.
The permanent `ProcSubset=all` correction remains installed and no runtime
override should be created.

Build and verify from the reviewed checkout:

```bash
LOCAL_STAGE=$(mktemp -d /tmp/bal-worker-prod4.XXXXXX)
python3 scripts/worker_service_snapshot.py build \
  --source "$PWD" --destination "$LOCAL_STAGE/bal003-prod4" \
  --version bal003-prod4
python3 scripts/worker_service_snapshot.py verify \
  --archive "$LOCAL_STAGE/bal003-prod4/blenderassetlab-worker-code-bal003-prod4.tar" \
  --inventory "$LOCAL_STAGE/bal003-prod4/blenderassetlab-worker-code-bal003-prod4.inventory.json"
sha256sum "$LOCAL_STAGE/bal003-prod4/"* scripts/worker_service_snapshot.py \
  scripts/worker_production_acceptance.py examples/worker_asset_demo.py \
  tests/validate_worker_asset_demo.py
```

Reviewed prod4 identities:

```text
d8e7b397bb28b7557ef1c9255b81703d95d1585224e91f59eeb7cce4a02f4791  blenderassetlab-worker-code-bal003-prod4.tar
2214d0b79f81d219b241ac5921437186d5af9437be90c383864970fa75fba3af  blenderassetlab-worker-code-bal003-prod4.inventory.json
a787902af65e8ee2d1e8542aaf45b4a690969e09e4250ff732d02c9ccf92b5bd  worker_service_snapshot.py
b2dbb72546dd0f64c07291bdc85803c5fcde2589e88ead76bdbf37c27735f68a  worker_production_acceptance.py
615ece21563fe87a1e760dc36d3d9a9ea0e9cd4c880213cf257ebe9db78923d4  worker_asset_demo.py
5a7215e6de6083c261adf8aef861969c4cc9fa499f1d660a3cf64372971d6367  validate_worker_asset_demo.py
```

Transfer to a new unprivileged stage and verify before any owner action:

```bash
WORKER_STAGE=$(ssh smithkt@<WORKER_HOST> 'mktemp -d /tmp/bal-worker-prod4.XXXXXX')
ssh smithkt@<WORKER_HOST> \
  "mkdir -p '$WORKER_STAGE/scripts' '$WORKER_STAGE/examples' '$WORKER_STAGE/tests'"
scp "$LOCAL_STAGE/bal003-prod4/"* scripts/worker_service_snapshot.py \
  "smithkt@<WORKER_HOST>:$WORKER_STAGE/"
scp scripts/worker_production_acceptance.py \
  "smithkt@<WORKER_HOST>:$WORKER_STAGE/scripts/"
scp examples/worker_asset_demo.py \
  "smithkt@<WORKER_HOST>:$WORKER_STAGE/examples/"
scp tests/validate_worker_asset_demo.py \
  "smithkt@<WORKER_HOST>:$WORKER_STAGE/tests/"
ssh smithkt@<WORKER_HOST>
cd <WORKER_STAGE>
sha256sum blenderassetlab-worker-code-bal003-prod4.tar \
  blenderassetlab-worker-code-bal003-prod4.inventory.json \
  worker_service_snapshot.py scripts/worker_production_acceptance.py \
  examples/worker_asset_demo.py tests/validate_worker_asset_demo.py
python3 worker_service_snapshot.py verify \
  --archive blenderassetlab-worker-code-bal003-prod4.tar \
  --inventory blenderassetlab-worker-code-bal003-prod4.inventory.json \
  --extract verified-bal003-prod4
exit
```

Install the new immutable code and atomically select it. Do not reinstall the
unit or modify the permanent systemd configuration:

```bash
cd <WORKER_STAGE>
sudo test -d /opt/blenderassetlab-worker/versions/bal003-prod3
sudo test ! -e /opt/blenderassetlab-worker/versions/bal003-prod4
sudo install -d -o root -g root -m 0755 \
  /opt/blenderassetlab-worker/versions/bal003-prod4
sudo cp -a verified-bal003-prod4/. \
  /opt/blenderassetlab-worker/versions/bal003-prod4/
sudo chown -R root:root /opt/blenderassetlab-worker/versions/bal003-prod4
sudo find /opt/blenderassetlab-worker/versions/bal003-prod4 -type d -exec chmod 0755 {} +
sudo find /opt/blenderassetlab-worker/versions/bal003-prod4 -type f -exec chmod 0644 {} +
sudo chmod 0755 /opt/blenderassetlab-worker/versions/bal003-prod4/scripts/*.py
sudo -u balworker /usr/bin/python3 \
  /opt/blenderassetlab-worker/versions/bal003-prod4/scripts/bal_worker.py \
  --config /etc/blenderassetlab/worker.json --check-config
sudo test ! -e \
  /run/systemd/system/blenderassetlab-worker.service.d/10-proc-compatibility.conf
sudo systemctl stop blenderassetlab-worker.service
sudo ln -s versions/bal003-prod4 /opt/blenderassetlab-worker/current.prod4
sudo mv -Tf /opt/blenderassetlab-worker/current.prod4 \
  /opt/blenderassetlab-worker/current
sudo systemctl start blenderassetlab-worker.service
readlink -f /opt/blenderassetlab-worker/current
sudo systemctl show blenderassetlab-worker.service \
  -p ActiveState -p SubState -p MainPID -p TasksCurrent -p TasksMax \
  -p ProcSubset -p ProtectProc -p Delegate -p DelegateControllers
sudo systemctl status blenderassetlab-worker.service --no-pager
```

Run section 8 with the staged prod4 acceptance client. A complete report has
exactly 31 mandatory checks and must return 31 PASS, 0 FAIL, 0 BLOCKED. Retain
the report, log, snapshot identities, and before/after toolkit integrity.

Rollback preserves prod4 and all job/evidence data, changes only the selector,
and retains the permanent corrected unit:

```bash
sudo systemctl stop blenderassetlab-worker.service
sudo test -d /opt/blenderassetlab-worker/versions/bal003-prod3
sudo ln -s versions/bal003-prod3 /opt/blenderassetlab-worker/current.rollback
sudo mv -Tf /opt/blenderassetlab-worker/current.rollback \
  /opt/blenderassetlab-worker/current
sudo systemctl start blenderassetlab-worker.service
readlink -f /opt/blenderassetlab-worker/current
sudo systemctl status blenderassetlab-worker.service --no-pager
```

## BAL-003 final production correction: bal003-prod3

Prod3 replaces immutable service code and installs the permanent
`ProcSubset=all` unit. It preserves the worker JSON, token, state/database/job
history, protected toolkit, Blender, service identity, and the unit's existing
enabled/disabled state. It does not delete prod1 or prod2.

Build and verify from the reviewed checkout:

```bash
LOCAL_STAGE=$(mktemp -d /tmp/bal-worker-prod3.XXXXXX)
python3 scripts/worker_service_snapshot.py build \
  --source "$PWD" --destination "$LOCAL_STAGE/bal003-prod3" \
  --version bal003-prod3
python3 scripts/worker_service_snapshot.py verify \
  --archive "$LOCAL_STAGE/bal003-prod3/blenderassetlab-worker-code-bal003-prod3.tar" \
  --inventory "$LOCAL_STAGE/bal003-prod3/blenderassetlab-worker-code-bal003-prod3.inventory.json"
sha256sum "$LOCAL_STAGE/bal003-prod3/"* scripts/worker_service_snapshot.py \
  scripts/worker_production_acceptance.py examples/worker_asset_demo.py \
  tests/validate_worker_asset_demo.py
```

Reviewed prod3 identities:

```text
7807ae2e8598f499a2dfc272de25385def658d89d59824c0fe9183eb7ad88179  blenderassetlab-worker-code-bal003-prod3.tar
0ef87c4e07530301f76ded85dc973fdc17b2e90f47675e33ecf62119fef7d8a3  blenderassetlab-worker-code-bal003-prod3.inventory.json
a787902af65e8ee2d1e8542aaf45b4a690969e09e4250ff732d02c9ccf92b5bd  worker_service_snapshot.py
51dcac8ab397a2a9558290efe997fd4365c4cfe43f6a75c5d6b58c488e135913  worker_production_acceptance.py
615ece21563fe87a1e760dc36d3d9a9ea0e9cd4c880213cf257ebe9db78923d4  worker_asset_demo.py
5a7215e6de6083c261adf8aef861969c4cc9fa499f1d660a3cf64372971d6367  validate_worker_asset_demo.py
```

Transfer into a newly created unprivileged staging directory, then verify and
extract without sudo:

```bash
WORKER_STAGE=$(ssh smithkt@<WORKER_HOST> 'mktemp -d /tmp/bal-worker-prod3.XXXXXX')
ssh smithkt@<WORKER_HOST> "mkdir -p '$WORKER_STAGE/scripts' '$WORKER_STAGE/examples' '$WORKER_STAGE/tests'"
scp "$LOCAL_STAGE/bal003-prod3/"* scripts/worker_service_snapshot.py \
  "smithkt@<WORKER_HOST>:$WORKER_STAGE/"
scp scripts/worker_production_acceptance.py \
  "smithkt@<WORKER_HOST>:$WORKER_STAGE/scripts/"
scp examples/worker_asset_demo.py \
  "smithkt@<WORKER_HOST>:$WORKER_STAGE/examples/"
scp tests/validate_worker_asset_demo.py \
  "smithkt@<WORKER_HOST>:$WORKER_STAGE/tests/"
ssh smithkt@<WORKER_HOST>
cd <WORKER_STAGE>
sha256sum blenderassetlab-worker-code-bal003-prod3.tar \
  blenderassetlab-worker-code-bal003-prod3.inventory.json \
  worker_service_snapshot.py scripts/worker_production_acceptance.py \
  examples/worker_asset_demo.py tests/validate_worker_asset_demo.py
python3 worker_service_snapshot.py verify \
  --archive blenderassetlab-worker-code-bal003-prod3.tar \
  --inventory blenderassetlab-worker-code-bal003-prod3.inventory.json \
  --extract verified-bal003-prod3
exit
```

Owner-executed immutable install, permanent unit correction, selector switch,
and removal of the now-redundant runtime override:

```bash
cd <WORKER_STAGE>
sudo test -d /opt/blenderassetlab-worker/versions/bal003-prod1
sudo test -d /opt/blenderassetlab-worker/versions/bal003-prod2
sudo test ! -e /opt/blenderassetlab-worker/versions/bal003-prod3
sudo install -d -o root -g root -m 0755 \
  /opt/blenderassetlab-worker/versions/bal003-prod3
sudo cp -a verified-bal003-prod3/. \
  /opt/blenderassetlab-worker/versions/bal003-prod3/
sudo chown -R root:root /opt/blenderassetlab-worker/versions/bal003-prod3
sudo find /opt/blenderassetlab-worker/versions/bal003-prod3 -type d -exec chmod 0755 {} +
sudo find /opt/blenderassetlab-worker/versions/bal003-prod3 -type f -exec chmod 0644 {} +
sudo chmod 0755 /opt/blenderassetlab-worker/versions/bal003-prod3/scripts/*.py
sudo -u balworker /usr/bin/python3 \
  /opt/blenderassetlab-worker/versions/bal003-prod3/scripts/bal_worker.py \
  --config /etc/blenderassetlab/worker.json --check-config
sudo systemd-analyze verify \
  /opt/blenderassetlab-worker/versions/bal003-prod3/deployment/blenderassetlab-worker.service
sudo systemctl stop blenderassetlab-worker.service
sudo install -o root -g root -m 0644 \
  /opt/blenderassetlab-worker/versions/bal003-prod3/deployment/blenderassetlab-worker.service \
  /etc/systemd/system/blenderassetlab-worker.service
sudo test "$(grep -c '^ProcSubset=all$' /etc/systemd/system/blenderassetlab-worker.service)" -eq 1
sudo rm /run/systemd/system/blenderassetlab-worker.service.d/10-proc-compatibility.conf
sudo rmdir --ignore-fail-on-non-empty \
  /run/systemd/system/blenderassetlab-worker.service.d
sudo systemctl daemon-reload
sudo ln -s versions/bal003-prod3 /opt/blenderassetlab-worker/current.prod3
sudo mv -Tf /opt/blenderassetlab-worker/current.prod3 \
  /opt/blenderassetlab-worker/current
sudo systemctl start blenderassetlab-worker.service
readlink -f /opt/blenderassetlab-worker/current
sudo systemctl show blenderassetlab-worker.service \
  -p ProcSubset -p ProtectProc -p ProtectKernelTunables -p NoNewPrivileges \
  -p MainPID -p ControlGroup -p Delegate -p DelegateControllers
sudo systemctl status blenderassetlab-worker.service --no-pager
systemctl is-enabled blenderassetlab-worker.service
```

If the runtime override is already absent, replace the `sudo rm` line with
`sudo test ! -e .../10-proc-compatibility.conf`; do not use `rm -f` against an
unresolved path. After readiness passes, run the complete acceptance client as
documented below. A passing report must include the downloaded 1,051-assertion
reference report and 7-check hardware report.

Rollback keeps all three immutable versions and changes only the service-code
selector. The corrected permanent unit is retained because `ProcSubset=all` is
required for every version on this system:

```bash
sudo systemctl stop blenderassetlab-worker.service
sudo test -d /opt/blenderassetlab-worker/versions/bal003-prod2
sudo ln -s versions/bal003-prod2 /opt/blenderassetlab-worker/current.rollback
sudo mv -Tf /opt/blenderassetlab-worker/current.rollback \
  /opt/blenderassetlab-worker/current
sudo systemctl start blenderassetlab-worker.service
readlink -f /opt/blenderassetlab-worker/current
sudo systemctl status blenderassetlab-worker.service --no-pager
```

To roll farther back, substitute `bal003-prod1` after verifying that directory.
Do not remove prod1, prod2, prod3, configuration, credentials, or job history.

## BAL-003 production correction: bal003-prod2

`bal003-prod2` replaces only immutable worker service code. It preserves
`/etc/blenderassetlab/worker.json`, `/etc/blenderassetlab/worker.token`,
`/var/lib/blenderassetlab/worker`, Blender, the protected v1.0.0 toolkit,
service identities, and the disabled/enabled state of the unit. The service is
started below but is deliberately not enabled for automatic startup.

Build and verify on the development checkout:

```bash
LOCAL_STAGE=$(mktemp -d /tmp/bal-worker-prod2.XXXXXX)
python3 scripts/worker_service_snapshot.py build \
  --source "$PWD" --destination "$LOCAL_STAGE/bal003-prod2" \
  --version bal003-prod2
python3 scripts/worker_service_snapshot.py verify \
  --archive "$LOCAL_STAGE/bal003-prod2/blenderassetlab-worker-code-bal003-prod2.tar" \
  --inventory "$LOCAL_STAGE/bal003-prod2/blenderassetlab-worker-code-bal003-prod2.inventory.json"
sha256sum "$LOCAL_STAGE/bal003-prod2/"* \
  scripts/worker_production_acceptance.py \
  examples/worker_asset_demo.py tests/validate_worker_asset_demo.py
```

Reviewed build identities for this correction are:

```text
8034b0c5c8676782542aaadd2617375e1894f9a25d7598cb2b03affc680e5f82  blenderassetlab-worker-code-bal003-prod2.tar
9b70512d2168e4feacc809ffbd3e7155f23233b04a066667af44f80a19956414  blenderassetlab-worker-code-bal003-prod2.inventory.json
1df38dd0519e83c1f420882019cfc77dcb407c22f844bdf5645945d5d8aec06e  scripts/worker_production_acceptance.py
615ece21563fe87a1e760dc36d3d9a9ea0e9cd4c880213cf257ebe9db78923d4  examples/worker_asset_demo.py
5a7215e6de6083c261adf8aef861969c4cc9fa499f1d660a3cf64372971d6367  tests/validate_worker_asset_demo.py
```

Transfer to each existing disposable staging directory, then verify and extract
as the unprivileged administrator. Replace `<WORKER_HOST>` and `<WORKER_STAGE>`
with the literal worker and staging path:

```bash
ssh smithkt@<WORKER_HOST> \
  "mkdir -p '<WORKER_STAGE>/scripts' '<WORKER_STAGE>/examples' '<WORKER_STAGE>/tests'"
scp "$LOCAL_STAGE/bal003-prod2/"* scripts/worker_service_snapshot.py \
  "smithkt@<WORKER_HOST>:<WORKER_STAGE>/"
scp scripts/worker_production_acceptance.py \
  "smithkt@<WORKER_HOST>:<WORKER_STAGE>/scripts/"
scp examples/worker_asset_demo.py \
  "smithkt@<WORKER_HOST>:<WORKER_STAGE>/examples/"
scp tests/validate_worker_asset_demo.py \
  "smithkt@<WORKER_HOST>:<WORKER_STAGE>/tests/"
ssh smithkt@<WORKER_HOST>
cd <WORKER_STAGE>
python3 worker_service_snapshot.py verify \
  --archive blenderassetlab-worker-code-bal003-prod2.tar \
  --inventory blenderassetlab-worker-code-bal003-prod2.inventory.json \
  --extract verified-bal003-prod2
exit
```

The owner installs the new immutable directory without altering configuration
or state, switches the selector atomically, and starts the service:

```bash
cd <WORKER_STAGE>
sudo test -d /opt/blenderassetlab-worker/versions/bal003-prod1
sudo test ! -e /opt/blenderassetlab-worker/versions/bal003-prod2
sudo install -d -o root -g root -m 0755 \
  /opt/blenderassetlab-worker/versions/bal003-prod2
sudo cp -a verified-bal003-prod2/. \
  /opt/blenderassetlab-worker/versions/bal003-prod2/
sudo chown -R root:root /opt/blenderassetlab-worker/versions/bal003-prod2
sudo find /opt/blenderassetlab-worker/versions/bal003-prod2 -type d -exec chmod 0755 {} +
sudo find /opt/blenderassetlab-worker/versions/bal003-prod2 -type f -exec chmod 0644 {} +
sudo chmod 0755 /opt/blenderassetlab-worker/versions/bal003-prod2/scripts/*.py
sudo -u balworker /usr/bin/python3 \
  /opt/blenderassetlab-worker/versions/bal003-prod2/scripts/bal_worker.py \
  --config /etc/blenderassetlab/worker.json --check-config
sudo systemctl stop blenderassetlab-worker.service
sudo ln -s versions/bal003-prod2 /opt/blenderassetlab-worker/current.prod2
sudo mv -Tf /opt/blenderassetlab-worker/current.prod2 \
  /opt/blenderassetlab-worker/current
sudo systemctl start blenderassetlab-worker.service
sudo systemctl status blenderassetlab-worker.service --no-pager
systemctl is-enabled blenderassetlab-worker.service
```

Verify readiness before submitting acceptance jobs. The capability response must
show both diagnostics available; the service root must have no internal process,
while `api/cgroup.procs` contains the API PID:

```bash
sudo journalctl -u blenderassetlab-worker.service -n 100 --no-pager
sudo systemctl show blenderassetlab-worker.service \
  -p MainPID -p ControlGroup -p Delegate -p DelegateControllers -p RestrictNamespaces
CG=/sys/fs/cgroup/system.slice/blenderassetlab-worker.service
sudo cat "$CG/cgroup.subtree_control" "$CG/cgroup.procs" "$CG/api/cgroup.procs"
```

Run acceptance using the existing token only through stdin as documented in
section 8. The corrected client performs readiness gating and always writes a
failed JSON report for handled infrastructure failures. Record updated client
and artifact checksums with `sha256sum`.

Verified rollback retains `bal003-prod2` for diagnosis and changes only the
selector back to the still-installed `bal003-prod1`:

```bash
sudo systemctl stop blenderassetlab-worker.service
sudo test -d /opt/blenderassetlab-worker/versions/bal003-prod1
sudo ln -s versions/bal003-prod1 /opt/blenderassetlab-worker/current.rollback
sudo mv -Tf /opt/blenderassetlab-worker/current.rollback \
  /opt/blenderassetlab-worker/current
sudo systemctl start blenderassetlab-worker.service
readlink -f /opt/blenderassetlab-worker/current
sudo systemctl status blenderassetlab-worker.service --no-pager
```

Do not delete either immutable version or any job history during upgrade or
rollback.

## 1. Build the allowlisted snapshot on Nitro5Laptop

From the repository root, choose a unique local staging directory. The builder
includes only the explicit worker allowlist, rejects links/special files, writes
a SHA-256 inventory, and refuses an existing destination.

```bash
LOCAL_STAGE=$(mktemp -d /tmp/bal-worker-build.XXXXXX)
python3 scripts/worker_service_snapshot.py build \
  --source "$PWD" --destination "$LOCAL_STAGE/bal003-prod1" --version bal003-prod1
python3 scripts/worker_service_snapshot.py verify \
  --archive "$LOCAL_STAGE/bal003-prod1/blenderassetlab-worker-code-bal003-prod1.tar" \
  --inventory "$LOCAL_STAGE/bal003-prod1/blenderassetlab-worker-code-bal003-prod1.inventory.json"
sha256sum scripts/worker_service_snapshot.py
```

The snapshot excludes credentials, local worker configuration, caches, Git
metadata, generated output, evidence, and all non-service source.

## 2. Transfer and verify on each worker

Laptop variables are used only by the laptop shell; no command assumes they
survive an SSH login. Create distinct remote directories and print their paths:

```bash
FLUX_STAGE=$(ssh smithkt@192.168.10.26 'mktemp -d /tmp/bal-worker-flux.XXXXXX')
STORY_STAGE=$(ssh smithkt@192.168.10.23 'mktemp -d /tmp/bal-worker-story.XXXXXX')
scp "$LOCAL_STAGE/bal003-prod1/"* scripts/worker_service_snapshot.py \
  "smithkt@192.168.10.26:$FLUX_STAGE/"
scp "$LOCAL_STAGE/bal003-prod1/"* scripts/worker_service_snapshot.py \
  "smithkt@192.168.10.23:$STORY_STAGE/"
ssh smithkt@192.168.10.26 "mkdir -p '$FLUX_STAGE/scripts' '$FLUX_STAGE/examples' '$FLUX_STAGE/tests'"
ssh smithkt@192.168.10.23 "mkdir -p '$STORY_STAGE/scripts' '$STORY_STAGE/examples' '$STORY_STAGE/tests'"
scp scripts/worker_production_acceptance.py "smithkt@192.168.10.26:$FLUX_STAGE/scripts/"
scp examples/worker_asset_demo.py "smithkt@192.168.10.26:$FLUX_STAGE/examples/"
scp tests/validate_worker_asset_demo.py "smithkt@192.168.10.26:$FLUX_STAGE/tests/"
scp scripts/worker_production_acceptance.py "smithkt@192.168.10.23:$STORY_STAGE/scripts/"
scp examples/worker_asset_demo.py "smithkt@192.168.10.23:$STORY_STAGE/examples/"
scp tests/validate_worker_asset_demo.py "smithkt@192.168.10.23:$STORY_STAGE/tests/"
```

On FluxBox, replace `<FLUX_STAGE>` with the printed literal path; on StoryAI use
the printed `<STORY_STAGE>`. Verify the verifier's SHA-256 against the laptop
value above, then verify and extract to a new directory:

```bash
ssh -t smithkt@192.168.10.26
cd <FLUX_STAGE>
sha256sum worker_service_snapshot.py
python3 worker_service_snapshot.py verify \
  --archive blenderassetlab-worker-code-bal003-prod1.tar \
  --inventory blenderassetlab-worker-code-bal003-prod1.inventory.json \
  --extract verified-bal003-prod1
exit
```

Repeat on `smithkt@192.168.10.23` using `<STORY_STAGE>`.

## 3. Install prerequisites and identity on each worker

Run interactively on each worker. Existing `baljobs` from toolkit deployment is
reused; neither account receives sudo rights.

```bash
sudo apt-get update
sudo apt-get install --no-install-recommends bubblewrap
getent group baljobs >/dev/null || sudo groupadd --system baljobs
id balworker >/dev/null 2>&1 || sudo useradd --system --no-create-home \
  --home-dir /nonexistent --shell /usr/sbin/nologin --gid baljobs balworker
sudo install -d -o root -g root -m 0755 /opt/blenderassetlab-worker/versions
sudo install -d -o balworker -g baljobs -m 0750 /var/lib/blenderassetlab/worker
sudo install -d -o root -g baljobs -m 0750 /etc/blenderassetlab
```

## 4. Install immutable service code without overwriting

From the worker's literal staging directory, this deliberately fails if the
service-code version already exists. Toolkit releases remain separate under
`/opt/blenderassetlab`.

```bash
cd <WORKER_STAGE>
sudo test ! -e /opt/blenderassetlab-worker/versions/bal003-prod1
sudo install -d -o root -g root -m 0755 \
  /opt/blenderassetlab-worker/versions/bal003-prod1
sudo cp -a verified-bal003-prod1/. \
  /opt/blenderassetlab-worker/versions/bal003-prod1/
sudo chown -R root:root /opt/blenderassetlab-worker/versions/bal003-prod1
sudo find /opt/blenderassetlab-worker/versions/bal003-prod1 -type d -exec chmod 0755 {} +
sudo find /opt/blenderassetlab-worker/versions/bal003-prod1 -type f -exec chmod 0644 {} +
sudo chmod 0755 /opt/blenderassetlab-worker/versions/bal003-prod1/scripts/*.py
sudo ln -s versions/bal003-prod1 /opt/blenderassetlab-worker/current.new
sudo mv -T /opt/blenderassetlab-worker/current.new /opt/blenderassetlab-worker/current
```

## 5. Configure identity and authentication

Install the example once, then use `sudoedit`. Set `worker_id` to `fluxbox` on
192.168.10.26 and `storyai` on 192.168.10.23. Retain loopback
`127.0.0.1:8765`, exact `/opt` paths, Bubblewrap, and `require_cgroup_v2: true`.
Keep `service_memory_bytes`/`service_process_limit` aligned with systemd
`MemoryMax`/`TasksMax`; configuration validation reserves capacity for the API.

```bash
sudo test ! -e /etc/blenderassetlab/worker.json
sudo install -o root -g baljobs -m 0640 \
  /opt/blenderassetlab-worker/current/config/worker.example.json \
  /etc/blenderassetlab/worker.json
sudoedit /etc/blenderassetlab/worker.json
sudo test ! -e /etc/blenderassetlab/worker.token
sudo install -o balworker -g baljobs -m 0600 /dev/null \
  /etc/blenderassetlab/worker.token
sudo sh -c 'head -c 48 /dev/urandom | base64 > /etc/blenderassetlab/worker.token'
sudo chown balworker:baljobs /etc/blenderassetlab/worker.token
sudo chmod 0600 /etc/blenderassetlab/worker.token
```

The generated token is not printed. Never pass it as an argument, store it in
Git, or paste it into shell history.

## 6. Validate, install and start systemd

```bash
sudo -u balworker /usr/bin/python3 \
  /opt/blenderassetlab-worker/current/scripts/bal_worker.py \
  --config /etc/blenderassetlab/worker.json --check-config
sudo install -o root -g root -m 0644 \
  /opt/blenderassetlab-worker/current/deployment/blenderassetlab-worker.service \
  /etc/systemd/system/blenderassetlab-worker.service
sudo systemd-analyze verify /etc/systemd/system/blenderassetlab-worker.service
sudo systemctl daemon-reload
sudo systemctl enable --now blenderassetlab-worker.service
sudo systemctl status blenderassetlab-worker.service
sudo journalctl -u blenderassetlab-worker.service -n 100 --no-pager
curl -fsS http://127.0.0.1:8765/healthz
```

The unit delegates only memory/pids controllers. If delegation or unprivileged
user namespaces are blocked, capabilities report false and jobs fail closed;
do not weaken that check.

## 7. Establish laptop SSH tunnels

Use two terminals and keep them open:

```bash
ssh -N -L 18765:127.0.0.1:8765 smithkt@192.168.10.26
ssh -N -L 18766:127.0.0.1:8765 smithkt@192.168.10.23
```

## 8. Run and collect production acceptance

Run the client on each worker from its disposable staging tree so independent
validation uses that worker's protected Blender 4.5.17 and toolkit. Pipe the
mode-0600 token on stdin; it is not printed, stored in history, passed as an
argument, or written to the report.

```bash
ssh -t smithkt@192.168.10.26
cd <FLUX_STAGE>
sudo cat /etc/blenderassetlab/worker.token | \
python3 scripts/worker_production_acceptance.py --token-stdin \
  --worker-id fluxbox --url http://127.0.0.1:8765 --toolkit-version 1.0.0 \
  --blender /opt/blender/4.5.17/blender \
  --toolkit-root /opt/blenderassetlab/versions/1.0.0 \
  --timeout 14400 --report fluxbox-acceptance.json
sha256sum fluxbox-acceptance.json
exit

ssh -t smithkt@192.168.10.23
cd <STORY_STAGE>
sudo cat /etc/blenderassetlab/worker.token | \
python3 scripts/worker_production_acceptance.py --token-stdin \
  --worker-id storyai --url http://127.0.0.1:8765 --toolkit-version 1.0.0 \
  --blender /opt/blender/4.5.17/blender \
  --toolkit-root /opt/blenderassetlab/versions/1.0.0 \
  --timeout 14400 --report storyai-acceptance.json
sha256sum storyai-acceptance.json
exit

mkdir -p output/evidence/BAL-003-production/FluxBox \
  output/evidence/BAL-003-production/StoryAI
scp "smithkt@192.168.10.26:$FLUX_STAGE/fluxbox-acceptance.json" \
  output/evidence/BAL-003-production/FluxBox/acceptance.json
scp "smithkt@192.168.10.23:$STORY_STAGE/storyai-acceptance.json" \
  output/evidence/BAL-003-production/StoryAI/acceptance.json
sha256sum output/evidence/BAL-003-production/*/acceptance.json \
  > output/evidence/BAL-003-production/SHA256SUMS
```

Overall status must be `PASS`. Any mandatory `SKIP` is a failure. Preserve the
JSON reports, SHA256SUMS, snapshot inventory, service version, worker journal
excerpt, and this output as production evidence:

```bash
sudo systemctl show blenderassetlab-worker.service \
  -p ActiveState -p SubState -p MainPID -p MemoryCurrent -p TasksCurrent
```

## 9. Operations and rollback

```bash
sudo systemctl restart blenderassetlab-worker.service
sudo journalctl -fu blenderassetlab-worker.service
sudo -u balworker /usr/bin/python3 \
  /opt/blenderassetlab-worker/current/scripts/bal_worker_cleanup.py \
  --config /etc/blenderassetlab/worker.json
```

Rollback changes only the service-code selector; it never modifies toolkit
releases or deletes job/evidence data:

```bash
sudo systemctl stop blenderassetlab-worker.service
sudo test -d /opt/blenderassetlab-worker/versions/PREVIOUS_REVIEWED_SERVICE
sudo ln -s versions/PREVIOUS_REVIEWED_SERVICE \
  /opt/blenderassetlab-worker/current.rollback
sudo mv -Tf /opt/blenderassetlab-worker/current.rollback \
  /opt/blenderassetlab-worker/current
sudo systemctl start blenderassetlab-worker.service
sudo systemctl status blenderassetlab-worker.service
```
