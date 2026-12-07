# Never Twice

**Support agents that never solve the same problem twice.** A multi-agent support desk where every
verified fix becomes shared memory in [Meko](https://mekodata.ai) (YugabyteDB's context engine), so
when one agent cracks a problem on Monday, every agent already knows the answer on Tuesday.

Built for **ContextCon: Remember Everything** — Challenge 02, *Agentic support: Never Solve It Twice*.

**Demo video (2:52):** https://youtu.be/A-Er3MdIfoU (also in [`docs/never-twice-demo.mp4`](docs/never-twice-demo.mp4))

## Results (Meko Cloud, free tier, 37 synthetic tickets)

| | Baseline (no shared memory) | Meko shared memory | Change |
|---|---|---|---|
| Prompt tokens, all tickets | 842,265 | 220,058 | **74% fewer** |
| LLM calls, all tickets | 197 | 117 | 41% fewer |
| Tool steps, all tickets | 197 | 128 | 35% fewer |
| Escalations to a human | 3 | 1 | 67% fewer |
| Tickets verified resolved | 37 | 37 | same quality |

Repeat tickets only (an issue the desk had already seen once):

| | Baseline | Meko | Change |
|---|---|---|---|
| Prompt tokens per ticket | 22,511 | 1,056 | **95% fewer** |
| Tool steps per ticket | 5.3 | 2.07 | 61% fewer |

- **27 of 27** repeat tickets were solved by reusing a fix another agent (or the human lead) had learned.
- **0** applied fixes failed verification. 21 weak memory matches were ruled out by a read-only
  condition check *before* anything was changed on a customer's account.
- The one problem no doc covered (a DST time-zone bug) was escalated to the human lead **once**;
  the next two times an agent fixed it in 2 steps from the lead's memory.

Full per-ticket log: [`results/report.md`](results/report.md). Raw data, every Meko call and the timeline:
[`results/meko.json`](results/meko.json), [`results/baseline.json`](results/baseline.json).

## How it works

```
             ticket ──► triage ──► resolver-alpha (chat) ─┐
                                   resolver-bravo (email) ┤
                                                          ▼
                       1. context_search  (memory + knowledge base + past conversations, one call)
                       2. candidate fix found? ─► check its "applies when" condition (read-only)
                              │ holds                    │ not met / nothing found
                              ▼                          ▼
                       apply + verify             investigate step by step
                                                  (escalate to the lead after 8 steps)
                                                          │ verified new fix
                                                          ▼
               never-twice-inbox  ◄── memory_add (candidate fix, may contain customer PII)
                       │
                 support-lead (human in the loop): approve, redact PII, narrow memories that misled
                       ▼
               never-twice-support ◄── memory_add (approved, shared by every agent)
                       │
        every turn: conversation_add_message (reasoning + plan = decision trace), track_token_usage
        end of run: auditor stores the report with artifact_put, reads datapack_describe + selflearning_status
```

### Meko features used

| Meko feature | How Never Twice uses it |
|---|---|
| **Datapacks** (2, governed) | `never-twice-support` holds only approved context; `never-twice-inbox` holds unreviewed candidate fixes. Agents search only the support datapack. |
| **Knowledge base** | 5 product/policy docs uploaded with `knowledgebase_upload_document`; searched in the same `context_search` call. |
| **Collective memory** | Every approved fix is a `memory_add` in the shared datapack, with provenance metadata (found_by, approved_by, source ticket, verified). |
| **`context_search`** | One call per ticket before any work: memory + knowledge base + conversations. |
| **Learnings / corrections** | When a memory looked right but its condition didn't hold (rotated-secret vs raw-body webhook bug), the lead narrows the old memory with `memory_update`. |
| **Learn from people** | The human lead's escalation answer is saved as shared memory; agents reuse it afterwards. |
| **Conversations + decision traces** | Each ticket is a conversation; each resolution a turn with `reasoning` and a numbered `plan` naming the memory id and score it relied on. Anyone can answer "why did the agent do that?" from the portal. |
| **`track_token_usage`** | Each ticket's prompt tokens are recorded on its trace. |
| **Artifacts** | The auditor stores the run report in the datapack with `artifact_put`. |
| **Self-learning** | The auditor reads `selflearning_status` to see which searches found little context. |

### What is real and what is simulated

- **Real:** every Meko call (Meko Cloud at `https://mcp.mekodata.ai/mcp`, free tier; the same code runs on
  open-source Meko), the retrieval results and scores, the governance flow, the decision traces, and
  the token counts (the actual prompt text an LLM agent would send at each reasoning step, counted with
  `tiktoken` cl100k_base).
- **Simulated:** the customer's systems. `never_twice/world.py` is a fictional SaaS ("Lumen Billing") with
  10 recurring root causes, 37 paraphrased tickets and diagnostic tools that return synthetic logs. The
  environment knows each ticket's hidden root cause, so a fix only counts when it really resolves that
  ticket. All data is synthetic.
- The agents' policy (search → check condition → apply/verify → investigate → escalate) is
  deterministic so the run is reproducible without paying for an LLM. Plugging an LLM into the
  reasoning steps doesn't change the memory flow; it only replaces the token estimate with real usage.

## Run it

Python 3.10+.

```bash
pip install -r requirements.txt

# Meko Cloud (free account at https://cloud.mekodata.ai, Settings > API keys)
export MEKO_URL=https://mcp.mekodata.ai/mcp
export MEKO_API_KEY=mko_tkn_...

# or open-source Meko on your machine
curl -fsSL https://mekodata.ai/install.sh | sh && meko start
export MEKO_URL=http://127.0.0.1:7777/mcp MEKO_API_KEY=$(meko token)

python -m never_twice.run --mode both --reset   # baseline + Meko run + comparison report
python -m never_twice.run --mode meko --resume  # continue a run that stopped part-way
```

`--reset` deletes and recreates the two `never-twice-*` datapacks. Results land in `results/`.

## What we learned

- **Search before solving is most of the win.** One `context_search` (~1.4 s p50 on the free tier)
  replaces a 5-step investigation that stuffs every doc and log into the prompt.
- **Similar isn't the same.** "Webhook signature fails" has two different root causes. Shared memory
  needs an *applies-when* condition and a cheap check, or agents will confidently apply the wrong fix.
- **Embeddings don't understand "NOT".** Narrowing a memory by appending "does NOT apply when …"
  made it rank *higher* for exactly the tickets it shouldn't match (T-021). The condition check caught
  it; a better design stores the exclusion as metadata, not text.
- **Governance belongs in the datapack layout.** Keeping unreviewed fixes in a separate inbox datapack
  meant no agent could reuse an unapproved fix or a customer's email address.

## Files

- `never_twice/desk.py` — the agents, governance flow and Meko calls
- `never_twice/world.py` — synthetic SaaS, tickets, diagnostic tools, verification
- `never_twice/run.py` — CLI, metrics, report, artifact upload
- `never_twice/meko_client.py` — tiny MCP (streamable HTTP) client for Meko Cloud or open-source Meko
- `data/kb/` — the knowledge-base documents
- `docs/never-twice-demo.mp4` — demo video

MIT licensed.
