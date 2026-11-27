# Evaluate a Business Agent

EvalScope can run externally generated evaluation sets against a business Agent
that exposes an HTTP chat API. Generation and execution are deliberately
separate:

- a coding-agent skill ([evalscope-evalgen](https://github.com/frostloom/evalgen-skill)) reads the project and its
  knowledge base, produces `eval_set.v1.jsonl`, and imports it;
- EvalScope imports, previews, executes, judges and reports the set.

EvalScope never reads the project source tree.

## 1. Start the service

The service only accepts JSONL files below a directory declared with
`--eval-set-root`:

```bash
evalscope service --host 127.0.0.1 --port 9010 --outputs ./outputs \
  --enable-project-eval --eval-set-root /path/to/eval-sets \
  --state-root /path/to/runtime-state
```

`--eval-set-root` is the allowlist for imported JSONL files; `--state-root` is
the allowlist for the runtime state directory used by end-state checks. Both
flags are repeatable.

The **Eval Sets** page appears in the navigation when the feature is enabled.

## 2. Install the generation skill

Copy the skill directory into your coding agent's skill-discovery path. For
Claude Code:

```bash
git clone https://github.com/frostloom/evalgen-skill.git ~/.claude/skills/evalscope-evalgen
```

Other coding agents use their own skill path. The skill only needs Python 3.11+
and its bundled standard-library scripts.

## 3. Generate and import

Ask the coding agent to generate a business-agent eval set. The skill:

1. scans selected source and knowledge-base files (read-only);
2. discovers and probes the business Agent; it stops and asks you to start the
   service when the Agent is offline;
3. asks for the task count and difficulty ratio;
4. writes a new run directory under the eval-set root, validates the file and
   dry-runs one task per interaction shape;
5. imports the file through `POST /api/v1/project-eval/import`.

Each generation creates a new set; earlier sets are never overwritten. If you
explicitly choose offline generation, the set is imported without a dry-run and
is marked unverified.

## 4. Preview and run

On **Eval Sets**, select a set to preview its questions, reference answers,
rubric criteria and checks. Enter the business Agent URL and judge settings,
then use **Test connection**:

- `online` — the service is reachable and **Run** is enabled;
- `offline` — start the Agent and test again;
- `imported` — not probed yet; the first run probes the Agent and refuses with
  HTTP 409 when it is offline.

A dry-run-passed set shows a **Verified** badge. The badge is informational; the
run gate is the connection probe.

The page prefills the business Agent URL and the runtime state directory from
the import (`--agent-url` and `--state-dir`). The state directory is where the
business state lives (for example the directory containing `agent.db`), not the
source project. Judge URL, model and key are runtime credentials and are not
stored.

After a run, the report's detail view shows the model reply, reference answer,
rubric evidence and end-state check evidence. Each end-state check can be
expanded to show the SQL query and returned rows, or the HTTP/JSON value it
observed. Check results are captured immediately after the Agent call and saved
with the prediction; a cached `rerun_review` uses the saved evidence instead of
re-reading live state. Checks are read-only assertions; EvalScope does not build
a generic before/after database diff. The task output directory also contains
`run.json` with the eval-set digest, trace modes, check types, Agent/state paths
and judge model ids.

## 5. Contract and limitations

The JSONL contract, check types and Agent envelope are documented in the skill
references:

- [`references/jsonl-contract.md`](https://github.com/frostloom/evalgen-skill/blob/main/references/jsonl-contract.md)
- [`references/checks.md`](https://github.com/frostloom/evalgen-skill/blob/main/references/checks.md)
- [`references/agent-api.md`](https://github.com/frostloom/evalgen-skill/blob/main/references/agent-api.md)

Key limitations:

- checks are read-only and run against files, SQLite, JSON and loopback HTTP;
- `http` checks allow only GET/HEAD; `http_json` is GET-only;
- the `project_root` passed at run time must be under a `--state-root`
  directory configured on the service;
- `reset_url` and check URLs must use `http://127.0.0.1` or
  `http://localhost`;
- the standard Agent envelope is `POST /v1/eval/chat` with `reply` and optional
  `steps` / `tool_calls` / `trace`; if the business Agent exposes another API,
  use a separate thin adapter — do not modify the business code or EvalScope
  core;
- L0 and L2 inline trace are supported; `trace.mode=fetch` (L1) is not
  implemented in this version and is rejected;
- `run` is a blocking request; the dashboard does not yet provide a file picker,
  task editing or run polling;
- process criteria are `not_evaluable` when the Agent returns no trace, and a
  `must_pass` process criterion marks the run `needs_review` without failing it.

Generation, task/Rubric/check editing and versioning stay outside EvalScope.
The local coding-agent model sees the scanned source/KB excerpts; the Judge
sees the reference answer, expected/forbidden facts, rubric criteria and check
evidence, not the raw source.

## Example

[`examples/minimal`](https://github.com/frostloom/evalgen-skill/tree/main/examples/minimal)
contains a one-task example of the JSONL contract.
