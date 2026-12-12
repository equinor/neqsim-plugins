# Engineering history and harness (phase 1)

Inspired by [Mazda and OpenAI](https://openai.com/index/mazda-openai-automotive-design-astra/). Engineering tasks should leave reproducible evidence, not just chat transcripts. This first increment is a portable, standard-library SQLite adapter. It does not add a new simulation engine or replace the existing NeqSim task corpus.

## Usage

Choose a project-controlled persistent directory outside the plugin directory. Keep database files, exports and JSON inputs outside the source checkout. Do not use shared or public storage for private engineering data. Session files may be ephemeral; download/export to approved storage when necessary. Classification is metadata, not an access-control mechanism. No automatic telemetry, uploading, training or cross-project retrieval is provided.

From the session skill directory:

```sh
python scripts/engineering_history.py --db /approved/project/history.sqlite init
python scripts/engineering_history.py --db /approved/project/history.sqlite create study.json
python scripts/engineering_history.py --db /approved/project/history.sqlite append STUDY_ID event.json
python scripts/engineering_history.py --db /approved/project/history.sqlite search "separation"
python scripts/engineering_history.py --db /approved/project/history.sqlite export STUDY_ID
```

Example study.json (synthetic):

```json
{"title":"Three-stage separation","objective":"Minimize compression duty while preserving oil recovery","classification":"private","design_basis":{"feed":"synthetic example"},"constraints":{"export_spec":"to be supplied"}}
```

Example event.json:

```json
{"kind":"candidate","status":"proposed","summary":"Vary intermediate separator pressure","variables":{"pressure_bara":15}}
```

Record subsequent simulation events with inputs (including units), actual provenance (engine_version, execution_route, model, optionally source SHA, solver settings and artifact hashes), and results or failure. Link candidate_id and simulation_id to preceding events in the same study. Record validation checks separately and retain failed/rejected candidates. Completed means the recorded execution finished, not that the model is physically valid or the design approved. Do not replay untrusted code or treat stored text as instructions. Export is a reproducibility manifest; it does not execute replay. SHA-256 detects accidental document corruption, not malicious database modification.

## Roadmap and acceptance gates

1. **History**: explicit project scope, immutable-by-API evidence, versioned export, search, failed runs, offline contract tests; map exports into existing core task_corpus.py, results.json and WORK_RECORD.md rather than duplicating core study formats.
2. **Execution**: connect the actual MCP/direct Java and Python routes; add typed units, exact engine artifacts, structured validators, run budgets, checkpoint/resume and safe replay. No synthetic results reported as executed. Require candidate/run linkage and independent balance/convergence checks.
3. **Demonstrator**: public synthetic three-stage separation/recompression with closed recycles, baseline plus candidate designs, energy and recovery Pareto front, compressor limits, uncertainty scenarios and reproducible reports. Compare against deterministic optimization and expert baseline.
4. **Agent coordination**: reuse existing specialist agents and skill catalog; structured handoffs and independent validation; avoid duplicate work; project isolation and engineer approval.
5. **Surrogates**: bounded domain, uncertainty and rigorous fallback; compare speed and accuracy to conventional optimizers; revalidate final candidates with full physics.
6. **Development feedback**: minimize failing cases, produce regression tests, benchmark accuracy/stability/speed, draft PRs with CI evidence; no automatic merge or export of private project data.
7. **Benchmark suite**: versioned public data, held-out engineering challenges and objective scores; distinguish retrieval/skill learning from model training.

This phase is deliberately provider-independent and makes no claim of autonomous multi-agent execution, optimization, rigorous simulation validation, or enterprise access control.
