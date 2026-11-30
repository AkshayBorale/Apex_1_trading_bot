# Chrony/NTS host-clock deployment requirements

**Status:** host deployment prerequisite. The public validation/recovery APIs are wired to the Chrony/NTS clock authority and fail closed if it is not installed or healthy. No VPS configuration has been inspected or changed; production deployment acceptance remains pending.

## Why Chrony/NTS is the selected host integration candidate

The APEX target environment recorded for this project is Ubuntu 26.04 on an Oracle Cloud VPS. Ubuntu 26.04 release notes state that Chrony is the default time daemon for new installations and that NTS is enabled by default with Ubuntu time servers. This makes Chrony/NTS the most compatible candidate for the target host, but the actual VPS configuration must still be checked before it is trusted.

Official references:
- Ubuntu 26.04 release notes: https://documentation.ubuntu.com/release-notes/26.04/summary-for-lts-users/
- Ubuntu Chrony client guide: https://ubuntu.com/server/docs/how-to/networking/chrony-client/
- Chrony `chronyc` manual: https://chrony-project.org/doc/latest/chronyc.html

## Required host checks (read-only)

Run these on the intended APEX host before enabling the adapter. The explicit `-h 127.0.0.1` matches the adapter's actual command path and verifies loopback command access; do not substitute a Unix-socket-only `chronyc` invocation for this check:

```bash
systemctl is-active chrony
systemctl is-enabled chrony
chronyc -h 127.0.0.1 -N tracking
chronyc -h 127.0.0.1 -N sources
chronyc -h 127.0.0.1 -N authdata
```

Acceptance requirements:

1. `chrony` service is active and enabled.
2. `tracking` reports `Leap status: Normal`, an acceptable stratum, a non-local reference, and bounded system offset/root dispersion.
3. `sources` has exactly one selected network source (`^*`) from the explicit deployment allowlist; it is reachable and its `LastRx` age is within policy.
4. `authdata` for that same selected source reports `Mode NTS` and a documented AEAD algorithm/key pairing: Type 15 with KLen 256, or Type 30 with KLen 128. Require `Cook >= 8`, `CLen > 0`, `NAK = 0`, and `Atmp` in the range 0–1; Chrony documents values above 1 as a problem. Require a parseable non-negative `Last` age. Chrony documents `KeyID` as starting at zero on the first successful NTS-KE exchange, so zero is valid when the other authentication fields are healthy.
5. The exact source hostnames are copied from the active host configuration and reviewed; do not infer the allowlist solely from the Ubuntu release default.

Ubuntu's guide documents the NTS check: selected source from `chronyc -N sources`, then `chronyc -N authdata`. Require NTS mode, a documented AEAD Type/key-length pair (15/256 or 30/128), at least eight cookies, positive cookie length, zero NAKs, and Atmp in the range 0–1. Require a parseable non-negative Last age. Chrony's manual defines KeyID as starting at zero for the first successful NTS-KE exchange, so KeyID zero is valid when the remaining fields are healthy.

## Read-only command access for the APEX service

The adapter invokes only:

- `/usr/bin/chronyc -h 127.0.0.1 -N tracking`
- `/usr/bin/chronyc -h 127.0.0.1 -N sources`
- `/usr/bin/chronyc -h 127.0.0.1 -N authdata`

It pins the command target to loopback, does not invoke a shell, and does not access Chrony's privileged Unix command socket. Chrony's documentation says ordinary monitoring commands are allowed from localhost by default, while `authdata` requires an explicit `opencommands` allowance for network/loopback access.

If the host owner approves this access pattern, the Chrony configuration should be reviewed to ensure command access is bound to loopback only and only the `authdata` monitoring command is opened. A minimal configuration intent is:

```text
bindcmdaddress 127.0.0.1
cmdallow 127.0.0.1
opencommands authdata
```

Do not expose the command port on a public or private network interface. Do not grant the APEX process access to Chrony's privileged Unix command socket, run APEX as root, or grant broad Chrony control privileges. The above is a proposed host configuration; do not apply it without a separate owner-approved change and a backup of the existing Chrony configuration.

## Source allowlist

The adapter constructor requires an explicit `approved_sources` allowlist. For a default Ubuntu 26.04 install, the release notes identify Ubuntu time sources in `/etc/chrony/sources.d/ubuntu-ntp-pools.sources`. The actual host may have been customized or upgraded, so the configured source list must be read and approved on-host before populating the allowlist.

The adapter must fail closed if:
- the selected source is not in the allowlist;
- the selected source is not NTS-authenticated;
- source reachability/age is inadequate;
- Chrony reports unsynchronized/local-reference status;
- calculated uncertainty exceeds policy;
- wall-clock and monotonic progression disagree;
- the adapter has latched a fault and has not completed explicit verified recovery.

Chrony's documented absolute error bound is:

`clock_error <= |system_time_offset| + root_dispersion + (0.5 * root_delay)`

The adapter uses this bound for `uncertainty_ms`. Policy values in code are conservative defaults for offline tests and must be reviewed against the actual deployment's measured NTS source quality before production use.

## Trusted service bootstrap

After the read-only host checks and source allowlist have been reviewed, configure the APEX service environment with the exact comma-separated source hostnames from the active Chrony configuration:

```text
APEX_TRUSTED_NTS_SOURCES=source-a.example,source-b.example
```

The values above are placeholders, not approved hostnames. Do not copy them literally. In the trusted service startup path, call this once before validation or recovery APIs:

```python
from evidence_interface.bootstrap import install_host_clock_from_environment
install_host_clock_from_environment()
```

If the environment variable is missing, malformed, or the local Chrony/NTS check fails, the public APIs return `CLOCK_UNTRUSTED` and do not fall back to caller/payload time. After an adapter fault, an operator/bootstrap may call `recover_host_clock_after_verified_health()` only after independently checking host health. This re-arms the adapter without resetting replay watermarks, checkpoints, or anchors.

This repository does not currently wire that function into a production service entrypoint. The actual VPS allowlist and service bootstrap integration remain deployment tasks.

## Isolation and service safety

- This guide does not authorize or perform any change to the Oracle VPS.
- Do not restart, stop, or reconfigure `gold-agent.service` or `mt5-wine.service`.
- Do not install packages or change firewall/service configuration as part of this code PR.
- Chronyd performs NTS network synchronization; the APEX adapter only reads the local monitoring interface.
- This does not authenticate broker evidence or make broker timestamps trustworthy.
- G1 remains blocked; Phase 2.3 remains unauthorized; execution remains SHADOW_SIM-only.

## Integration gate

Before accepting F-7 for the target deployment:

1. Obtain read-only host output for the checks above.
2. Approve the actual source allowlist and loopback command-access design.
3. Integrate `install_host_clock_from_environment()` into the trusted service startup before any validation/recovery API is used.
4. Verify no public path accepts caller-supplied time or clock providers; preserve the one-sample validation/persistence flow.
5. Keep no-write assertions for clock faults and replay/checkpoint/anchor integrity.
6. Obtain an independent security review (Hermes or Claude) and resolve findings.
7. Run exact-HEAD CI and record the deployment-specific verification evidence.
