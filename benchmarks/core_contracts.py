"""Run selected pinned core tests against the installed wheel without rebuilding NeqSim."""

import argparse
import hashlib
import json
import os
import subprocess
from importlib.metadata import distribution
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
REFS = ROOT / "plugins/neqsim/skills/neqsim/references"
JUNIT_SHA = "b016ef6b1c3454d6d7c2c88ce081dabf289699686af6622d6e4e2e1b54b4a2fc"
TESTS = """
thermodynamicoperations.flashops.saturationops.HydrateAutomaticWaterReferenceTest
process.equipment.absorber.TEGDehydrationTutorialTest#equilibriumContactExampleConservesMass
process.processmodel.GlycolRigTest
process.equipment.distillation.TegRegenerationEnergyBalanceTest
process.util.scenario.AntiSurgeDynamicBenchmarkTest
process.equipment.compressor.AntiSurgeRecycleCalculatorTest
process.lng.LNGProcessBuilderTest
process.equipment.network.FieldWellNetworkProcessUnitTest
process.fielddevelopment.subsea.FieldSurfDesignOptimizationAcceptanceTest
thermo.phase.PitzerReactiveCarbonatePhreeqcValidationTest
process.costestimation.equipmentlist.EquipmentListEarlyPhaseTest
process.costestimation.equipmentlist.EquipmentListTest
process.util.optimizer.EclipseVFPExporterContractTest
""".split()
RESOURCES = [
    "optimizer/vfp/vfpinj_metric.inc",
    "optimizer/vfp/vfpprod_field.inc",
    "optimizer/vfp/vfpprod_metric.inc",
    "neqsim/thermodynamicoperations/flashops/saturationops/methane-ice-hydrate.csv",
    "neqsim/thermodynamicoperations/flashops/saturationops/ternary-ice-hydrate.csv",
]


def digest(path):
    with path.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def run(repo, junit, temp):
    if digest(junit) != JUNIT_SHA:
        raise ValueError("Require JUnit Platform Console Standalone 1.11.4")
    wheel = distribution("neqsim")
    jars = [
        Path(wheel.locate_file(p)).resolve()
        for p in wheel.files
        if str(p).endswith(".jar")
    ]
    if wheel.version != "3.31.0" or len(jars) != 1:
        raise ValueError("Expected one NeqSim 3.31.0 wheel JAR")
    revision = json.loads((REFS / "sources.json").read_text())["neqsim"]
    classes = temp / "classes"
    classes.mkdir()

    def read(path):
        return subprocess.check_output(
            ["git", "-C", repo, "show", f"{revision}:src/test/{path}"]
        )

    for rel in RESOURCES:
        dest = classes / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(read("resources/" + rel))
    sources = []
    for test in ["NeqSimTest", *TESTS]:
        rel = test.split("#")[0].replace(".", "/") + ".java"
        dest = temp / Path(rel).name
        dest.write_bytes(read("java/neqsim/" + rel))
        sources.append(dest)
    subprocess.run(
        [
            "java",
            "-m",
            "jdk.compiler/com.sun.tools.javac.Main",
            "-proc:none",
            "-encoding",
            "UTF-8",
            "-classpath",
            os.pathsep.join(map(str, [junit, jars[0]])),
            "-d",
            classes,
            *sources,
        ],
        cwd=temp,
        check=True,
    )
    selectors = [
        ("--select-method=" if "#" in name else "--select-class=") + "neqsim." + name
        for name in TESTS
    ]
    subprocess.run(
        [
            "java",
            "-ea",
            "-Xmx1500m",
            "-XX:ActiveProcessorCount=3",
            "-jar",
            junit,
            "execute",
            "--class-path",
            os.pathsep.join(map(str, [classes, jars[0]])),
            "--fail-if-no-tests",
            "--disable-ansi-colors",
            "--details=summary",
            "--reports-dir",
            temp / "reports",
            *selectors,
        ],
        cwd=temp,
        check=True,
    )
    suite = ElementTree.parse(temp / "reports/TEST-junit-jupiter.xml").getroot()
    counts = {}
    for case in suite.findall("testcase"):
        name = case.attrib["classname"]
        if case.find("skipped") is not None:
            raise ValueError("Skipped test: " + name)
        counts[name] = counts.get(name, 0) + 1
    if set(counts) != {"neqsim." + test.split("#")[0] for test in TESTS}:
        raise ValueError("Unexpected test discovery")
    return {
        "core_revision": revision,
        "wheel": wheel.version,
        "engine_sha256": digest(jars[0]),
        "junit_sha256": JUNIT_SHA,
        "successful": counts,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("core", type=Path)
    parser.add_argument("junit", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        print(
            json.dumps(
                run(args.core.resolve(), args.junit.resolve(), Path(tmp)), indent=2
            )
        )
