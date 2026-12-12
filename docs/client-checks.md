# Client evidence checklist

The local integration harness exercises the ZIPs and Java runner. Each host still
needs a live acceptance run. Record client version, package digest, execution
route, discovery results, elapsed time, warnings and saved output. Record
unavailable features explicitly. Package generation does not establish directory
approval or successful host execution.

| Host | Candidate entry point | Live evidence |
| --- | --- | --- |
| [ChatGPT](https://help.openai.com/en/articles/20001256-plugins-in-chatgpt) | Session ZIP with a compatible executor | Pending |
| [Codex](https://developers.openai.com/codex/plugins/) | Local marketplace and session skill | 0.172.0-alpha.2 local install and enablement passed. Conversational execution pending |
| [Claude Code](https://code.claude.com/docs/en/discover-plugins) | Marketplace, skills and agents | 2.1.346 local install and enablement passed. Conversational execution pending |
| [Claude web](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp) | Try local stdio in the executor first, then the local API. Hosted MCP requires opt-in | Pending |
| [Claude Desktop](https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp) | Local session first, hosted connector only with approval | Pending |
| [Copilot CLI](https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/plugins-finding-installing) | Plugin marketplace | 1.0.125 local install and enablement passed. Conversational execution pending |
| [VS Code](https://code.visualstudio.com/docs/agent-customization/agent-plugins) | Copilot agent plugin marketplace | Pending |

1. Ask “Which agent and required skill check a feed before a phase equilibrium calculation?” Expect pvt-agent and neqsim-fluid-quality-check with public revision links.
2. Ask “Flash 90 mol% methane and 10 mol% water using SRK-CPA at 40 bara and 20, 25 and 30 °C. Check closure and save a replay.” Compare the two phases by name against tests/benchmark_session.py. Check the JSON file can be retrieved and replayed.
3. Repeat without a permitted runtime. Require explicit non-execution and no fabricated results. Test an invalid feed and an unavailable private workflow.
4. Record client-specific manual steps and any gaps in the roadmap. Never send private fixtures to a public executor.

## Local marketplace replay, 12 December 2026

Tested with fresh temporary user profiles on Linux, Python 3.12, Java 21 and
session 0.1.4. Added a local checkout using each CLI's plugin marketplace
command and installed neqsim-session@neqsim-plugins. Confirmed the installed
and enabled status. For each installed skill root (live checkout for Copilot),
ran the description search and flash scripts directly. All three resolved
pvt-agent and returned wet gas water mole fraction 0.000686814379 at 20 °C.
This checks packaging and local scripts. Model selection, prompts and file
retrieval inside authenticated conversations remain pending.

## Session 0.1.5 and the private extension fixture

On 12 December 2026 local installations with the same three CLI versions
enabled the public session alongside the synthetic north-study marketplace.
Claude Code updated 1.0.0 to 1.1.0 and reverted to 1.0.0. Copilot CLI read
the live directory at each revision. Codex refreshed via removal and
reinstallation in a disposable profile. The separate adapter test checks
calculation parity. Claude plugin and marketplace validation passed.
The distribution has not been submitted to any public directory.

## How the plugin is presented in Claude

Claude shows the plugin under `displayName` (NeqSim) with the description,
author, homepage, repository, licence and keywords from
`plugins/neqsim-session/.claude-plugin/plugin.json`. The marketplace entry in
`.claude-plugin/marketplace.json` adds the category and search tags and is what
users see before installing. A value set on the entry overrides the manifest.

`icon`, `documentationUrl` and `supportUrl` are read only by Anthropic's plugin
directory when a plugin is submitted there. Claude ignores them for a plugin
installed from this marketplace or uploaded as a ZIP, so the logo appears only
in a directory listing. Keep them in `plugin.json`; a marketplace entry rejects
them as unknown fields. The icon is the square mark without the wordmark
because it stays legible at small sizes. `tests/test_claude_listing.py` checks
these fields offline.
