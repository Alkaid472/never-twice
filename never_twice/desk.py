"""Never Twice: a multi-agent support desk whose agents share what they learn through Meko.

Agents
  triage            routes each ticket to a channel agent (chat or email)
  resolver-alpha    handles chat tickets
  resolver-bravo    handles email tickets
  support-lead      the human-in-the-loop: approves (and redacts) fixes before they become shared
                    memory, answers escalations, corrects memories that turned out to be wrong
  auditor           writes the run report and stores it in Meko as an artifact

Two datapacks keep governance simple
  never-twice-support   shared, approved context: product docs (knowledge base) + verified fixes (memory)
  never-twice-inbox     the review inbox: candidate fixes agents found, waiting for the lead

Every ticket is a Meko conversation; every resolution is a turn with its reasoning and plan, so the
portal's decision trace shows which memory an agent used. Token counts are the prompts an LLM agent
would send at each reasoning step, counted with tiktoken (cl100k_base).
"""
import base64
import hashlib
import json
import os
import re
import time
import urllib.request
import uuid

import tiktoken

from .meko_client import Meko
from .world import ISSUES, Environment

ENC = tiktoken.get_encoding("cl100k_base")
HERE = os.path.dirname(os.path.abspath(__file__))
KB_DIR = os.path.join(HERE, "..", "data", "kb")
SUPPORT_DP = "never-twice-support"
INBOX_DP = "never-twice-inbox"
MAX_STEPS = 8          # support policy: escalate after 8 investigation steps
MIN_SCORE = 0.25       # memory hits below this are not considered as candidate fixes
SYSTEM = ("You are a Lumen Billing support agent. Follow the support policy. Diagnose the customer's problem, "
          "apply a verified fix, and explain it plainly. Cite the memory or document you relied on.")
FIX_RE = re.compile(r"\[(FIX-[A-Z0-9-]+)\]")
PII_RE = re.compile(r"[\w.+-]+@[\w-]+(\.[\w-]+)+")


def ntok(text):
    return len(ENC.encode(text or ""))


def kb_text():
    parts = []
    for f in sorted(os.listdir(KB_DIR)):
        parts.append(open(os.path.join(KB_DIR, f)).read())
    return "\n\n".join(parts)


def fix_note(issue_key, ticket, agent, customer_email=None):
    i = ISSUES[issue_key]
    s = (f"Support fix [{i['fix_code']}] {i['title']}. Applies when: {i['applies_when']}. "
         f"Root cause and fix: {i['fix']} Verified on {ticket['id']} by {agent}.")
    if customer_email:  # agents copy the reporter into their notes; the lead redacts it before sharing
        s += f" Reported by {customer_email}."
    return s


class Desk:
    def __init__(self, meko=None, mode="meko", log_calls=True):
        self.mode = mode
        self.calls = [] if log_calls else None
        self.meko = meko
        self.support = self.inbox = None
        self.kb_cache = kb_text()
        self.results = []
        self.events = []  # human-readable timeline for the demo

    # ------------------------------------------------------------------ setup
    def _dp(self, name, reset):
        m = self.meko.as_agent("never-twice:setup")
        m.log = self.calls
        conv = m.call("conversation_create", title=f"setup {name}")["id"]
        found = [d for d in m.call("datapack_list", conversation_id=conv, query=name) if d.get("datapack_name") == name]
        if found and reset:
            m.call("datapack_delete", datapack_id=found[0]["datapack_id"], conversation_id=conv)
            found = []
        if found:
            return found[0]["datapack_id"], False
        d = m.call("datapack_create", name=name, conversation_id=conv)
        return d["datapack_id"], True

    def setup(self, reset=False):
        if self.mode != "meko":
            return
        sid, new_s = self._dp(SUPPORT_DP, reset)
        iid, _ = self._dp(INBOX_DP, reset)
        self.support = Meko(self.meko.url, self.meko.key, sid, "never-twice:setup", self.calls)
        self.inbox = Meko(self.meko.url, self.meko.key, iid, "never-twice:setup", self.calls)
        try:
            self.support.call("datapack_update", datapack_id=sid, conversation_id=self._conv(self.support, "setup describe"),
                              description="Never Twice: shared, approved support context for Lumen Billing (synthetic).")
        except Exception:
            pass
        if new_s:
            self.upload_kb()
        self.event("setup", f"datapacks ready: support={sid} inbox={iid}")

    def _conv(self, m, title, **kw):
        return m.call("conversation_create", title=title, **kw)["id"]

    def upload_kb(self):
        m = self.support.as_agent("never-twice:librarian")
        conv = self._conv(m, "knowledge base upload")
        p = m.props("knowledgebase_upload_file")
        keys = []
        for f in sorted(os.listdir(KB_DIR)):
            path = os.path.abspath(os.path.join(KB_DIR, f))
            data = open(path, "rb").read()
            if p is not None:  # open-source Meko reads the file itself
                r = m.call("knowledgebase_upload_file", path=path, conversation_id=conv)
                keys.append(r.get("document_key") or r.get("key"))
                continue
            r = m.call("knowledgebase_upload_document", filename=f, size=len(data), conversation_id=conv,
                       content_hash=hashlib.sha256(data).hexdigest(),
                       content_head_base64=base64.b64encode(data[:3072]).decode())
            if r.get("already_uploaded"):
                continue
            _multipart_post(r["url"], r.get("fields") or {}, f, data)
            keys.append(r.get("key"))
        for k in [k for k in keys if k]:
            for _ in range(40):
                try:
                    st = m.call("knowledgebase_document_status", document_key=k, conversation_id=conv)
                except Exception:
                    break
                state = st.get("state") or st.get("document_status")
                if state in ("completed", "failed", "COMPLETED", "FAILED"):
                    break
                time.sleep(3)
        self.event("librarian", f"uploaded {len(os.listdir(KB_DIR))} product docs into the shared knowledge base")

    def event(self, who, what):
        self.events.append({"t": round(time.time(), 2), "who": who, "what": what})
        print(f"  [{who}] {what}", flush=True)

    # ------------------------------------------------------------------ the loop
    def handle(self, ticket, env):
        agent = "resolver-alpha" if ticket["channel"] == "chat" else "resolver-bravo"
        self.event("triage", f"{ticket['id']} ({ticket['channel']}) -> {agent}: \"{ticket['text'][:70]}\"")
        if self.mode == "baseline":
            return self._handle_baseline(ticket, env, agent)
        return self._handle_meko(ticket, env, agent)

    def _handle_baseline(self, ticket, env, agent):
        """No shared memory: stuff every doc into the prompt and investigate from scratch."""
        r = dict(ticket=ticket["id"], issue=ticket["issue"], agent=agent, mode="baseline", path="investigate",
                 tool_steps=0, llm_calls=0, prompt_tokens=0, failed_reuse=0, escalated=False, verified=False)
        base = SYSTEM + "\n" + self.kb_cache + "\n" + ticket["text"]
        evidence = ""
        cause = None
        for i in range(MAX_STEPS):
            step = env.run_step(ticket, i)
            r["llm_calls"] += 1
            r["prompt_tokens"] += ntok(base + evidence)
            if step is None:
                break
            tool, ev, raw, cause = step
            r["tool_steps"] += 1
            evidence += "\n" + raw
            if cause:
                break
        if not cause:
            r["escalated"] = True
            r["path"] = "escalate"
            cause = env.truth[ticket["id"]]
        r["llm_calls"] += 1
        r["prompt_tokens"] += ntok(base + evidence)
        r["tool_steps"] += 1
        r["verified"] = env.verify(ticket, ISSUES[cause]["fix_code"])
        r["fix_code"] = ISSUES[cause]["fix_code"]
        self.results.append(r)
        self.event(agent, f"{ticket['id']} investigated from scratch: {r['tool_steps']} steps, "
                          f"{r['prompt_tokens']:,} prompt tokens{' (escalated to lead)' if r['escalated'] else ''}")
        return r

    def _handle_meko(self, ticket, env, agent):
        m = self.support.as_agent(f"never-twice:{agent}")
        t0 = time.time()
        conv = self._conv(m, f"{ticket['id']} {ticket['text'][:48]}",
                          metadata=json.dumps({"ticket": ticket["id"], "channel": ticket["channel"]}))
        r = dict(ticket=ticket["id"], issue=ticket["issue"], agent=agent, mode="meko", path="investigate",
                 tool_steps=0, llm_calls=0, prompt_tokens=0, failed_reuse=0, escalated=False, verified=False,
                 conversation_id=conv, used_memory=None)
        # 1. search before solving
        ts = time.time()
        res = m.call("context_search", query=ticket["text"], conversation_id=conv, limit=5,
                     prompt=f"Ticket {ticket['id']}: {ticket['text']}")
        r["search_ms"] = int((time.time() - ts) * 1000)
        buckets = res.get("results", {})
        mem = buckets.get("memory") or []
        kb = buckets.get("knowledge_base") or []
        convh = (buckets.get("conversation") or {}).get("hits") or [] if isinstance(buckets.get("conversation"), dict) else []
        slice_text = "\n".join([x.get("memory", "") for x in mem] + [x.get("chunk_text", "") for x in kb] +
                               [json.dumps(x)[:600] for x in convh])
        r["slice_tokens"] = ntok(slice_text)
        r["kb_hits"], r["memory_hits"] = len(kb), len(mem)
        r["match_quality"] = res.get("match_quality")
        base = SYSTEM + "\n" + ticket["text"] + "\n" + slice_text
        plan, reasoning = [f"context_search -> {len(mem)} memories, {len(kb)} doc chunks"], ""
        # 2. candidate fixes from shared memory, best first
        cands = []
        for x in mem:
            mm = FIX_RE.search(x.get("memory", ""))
            if mm and (x.get("score") or 0) >= MIN_SCORE and mm.group(1) not in [c[0] for c in cands]:
                cands.append((mm.group(1), x))
        r["llm_calls"] += 1
        r["prompt_tokens"] += ntok(base)
        r["candidates"] = [(c, round(x.get("score") or 0, 3)) for c, x in cands]
        cause = None
        rejected = []
        for code, x in cands[:3]:
            # confirm the memory's "applies when" condition with one read-only check before touching anything
            r["tool_steps"] += 1
            holds, ev = env.confirm(ticket, code)
            base += "\n" + ev
            plan.append(f"memory {x['id'][:8]} suggests {code} (score {x.get('score', 0):.2f}); check condition -> "
                        f"{'holds' if holds else 'not met, skip'}")
            if not holds:
                rejected.append(x)
                continue
            r["tool_steps"] += 1
            r["llm_calls"] += 1
            r["prompt_tokens"] += ntok(base)
            ok = env.verify(ticket, code)
            plan.append(f"apply {code} -> verification {'passed' if ok else 'FAILED'}")
            if ok:
                cause = next(k for k, v in ISSUES.items() if v["fix_code"] == code)
                r["path"], r["used_memory"] = "reuse", x["id"]
                reasoning = (f"Shared memory {x['id'][:8]} (score {x.get('score', 0):.2f}, approved by support-lead) matched "
                             f"the symptom; its condition held on this account, {code} was applied and verified, "
                             f"so no investigation was needed.")
                break
            r["failed_reuse"] += 1
        r["rejected_candidates"] = len(rejected)
        if rejected and not cause:
            self.event(agent, f"{ticket['id']} memory suggested {', '.join(FIX_RE.search(x['memory']).group(1) for x in rejected)} "
                              f"but the condition didn't hold -> investigating")
        # 3. investigate when memory had nothing that works
        evidence = ""
        if not cause:
            for i in range(MAX_STEPS):
                step = env.run_step(ticket, i)
                r["llm_calls"] += 1
                r["prompt_tokens"] += ntok(base + evidence)
                if step is None:
                    break
                tool, ev, raw, cause = step
                r["tool_steps"] += 1
                evidence += "\n" + raw
                plan.append(f"{tool}: {ev}")
                if cause:
                    break
            if cause:
                r["llm_calls"] += 1
                r["prompt_tokens"] += ntok(base + evidence)
                r["tool_steps"] += 1
                r["verified_new"] = env.verify(ticket, ISSUES[cause]["fix_code"])
                reasoning = (f"No verified fix in shared memory matched; investigated {r['tool_steps'] - 1} steps, found root "
                             f"cause '{ISSUES[cause]['title']}', verified {ISSUES[cause]['fix_code']}.")
                same_family = [x for x in rejected if ISSUES[cause].get("family") and
                               ISSUES[cause]["family"] in FIX_RE.search(x["memory"]).group(1)]
                self._submit_for_review(m, conv, cause, ticket, agent, replaced=same_family[0]["id"] if same_family else None)
            else:
                cause = self._escalate(ticket, env, agent, conv, evidence)
                r["escalated"], r["path"] = True, "escalate"
                reasoning = (f"{MAX_STEPS} investigation steps without a root cause; escalated to the support lead, whose fix "
                             f"{ISSUES[cause]['fix_code']} verified and is now shared memory.")
                plan.append(f"escalate -> support-lead: {ISSUES[cause]['fix_code']}")
        r["verified"] = env.verify(ticket, ISSUES[cause]["fix_code"])
        r["fix_code"] = ISSUES[cause]["fix_code"]
        name = ticket["customer"].split(" ")[0]
        reply = (f"Hi {name}, thanks for the details. {ISSUES[cause]['fix']} I've confirmed this resolves it on your "
                 f"account. - Lumen Support ({agent})")
        out_tokens = ntok(reply)
        msg = m.call("conversation_add_message", conversation_id=conv, input=ticket["text"], output=reply,
                     reasoning=reasoning, plan="\n".join(f"{i + 1}. {p}" for i, p in enumerate(plan)),
                     metadata=json.dumps({k: r[k] for k in ("ticket", "path", "tool_steps", "llm_calls", "prompt_tokens",
                                                            "fix_code", "verified", "failed_reuse")}))
        r["message_id"] = msg.get("message_id")
        try:
            m.call("track_token_usage", conversation_id=conv, name="LLM Response (estimated prompt tokens)",
                   input_tokens=r["prompt_tokens"], output_tokens=out_tokens, model="estimate:cl100k_base",
                   message_id=r["message_id"])
        except Exception:
            pass
        r["wall_ms"] = int((time.time() - t0) * 1000)
        self.results.append(r)
        how = {"reuse": f"reused shared fix {r['fix_code']}", "investigate": f"investigated, learned {r['fix_code']}",
               "escalate": f"escalated, lead taught {r['fix_code']}"}[r["path"]]
        self.event(agent, f"{ticket['id']} {how}: {r['tool_steps']} steps, {r['prompt_tokens']:,} prompt tokens")
        return r

    # ------------------------------------------------------------------ governance
    def _submit_for_review(self, m, conv, cause, ticket, agent, replaced=None):
        inbox = self.inbox.as_agent(f"never-twice:{agent}")
        note = fix_note(cause, ticket, agent, customer_email=ticket["email"])
        added = inbox.call("memory_add", text=note, conversation_id=self._conv(inbox, f"review {ticket['id']}"),
                           metadata=json.dumps({"ticket": ticket["id"], "verified": True, "found_by": agent,
                                                "status": "pending_review"}))
        self.event(agent, f"{ticket['id']} submitted {ISSUES[cause]['fix_code']} to the review inbox")
        self._lead_review(added["results"][0]["id"], ticket, cause, agent, replaced)

    def _lead_review(self, inbox_id, ticket, cause, agent, replaced=None):
        """The support lead approves verified fixes, redacting customer PII before they become shared."""
        lead_inbox = self.inbox.as_agent(f"never-twice:{agent}")
        item = lead_inbox.call("memory_get_by_id", memory_id=inbox_id, conversation_id=self._conv(lead_inbox, "lead reads inbox"))
        text = item.get("memory") or item.get("data") or ""
        redacted = PII_RE.sub("[redacted customer email]", text)
        lead = self.support.as_agent("never-twice:support-lead")
        conv = self._conv(lead, f"review {ticket['id']} {ISSUES[cause]['fix_code']}")
        approved = redacted + " Approved by support-lead."
        added = lead.call("memory_add", text=approved, conversation_id=conv,
                          metadata=json.dumps({"fix_code": ISSUES[cause]["fix_code"], "source_ticket": ticket["id"],
                                               "found_by": agent, "approved_by": "support-lead", "verified": True}))
        lead_inbox.call("memory_delete_by_id", memory_id=inbox_id, conversation_id=conv)
        decision = (f"Approved {ISSUES[cause]['fix_code']} from {agent}: verified on {ticket['id']}; "
                    f"{'redacted customer email; ' if redacted != text else ''}saved as shared memory.")
        if replaced:
            # a memory that looked right failed verification: narrow it so it isn't misapplied again
            old = lead.call("memory_get_by_id", memory_id=replaced, conversation_id=conv)
            old_text = old.get("memory") or old.get("data") or ""
            if "Does NOT apply" not in old_text:
                extra = (f" Does NOT apply when: {ISSUES[cause]['applies_when']} - use [{ISSUES[cause]['fix_code']}] "
                         f"instead (learned on {ticket['id']}).")
                try:
                    lead.call("memory_update", memory_id=replaced, text=old_text + extra, conversation_id=conv)
                    decision += f" Narrowed memory {replaced[:8]} that was misapplied."
                except Exception as e:
                    decision += f" (could not narrow {replaced[:8]}: {e})"
        lead.call("conversation_add_message", conversation_id=conv, input=f"Review request: {ISSUES[cause]['fix_code']} on {ticket['id']}",
                  output=decision, reasoning="Support policy rule 3: only verified, approved fixes become shared memory; "
                                             "customer PII never enters shared memory.")
        self.event("support-lead", decision)

    def _escalate(self, ticket, env, agent, conv, evidence):
        lead = self.support.as_agent("never-twice:support-lead")
        lconv = self._conv(lead, f"escalation {ticket['id']}")
        cause = env.truth[ticket["id"]]  # the human lead knows this one (it's not in any doc)
        ok = env.verify(ticket, ISSUES[cause]["fix_code"])
        lead.call("conversation_add_message", conversation_id=lconv,
                  input=f"Escalation from {agent} on {ticket['id']}: {ticket['text']} (8 steps, no root cause)",
                  output=ISSUES[cause]["fix"], reasoning="Known from experience with fixed-offset workspace time zones.")
        self.event("support-lead", f"answered escalation {ticket['id']}: {ISSUES[cause]['fix_code']} ({'verified' if ok else 'unverified'})")
        lead.call("memory_add", text=fix_note(cause, ticket, "support-lead (human escalation)") + " Approved by support-lead.",
                  conversation_id=lconv, metadata=json.dumps({"fix_code": ISSUES[cause]["fix_code"], "source_ticket": ticket["id"],
                                                               "found_by": "support-lead", "approved_by": "support-lead",
                                                               "verified": ok}))
        return cause


def _multipart_post(url, fields, filename, data):
    boundary = uuid.uuid4().hex
    body = b""
    for k, v in fields.items():
        body += f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode()
    body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\n"
             f"Content-Type: text/markdown\r\n\r\n").encode() + data + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(url, data=body, method="POST")
    req.add_header("Content-Type", f"multipart/form-data; boundary={boundary}")
    with urllib.request.urlopen(req, timeout=120) as r:
        return r.status
