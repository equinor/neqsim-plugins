# NeqSim plugins

Run open-source NeqSim thermodynamics and process simulations in the conversation. The plugin first starts the official Java MCP server inside the current session for supported calculations and the full NeqSim API through Python or Java for other calculations. The session plugin also locates workflows from NeqSim core, NeqSim Community Agents and NeqSim Community Skills. Each source link identifies the exact revision used in the build.

The current distribution targets [NeqSim 3.31.0](https://github.com/equinor/neqsim/releases/tag/v3.31.0) and includes the refreshed public community agent and skill catalog. The session and full-pack plugin versions are advanced together so clients can detect upgrades.

See the [local execution guide](docs/local-session.md) for Claude and ChatGPT, workflow planning, the two-well field simulation, report generation and the separate opt-in HTTP test.

## Use the session plugin

| Client | Installation from this repository |
| --- | --- |
| Codex | Run `codex plugin marketplace add equinor/neqsim-plugins`, then `codex plugin add neqsim@neqsim-plugins`. |
| Claude Code | Run `/plugin marketplace add equinor/neqsim-plugins`, then `/plugin install neqsim@neqsim-plugins`. |
| GitHub Copilot CLI | Run `copilot plugin marketplace add equinor/neqsim-plugins`, then `copilot plugin install neqsim@neqsim-plugins`. The repository can also be added as a plugin marketplace in VS Code. |
| ChatGPT | Open **Plugins → Add**, choose the built `neqsim.zip`, then select **Add plugin**. The package appears as **NeqSim** with the subtitle *Process simulation and PVT*. |

Try “Use NeqSim to flash a feed of 90 mol% methane and 10 mol% water at 20 °C and 40 bara using SRK-CPA. Report both phase compositions and check the component balances.” An executor with compatible Python and Java can run it in the conversation. Browser access to an executor, a JVM and package downloads depends on the environment. The session plugin has no external calculation endpoint. The dependency-free stdio client requires only Python 3.10+, Java 21+ and the verified runner JAR. See [hosted MCP deployment](docs/hosted-mcp.md).

To reproduce from this checkout with Java 21 and Python 3.12, use a virtual environment:

```sh
python -m venv .venv
. .venv/bin/activate
python -m pip install mcp==1.29.0 neqsim==3.31.0
python plugins/neqsim/skills/neqsim/scripts/mcp_stdio.py --list
python plugins/neqsim/skills/neqsim/scripts/mcp_stdio.py --call runFlash < plugins/neqsim/skills/neqsim/references/methane-water.json
python plugins/neqsim/skills/neqsim/scripts/flash.py
python plugins/neqsim/skills/neqsim/scripts/catalog.py pvt --kind agent
```

On Windows PowerShell activate the environment with `.\.venv\Scripts\Activate.ps1`. For MCP on PowerShell, pipe the input using `Get-Content -Raw PATH_TO_JSON | python PATH_TO_MCP_SCRIPT --call runFlash`. The first MCP run downloads the official 3.31.0 Java runner and verifies its SHA-256. Subsequent starts use the cached JAR. Set `NEQSIM_MCP_JAR` for an existing trusted runner, `NEQSIM_MCP_CACHE` for a different cache directory or `JAVA_TOOL_OPTIONS` for a larger study. Once the JAR, wheel and JVM are available, the calculation runs offline. The Python binding calls the Java engine in the same process. For another fluid or flowsheet, use the appropriate upstream agent and the full NeqSim API.

The session ZIP includes the NeqSim wordmark for the listing and the circular emblem for the chat composer. Both are square crops of the [original NeqSim artwork](https://github.com/equinor/neqsimhome/blob/1c1c406d68362c267aa4064dbbf2ea0aa80db5e8/figures/neqsimlogocircleflat.PNG). Edit the listing text and image paths in `plugins/neqsim/plugin.json`. The build copies those fields into the compatibility manifest used by older ZIP importers.

## Find a workflow

From the session skill directory, try `python scripts/catalog.py notebook --kind agent` for a teaching example or `python scripts/catalog.py "separator train" --kind skill` for an engineering study. Each space-separated term must occur in the ID, in any order. Use `--source core` or `--source community` to distinguish workflows sharing an ID. Search returns source links without executing code.

Contributors can use the [cross-platform development prompt](docs/development-prompt.md) to plan, implement and qualify one improvement at a time.

## Build the distribution

Run from this repository. Choose a new workspace directory for the three pinned public source checkouts, or supply existing clean checkouts at those exact commits.

```sh
python -m pip install PyYAML==6.0.3
python tools/build.py --fetch --workspace ../neqsim-public-sources
```

| Output | Contents |
| --- | --- |
| `dist/neqsim.zip` | Portable session skill, session-local Java MCP launcher, direct Python flash example and searchable pinned index of every public core/community agent and skill. Reading an indexed workflow requires GitHub access, a source checkout or the full packs. |
| `dist/neqsim-public-packs.zip` | The actual public skills, code and agent definitions assembled by NeqSim's existing builder, native agent files for Claude Code and Copilot, and the version-pinned local MCP launcher. Extract to a directory and add that directory as a local marketplace. Install both `neqsim` and `neqsim-community` for the complete set. |

The full packs use the upstream Copilot installer hooks. In other clients install any Python package required by a community skill into the session environment as documented by that skill. The local MCP launcher downloads the matching MCP runner when needed and supports an existing JAR through `NEQSIM_MCP_JAR`.

CI builds both archives, installs the community composition checker, runs the MCP and direct flashes from the extracted session ZIP, checks phase and component balances and compares the output with a direct Java call. Download the archives from the workflow run's `neqsim-public-plugins` artifact. To reproduce its final check:

```sh
python -m pip install ../neqsim-public-sources/neqsim-community-skills/skills/pvt/neqsim-fluid-quality-check
python tests/check_session.py
```

Update the revisions in `plugins/neqsim/skills/neqsim/references/sources.json` and regenerate the tracked index with `python tools/build.py --workspace PATH --refresh-index` when releasing a new catalog. Keep the tested wheel version and the local MCP runner version aligned. The private enterprise marketplace has its own release process.
Also update the matching public revisions in `examples/enterprise/extension.json` and run both enterprise tests. The sample deliberately rejects stale pins.

## Directory status

This repository prepares installable packages. Public ChatGPT and Claude directory approval and publication are separate publisher steps. The local session package targets environments that already provide code execution. A hosted MCP deployment is an option for clients without a suitable executor.

[OpenAI plugin submission](https://developers.openai.com/plugins/deploy/submission) · [Claude directory](https://claude.com/docs/build/overview) · [GitHub Copilot marketplaces](https://docs.github.com/en/copilot/how-tos/copilot-on-github/customize-copilot/create-and-share-plugin-marketplaces)

## Engineering history (experimental)

The session plugin includes an opt-in, local SQLite engineering history adapter. See the [engineering history guide](plugins/neqsim/skills/neqsim/references/engineering-history.md) for project-scoped study records, failed simulations, provenance, search, export and the engineering harness roadmap. It does not automatically collect or publish project information.

## Community workflow availability

The public build uses merged revisions in `sources.json`. Run
`python scripts/catalog.py illustration --details` from the session skill
directory to inspect missing required or optional skills. The default search
and native packs omit community agents with missing required skills. The full
archive lists omissions in `unavailable-agents.json`. Optional context gaps
do not disable unrelated calculations. After a dependency merges, refresh
the skills pin and rebuild with `--refresh-index` to restore affected agents.

## Enterprise extensions

Companies can build private plugins, agents and skills around pinned public releases. Keep company catalogs, data adapters and standards in separately governed packages. The public builder accepts only the three public source repositories. See the [proposed extension model and qualification exercise](docs/development-prompt.md#design-for-companies-building-their-own-plugins). Run `python tests/test_public_sources.py` to check the public source boundary.

## Qualification and teaching

Follow [the engineering roadmap](https://github.com/equinor/neqsim/issues/5823)
and [client checks](docs/client-checks.md). In the extracted session skill,
run `python scripts/catalog.py "characterization composition" --kind agent --details`
to search descriptions and inspect declared dependencies as JSON lines.
Try the [wet-gas lab](plugins/neqsim/skills/neqsim/references/water-lab.md)
with `python scripts/water_lab.py worked`. Use a new output directory.

After building both packages and installing the CI dependencies, run
`python tests/check_session.py`. It also runs the three-temperature replay,
failure tests and [synthetic enterprise example](examples/enterprise/README.md).
The build checks out the pinned sources in a temporary directory to keep
neighboring private repositories and uncommitted source edits out of the upstream builder.
Development checkouts of the plugin itself must contain only public files.

[Run the engineering benchmarks](benchmarks/README.md) for a phase envelope,
hydrate margin, steady and transient pipelines, three-stage separation with
recompression, constrained pressure screening and a CO₂ compression study.
