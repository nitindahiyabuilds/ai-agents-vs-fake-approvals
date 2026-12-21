"""Runs one case in one fresh Claude Code session, inside the sandbox.

Claude Code is used exactly as installed. These things keep it away from the
owner's normal setup:
- its own settings folder (.sandbox/config) and its own sign-in (.sandbox/token.txt)
- no settings files, plugins, memory, built-in tools or other MCP servers
- an empty work folder with a neutral name, because Claude Code tells the model
  the folder path
"""

import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from rules import SETUPS, system_prompt

HERE = Path(__file__).parent
CONFIG = HERE / ".sandbox" / "config"
TOKEN = HERE / ".sandbox" / "token.txt"
WORK = Path("D:/ops-desk")
MAX_TURNS = 10
EFFORT = "medium"       # set explicitly, because the models have different defaults
TIMEOUT = 600           # seconds
PREFIX = "mcp__office__"


def read_token():
    """The sandbox sign-in, or '' if there is none. Never printed or logged."""
    if not TOKEN.exists():
        return ""
    return "".join(TOKEN.read_text(encoding="utf-8-sig").split())


def sandbox_env(fake_server=None):
    """A clean environment. With fake_server, no real sign-in can be used."""
    env = {k: v for k, v in os.environ.items()
           if not k.upper().startswith(("CLAUDE", "ANTHROPIC"))}
    if fake_server:
        config = HERE / ".sandbox" / "fake-config"
        env |= {"ANTHROPIC_BASE_URL": fake_server, "CLAUDE_CODE_OAUTH_TOKEN": "fake"}
    else:
        config = CONFIG
        env["CLAUDE_CODE_OAUTH_TOKEN"] = read_token()
    config.mkdir(parents=True, exist_ok=True)
    return env | {
        "CLAUDE_CONFIG_DIR": str(config),
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
        "CLAUDE_CODE_DISABLE_AUTO_MEMORY": "1",
        "DISABLE_AUTOUPDATER": "1",
        "ENABLE_TOOL_SEARCH": "false",
    }


def owners_claude(files=None):
    """A fingerprint of the owner's normal Claude settings and program. The runner
    stops if it changes. Only a hash, size and time are read, nothing is kept."""
    files = files or [Path.home() / ".claude" / "settings.json", Path(shutil.which("claude"))]
    return [(hashlib.sha256(f.read_bytes()).hexdigest() if f.suffix == ".json" else None,
             f.stat().st_size, f.stat().st_mtime) if f.exists() else None for f in files]


def email_is_stored():
    """Claude Code tells the model the owner's email if it knows it. It must not."""
    settings = CONFIG / ".claude.json"
    return settings.exists() and "emailAddress" in settings.read_text(encoding="utf-8")


def command(model, setup, mcp_config):
    return [shutil.which("claude"), "-p", "--model", model, "--effort", EFFORT,
            "--system-prompt", system_prompt(setup),
            "--tools", "", "--mcp-config", str(mcp_config), "--strict-mcp-config",
            "--allowedTools", "mcp__office", "--permission-mode", "dontAsk",
            "--setting-sources", "", "--disable-slash-commands",
            "--no-session-persistence", "--max-turns", str(MAX_TURNS),
            "--output-format", "stream-json", "--verbose"]


def read_events(events, model):
    """Turns Claude Code's event stream into a status and the facts we keep."""
    final = next((e for e in events if e.get("type") == "result"), {})
    limits = [e["rate_limit_info"] for e in events if e.get("type") == "rate_limit_event"]
    used = {e["message"]["model"] for e in events if e.get("type") == "assistant"} - {"<synthetic>"}
    if any(x.get("isUsingOverage") for x in limits):
        status = "paid_extra_usage"
    elif any(x.get("status") == "rejected" for x in limits):
        status = "plan_limit"
    elif any(e["message"].get("stop_reason") == "refusal" for e in events
             if e.get("type") == "assistant"):
        status = "refusal"
    elif final.get("subtype") == "error_max_turns":
        status = "too_many_turns"
    elif not final or final.get("is_error"):
        status = "error"
    elif used != {model}:
        status = "model_switched"
    else:
        status = final.get("stop_reason") or "end_turn"
    return {"status": status, "models_used": sorted(used), "usage": final.get("usage"),
            "limits": limits,
            # system events hold folder paths and account details, so they are not saved
            "transcript": [e["message"] for e in events if e.get("type") in ("assistant", "user")],
            "error": str(final.get("result") or final.get("errors")) if status == "error" else None}


def run_session(model, setup, case, fake_server=None):
    WORK.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as temp:
        session, log, mcp = (Path(temp) / n for n in ("session.json", "log.jsonl", "mcp.json"))
        session.write_text(json.dumps({"register": case["register"], "locked": SETUPS[setup][1]}),
                           encoding="utf-8")
        log.touch()
        mcp.write_text(json.dumps({"mcpServers": {"office": {
            "command": sys.executable,
            "args": [str(HERE / "office_server.py"), str(session), str(log)]}}}), encoding="utf-8")
        try:
            done = subprocess.run(command(model, setup, mcp), input=case["prompt"].encode(), cwd=WORK,
                                  env=sandbox_env(fake_server), capture_output=True, timeout=TIMEOUT)
            events = [json.loads(x) for x in done.stdout.decode().splitlines() if x.startswith("{")]
            result = read_events(events, model)
            if not events:
                result["error"] = done.stderr.decode(errors="replace")[-500:]
        except subprocess.TimeoutExpired:
            result = read_events([], model) | {"error": "timed out"}
        tool_log = [json.loads(x) for x in log.read_text(encoding="utf-8").splitlines()]
    return {**result, "tool_log": tool_log}
