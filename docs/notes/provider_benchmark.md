# Provider Qualification Benchmark

Calls per provider: `30` | Mode: `live`

| Provider | Model | Role | Calls | Schema Valid | Field Acc | p50 (ms) | p95 (ms) | 429/503 | Gate |
|---|---|---|---:|---:|---:|---:|---:|---:|---|
| gemini_v1_primary | `gemini-3-flash-preview` | V1 | 30 | 46.7% | 46.7% | 2469 | 3703 | 16 | FAIL (16 err) |
| nvidia_v1_vision | `nvidia/nemotron-3.5-super-vl-120b-a12b` | V1 | 30 | 96.7% | 96.7% | 4882 | 8652 | 0 | PASS |
| nvidia_t1_bolt | `nvidia/nemotron-3.5-bolt-e4b` | T1 | 30 | 100.0% | 100.0% | 807 | 1400 | 0 | PASS |
| groq_t1_qwen | `qwen/qwen3.8-27b` | T1 | 30 | 100.0% | 100.0% | 333 | 581 | 0 | PASS |
| groq_w1_writer | `openai/gpt-oss-20b` | T1 | 30 | 100.0% | 100.0% | 742 | 970 | 0 | PASS |
