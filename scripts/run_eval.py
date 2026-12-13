"""Evaluation harness for ResolveIQ.

Runs `tests/eval/golden_set.jsonl` and writes real metrics to `docs/EVAL_RESULTS.md`.
Usage:
    python scripts/run_eval.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app.core.config import get_settings
from app.db.database import init_db, seed_default_users
from app.rag.vectorstore import rebuild_local_index_from_sample_kb
from app.rag.workflow import ask


def main() -> None:
    init_db()
    seed_default_users()
    rebuild_local_index_from_sample_kb()

    eval_path = ROOT / "tests" / "eval" / "golden_set.jsonl"
    cases = [json.loads(line) for line in eval_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    user = {"username": "alex.employee", "role": "employee", "full_name": "Alex Rivera"}

    passed = 0
    rows = []
    latencies = []
    confs = []

    for idx, c in enumerate(cases, start=1):
        print(f"[{idx:02d}/{len(cases)}] {c['id']} ({c['category']})...", flush=True)
        res = ask(c["question"], user=user)
        actual = res["source_used"]
        ok = actual == c["expected_source"]
        if ok:
            passed += 1
        print(f"    -> {'PASS' if ok else 'FAIL'} (expected={c['expected_source']}, actual={actual}, {res['latency_ms']} ms)", flush=True)
        latencies.append(res["latency_ms"])
        confs.append(res["confidence"])
        rows.append(
            f"| {c['id']} | {c['category']} | `{c['expected_source']}` | `{actual}` | "
            f"{res['confidence']:.0%} | {res['latency_ms']} ms | {'PASS' if ok else 'FAIL'} |"
        )

    total = len(cases)
    acc = (passed / total) * 100 if total else 0.0
    avg_lat = sum(latencies) / len(latencies) if latencies else 0.0
    avg_conf = (sum(confs) / len(confs)) * 100 if confs else 0.0
    cfg = get_settings()

    report = f"""# ResolveIQ — Evaluation Results

- **Provider Mode:** `LLM_PROVIDER={cfg.llm_provider}`, `VECTORSTORE_PROVIDER={cfg.vectorstore_provider}`, `HYBRID_SEARCH={cfg.enable_hybrid_search}`
- **Golden Set Size:** {total} cases (KB, Web Fallback, Greeting, Clarify, Tools, HITL Approval, Out-of-Scope, Adversarial Injection)
- **Routing & Policy Accuracy:** **{passed}/{total} ({acc:.1f}%)**
- **Average Confidence Score:** **{avg_conf:.1f}%**
- **Average Latency:** **{avg_lat:.1f} ms**

## Per-Case Breakdown

| ID | Category | Expected Source | Actual Source | Confidence | Latency | Result |
|---|---|---|---|---|---|---|
{chr(10).join(rows)}

> Re-run anytime with `python scripts/run_eval.py`. In live Groq + Pinecone mode, set `LLM_PROVIDER=groq` and `VECTORSTORE_PROVIDER=pinecone` to measure live LLM faithfulness & relevance.
"""
    out_path = ROOT / "docs" / "EVAL_RESULTS.md"
    out_path.write_text(report, encoding="utf-8")
    print(f"Evaluation complete: {passed}/{total} passed ({acc:.1f}%). Wrote {out_path}")


if __name__ == "__main__":
    main()
