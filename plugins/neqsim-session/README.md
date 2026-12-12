# NeqSim

Run thermodynamic flashes and process studies in a Claude, ChatGPT, Codex or Copilot session with permission to start local processes. Search the pinned public catalog for engineering and teaching workflows.

## Install in Claude

```
/plugin install neqsim-session --marketplace equinor/neqsim-plugins
```

The plugin is listed as **NeqSim** in the Engineering category.

## First calculation

Use Java 21 and Python 3.12. From the installed plugin directory, run the public methane and water example.

```sh
cd skills/neqsim-session
python scripts/local_first.py runFlash --require-mcp < references/methane-water.json
```

The first run downloads and verifies the NeqSim 3.31.0 runner. The bundled client works without the Python MCP SDK and is also used when the host has a different major SDK version preinstalled. Use `python scripts/mcp_stdio.py --batch TOOL` with a JSON array of cases to run a sweep in one Java process. Run `python scripts/mcp_stdio.py --doctor` to inspect Java discovery and runner availability. For offline use, cache the verified runner first and set `NEQSIM_OFFLINE=1`. For multi-call SDK sessions and direct Java calculations through Python, install `mcp==1.29.0` and `neqsim==3.31.0` in a virtual environment.

## Engineering use

The session may run in a cloud sandbox. Use only data approved for that environment. The plugin does not automatically forward cases to a hosted server. Save optional engineering history outside the plugin folder. Check convergence, balances, assumptions and model applicability before using results for design. See [the workflow instructions](skills/neqsim-session/SKILL.md) for study examples and limitations.
