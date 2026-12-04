import asyncio, json, sys, types, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from dashboard import holographic as H

class Validation(unittest.TestCase):
    def test_unknown_tool(self): self.assertFalse(H.validate_tool_call("os_system", {"cmd": "dir"})[0])
    def test_panel_ok_and_trim(self):
        ok, a = H.validate_tool_call("show_panel", {"title": "T", "text": "x" * 99999, "sections": [{"heading": "h", "body": "b"}] * 50})
        self.assertTrue(ok); self.assertEqual(len(a["text"]), H.MAX_PANEL_CHARS); self.assertEqual(len(a["sections"]), H.MAX_SECTIONS)
    def test_panel_needs_title(self): self.assertFalse(H.validate_tool_call("show_panel", {"text": "x"})[0])
    def test_diagram_drops_dangling_edges(self):
        ok, a = H.validate_tool_call("show_diagram", {"title": "d", "nodes": [{"id": "a", "label": "A"}, {"id": "b", "label": "B"}],
                                                       "edges": [{"from": "a", "to": "b"}, {"from": "a", "to": "zzz"}]})
        self.assertTrue(ok); self.assertEqual(len(a["edges"]), 1)
    def test_diagram_limits(self):
        ok, a = H.validate_tool_call("show_diagram", {"title": "d", "nodes": [{"id": str(i), "label": "x"} for i in range(500)]})
        self.assertEqual(len(a["nodes"]), H.MAX_NODES)
    def test_chart(self):
        self.assertTrue(H.validate_tool_call("show_chart", {"title": "c", "labels": ["a", "b"], "values": [1, 2]})[0])
        self.assertFalse(H.validate_tool_call("show_chart", {"title": "c", "labels": ["a"], "values": ["x"]})[0])
        self.assertFalse(H.validate_tool_call("show_chart", {"title": "c", "labels": [], "values": []})[0])
    def test_enums(self):
        self.assertFalse(H.validate_tool_call("close_panels", {"scope": "rm -rf"})[0])
        self.assertFalse(H.validate_tool_call("set_mode", {"mode": "x"})[0])
        self.assertTrue(H.validate_tool_call("expand_panel", {"action": "expand"})[0])
    def test_bad_args_type(self): self.assertFalse(H.validate_tool_call("show_panel", "oops")[0])
    def test_html_is_kept_as_inert_text(self):   # o front usa textContent; aqui só garantimos que nada é interpretado/removido
        ok, a = H.validate_tool_call("show_panel", {"title": "<script>alert(1)</script>"}); self.assertTrue(ok); self.assertIn("<script>", a["title"])
    def test_declarations_match_whitelist(self):
        self.assertEqual({d["name"] for d in H.tool_declarations()}, H.UI_TOOLS | H.CONFIRM_TOOLS)

class StaticSafety(unittest.TestCase):
    def test_traversal_blocked(self):
        root = ROOT / "dashboard/static/holographic"
        self.assertIsNotNone(H.safe_static(root, "index.html"))
        for bad in ("../../server.py", "..%2f..%2fserver.py", "/etc/passwd", "js/../../../holographic.py"):
            self.assertIsNone(H.safe_static(root, bad), bad)

# ---------- teste de fluxo da sessão com Gemini simulado ----------
def install_stubs(script):
    g = types.ModuleType("google"); ge = types.ModuleType("google.genai"); ty = types.ModuleType("google.genai.types")
    class Rec:
        def __init__(s, **k): s.__dict__.update(k)
    for n in ("LiveConnectConfig", "SessionResumptionConfig", "ContextWindowCompressionConfig", "SlidingWindow", "Blob", "FunctionResponse"): setattr(ty, n, type(n, (Rec,), {}))
    class Sess:
        def __init__(s): s.audio = []; s.resp = []; s.texts = []
        async def send_realtime_input(s, **k):
            if "audio" in k: s.audio.append(k["audio"].data)
            if "text" in k: s.texts.append(k["text"])
        async def send_tool_response(s, function_responses): s.resp += function_responses
        async def receive(s):
            for item in script: await asyncio.sleep(0.01); yield item
            await asyncio.sleep(10)
    sess = Sess()
    class CM:
        async def __aenter__(s): return sess
        async def __aexit__(s, *a): return False
    class Client:
        def __init__(s, **k): s.aio = types.SimpleNamespace(live=types.SimpleNamespace(connect=lambda **kw: CM()))
    ge.Client = Client; ge.types = ty; g.genai = ge
    core = types.ModuleType("core"); cg = types.ModuleType("core.gemini"); cg.api_key = lambda: "k"; cg._live_model = lambda: "m"; core.gemini = cg
    sys.modules.update({"google": g, "google.genai": ge, "google.genai.types": ty, "core": core, "core.gemini": cg})
    return sess

class FakeWS:
    def __init__(s): s.q = asyncio.Queue(); s.out = []
    async def receive(s): return await s.q.get()
    async def send_text(s, t): s.out.append(json.loads(t))
    async def send_bytes(s, b): s.out.append(("bytes", b))
    def push_text(s, o): s.q.put_nowait({"type": "websocket.receive", "text": json.dumps(o)})
    def push_bytes(s, b): s.q.put_nowait({"type": "websocket.receive", "bytes": b})
    def disconnect(s): s.q.put_nowait({"type": "websocket.disconnect"})

def R(**k):
    base = dict(data=None, server_content=None, tool_call=None, go_away=None, session_resumption_update=None); base.update(k); return types.SimpleNamespace(**base)
def FC(i, n, a): return types.SimpleNamespace(id=i, name=n, args=a)

class SessionFlow(unittest.TestCase):
    def run_flow(self, script, drive):
        sess = install_stubs(script); ws = FakeWS()
        srv = types.SimpleNamespace(_command_queue=asyncio.Queue(), _wake_callback=None, _tokens={"t"})
        async def main():
            t = asyncio.create_task(H._session(ws, srv)); await drive(ws, srv); await asyncio.sleep(0.2); ws.disconnect()
            await asyncio.wait_for(t, 3)
        asyncio.run(main()); return sess, ws, srv

    def test_audio_both_ways_and_tool(self):
        script = [R(data=b"\x01\x00\x02\x00"),
                  R(server_content=types.SimpleNamespace(interrupted=False, input_transcription=types.SimpleNamespace(text="oi"), output_transcription=None, turn_complete=False)),
                  R(tool_call=types.SimpleNamespace(function_calls=[FC("1", "show_panel", {"title": "Olá"}), FC("2", "rm_rf", {})]))]
        async def drive(ws, srv): ws.push_bytes(b"\x09\x09"); ws.push_text({"type": "text", "text": "ola"})
        sess, ws, _ = self.run_flow(script, drive)
        self.assertEqual(sess.audio, [b"\x09\x09"]); self.assertEqual(sess.texts, ["ola"])
        kinds = [o if isinstance(o, tuple) else o["type"] for o in ws.out]
        self.assertIn(("bytes", b"\x01\x00\x02\x00"), ws.out); self.assertIn("transcript", kinds); self.assertEqual(kinds.count("tool"), 1)
        res = {r.id: r.response["result"] for r in sess.resp}; self.assertEqual(res["1"], "exibido"); self.assertTrue(res["2"].startswith("erro"))

    def test_ask_jarvis_requires_confirmation(self):
        script = [R(tool_call=types.SimpleNamespace(function_calls=[FC("9", "ask_jarvis", {"command": "abrir calculadora"})]))]
        async def deny(ws, srv):
            await asyncio.sleep(0.1); req = [o for o in ws.out if isinstance(o, dict) and o["type"] == "confirm_request"][0]; ws.push_text({"type": "confirm", "id": req["id"], "ok": False})
        sess, ws, srv = self.run_flow(script, deny)
        self.assertTrue(srv._command_queue.empty()); self.assertIn("recusou", sess.resp[0].response["result"])
        async def allow(ws, srv):
            await asyncio.sleep(0.1); req = [o for o in ws.out if isinstance(o, dict) and o["type"] == "confirm_request"][0]; ws.push_text({"type": "confirm", "id": req["id"], "ok": True})
        sess, ws, srv = self.run_flow(script, allow)
        self.assertEqual(srv._command_queue.get_nowait(), "abrir calculadora")

    def test_no_confirm_without_response_is_denied(self):
        H_orig = asyncio.wait_for
        script = [R(tool_call=types.SimpleNamespace(function_calls=[FC("9", "ask_jarvis", {"command": "x"})]))]
        async def drive(ws, srv): await asyncio.sleep(0.1)
        async def fast(fut, timeout): return await H_orig(fut, 0.05)
        H.asyncio.wait_for = fast
        try: sess, ws, srv = self.run_flow(script, drive)
        finally: H.asyncio.wait_for = H_orig
        self.assertTrue(srv._command_queue.empty())

if __name__ == "__main__": unittest.main()
