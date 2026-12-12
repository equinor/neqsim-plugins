# Fictional wet-gas extension

Run `python tests/enterprise_example.py` at the repository root after the public build.
Keep the example outside both distributions. In a company deployment, use a
separately reviewed private repository for the adapter, policy and manifest.

The example maps a fixed methane/water lab from percent and absolute kPa to
the public calculation, checks the composition and exercises an approval gate.
The test rejects an unknown company, insufficient rights, mismatched engine,
absent or duplicated dependencies, incompatible units, and a remote route.
It then replays the original lock and compares the mapped result to a public run.
It scans both ZIPs for the fictional tenant marker. This is a regression probe,
not a comprehensive secret scanner.

The caller supplies simulated claims, trusted code and a local calculation.
There is no authentication service or real isolation here. Production hosts must
authenticate before discovery, enforce permissions and egress outside the model,
bind approval to a specific result and reviewer, and isolate caches and records.
For upgrades, rebuild in a private staging area, change pins together, rerun
company reference cases, and retain the previous artifacts and manifest for rollback.

## Exercise version changes

Generate separate local marketplaces outside this repository.

```sh
python examples/enterprise/package.py ../north-v1 --version 1.0.0
python examples/enterprise/package.py ../north-v2 --version 1.1.0
python tests/enterprise_upgrade.py
```

Use a disposable client profile. Add a copy of north-v1 as a local marketplace
and install north-study@north-lab alongside neqsim. Stage north-v2
at the same marketplace path, reload and verify version 1.1.0. Restore the
first directory and confirm version 1.0.0. Use a fresh session after changes.
The fixture adds absolute bar inputs to the original kPa-only mapper.
The test verifies both representations against the same local public flash,
rejects an incompatible engine and verifies the legacy input rules after
rollback. This is synthetic compatibility testing. The company host must
supply real access controls and verified release approvals.
