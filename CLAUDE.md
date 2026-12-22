# Gephi AI — Instructions for AI Coding Agents

This repository ships an MCP server (`gephi-ai` on PyPI) that controls a
running Gephi Desktop through a local HTTP API provided by the Gephi AI plugin
(`gephi-ai-<version>.nbm`), plus a portable skill that teaches network-analysis
practice. The server exposes 126 tools whose names start with `gephi_`
(Claude Code shows them as `mcp__gephi-ai__gephi_*` when the server is
registered by hand, and as `mcp__plugin_gephi-network-analysis_gephi-ai__gephi_*`
when they come from the plugin).

When a user asks to build, analyze, lay out, style, or export a network, follow
this chain:

1. **MCP tools present** (tool names start with `gephi_`): use them. Call
   `gephi_health_check` first. It confirms that Gephi Desktop is running with
   the plugin installed, reports the plugin and server versions, and says
   whether an update is available. If it fails, tell the user to start Gephi
   (with the plugin installed from the Releases page) and stop; nothing else
   works without it.

2. **Your agent supports MCP but the server is not registered**: the user can
   add it with one command. The launcher is the same everywhere; only the
   registration syntax differs.

   ```bash
   claude mcp add gephi-ai -- uvx gephi-ai
   codex mcp add gephi-ai -- uvx gephi-ai
   gemini mcp add -s user gephi-ai uvx gephi-ai
   ```

   `uvx` fetches the current `gephi-ai` release from PyPI on first run and
   caches it. Any other MCP client: point it at `uvx gephi-ai` over stdio.

3. **No MCP at all**: there is no fallback. The server talks to Gephi Desktop
   on `127.0.0.1:8080`, so it has to run on the machine where Gephi runs.
   Say so, and point the user at the README's Install section.

## The skill

`plugins/claude-code/skills/gephi/` is a self-contained skill folder (`SKILL.md` plus
`references/`): tool reference, layout guide, statistics guide, filtering,
claim verification, text networks, and how to read a network map. It is
written for any agent that reads the portable skill format. Install it by
copying the folder into your agent's skills directory (`~/.codex/skills/`,
`~/.cursor/skills/`, `~/.copilot/skills/`, or `.agents/skills/` in a project);
Claude Code users get it through the plugin, together with slash commands and
subagents that only Claude Code can run.

## Working principles, in brief

- Read before you restyle. Profile the graph (`gephi_profile_graph`) and ask
  what the nodes and ties are before choosing metrics or a layout.
- Compute before you claim. `modularity_class`, `Degree`, and centrality
  columns do not exist until their statistic has run.
- Never describe a heavy-tailed degree distribution as "scale-free" or a
  "power law"; describe hub dominance as a property of this network.
- A verified claim comes with receipts: `gephi_claim_record` re-reads the cited
  nodes and values from the live graph and returns the record.
- Every final export ships with its caption: data, layout and key settings,
  what size and color encode, and what the map does and does not license.
- Tools that clear, bulk-remove, merge, extract, or prune the graph (for example
  `gephi_clear_graph`, `gephi_bulk_remove_nodes`, `gephi_merge_nodes`,
  `gephi_remove_isolates`, `gephi_filter_by_degree`) take an undo snapshot;
  `gephi_undo` restores it. These do not: `gephi_remove_node`,
  `gephi_remove_edge`, and `gephi_apply_filter` or `gephi_apply_filters` with
  `action="column"`, which writes a column. Call `gephi_snapshot` first if you
  may need to undo one of them. Say what a filter will remove before running it.

Full guidance lives in `SKILL.md` and its references; prefer them over
improvising.

## Claude Code specifically

Install the plugin rather than registering the bare server; it bundles the
server, the skill, the slash commands (`/import-and-explore`, `/explore`,
`/analyze-network`, `/community-detection`, `/centrality`, `/counterfactual`,
`/verify-claim`, `/text-network`, `/teach`, `/visualize`, `/export-map`), and
the subagents (`network-analyst`, `claim-verifier`, `layout-iterator`,
`text-network-builder`):

```bash
claude plugin marketplace add MattArtzAnthro/gephi-ai
claude plugin install gephi-network-analysis@gephi-ai
```

Repository layout: `gephi-ai-plugin/` (Java, the Gephi side), `mcp-server/`
(Python, the MCP side; tests in `mcp-server/tests/`), `plugins/claude-code/` (skill,
commands, agents). `RELEASING.md` is the release procedure and
`scripts/check-drift.sh` reports which channel is behind.

Before a pull request, run what CI runs:
- `mvn -Dmaven.antrun.skip=true verify` in `gephi-ai-plugin/`, on Java 17 or 21, which runs Gephi
  core's checkstyle, the tests and the JaCoCo coverage floor, builds the `.nbm` and runs SpotBugs
  (without the `-D` flag it also copies the plugin into your own Gephi);
- `ruff check .`, `mypy ./*.py gephi_mcp_viewer`, `bandit -q -c pyproject.toml -r .` and
  `python -m pytest -q --cov` (coverage floor in `pyproject.toml`) in `mcp-server/`;
- `shellcheck install.sh scripts/*.sh plugins/claude-code/scripts/*.sh` and
  `bash plugins/claude-code/scripts/test-check-gephi.sh`.

The one-command installers (`install.sh` for macOS and Linux, `install.ps1` for
Windows) have their own workflow, `.github/workflows/installers.yml`, which runs
them end to end against a real Gephi on all three platforms. To try a change
locally without touching your own setup, point `HOME` at an empty folder:
`HOME=/tmp/sandbox bash install.sh --yes --clients claude,codex,gemini,desktop`. The
Desktop step only edits the settings file under `HOME`. Close a running Gephi first, or
add `--skip-gephi-plugin`: the installer closes the Gephi it finds whatever `HOME` says.

A `fix` commit carries a test that fails without it. Plugin changes also get the live smoke test in a separate Gephi; its docstring gives the command. Every server release also gets `mcp-server/tests/live_workflow_test.py` against that Gephi: the unit suite replaces the HTTP client, so properties that hold across calls are checked only there.
