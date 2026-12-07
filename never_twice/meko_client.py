"""Tiny Meko MCP client (streamable HTTP, JSON-RPC). Works with Meko Cloud and open-source Meko."""
import json, os, time, urllib.request, urllib.error, itertools

_ids = itertools.count(1)


def _opener(url):
    # a local Meko must not be reached through an HTTP proxy
    if "127.0.0.1" in url or "localhost" in url:
        return urllib.request.build_opener(urllib.request.ProxyHandler({}))
    return urllib.request.build_opener()


class Meko:
    def __init__(self, url=None, api_key=None, datapack_id=None, agent_id="meko_agent", log=None):
        self.url = url or os.environ.get("MEKO_URL", "https://mcp.mekodata.ai/mcp")
        self.key = api_key or os.environ.get("MEKO_API_KEY", "")
        self.datapack_id = datapack_id
        self.agent_id = agent_id
        self.log = log  # list to append call records to

    def as_agent(self, agent_id):
        m = Meko(self.url, self.key, self.datapack_id, agent_id, self.log)
        return m

    def rpc(self, method, params=None):
        body = json.dumps({"jsonrpc": "2.0", "id": next(_ids), "method": method, "params": params or {}}).encode()
        req = urllib.request.Request(self.url, data=body, method="POST")
        req.add_header("Content-Type", "application/json")
        req.add_header("Accept", "application/json, text/event-stream")
        if self.key:
            req.add_header("Authorization", "Bearer " + self.key)
        for attempt in range(4):
            try:
                with _opener(self.url).open(req, timeout=120) as r:
                    text = r.read().decode()
                break
            except urllib.error.HTTPError as e:
                if e.code in (429, 500, 502, 503, 504) and attempt < 3:
                    time.sleep(2 * (attempt + 1)); continue
                raise RuntimeError(f"MCP HTTP {e.code}: {e.read()[:300]!r}")
            except urllib.error.URLError:
                if attempt < 3:
                    time.sleep(2 * (attempt + 1)); continue
                raise
        if not text.lstrip().startswith("{"):
            text = "\n".join(l[5:].strip() for l in text.splitlines() if l.startswith("data:"))
        d = json.loads(text)
        if "error" in d:
            raise RuntimeError(f"MCP error: {d['error']}")
        return d["result"]

    _schemas = {}

    def props(self, tool):
        key = self.url
        if key not in Meko._schemas:
            Meko._schemas[key] = {t["name"]: set(t["inputSchema"].get("properties", {})) for t in self.rpc("tools/list")["tools"]}
        return Meko._schemas[key].get(tool)

    def call(self, tool, **args):
        p = self.props(tool) or set()
        if self.datapack_id and "datapack_id" in p and "datapack_id" not in args:
            args["datapack_id"] = self.datapack_id
        if "agent_id" in p and "agent_id" not in args:
            args["agent_id"] = self.agent_id
        args = {k: v for k, v in args.items() if v is not None and (not p or k in p)}
        t0 = time.time()
        res = self.rpc("tools/call", {"name": tool, "arguments": args})
        ms = int((time.time() - t0) * 1000)
        txt = "".join(c.get("text", "") for c in res.get("content", []) if c.get("type") == "text")
        try:
            out = json.loads(txt)
        except Exception:
            out = {"text": txt}
        if self.log is not None:
            self.log.append({"agent": self.agent_id, "tool": tool, "ms": ms,
                             "args": {k: (v if len(str(v)) < 200 else str(v)[:200] + "…") for k, v in args.items() if k != "content_base64"},
                             "error": out.get("error") if isinstance(out, dict) else None})
        if isinstance(out, dict) and out.get("error"):
            raise RuntimeError(f"{tool}: {out}")
        return out
