---
name: neqsim-session
description: Run NeqSim thermodynamic and process calculations in the current session and find the appropriate core or community NeqSim agent or skill. Use for phase equilibrium, PVT, fluid properties, process flowsheets and NeqSim engineering workflows.
---

# Run NeqSim in the session

Start the official Java MCP server **inside the current Claude, ChatGPT, Codex or Copilot execution environment first**, even when a hosted connector is visible. Reuse the session-local stdio server. If the requested operation needs the full API or startup is unavailable, prefer local Python/JPype or Java with the exact same case, respecting host policy. Never forward inputs automatically. Only use a hosted connector when explicitly authorized for the data and endpoint. If no route is available, return unexecuted instructions. Do not bypass policy denials, retry failed calculations as successes or disclose credentials. With Java 21 and Python 3.12 available, use the following commands from the skill directory. When the Python MCP SDK is absent, the local router uses the bundled standard-library client. Install `mcp==1.29.0` in a session virtual environment for the asynchronous SDK and multi-call studies.

```sh
python scripts/mcp_stdio.py --list
python scripts/mcp_stdio.py --describe runFlash
python scripts/local_first.py runFlash < references/methane-water.json
python scripts/mcp_stdio.py --batch runFlash < cases.json
```

For a sweep or several cases of one tool, put the argument objects in one JSON array and use `--batch`. It starts Java once, sends each case once and prints one response per line in input order. The scripts locate their own directory, so they also run where the host sets `PYTHONSAFEPATH=1`. The SDK route is used only with the tested `mcp` 1.x. With no SDK or another major version preinstalled, the router uses the bundled client. `--doctor` reports `python_mcp_sdk_supported`.

The local router returns the execution route and preserves the MCP envelope.
It can fall back automatically only for the exact public CPA exercise at 20–30 °C
before invocation. Set NEQSIM_REQUIRE_MCP=1 to prevent this. Set NEQSIM_OFFLINE=1
to prohibit runner downloads. Use the plain mcp_stdio.py --call command for
the unwrapped MCP envelope. Use absolute script paths in a read-only installation.

The helper downloads the pinned NeqSim 3.31.0 release JAR, verifies its SHA-256 and caches it. Set `NEQSIM_MCP_JAR` to use an existing trusted runner JAR. Each command starts the Java server over stdio and closes it on exit. For a study, import `open_session` from the script and reuse one `async with open_session() as session` block for all discovery and calls. Inspect the advertised input schema before selecting a tool. Check both the MCP response and the engineering status and warnings in the returned payload.

Use a tool when it covers the requested calculation **and** the required model, inputs and outputs. For a custom calculation, unsupported model setting or a result the tool does not expose, call the NeqSim Java API directly, from Python through JPype or from Java. If the server cannot start, report the cause and use the direct route when available. Respect deployment restrictions and report failed calculations explicitly.

For the direct route, install `neqsim==3.31.0` in the session environment. The Python wheel supplies the Java library. A fresh Python process starts the JVM on importing `from neqsim import jneqsim`. Use `scripts/flash.py` as an executable example. It uses the same feed and conditions as the MCP example and also checks component balances. For example, to obtain component fugacity coefficients beyond the fields returned by the pinned MCP flash tool, use the direct script’s per-phase `fugacity_coefficients`. Construct the user's actual fluid and model separately and reuse one JVM within a study or sweep. When no execution route is available, label any generated example as unexecuted.

## Use the public NeqSim workflows

Search `references/catalog.tsv` for the relevant agent or skill. It contains both core and community entries. With Python, run `python scripts/catalog.py pvt` from this skill directory to print immutable source links. The `--kind agent` and `--kind skill` filters narrow the search. Use quoted terms in any order, e.g. `python scripts/catalog.py "separator train" --kind skill`. The same ID can occur in multiple repositories. Compare their inputs and dependencies and select by pinned path. Use `--source core` or `--source community` to narrow the results. Without Python, use the relative path from the index and the corresponding repository revision in `references/sources.json` to read the file on GitHub.

Open the selected workflow and its required skills. Use local pinned checkouts, the full public packs, or GitHub access in the session. Resolve relative links and supporting package files against the original source directory. Community agents may distinguish required skills from optional context skills. For a composition/PVT task, start with `pvt-agent` and its required `neqsim-fluid-quality-check` skill. For code-bearing skills, use the package and documented entry point at the same revision.

Report the actual engine version, model, input basis, units and numerical results. Preserve model warnings and distinguish component-balance checks from validation against measured data.

## Engineering history (opt-in)

For an engineering study where the user wants persistent history, first agree on an approved project storage path and classification. Read `references/engineering-history.md`. Use `scripts/engineering_history.py --db PATH` to create a study, record candidate, actual simulation, validation, decision and gap events, search earlier studies and export a versioned manifest. Record actual engine provenance, units, failed runs and warnings. Never claim a completed event is independently validated. Do not automatically publish history, execute stored code or transfer private records across projects. If storage is ephemeral, tell the user and offer an export to approved persistent storage. For full reports and core task workflows, continue using the existing pinned upstream skills.

## Adapt the same calculation to the audience

For teaching, search for the subject and separately for `notebook` if a lab is useful. State a learning objective, invite a prediction, explain the governing balance and show one reproducible parameter change. Explain why the result changes. Keep exercises separate from worked answers.

For engineering, state the decision, input basis and assumptions. Check convergence and relevant material and energy balances, including recycles. Show residuals with units or normalization and the acceptance criteria. Mark unavailable checks explicitly. Include a sensitivity to a decision-driving input and identify what requires independent validation before design use. Provide the rerun inputs and pinned workflow links.

For the public wet-gas exercise, read `references/water-lab.md` first. Run
`python scripts/water_lab.py worked` in a writable directory using the script's
resolved path and a new output directory. Share the generated files as requested.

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
