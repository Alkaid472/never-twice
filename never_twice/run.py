"""Run the Never Twice support desk.

  python -m never_twice.run --mode baseline          # no shared memory (no Meko calls)
  python -m never_twice.run --mode meko --reset      # shared memory through Meko
  python -m never_twice.run --mode both --reset      # both, then the comparison report

Meko connection: MEKO_URL (default https://mcp.mekodata.ai/mcp) and MEKO_API_KEY.
For open-source Meko: MEKO_URL=http://127.0.0.1:7777/mcp MEKO_API_KEY=$(meko token)
"""
import argparse
import base64
import json
import os
import statistics
import time

from .desk import Desk
from .meko_client import Meko
from .world import ISSUES, Environment, tickets

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "results")


def summarize(rows):
    def agg(rs):
        if not rs:
            return None
        return dict(tickets=len(rs), tool_steps=sum(r["tool_steps"] for r in rs), llm_calls=sum(r["llm_calls"] for r in rs),
                    prompt_tokens=sum(r["prompt_tokens"] for r in rs),
                    tokens_per_ticket=round(statistics.mean(r["prompt_tokens"] for r in rs)),
                    steps_per_ticket=round(statistics.mean(r["tool_steps"] for r in rs), 2),
                    escalations=sum(1 for r in rs if r["escalated"]), verified=sum(1 for r in rs if r["verified"]),
                    reused=sum(1 for r in rs if r["path"] == "reuse"), failed_reuse=sum(r["failed_reuse"] for r in rs),
                    rejected_candidates=sum(r.get("rejected_candidates", 0) for r in rs))
    seen, first, repeat = set(), [], []
    for r in rows:
        (repeat if r["issue"] in seen else first).append(r)
        seen.add(r["issue"])
    return dict(all=agg(rows), first_time=agg(first), repeat=agg(repeat))


def run(mode, reset, limit=None, resume=False):
    ts = tickets()[:limit] if limit else tickets()
    env = Environment(ts)
    meko = Meko() if mode == "meko" else None
    desk = Desk(meko=meko, mode=mode)
    print(f"== {mode} run: {len(ts)} tickets ==")
    desk.setup(reset=reset and not resume)
    part = os.path.join(OUT, f"{mode}.partial.jsonl")
    done = {}
    if resume and os.path.exists(part):
        for line in open(part):
            rec = json.loads(line)
            done[rec["result"]["ticket"]] = rec
    elif os.path.exists(part):
        os.remove(part)
    os.makedirs(OUT, exist_ok=True)
    for t in ts:
        if t["id"] in done:
            desk.results.append(done[t["id"]]["result"])
            desk.events.extend(done[t["id"]]["events"])
            continue
        n_ev, n_calls = len(desk.events), len(desk.calls or [])
        r = desk.handle(t, env)
        with open(part, "a") as f:
            f.write(json.dumps({"result": r, "events": desk.events[n_ev:], "calls": (desk.calls or [])[n_calls:]}, default=str) + "\n")
    if resume and desk.calls is not None:
        prev = [c for rec in done.values() for c in rec.get("calls", [])]
        desk.calls[:0] = prev
    s = summarize(desk.results)
    out = dict(mode=mode, finished_at=time.strftime("%Y-%m-%d %H:%M:%S %Z"), summary=s, tickets=desk.results,
               events=desk.events, meko_calls=desk.calls if mode == "meko" else [])
    if mode == "meko":
        out["support_datapack"] = desk.support.datapack_id
        out["inbox_datapack"] = desk.inbox.datapack_id
        out["meko_url"] = meko.url
        aud = desk.support.as_agent("never-twice:auditor")
        conv = aud.call("conversation_create", title="auditor: run report")["id"]
        for tool, args in (("datapack_describe", {}), ("selflearning_status", {"last": "7d"})):
            try:
                out[tool] = aud.call(tool, conversation_id=conv, **args)
            except Exception as e:
                out[tool] = {"error": str(e)[:300]}
        out["calls_by_tool"] = {}
        for c in desk.calls:
            out["calls_by_tool"][c["tool"]] = out["calls_by_tool"].get(c["tool"], 0) + 1
        out["meko_ms"] = dict(p50=statistics.median([c["ms"] for c in desk.calls]),
                              search_p50=statistics.median([r["search_ms"] for r in desk.results]))
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, f"{mode}.json"), "w") as f:
        json.dump(out, f, indent=1, default=str)
    if mode == "meko":
        report = make_report()
        try:
            a = aud.call("artifact_put", filename="never-twice-report.md", content_type="text/markdown", conversation_id=conv,
                         content_base64=base64.b64encode(report.encode()).decode())
            out["report_artifact"] = a
            aud.call("conversation_add_message", conversation_id=conv, input="Write the run report",
                     output=f"Report stored as artifact {a.get('content_hash', '')[:12]}",
                     reasoning="Auditor summarises the run from the ticket traces and stores it next to the context it describes.")
            with open(os.path.join(OUT, f"{mode}.json"), "w") as f:
                json.dump(out, f, indent=1, default=str)
        except Exception as e:
            print("artifact_put failed:", e)
    print(json.dumps(s, indent=1))
    return out


def make_report():
    def load(m):
        p = os.path.join(OUT, f"{m}.json")
        return json.load(open(p)) if os.path.exists(p) else None
    b, k = load("baseline"), load("meko")
    lines = ["# Never Twice - run report", ""]
    if b and k:
        sb, sk = b["summary"], k["summary"]
        lines += ["| | Baseline (no shared memory) | Meko shared memory | Change |", "|---|---|---|---|"]
        for label, key in (("Prompt tokens, all tickets", "prompt_tokens"), ("Tool steps, all tickets", "tool_steps"),
                           ("LLM calls, all tickets", "llm_calls"), ("Escalations to a human", "escalations"),
                           ("Tickets verified resolved", "verified")):
            x, y = sb["all"][key], sk["all"][key]
            ch = f"{(1 - y / x) * 100:.0f}% fewer" if x and key not in ("verified",) and y <= x else ("same" if x == y else f"{y - x:+}")
            lines.append(f"| {label} | {x:,} | {y:,} | {ch} |")
        lines += ["", "Repeat tickets only (an issue the desk had already seen):", "",
                  "| | Baseline | Meko | Change |", "|---|---|---|---|"]
        for label, key in (("Prompt tokens per ticket", "tokens_per_ticket"), ("Tool steps per ticket", "steps_per_ticket")):
            x, y = sb["repeat"][key], sk["repeat"][key]
            lines.append(f"| {label} | {x:,} | {y:,} | {(1 - y / x) * 100:.0f}% fewer |")
        lines += ["", f"Repeat tickets solved by reusing a shared fix: {sk['repeat']['reused']} of {sk['repeat']['tickets']}; "
                      f"memory suggestions ruled out by a read-only condition check before anything was changed: "
                      f"{sk['all']['rejected_candidates']}; applied fixes that failed verification: {sk['all']['failed_reuse']}.", ""]
    if k:
        lines += ["## Ticket log (Meko run)", "", "| Ticket | Agent | Issue | Path | Steps | Prompt tokens | Fix |", "|---|---|---|---|---|---|---|"]
        for r in k["tickets"]:
            lines.append(f"| {r['ticket']} | {r['agent']} | {ISSUES[r['issue']]['title']} | {r['path']}"
                         f"{f" ({r.get('rejected_candidates')} memory ruled out)" if r.get('rejected_candidates') else ''} | {r['tool_steps']} | {r['prompt_tokens']:,} | {r['fix_code']} |")
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["meko", "baseline", "both"], default="both")
    ap.add_argument("--reset", action="store_true", help="delete and recreate the two datapacks first")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--resume", action="store_true", help="continue a run that stopped part-way")
    a = ap.parse_args()
    if a.mode in ("baseline", "both"):
        run("baseline", False, a.limit)
    if a.mode in ("meko", "both"):
        run("meko", a.reset, a.limit, a.resume)
    rep = make_report()
    open(os.path.join(OUT, "report.md"), "w").write(rep)
    print(rep)


if __name__ == "__main__":
    main()
