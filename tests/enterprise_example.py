"""Run the synthetic company workflow against extracted public artifacts."""

import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "examples/enterprise"
sys.path.insert(0, str(EXAMPLE))
from study import run


def main():
    manifest = json.loads((EXAMPLE / "extension.json").read_text())
    record = {"CH4_pct": 90, "H2O_pct": 10, "kPa_abs": 4000, "degC": 25}
    permissions = {"study", "release-report"}
    tenant = manifest["namespace"]
    for name in ("neqsim.zip", "neqsim-public-packs.zip"):
        with ZipFile(ROOT / "dist" / name) as bundle:
            for item in bundle.namelist():
                assert tenant not in item and tenant.encode() not in bundle.read(item)
    with TemporaryDirectory() as tmp:
        with ZipFile(ROOT / "dist/neqsim.zip") as bundle:
            bundle.extractall(tmp)
        skill = Path(tmp) / "skills/neqsim"
        refs = skill / "references"
        sys.path.insert(0, str(skill / "scripts"))
        from flash import methane_water_flash
        from water_lab import check

        expected = methane_water_flash(298.15)
        compute = Mock(side_effect=methane_water_flash)
        for config, actor, rights, data in (
            (manifest, "other-tenant", permissions, record),
            (manifest, tenant, set(), record),
            ({**manifest, "route": "remote"}, tenant, permissions, record),
            ({**manifest, "engine": "unsupported"}, tenant, permissions, record),
            ({**manifest, "public": []}, tenant, permissions, record),
            (
                {**manifest, "public": manifest["public"] * 2},
                tenant,
                permissions,
                record,
            ),
            (manifest, tenant, permissions, {**record, "CH4_pct": 89}),
            (manifest, tenant, permissions, {**record, "kPa_abs": 40}),
        ):
            try:
                run(config, refs, actor, rights, data, compute)
            except (PermissionError, ValueError):
                continue
            raise AssertionError("Expected the extension to stop")
        compute.assert_not_called()
        assert run(manifest, refs, tenant, {"study"}, record, compute) == {
            "status": "approval_required"
        }
        approved = run(manifest, refs, tenant, permissions, record, compute)
        assert approved["result"] == expected
        check(approved["result"])
        print("Public and mapped case agree. Policy and archive checks passed.")


if __name__ == "__main__":
    main()
