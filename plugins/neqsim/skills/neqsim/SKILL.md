---
name: neqsim
description: Run NeqSim thermodynamic and process calculations in the current session and find the appropriate core or community NeqSim agent or skill. Use for phase equilibrium, PVT, fluid properties, process flowsheets and NeqSim engineering workflows.
---

# Run NeqSim in the session

## Step 0: route the task to the pinned agents and skills

For any study or calculation beyond a single flash or property lookup, run this **before the first calculation, tool call or model build**, even when the user did not mention agents or skills:

```sh
python scripts/route.py "<the user's request, in their words>"
```

It uses the catalog in this package and needs no network. It prints the matching agent(s), the skills they require, their pinned source links and a `catalog.py --read` command for each file, and writes `workflow_receipt.json` in the working directory. Then:

1. Run the printed read commands in order, required skills first. For multiple studies, give each route its own `--receipt FILE` and keep that option on each read. For offline access to the matching public distribution, set `NEQSIM_PUBLIC_PACKS` to the local `neqsim-public-packs.zip` or its extracted root. This reads the rendered pack instructions and records their relative path and digest. Stop if verification fails. Without that setting, the command reads from a local checkout (`NEQSIM_WORKFLOW_ROOTS`), the cache, or the pinned commit on GitHub, and marks the receipt. If it cannot fetch, open the printed link with the host's file or web tool.
2. A match is a candidate. The entries marked `(candidate)` are not for reading at first; take one if it fits the request better than the ones above it, and say why. When the output says `No good match`, no pinned workflow covers the subject: say so, and do not follow a poor match. Follow the agent's own rules, including the ones that stop the study (for example an unresolved sample review).
3. In the answer, name the agents and skills used, with revisions, and any you skipped and why. Reading a workflow is not evidence that a calculation ran or was validated.

Skip routing for a single flash, a property table, a fluid-library lookup or a question about the plugin itself. When in doubt, route: it costs one command.


Start the official Java MCP server **inside the current Claude, ChatGPT, Codex or Copilot execution environment first**, even when a hosted connector is visible. Reuse the session-local stdio server. If the requested operation needs the full API or startup is unavailable, prefer local Python/JPype or Java with the exact same case, respecting host policy. Never forward inputs automatically. Only use a hosted connector when explicitly authorized for the data and endpoint. If no route is available, return unexecuted instructions. Do not bypass policy denials, retry failed calculations as successes or disclose credentials. With Java 21 and Python 3.12 available, use the following commands from the skill directory. When the Python MCP SDK is absent, the local router uses the bundled standard-library client. Install `mcp==1.29.0` in a session virtual environment for the asynchronous SDK and multi-call studies.

```sh
python scripts/mcp_stdio.py --list
python scripts/mcp_stdio.py --describe runFlash
python scripts/local_first.py runFlash < references/methane-water.json
python scripts/mcp_stdio.py --batch runFlash < cases.json
```

In PowerShell, or any shell without `<`, give the arguments file with `--input FILE` in place of `< FILE`, for example `python scripts/local_first.py runFlash --input references/methane-water.json`. Use `python3` or `py` where `python` is not the interpreter.

For a sweep or several cases of one tool, put the argument objects in one JSON array and use `--batch`. It starts Java once, sends each case once and prints one response per line in input order. The scripts locate their own directory, so they also run where the host sets `PYTHONSAFEPATH=1`. The SDK route is used only with the tested `mcp` 1.x. With no SDK or another major version preinstalled, the router uses the bundled client. The MCP route needs no Python packages. When a command cannot start, run `python scripts/mcp_stdio.py --doctor`. It reports Java and its version, the cached runner, the installed wheel and `next_steps`, and exits 0 only when the MCP route is ready. Tell the user what is missing and what you did not run. Never present an example value as a result.

For `runFlash`, send numeric mole fractions in [0, 1] totaling 1 within
1e-6. Preserve zero and trace components. Resolve incomplete feeds before
execution. Check every requested option against the discovered fields.
NeqSim 3.32.0 does not expose `mixingRule` through this tool. Never discard
an unsupported option to obtain a successful response. Use a permitted
direct API with the requested settings or report the limitation.

For a natural gas phase envelope, resolve the PVT agent and the core
`neqsim-phase-envelope` skill. Check the feed on the same mole fraction
basis as runFlash. Discover `getPhaseEnvelope` first. In 3.32.0 it accepts
only `components` and `eos`. Never drop a requested mixing rule or other
option. Check the returned model, feed, convergence, warnings and point
count before using the curve. Preserve branch labels and K, °C and bara.
If a requested branch or extremum is missing, report the gap. Keep
engineering review flags even when the calculation passes.

The local router returns the execution route and preserves the MCP envelope.
It can fall back automatically only for the exact public CPA exercise at 20–30 °C
when startup is unavailable. After initialization, stop on discovery,
policy, invocation or cleanup failures. Managed profiles and MCP credentials
require the local runner even for the public exercise. Keep the deployment
settings intact. Set NEQSIM_REQUIRE_MCP=1 wherever direct fallback is
prohibited, including when policy is configured outside the session.
Set NEQSIM_OFFLINE=1 to prohibit runner downloads. Use the plain mcp_stdio.py --call command for
the unwrapped MCP envelope. Use absolute script paths in a read-only installation.

The helper downloads the pinned NeqSim 3.32.0 release JAR, verifies its SHA-256 and caches it. Set `NEQSIM_MCP_JAR` to use an existing trusted runner JAR. Each command starts the Java server over stdio and closes it on exit. For a study, import `open_session` from the script and reuse one `async with open_session() as session` block for all discovery and calls. Inspect the advertised input schema before selecting a tool. Check both the MCP response and the engineering status and warnings in the returned payload.

Use a tool when it covers the requested calculation **and** the required model, inputs and outputs. For a custom calculation, unsupported model setting or a result the tool does not expose, call the NeqSim Java API directly, from Python through JPype or from Java. If the server cannot start, report the cause and use the direct route when available. Respect deployment restrictions and report failed calculations explicitly.

For the direct route, install `neqsim==3.32.0` in the session environment. The Python wheel supplies the Java library. A fresh Python process starts the JVM on importing `from neqsim import jneqsim`. Use `scripts/flash.py` as an executable example. It uses the same feed and conditions as the MCP example and also checks component balances. For example, to obtain component fugacity coefficients beyond the fields returned by the pinned MCP flash tool, use the direct script’s per-phase `fugacity_coefficients`. Construct the user's actual fluid and model separately and reuse one JVM within a study or sweep. When no execution route is available, label any generated example as unexecuted.

## Help, the manual and feedback

Tell the user which route produced a result (the MCP tool or direct Python or Java) and which NeqSim version ran. When the user asks for help, how to use the plugin or for the manual, use this plugin's `help` skill. The user manual is `USER_MANUAL.md` in the plugin root. When the user wants to report a bug or make a suggestion, or when a NeqSim limitation blocks their task and they want it reported, use the `report-issue` skill. It drafts the report and a link for the user to submit. Never file an issue for them unasked, and keep their data out of it.

## Dynamic runs

For a transient, discover `runDynamic` and send `dynamicJson` with `processJson`, `duration_seconds`, `timeStep_seconds` and, for a disturbance, `boundarySchedule` (`stream` naming a feed, `time_seconds` starting at 0 and rising, and `pressure_bara` or `massFlow_kg_h`). NeqSim adds standard transmitters and controllers when the definition has no `controlPhilosophy`. The reply has `time_seconds`, `transmitters` and controller outputs. Read the trends before reporting. In 3.32.0 the quality gate read `passed` for a two-stage model without outlet valves whose separator pressure rose from 60 to 1,620 bara, and a sudden 20% feed step stopped with a convergence error. Ask for outlet valves, vessel sizes and controllers first, and change a feed gradually. The public example `examples/process-json/three-stage-recompression.json` at the pinned NeqSim revision ran with its documented disturbance.

## Read the matching reference before these tasks

Each file holds the rules for its task. Open it first and do not work from memory.

| Task | Read first |
| --- | --- |
| Hydrate equilibrium margins, or a hydrate study to check in another session | `references/hydrate-studies.md` |
| The native `runBatch` tool, a sweep of many cases, or replaying a saved sweep | `references/batch-sweeps.md` |
| The public wet-gas exercise (case 01), trial IDs and replay files | `references/wet-gas-exercise.md` |
| An E300 reservoir fluid deck in a process, or moving a process with its decks | `references/e300-cases.md` |
| A compressor performance map in process JSON | `references/compressor-curves.md` |
| Listing, running, changing, saving or adding a ready-made process case, or showing its draw.io drawing | `library/README.md` |

## Use the public NeqSim workflows

Search `references/catalog.tsv` for the relevant agent or skill. It contains both core and community entries. With Python, run `python scripts/catalog.py pvt` from this skill directory to print immutable source links. The `--kind agent` and `--kind skill` filters narrow the search. Use quoted terms in any order, e.g. `python scripts/catalog.py "separator train" --kind skill`. The same ID can occur in multiple repositories. Compare their inputs and dependencies and select by pinned path. Use `--source core` or `--source community` to narrow the results. Without Python, use the relative path from the index and the corresponding repository revision in `references/sources.json` to read the file on GitHub.

Search covers IDs, descriptions and calculation bases. Use `--details` to inspect metadata and `--basis neqsim-java` to restrict results to that declared basis. Resolve a selection with `python scripts/catalog.py --resolve pvt-agent --kind agent --source community`. For a saved selection add `--revision` with its full root commit. Stop on a mismatch or missing requirement. Inspect each returned skill's own basis, including screening methods. A null basis means unclassified. Resolution alone provides no calculation evidence.

Open the selected workflow and its required skills. Use local pinned checkouts, the full public packs, or GitHub access in the session. Resolve relative links and supporting package files against the original source directory. Community agents may distinguish required skills from optional context skills. For a composition/PVT task, start with `pvt-agent` and its required `neqsim-fluid-quality-check` skill. For code-bearing skills, use the package and documented entry point at the same revision.

Report the actual engine version, model, input basis, units and numerical results. Preserve model warnings and distinguish component-balance checks from validation against measured data.

## Fluid library

The plugin ships synthetic fluids in `library/fluids/`: characterized reservoir fluids as E300 decks (gas, gas condensate, oil, heavy oil, each with and without water), the same fluids as uncharacterized laboratory input for `characterizeFluid`, natural gases (lean, rich, sales, sour, hydrogen blend) and liquids (LPG, NGL, condensate, LNG, MEG). When the user asks for a fluid, or what fluids exist, use it before building one by hand. Read `library/fluids/README.md` first.

```sh
python scripts/fluid_library.py list --kind reservoir --type gas-condensate
python scripts/fluid_library.py show NAME
python scripts/fluid_library.py flash NAME --temperature 80:C --pressure 50:bara
python scripts/fluid_library.py process-block NAME   # the fluid block, or the E300 route
python scripts/fluid_library.py add FILE --name MY_NAME
```

Show the list as a table. Say that shipped fluids are invented and that their model results are not laboratory data. Fluids the user adds are `confidential` and stay in the private layer until the user approves sharing.

## Process library

The plugin ships ready-made process cases in `library/` (steady and dynamic, several fluid models), and each user has a private layer for their own. When the user asks what processes exist, wants to start from one, or wants to keep or share one, use the library before building a flowsheet from scratch. Read `library/README.md` first.

```sh
python scripts/library.py                      # the list
python scripts/library.py show NAME            # description, units, parameters, drawing
python scripts/library.py run NAME --set "UNIT.property=value:unit"
python scripts/library.py save NAME --as MY_NAME --set "..."
python scripts/library.py add FILE --name MY_NAME   # a used name is refused; ask the user before --replace
python scripts/library.py share MY_NAME        # copy a public case for a pull request
```

Show the user the list as a table. When the user asks to see a process ("show process", "vis prosess", "show the TEG case") or a case is selected, run, changed or saved, **show the process flow drawing in the chat without being asked again**: every one of these commands writes a draw.io file of the current JSON by NeqSim's `DrawioPfdExporter` and, through `scripts/pfd_preview.py`, a PNG and SVG of the process flow sheet made by NeqSim's `process-report` (ISO 10628 symbols, numbered streams, legend, title block). The command prints `Preview: PATH.png`. Send that PNG with `SendUserFile` and `display: "render"` so it appears in the chat, then send the `.drawio` file for draw.io. Do not redraw the process by hand or from the stream table when a `Preview:` line exists. A chat cannot render a `.drawio` file, so the PNG is what the user sees. Both are drafts, not controlled drawings, and the preview carries the report's "basis not confirmed" label. If the command prints `No preview:` read the note (the usual causes are the missing `neqsim==3.32.0` wheel, `pip install python-docx matplotlib pymupdf openpyxl pyyaml`, or no network for the one-time 12 MB fetch of the pinned `devtools`), fix it and run `python scripts/pfd_preview.py process.json --out OUTDIR --name NAME`. Say what is missing if you cannot. `NEQSIM_PREVIEW=0` turns the preview off.

Read the quality gate and warnings the command prints, not only `status`. Report the status of the case (`tested` is not validation against data; `demonstration` and `experimental` cases need the notes read first). For a dynamic case read the trend check and the trends. Cases the user adds are `confidential` unless they say otherwise, stay in the private layer, and are not shared or published without their approval. A missing feature, for example loading a stored case by name in the MCP server, is an upstream request for `equinor/neqsim`, not plugin code.

## Process models across sessions

A session is temporary. For a process model the user will change or resume, build it as a NeqSim process definition (`fluid` plus ordered `process` JSON), solve it with the MCP `runProcess` tool, and ask the user where to keep the JSON: the Google Drive connector (save as a plain `.json` file, no conversion), project files, git or a local download. Never rely on files inside the session. For changes, edit the JSON and run again. For what-if studies use `runParametricStudy`. In 3.32.0 `manageSession` can also create a session from a process definition, `modify` an input and `run` it again, but the session lives only in the running server, so the saved JSON stays the record. For a professional report use the NeqSim `process-study-report` workflow: fetch only `devtools` from `equinor/neqsim` at the pinned revision with a sparse, filtered fetch (about 18 MB), `pip install python-docx matplotlib pymupdf openpyxl pyyaml`, and run `PYTHONPATH=devtools python devtools/neqsim_cli.py process-report process.json --out report --no-word` (see the [process guide](https://github.com/equinor/neqsim-plugins/blob/main/docs/process-models.md)). Give the user the Word report, the PFD drawing and the validation result, and state that the basis is a draft until confirmed. In 3.32.0 a valve set to raise pressure gives `qualityGate.verdict` `failed` and a `VALVE_PRESSURE_RISE` issue under `validation` while `status` still reads `success`, and the report fails its `EQ-VALVE-DP` check. Read the quality gate and the validation, not only `status`. Give the user a fallback table or file when a host cannot show a page.  The saved file contains the full fluid composition, so keep it in approved storage. If the process uses an E300 reservoir fluid, bundle the decks with the process using `scripts/e300_case.py save` and keep that case file instead; use `revise` to change it (read `references/e300-cases.md` first). When an operator-enabled MCP server provides persistent project storage, `scripts/e300_project.py save` records the verified inline definition and `open` recreates a working handle after restart. Transfer the complete portable case, not only its small project receipt, between unrelated ChatGPT, Claude or Copilot hosts. The process guide is on GitHub and is not part of the installed package.

## Engineering history (opt-in)

For an engineering study where the user wants persistent history, first agree on an approved project storage path and classification. Read `references/engineering-history.md`. Use `scripts/engineering_history.py --db PATH` to create a study, record candidate, actual simulation, validation, decision and gap events, search earlier studies and export a versioned manifest. Record actual engine provenance, units, failed runs and warnings. Never claim a completed event is independently validated. Do not automatically publish history, execute stored code or transfer private records across projects. If storage is ephemeral, tell the user and offer an export to approved persistent storage. For full reports and core task workflows, continue using the existing pinned upstream skills.

## Adapt the same calculation to the audience

For teaching, search for the subject and separately for `notebook` if a lab is useful. State a learning objective, invite a prediction, explain the governing balance and show one reproducible parameter change. Explain why the result changes. Keep exercises separate from worked answers.

For engineering, state the decision, input basis and assumptions. Check convergence and relevant material and energy balances, including recycles. Show residuals with units or normalization and the acceptance criteria. Mark unavailable checks explicitly. Include a sensitivity to a decision-driving input and identify what requires independent validation before design use. Provide the rerun inputs and pinned workflow links.

For the public wet-gas exercise, read `references/water-lab.md` first. Run
`python scripts/water_lab.py worked` in a writable directory using the script's
resolved path and a new output directory. Use the same local Java MCP and
trial rules as case 01. Give learners the prediction exercise before the
results and plot. Keep `solution.md` separate. Return `case.json` for replay
with its receipt, keeping the original trial ID and digest for the receiver.

Use `python scripts/catalog.py "characterization composition" --kind agent --details`
in the extracted package to search workflow descriptions as well as IDs.
Read the JSON lines for pinned paths, required skills and optional context.
Skip agents with `missing_required_skills`. If `missing_context_skills` is
present, omit only the affected optional steps and state the limitation.
Resolve every required skill before execution. A match is a candidate, not
evidence of execution or permission.

## Coordinate a field study

Run `python scripts/orchestrate.py --plan "reservoir to export optimization report"`
to compose the requested roles from the local catalog. Read the selected agent
instructions and required skills at their recorded revisions when applying a
plan. The plan is an ordered handoff, not evidence of separate model invocations.
Use the host's authorized specialist execution mechanism when available.
If that mechanism is absent, perform the steps in this session and state that.

For the **synthetic reference case only**, run
`python scripts/orchestrate.py --field OUTPUT_DIRECTORY`. Start with the
in-session MCP feed flash. Continue locally with JPype for the coupled equipment
model. Give the user the HTML report, SVG, CSV and replay JSON. The study
requires both local runtimes. Do not substitute this fixture for a user's
specific field. Empty feasible sets require reporting the failed constraints.

## Subsea network (SURF) studies

For subsea wells, flowlines, loops, risers, injection lines or an umbilical tied
back to a host, resolve the core `surf-design-study` agent and its required
skills with `python scripts/catalog.py surf`. No MCP tool runs this study in
3.32.0. (`runProcess` takes a small `fluid`, `nodes` and `elements` network
for an isothermal single-fluid pressure and flow check. Only its `two-wells`
example was run.) Use local Python/JPype with the `surf-study` toolkit from the pinned
`devtools`, fetched as for the process report. Run `--demo` first. Tell the
user these 3.32.0 limits before starting. Injection wells are liquid water
only. The specification check refuses a gas injection or gas lift fluid,
so such a line cannot be studied. A study needs at least two concepts. One
case can take several minutes, and the demo took about 17 minutes here.
The demo, a production-only layout without templates and a satellite tie-in
with a ring and parallel lines gave drawings and a report. In the satellite
layout two sheets failed the toolkit's layout check on a label overlap
(readiness `NOT_READY`, results unaffected). Always give an `umbilical` block
with a `spare` entry: without the block the run stops at once and without
`spare` the report step stops. If a drawing or the report fails, give
tables from the solved dataset and say what is missing.
Never report a non-converged service as a result. Keep the specification and
output in approved storage. See the [SURF guide](https://github.com/equinor/neqsim-plugins/blob/main/docs/surf-studies.md) when the session has GitHub access.

## Present a solved flowsheet

Check the host's preview capabilities before promising interaction. When a
trusted local HTML preview is available, show the flowsheet and stream table
from the same solved revision together. Otherwise attach the HTML for offline
viewing and show an SVG or PNG plus the stream table and CSV. In text-only
clients give the table and artifact links. Keep tags and units identical.
Check truncation.omitted before using a report. A 22-unit test flowsheet
exceeded the 3.32.0 reply limit. The server kept `report` and omitted
`processDefinition`, `pythonScript` and `utilizationSnapshot`. For a larger
flowsheet set `"includeStreamSummary": true` in the process definition. The
reply then has `operatingReport.streams` and `operatingReport.equipment`
(pressure, temperature, flows, duties and power) and no compositions,
`report` or `processDefinition`, so keep your own copy of the definition.
Never infer missing values or publish a case to an external viewer. Label a saved snapshot with its
run time and regenerate both views after a change.

## Lab reports and constrained studies

`characterizeFluid` needs a bubble point. In 3.32.0 it fails for gases and gas condensates ("no bubble point exists"), and the fluid library's `-uncharacterized` gas files cannot go through it. Route the task first (Step 0), then use the local Pedersen route in `references/lab-to-e300.md`. Keep molar masses as measured and report which parameters were measured, assumed or tuned, with a hold-out check.

The 3.32.0 runner lists characterizeFluid, checkProductSpecs and
runOptimization. Discover them in the active server and read each schema
before calling them. Here only characterizeFluid was run, once, on an
invented composition. Treat all three as untested for a real study.

For a PVT laboratory report, plan the intake first with
`python scripts/orchestrate.py --plan "Whitson fluid characterization report"`
using the actual request. Start with `pvt-agent` for sample evidence and
contamination review. Hand the original sources, disposition, assay and
test protocols to `fluid-characterization-agent`. Use its pinned
`neqsim-pseudocomponent-split-characterization` workflow. If no method is
specified, ask for it. Hold unresolved samples for review. The 3.32.0
`pvt_study.py` toolkit runs Pedersen and the Whitson gamma model. Whitson
needs `gamma_alpha` and `gamma_eta_g_mol` from the user or the laboratory.
The toolkit has no defaults, so ask for them and never assume a shape.
Never substitute a screening split or the other method. A Whitson run on
the bundled synthetic oil completed and failed its fit limits against a
synthetic reference that the Pedersen run reproduces. This shows the route
runs, not that it is accurate. After a reviewed intake,
use `neqsim-lab-report-to-e300` for applicable E300 export checks. See
[the lab workflow](references/lab-to-e300.md). Resume any downstream process
request only with the reviewed fluid.

For optimization confirm
the bounds, product methods and utility prices first. Reject a missing
product result and report optima on bounds explicitly.

## Study handoff

Catalog queries match IDs, descriptions and recorded calculation bases.
Near matches and code-search suggestions go to stderr. A missing name can
be a literature reference. Ask for the model, paper or equation before
substituting a similarly named routine. In particular Ulleberg in an
electrolyzer context does not identify a PVT method.

For lab intake, long studies and export follow
[the study checklist](references/study-handoff.md). Agree the classification
and destination before persisting any fluid, deck, plots, logs or model.

For reservoir forecasts, network timeouts and Flow summary replay, follow
[the OPM and well-network handoff](references/reservoir-handoff.md).
Check runtime capabilities before sending a model.
