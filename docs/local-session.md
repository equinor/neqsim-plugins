# Run inside the current session

Use the Claude or ChatGPT executor first. Local means inside the execution
environment provided by the host. For a cloud session, that environment can
be a cloud sandbox. It does not imply execution on the user's laptop.
Do not enter confidential data unless that environment is approved.

The public package contains no calculation endpoint. Install Python 3.12,
Java 21, mcp==1.29.0 and neqsim==3.31.0 in the executor. In the installed
skill directory, run the following commands using a writable output path.

```sh
python scripts/local_first.py runFlash < references/methane-water.json
python scripts/orchestrate.py --plan "reservoir to export process optimization report"
python scripts/orchestrate.py --field field-study --power-kw 1800 --return-kg-h 2500
```

The first command attempts session-local Java MCP over stdio. The launcher
downloads a checksum-verified runner once. For offline sessions, pre-stage
the dependencies, cache the runner and set NEQSIM_OFFLINE=1. An explicit
NEQSIM_MCP_JAR is an operator-trusted override. The automatic direct fallback
is limited to the explicit public wet-gas fixture and startup failures.
Set NEQSIM_REQUIRE_MCP=1 to stop instead. No business case is forwarded.
The SDK route requires mcp 1.x. Without it, or with another major version
preinstalled by the host, the bundled standard-library client is used.
The scripts add their own directory to the import path, so hosts that set
PYTHONSAFEPATH=1 need no PYTHONPATH. For several cases of one tool, run
`python scripts/mcp_stdio.py --batch runFlash < cases.json` with a JSON array
of argument objects. One Java process serves the whole array.
When the model or output is unsupported, construct the exact case locally
through the full API. Respect denials and engineering error responses.

## Study handoff

The planner selects roles from a supported vocabulary, resolves pinned
requirements, orders prerequisite skills and rejects ambiguous dependencies.
The reference workflow runs deterministic calculations in one session.
It does not start multiple LLMs. An authorized host may assign specialists
using the plan. Check each role's required inputs and predecessor outputs
before accepting its handoff. Never claim completion from the plan alone.

The reference case runs an SRK feed check over stdio and uses the Java API
for WellFlow, Beggs–Brill hydraulics, separation, recycle and export.
It assumes a synthetic dry gas-condensate fluid, fixed flowing bottomhole
pressure, isothermal segments, 75% recompression and 78% export compressor
isentropic efficiencies. The two prescribed pressure snapshots do not form
a history-matched reservoir simulation. MP choices are 8, 12 and 16 bara.
Reject absolute mass errors above 0.001 kg/h, per-component discrepancies
above 1e-6 mol/s or host energy residuals above 0.001 kW. Report infeasibility
rather than selecting a rejected point. The numerical limits test internal
consistency only.

Open report.html for a printable report or use a local HTML-to-PDF renderer.
The vector schematic, stream CSV and case JSON share the same study results.
The schematic omits instrumentation and mechanical specifications.

## Optional HTTP qualification

From the source checkout run `python tools/check_http.py`. It starts the
pinned server on IPv4 loopback, exercises Streamable HTTP with the public
CPA fixture and stops the child. This tests transport without deploying a
service.

Only after the operator has approved the endpoint and the data, supply
NEQSIM_HOSTED_URL and a short-lived NEQSIM_HOSTED_TOKEN through the host
secret manager. Use `python tools/check_http.py --approved-hosted-test`
for the public fixture only. It requires HTTPS, checks for anonymous
access denial and disables redirects. This tool is separate from the
session package. Never embed a credential in a prompt or the repository.
The organization supplies TLS, token validation, tenant authorization,
data policies and resource limits. A successful probe cannot qualify
these controls by itself.
