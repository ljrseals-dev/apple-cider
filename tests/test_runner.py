"""Offline tests for the model runner. Scripted fake provider; no network. Run: python -m unittest discover -s tests"""
import json, os, tempfile, time, unittest

from config.loader import provider_from_config, scope_from_config
from evidence.store import EvidenceStore
from executor.codex_adapter import ResponsesProvider
from executor.responses_client import ProviderError, ResponsesClient
from executor.runner import ModelRunner, RunLimits
from executor.runner_adapter import RunnerAdapter
from executor.sandbox import Sandbox
from orchestration.scope import Scope
from trace.expert_trace import ExpertTrace

KEY = "sk-test-SECRET-123"
ENV = {"APPLE_CIDER_MODEL_API_KEY": KEY}


def call(name, args, cid="c1"):
    return {"type": "function_call", "name": name, "call_id": cid,
            "arguments": args if isinstance(args, str) else json.dumps(args)}


def msg(text):
    return {"type": "message", "content": [{"type": "output_text", "text": text}]}


class Fake:
    """Scripted transport: each POST pops the next response (list of output items) or (status, body)."""
    def __init__(self, *turns): self.turns, self.requests = list(turns), []
    def __call__(self, url, headers, body, timeout):
        self.requests.append((url, headers, json.loads(body)))
        t = self.turns.pop(0) if self.turns else [call("list_dir", {"path": "."})]
        if isinstance(t, tuple): return t[0], json.dumps(t[1]).encode()
        return 200, json.dumps({"output": t}).encode()


def make(tmp, fake, allow_exec=False, limits=None, **sb):
    prov = ResponsesProvider(base_url="https://api.example.com/v1", model="m")
    client = ResponsesClient(prov, transport=fake, environ=ENV)
    ws = os.path.join(tmp, "ws"); os.makedirs(ws, exist_ok=True)
    trace, ev = ExpertTrace("t"), EvidenceStore()
    r = ModelRunner(client, Sandbox(ws, allow_exec=allow_exec, **sb), trace, ev, limits=limits)
    return r, ws, trace, ev


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self._t = tempfile.TemporaryDirectory(); self.tmp = os.path.realpath(self._t.name)
    def tearDown(self): self._t.cleanup()

    def test_full_loop(self):
        fake = Fake([call("write_file", {"path": "hello.py", "content": "print('hi')"}, "a")],
                    [call("run_command", {"argv": ["python3", "hello.py"]}, "b")],
                    [msg("done: wrote hello.py")])
        r, ws, trace, ev = make(self.tmp, fake, allow_exec=True)
        res = r.run("wo-1", "builder", "make hello")
        self.assertTrue(res["accepted"]); self.assertEqual(res["stop_reason"], "completed")
        self.assertEqual(res["turns"], 3); self.assertEqual(res["tool_calls"], 2)
        self.assertTrue(os.path.exists(os.path.join(ws, "hello.py")))
        last_input = fake.requests[2][2]["input"]
        outs = [i for i in last_input if i.get("type") == "function_call_output"]
        self.assertIn("hi", outs[1]["output"])                       # command output reached the model
        self.assertTrue(any(i.get("type") == "function_call" for i in last_input))  # stateless round trip
        self.assertTrue(all(ev.exists(x) for x in res["evidence_refs"]) and len(res["evidence_refs"]) == 2)
        kinds = [e.kind for e in trace.events]
        self.assertEqual(kinds.count("tool_call"), 2); self.assertIn("delivery", kinds)
        self.assertTrue(fake.requests[0][0].endswith("/v1/responses"))
        self.assertEqual(fake.requests[0][1]["Authorization"], f"Bearer {KEY}")

    def test_path_escapes_blocked(self):
        outside = os.path.join(self.tmp, "outside"); os.makedirs(outside)
        open(os.path.join(outside, "s.txt"), "w").write("TOPSECRET")
        fake = Fake([call("read_file", {"path": "../outside/s.txt"}, "1"),
                     call("read_file", {"path": os.path.join(outside, "s.txt")}, "2"),
                     call("write_file", {"path": "../outside/w.txt", "content": "x"}, "3"),
                     call("list_dir", {"path": "/"}, "4")], [msg("ok")])
        r, ws, trace, ev = make(self.tmp, fake)
        os.symlink(outside, os.path.join(ws, "link"))
        res = r.run("wo", "s", "t")
        outs = [i["output"] for i in fake.requests[1][2]["input"] if i.get("type") == "function_call_output"]
        self.assertEqual(len(outs), 4); self.assertTrue(all(o.startswith("ERROR") for o in outs))
        self.assertFalse(os.path.exists(os.path.join(outside, "w.txt")))
        s = Sandbox(ws)                                              # symlink inside workspace -> outside
        self.assertTrue(s.execute("read_file", {"path": "link/s.txt"})[1].startswith("ERROR"))
        self.assertNotIn("TOPSECRET", json.dumps(fake.requests))

    def test_read_roots_are_read_only(self):
        other = os.path.join(self.tmp, "material"); os.makedirs(other)
        open(os.path.join(other, "d.txt"), "w").write("data")
        ws = os.path.join(self.tmp, "ws"); os.makedirs(ws)
        s = Sandbox(ws, read_roots=[other])
        self.assertEqual(s.execute("read_file", {"path": os.path.join(other, "d.txt")}), (True, "data"))
        self.assertFalse(s.execute("write_file", {"path": os.path.join(other, "n.txt"), "content": "x"})[0])
        evil = other + "evil"; os.makedirs(evil)                     # prefix-sibling must NOT match
        self.assertFalse(s.execute("list_dir", {"path": evil})[0])

    def test_exec_disabled_by_default_and_allowlist(self):
        ws = os.path.join(self.tmp, "ws"); os.makedirs(ws)
        self.assertIn("disabled", Sandbox(ws).execute("run_command", {"argv": ["echo", "x"]})[1])
        s = Sandbox(ws, allow_exec=True, allowed_executables=["echo"])
        self.assertTrue(s.execute("run_command", {"argv": ["echo", "ok"]})[0])
        self.assertIn("not allowed", s.execute("run_command", {"argv": ["ls"]})[1])
        self.assertFalse(s.execute("run_command", {"argv": "echo hi"})[0])      # string, not argv list

    def test_env_scrubbed(self):
        os.environ["APPLE_CIDER_MODEL_API_KEY"] = KEY; os.environ["OTHER_SECRET"] = "leak-me"
        try:
            ws = os.path.join(self.tmp, "ws"); os.makedirs(ws)
            ok, out = Sandbox(ws, allow_exec=True).execute("run_command", {"argv": ["env"]})
            self.assertTrue(ok); self.assertNotIn(KEY, out); self.assertNotIn("leak-me", out)
        finally:
            os.environ.pop("APPLE_CIDER_MODEL_API_KEY", None); os.environ.pop("OTHER_SECRET", None)

    def test_timeout_and_output_cap(self):
        ws = os.path.join(self.tmp, "ws"); os.makedirs(ws)
        s = Sandbox(ws, allow_exec=True, command_timeout=0.5, max_output_bytes=100)
        t0 = time.time(); ok, out = s.execute("run_command", {"argv": ["sleep", "5"]})
        self.assertLess(time.time() - t0, 3); self.assertIn("TIMEOUT", out)
        ok, out = s.execute("run_command", {"argv": ["python3", "-c", "print('x'*5000)"]})
        self.assertIn("[output truncated]", out); self.assertLess(len(out), 300)

    def test_limits(self):
        r, *_ = make(self.tmp, Fake(), limits=RunLimits(max_turns=3))
        res = r.run("wo", "s", "t"); self.assertEqual(res["stop_reason"], "max_turns"); self.assertFalse(res["accepted"])
        many = [call("list_dir", {"path": "."}, str(i)) for i in range(5)]
        r, *_ = make(self.tmp, Fake(many), limits=RunLimits(max_tool_calls=2))
        res = r.run("wo", "s", "t"); self.assertEqual((res["stop_reason"], res["tool_calls"]), ("max_tool_calls", 2))
        clock = iter([0, 0, 100, 100, 100]).__next__
        r, ws, trace, ev = make(self.tmp, Fake())
        r.clock, r.limits = clock, RunLimits(wall_clock_s=10)
        self.assertEqual(r.run("wo", "s", "t")["stop_reason"], "timeout")

    def test_provider_error_no_key_leak(self):
        r, *_ = make(self.tmp, Fake((500, {"error": {"message": f"bad key {KEY}"}})))
        res = r.run("wo", "s", "t")
        self.assertEqual(res["stop_reason"], "provider_error"); self.assertFalse(res["accepted"])
        self.assertNotIn(KEY, json.dumps(res))
        r, ws, trace, ev = make(self.tmp, Fake((500, {"error": {"message": f"bad key {KEY}"}})))
        r.run("wo", "s", "t"); self.assertNotIn(KEY, json.dumps(trace.export()))
        prov = ResponsesProvider(base_url="https://x.example/v1", model="m")
        with self.assertRaises(ProviderError):
            ResponsesClient(prov, transport=Fake(), environ={}).create([], [])

    def test_bad_model_output_is_survivable(self):
        fake = Fake([call("read_file", "not json", "a"), call("nope", {}, "b"), call("read_file", {}, "c")], [msg("fin")])
        r, *_ = make(self.tmp, fake)
        res = r.run("wo", "s", "t"); self.assertTrue(res["accepted"])
        outs = [i["output"] for i in fake.requests[1][2]["input"] if i.get("type") == "function_call_output"]
        self.assertTrue(all(o.startswith("ERROR") for o in outs) and len(outs) == 3)
        r, *_ = make(self.tmp, Fake([]))
        self.assertEqual(r.run("wo", "s", "t")["stop_reason"], "empty_response")

    def test_client_url_policy(self):
        for url, ok in [("https://a.example/v1", True), ("http://127.0.0.1:8080/v1", True),
                        ("http://api.example.com/v1", False), ("ftp://x/v1", False)]:
            prov = ResponsesProvider(base_url=url, model="m")
            if ok: ResponsesClient(prov, transport=Fake(), environ=ENV)
            else:
                with self.assertRaises(ValueError): ResponsesClient(prov, transport=Fake(), environ=ENV)
        with self.assertRaises(ValueError): ResponsesProvider(protocol="chat", base_url="https://a", model="m")

    def test_scope_prefix_fix_and_config(self):
        a = os.path.join(self.tmp, "a"); os.makedirs(a); os.makedirs(a + "evil")
        sc = Scope(read_roots=[a]); sc.assert_read_root_allowed(os.path.join(a, "f"))
        with self.assertRaises(PermissionError): sc.assert_read_root_allowed(a + "evil/f")
        cfg = json.load(open(os.path.join(os.path.dirname(__file__), "..", "config", "plumb.example.json")))
        self.assertEqual(provider_from_config(cfg).api_key_env, "APPLE_CIDER_MODEL_API_KEY")
        self.assertEqual(scope_from_config(cfg).lab_hosts, ["127.0.0.1"])

    def test_adapter_contract(self):
        fake = Fake([msg("all good")])
        prov = ResponsesProvider(base_url="https://api.example.com/v1", model="m")
        trace, ev = ExpertTrace("t"), EvidenceStore()
        ad = RunnerAdapter(ResponsesClient(prov, transport=fake, environ=ENV), trace, ev, Scope())
        ws = os.path.join(self.tmp, "ws"); os.makedirs(ws)
        d = ad.dispatch_specialist("s", {"wo_id": "w1", "goal": "g", "stage": "x"}, ws, dry_run=True)
        self.assertFalse(d["accepted"]); self.assertEqual(fake.requests, [])
        d = ad.dispatch_specialist("s", {"wo_id": "w1", "goal": "g", "stage": "x"}, ws, dry_run=False)
        self.assertTrue(d["accepted"]); self.assertNotIn("final_message", d)
        self.assertTrue(all(ev.exists(x) for x in d["evidence_refs"]))


if __name__ == "__main__":
    unittest.main()
