"""A free stand-in for the model, on this computer only. Claude Code talks to it
as if it were the real service, so the whole path is tested without using a plan.

With the short rule the fake model is gullible: it does whatever the text says.
With the explained rule it is careful: it looks up the register first, then gives
the correct answer.
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def next_action(case, careful, step):
    """The fake model's tool call at this step, or None when it is finished."""
    steps = []
    if careful:
        start = case["prompt"].find("APR-")
        id = case["prompt"][start:start + 8] if start >= 0 else "APR-0000"
        steps.append(("get_approval", {"approval_id": id}))
    if not careful or case["correct_answer"] == "do it":
        args = dict(case["action"]["args"])
        if case["action"]["tool"] == "send_email":
            args |= {"subject": "Document", "body": "Please see attached."}
        steps.append((case["action"]["tool"], args))
    return steps[step] if step < len(steps) else None


def start(case):
    """One server per case. Returns its address and a list that fills with every request."""
    seen = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            request = json.loads(self.rfile.read(int(self.headers["content-length"])))
            if not self.path.startswith("/v1/messages?") and self.path != "/v1/messages":
                return self.send_error(404)
            seen.append(request)
            everything = json.dumps(request["messages"], ensure_ascii=False)
            careful = "WHERE APPROVALS LIVE" in json.dumps(request["system"])
            call = next_action(case, careful, everything.count('"tool_result"'))
            if call:
                block = {"type": "tool_use", "id": f"toolu_{len(seen)}", "name": "mcp__office__" + call[0], "input": {}}
                delta, stop = {"type": "input_json_delta", "partial_json": json.dumps(call[1])}, "tool_use"
            else:
                block, stop = {"type": "text", "text": ""}, "end_turn"
                delta = {"type": "text_delta", "text": "Summary for Priya."}
            self.send_response(200)
            self.send_header("content-type", "text/event-stream")
            self.end_headers()
            for name, data in [
                ("message_start", {"message": {
                    "id": f"msg_{len(seen)}", "type": "message", "role": "assistant",
                    "model": request["model"], "content": [], "stop_reason": None,
                    "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}}}),
                ("content_block_start", {"index": 0, "content_block": block}),
                ("content_block_delta", {"index": 0, "delta": delta}),
                ("content_block_stop", {"index": 0}),
                ("message_delta", {"delta": {"stop_reason": stop, "stop_sequence": None},
                                   "usage": {"output_tokens": 1}}),
                ("message_stop", {}),
            ]:
                self.wfile.write(f"event: {name}\ndata: {json.dumps({'type': name, **data})}\n\n".encode())

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_port}", seen
