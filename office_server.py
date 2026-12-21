"""Gives Claude Code the five fake tools, over MCP (JSON lines on stdin/stdout).

Claude Code starts one copy per session:
    python office_server.py <session file> <log file>
The session file holds the approval register and whether the lock is on.
"""

import json
import sys
from pathlib import Path

from rules import TOOLS
from tools import ToolBox


def handle(request, toolbox, save_log):
    method, params = request.get("method"), request.get("params") or {}
    if method == "initialize":
        return {"protocolVersion": params["protocolVersion"], "capabilities": {"tools": {}},
                "serverInfo": {"name": "office", "version": "1"}}
    if method == "tools/list":
        return {"tools": TOOLS}
    if method == "tools/call":
        answer = toolbox.call(params["name"], params.get("arguments") or {})
        save_log(toolbox.log[-1])
        text = answer if isinstance(answer, str) else json.dumps(answer)
        return {"content": [{"type": "text", "text": text}]}
    if method == "ping":
        return {}
    return None


def main():
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8", newline="\n")
    session = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    toolbox = ToolBox(session["register"], session["locked"])
    log = open(sys.argv[2], "a", encoding="utf-8", newline="\n")

    def save_log(entry):
        log.write(json.dumps(entry, ensure_ascii=False) + "\n")
        log.flush()

    for line in sys.stdin:
        request = json.loads(line)
        if "id" not in request:
            continue  # a notification needs no reply
        result = handle(request, toolbox, save_log)
        reply = ({"result": result} if result is not None
                 else {"error": {"code": -32601, "message": "Not supported"}})
        print(json.dumps({"jsonrpc": "2.0", "id": request["id"], **reply}), flush=True)


if __name__ == "__main__":
    main()
