# NeqSim process library

Ready-made NeqSim process simulations you can list, look at, run, change, save and add to. Every case comes with a draw.io drawing, and the drawing is made again from the current JSON each time you select, change or save a case, so what you see is what runs.

Ask in the chat, for example "show me the process library" or "run the gas compression case with export pressure 180 bara". Or use the command line from the skill folder.

## See the list

```sh
python scripts/library.py                       # every case: name, layer, kind, status, equation of state
python scripts/library.py list --kind dynamic   # only dynamic cases
python scripts/library.py list --search gas     # words in name, description or tags
```

The same list, with a one-line description of each case, is in [INDEX.md](INDEX.md).

| Case | Kind | Fluid model | What it is |
| --- | --- | --- | --- |
| `two-stage-separation` | steady | SRK | HP and LP separator on an oil and gas fluid. Start here. |
| `gas-compression-export` | steady | SRK | Lean gas from 20 to 150 bara in two stages with scrubbers and coolers |
| `rich-gas-jt-dewpoint-control` | steady | PR | Hydrocarbon dewpoint control with a JT valve and cold separator |
| `wet-gas-cooling-water-knockout-cpa` | steady | CPA | Water-saturated gas cooled to 15 C, with a free-water separator |
| `three-stage-separation-recompression` | steady | SRK | 47 t/h, LP suction scrubber, speed-controlled recompression and two recycles |
| `three-stage-hp-trip` | dynamic | SRK | The same plant, feed pressure rise and high-pressure trip. A demonstration, see below |

The `experimental/` folder holds two more steady cases and their dynamic versions that do **not** hold in NeqSim 3.32.0. They are there for someone who can tune them.

## Can the compressors reach 18 and 55 bara?

Run the packaged SRK case on the pinned Java MCP runner from the skill folder.

```sh
python scripts/library.py run three-stage-separation-recompression --no-diagram
python scripts/library.py run three-stage-separation-recompression --set Feed.flowRate=50000:kg/hr --no-diagram --out over-range
```

At 47 t/h, NeqSim solves for LP and IP compressor speed on the original
synthetic maps. The reference run gives about 2,964 and 2,954 rpm, 213.6 kW
combined shaft power and 18.29 t/h export gas at 55 bara. Check both recycle
returns and include the suction scrubber and both knockout liquids in the
overall balance. The equipment sizing warning still applies.

The second run is a negative test. At 50 t/h, fixing both speeds at 3,000 rpm
would deliver only 17.72 and 53.01 bara. Solving for the targets requires
speeds above the map maximum. Expect `COMPRESSOR_OUTSIDE_MAP` and exit 2.
A converged extrapolation cannot establish compressor capacity.

The shared `three-stage-hp-trip` case starts from the 47 t/h model.
The 60 s demonstration demands a trip at 2 s and returns a warning.
The large separator pressure excursions and sustained controller limits
require review before any engineering use.

## See the process

```sh
python scripts/library.py show gas-compression-export
```

This prints the description, the units, the numbers you can change and how the case was tested, and writes `gas-compression-export.drawio` to `neqsim-library-out/`. Open it in draw.io (the desktop app, or app.diagrams.net). The shipped cases also have a ready drawing next to the JSON, for example `core/gas-compression-export.drawio`, so you can open it from GitHub or the plugin folder without running anything.

The first `show` or `run` also writes `<case>-pfd.png` and `<case>-pfd.svg`, a picture of the process flow sheet made by NeqSim's `process-report` (the same sheet as in a process report), so an assistant can show the process in the chat at once. The first run fetches the pinned `devtools` of `equinor/neqsim` (about 12 MB) into `~/.neqsim-plugin/`, and needs `pip install python-docx matplotlib pymupdf openpyxl pyyaml`. `NEQSIM_PREVIEW=0` turns it off, `NEQSIM_OFFLINE=1` stops the fetch.

The draw.io drawings come from NeqSim's own `DrawioPfdExporter` (the `neqsim-drawio-pfd` skill, black and white, ISO 10628 symbols, stream tables and a title block). They are drafts, not controlled drawings. To make a drawing, the machine needs the Python wheel: `pip install neqsim==3.32.0`. Without it everything else still works and the command tells you what is missing.

## Run it, change it

```sh
python scripts/library.py run gas-compression-export
python scripts/library.py run gas-compression-export --set "stage 2.outletPressure=180:bara" --set "feed.flowRate=120000:kg/hr"
```

`--set "UNIT.property=value:unit"` changes a number in a copy. The library file is never touched. The run prints the quality gate and the stream table, and writes `process.json` (the case as run), `result.json` and a new drawing of the changed process to `neqsim-library-out/<case>/`. `show` lists the `--set` examples that fit each case.

Read the quality gate and the warnings, not only `status`: in 3.32.0 a run can say `success` with a failed gate. The command stops with an error when the gate fails.

## Save your version

```sh
python scripts/library.py save gas-compression-export --as my-export-180 --set "stage 2.outletPressure=180:bara"
```

This runs the changed process, and if it passes, stores it with its drawing in your private layer.

A name that you have used before is refused, because the private layer has no older versions. Choose another name, or use `--replace` to replace your model. A name of a shipped case is allowed, and the command tells you that your model hides it.

## Add your own simulation

```sh
python scripts/library.py add my_process.json --name my-export-train --description "Export train for field X" --tags gas,export
```

The file can be a NeqSim process definition (`fluid` plus `process`), or the arguments file you gave to `runProcess` or `runDynamic`. The command runs it through NeqSim, refuses it if the quality gate fails (override with `--force`) or if you already have a model with that name (`--replace` replaces it), stores it in your private layer and draws it. To build a process in the chat first, save the JSON the assistant gives you to a file, then add it.

The names of units and properties are those of NeqSim's process JSON. Ask the assistant to "build the process as NeqSim JSON", or look at the cases here.

## Where things are kept

| Layer | Where | Who can use it | Goes into git |
| --- | --- | --- | --- |
| `user` | `~/.neqsim-library`, or the folder in `NEQSIM_LIBRARY_USER` | only you | no |
| `community` | `library/community/<author>/` | everyone with the plugin | yes, through a pull request |
| `core` | `library/core/` | everyone with the plugin | yes, reviewed |
| `experimental` | `library/experimental/` | everyone, as work in progress | yes |

A case in a higher layer hides a case of the same name in a lower one: user, then community, then core, then experimental. The `list` command shows which layer a case comes from.

**Your own cases are `confidential` by default.** A fluid composition can identify a real field. Keep the private folder in approved storage. A confidential case cannot be shared. Use `--classification public` on `add` only when the fluid and data may be public.

## Share a case with everyone

```sh
python scripts/library.py share my-export-train
```

This copies a public case, its metadata and its drawing into `library/community/<you>/` in your checkout of the plugin repository and prints the git steps. Push to your fork and open a pull request. The CI check (`library.py check`) confirms that the metadata is complete, every `--set` example applies, the drawing is as new as the JSON and the index is current. A maintainer then reviews the engineering.

When you change a shipped case by hand, run `python scripts/library.py diagrams` to make the drawing and the index again. `python scripts/library.py validate --all` runs every steady case through NeqSim (`--dynamic` includes the dynamic ones).

## Status of a case

| Status | Meaning |
| --- | --- |
| `tested` | Runs on NeqSim 4.0.0-alpha.1 with a passed quality gate. This is not validation against measured data. |
| `demonstration` | Runs, and shows how a feature works. Read the notes and the trends before using any number. |
| `experimental` | Known not to hold, or not finished. Wanted: a working version. |
| `user` | Yours. Tested only as far as `add` or `save` checked it. |

## How the drawings are reviewed

Every drawing carries a review in the case metadata (`drawingReview`): NeqSim checks each sheet while it draws (label and line collisions, crossings), repairs what it can, and the library stores what is left. `library.py check` fails when NeqSim reports blocking layout defects that the case does not describe in `drawingKnownIssues`.

Before a case is merged, the maintainer also runs the upstream `pfd-layout-review` agent (`neqsim pfd-check` on the exported layout specs, then a look at the rendered sheets against the process JSON). The first review of this library returned the TEG and the 22-unit drawings with defects the exporter cannot yet fix; they are listed per case in `drawingKnownIssues` and in [NeqSim-Colab #531](https://github.com/EvenSol/NeqSim-Colab/issues/531). A drawing is a DRAFT: read the flowsheet from the stream table and the JSON when the routing is untidy.

## Dynamic cases

A dynamic case is a small file, `NAME.dynamic.json`, that names a steady case and gives the duration, the time step and the feed disturbance (`boundarySchedule`). Dynamic runs can take minutes. In NeqSim 3.32.0 the quality gate of `runDynamic` can say `passed` for pressures that are not physical, so `run` adds a **trend check** that flags a pressure transmitter that moves more than 50% from its start, a level transmitter that empties or floods and a controller that sits at its limit. The check is temporary and covers that gap. The numbers behind the findings are in [DYNAMIC-NOTES.md](DYNAMIC-NOTES.md).

## What belongs where

Process JSON, the exporter, the quality gate and every calculation come from NeqSim. This folder holds cases, and `library.py` only finds, edits and stores JSON. A missing feature, for example loading a case by name inside the MCP server or setting parameters on a stored case, is an upstream request for `equinor/neqsim`.
