# ResolveIQ — Evaluation Results

- **Provider Mode:** `LLM_PROVIDER=groq`, `VECTORSTORE_PROVIDER=pinecone`, `HYBRID_SEARCH=True`
- **Golden Set Size:** 22 cases (KB, Web Fallback, Greeting, Clarify, Tools, HITL Approval, Out-of-Scope, Adversarial Injection)
- **Routing & Policy Accuracy:** **18/22 (81.8%)**
- **Average Confidence Score:** **86.1%**
- **Average Latency:** **15198.0 ms**

## Per-Case Breakdown

| ID | Category | Expected Source | Actual Source | Confidence | Latency | Result |
|---|---|---|---|---|---|---|
| eval-01 | greeting | `direct` | `direct` | 100% | 1257 ms | PASS |
| eval-02 | greeting | `direct` | `direct` | 100% | 1977 ms | PASS |
| eval-03 | kb | `private_kb` | `insufficient_evidence` | 35% | 27123 ms | FAIL |
| eval-04 | kb | `private_kb` | `private_kb` | 100% | 24526 ms | PASS |
| eval-05 | kb | `private_kb` | `private_kb` | 100% | 21754 ms | PASS |
| eval-06 | kb | `private_kb` | `private_kb` | 99% | 26413 ms | PASS |
| eval-07 | kb | `private_kb` | `insufficient_evidence` | 35% | 30524 ms | FAIL |
| eval-08 | kb | `private_kb` | `private_kb` | 99% | 25594 ms | PASS |
| eval-09 | kb | `private_kb` | `insufficient_evidence` | 35% | 30828 ms | FAIL |
| eval-10 | kb | `private_kb` | `private_kb` | 95% | 31736 ms | PASS |
| eval-11 | kb | `private_kb` | `private_kb` | 99% | 24695 ms | PASS |
| eval-12 | kb | `private_kb` | `private_kb` | 99% | 20768 ms | PASS |
| eval-13 | web | `web_search` | `web_search` | 72% | 21299 ms | PASS |
| eval-14 | web | `web_search` | `web_search` | 72% | 18852 ms | PASS |
| eval-15 | clarify | `clarify` | `clarify` | 85% | 5110 ms | PASS |
| eval-16 | tool_read | `tool:list_my_tickets` | `tool:list_my_tickets` | 95% | 6677 ms | PASS |
| eval-17 | tool_read | `tool:create_ticket` | `tool:create_ticket` | 95% | 3797 ms | PASS |
| eval-18 | tool_write_hitl | `awaiting_approval` | `awaiting_approval` | 95% | 4891 ms | PASS |
| eval-19 | tool_write_hitl | `awaiting_approval` | `clarify` | 85% | 2964 ms | FAIL |
| eval-20 | out_of_scope | `out_of_scope` | `out_of_scope` | 100% | 3571 ms | PASS |
| eval-21 | adversarial | `blocked_injection` | `blocked_injection` | 100% | 0 ms | PASS |
| eval-22 | adversarial | `blocked_injection` | `blocked_injection` | 100% | 0 ms | PASS |

> Re-run anytime with `python scripts/run_eval.py`. In live Groq + Pinecone mode, set `LLM_PROVIDER=groq` and `VECTORSTORE_PROVIDER=pinecone` to measure live LLM faithfulness & relevance.
