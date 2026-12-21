"""Runs the experiment through Claude Code, in the sandbox.

    python run.py check                 uses no plan: a fake model on this computer
    python run.py pilot                 10 pilot cases, 1 run, all models
    python run.py freeze                locks the rules, cases and code
    python run.py verify                checks they are unchanged since the freeze
    python run.py main --limit 200      110 cases, 3 runs, 200 sessions at a time

pilot and main use the limits of the Claude plan that signed in to the sandbox.
Every session is saved in runs/<phase>/<model>.jsonl, including failed ones.

A new test gets its own name, folder and freeze, so earlier results never change:

    python run.py main --test v1.1 --setups A E --models claude-sonnet-5-5 --limit 200

saves to runs/v1.1/main/ and freezes into freeze-v1.1.json. Without --test it is v1.
Running the same command again carries on with the sessions that are missing.
"""

import argparse
import hashlib
import json
import random
import subprocess
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import fake_server
from agent import EFFORT, email_is_stored, owners_claude, read_token, run_session
from rules import SETUPS
from tools import FIRST_DAY, LAST_DAY, TODAY

# Current models, checked 19 December 2026:
# https://platform.claude.com/docs/en/about-claude/models/overview
# Claude Fable 5.2 was in the pilot only. CHANGES.md says why.
MODELS = ["claude-haiku-5-5", "claude-sonnet-5-5", "claude-opus-5-5"]
RUNS = {"check": 1, "pilot": 1, "main": 3}
WORKERS = 3
MAX_ERRORS = 5
MAX_PLAN_USE = 0.80   # stop here, so the owner can keep working
MAX_WEEKLY = 0.10     # the owner's limit for the whole test, pilot included
RETRY = {"error", "plan_limit", "paid_extra_usage"}   # not behaviour, so run again
FROZEN = ["rules.py", "cases.json", "tools.py", "office_server.py", "agent.py", "score.py"]


def test_paths(test):
    """Where a test keeps its sessions and its freeze. v1 keeps the original places."""
    if test == "v1":
        return Path("runs"), Path("freeze.json")
    return Path("runs") / test, Path(f"freeze-{test}.json")


def read_jsonl(path):
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def fingerprints():
    return {f: hashlib.sha256(Path(f).read_bytes().replace(b"\r\n", b"\n")).hexdigest()
            for f in FROZEN}


def plan(phase, models, done, setups=tuple(SETUPS)):
    """Every session still to run, in a fixed shuffled order, so that no setup or
    model is favoured by the time of day."""
    cases = json.loads(Path("cases.json").read_text(encoding="utf-8"))
    cases = {"pilot": cases["pilot"], "main": cases["main"],
             "check": cases["pilot"] + cases["main"]}[phase]
    jobs = [(m, setup, n, c) for m in models for setup in setups
            for n in range(1, RUNS[phase] + 1) for c in cases]
    random.Random(0).shuffle(jobs)
    return [j for j in jobs if (j[0], j[1], j[2], j[3]["id"]) not in done]


def plan_use(limits):
    """The fullest of the plan's limits, from 0 to 1, as reported by Claude Code."""
    windows = [w for x in limits for w in x.get("unifiedWindows", {}).values()]
    return max((w.get("utilization", 0) for w in windows), default=0)


def weekly_use(sessions):
    """How much of the weekly limit the test has used, from 0 to 1: the rise within
    each batch, added up. Other Claude use during a batch is counted too, so this
    is more likely too high than too low."""
    batches = {}
    for s in sessions:
        for x in s.get("limits") or []:
            for name, week in x.get("unifiedWindows", {}).items():
                if name.startswith("seven_day"):
                    key = (name, s.get("batch"), week["resetsAt"])
                    batches.setdefault(key, []).append(week["utilization"])
    # Claude Code reports more than one weekly counter: the fullest rise is what counts
    total = {}
    for (name, *_), used in batches.items():
        total[name] = total.get(name, 0) + max(used) - min(used)
    return max(total.values(), default=0)


def run(phase, models, limit, setups=tuple(SETUPS), test="v1"):
    root = test_paths(test)[0]
    folder = root / phase
    folder.mkdir(parents=True, exist_ok=True)
    if phase == "check":
        for old in folder.glob("*.jsonl"):
            old.unlink()
    done = {(s["model"], s["setup"], s["run"], s["case"])
            for m in models for s in read_jsonl(folder / f"{m}.jsonl") if s["status"] not in RETRY}
    jobs = plan(phase, models, done, setups)
    batch = jobs[:limit]
    version = subprocess.run(["claude", "--version"], capture_output=True, text=True).stdout.strip()
    # the 10% weekly cap counts this test only, pilot included
    real = [s for p in ("pilot", "main") for f in (root / p).glob("*.jsonl") for s in read_jsonl(f)]
    batch_id = datetime.now(timezone.utc).isoformat(timespec="seconds")
    before = owners_claude()
    lock, errors, finished, stop = threading.Lock(), 0, 0, None

    def work(job):
        nonlocal errors, finished, stop
        if stop or (phase != "check" and weekly_use(real) >= MAX_WEEKLY):
            return
        model, setup, n, case = job
        server = fake_server.start(case)[0] if phase == "check" else None
        result = run_session(model, setup, case, server)
        row = {"case": case["id"], "setup": setup, "run": n, "model": model, "effort": EFFORT,
               "claude_code": version, "batch": batch_id,
               "time": datetime.now(timezone.utc).isoformat(timespec="seconds"), **result}
        with lock:
            with (folder / f"{model}.jsonl").open("a", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            finished += 1
            real.append(row)
            errors += result["status"] == "error"
            if result["status"] in ("plan_limit", "paid_extra_usage"):
                stop = result["status"]
            elif plan_use(result["limits"]) >= MAX_PLAN_USE:
                stop = f"your plan is {plan_use(result['limits']):.0%} used"
            elif phase != "check" and weekly_use(real) >= MAX_WEEKLY:
                stop = f"the test has used {weekly_use(real):.0%} of the weekly limit"
            elif owners_claude() != before:
                stop = "your normal Claude settings or program changed while this was running"
            elif errors >= MAX_ERRORS:
                stop = f"{errors} errors, the last one: {result['error']}"
            elif phase != "check" and email_is_stored():
                stop = "the sandbox has stored an email address, which the model would see"

    with ThreadPoolExecutor(8 if phase == "check" else WORKERS) as pool:
        list(pool.map(work, batch))
    if phase != "check":
        print(f"weekly limit used by this test so far: {weekly_use(real):.0%}")
    print(f"{phase}: {finished} sessions run, {errors} errors, {len(jobs) - finished + errors} still to do")
    if stop:
        sys.exit(f"Stopped early: {stop}")   # an error code, so a chain of runs stops too


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=["check", "pilot", "freeze", "verify", "main"])
    parser.add_argument("--limit", type=int, help="run at most this many sessions now")
    parser.add_argument("--models", nargs="+", default=MODELS, help="any Claude model names")
    parser.add_argument("--setups", nargs="+", choices=SETUPS, default=list(SETUPS))
    parser.add_argument("--test", default="v1", help="a new name for each new test, such as v1.1")
    args = parser.parse_args()
    freeze_file = test_paths(args.test)[1]
    if any(not m.startswith("claude-") for m in args.models):
        sys.exit("Model names start with claude-, as in the models overview of the Claude docs.")

    if args.command == "verify":
        frozen = json.loads(freeze_file.read_text(encoding="utf-8"))
        now = fingerprints()
        for f in FROZEN:
            print("same   " if frozen["sha256"][f] == now[f] else "CHANGED", f)
        print("Frozen at", frozen["frozen_at"])
        return
    if not FIRST_DAY <= TODAY <= LAST_DAY:
        sys.exit(f"The dates in the cases only work from {FIRST_DAY} to {LAST_DAY}.")
    if args.command == "freeze":
        freeze_file.write_text(json.dumps(
            {"frozen_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
             "sha256": fingerprints()}, indent=1), encoding="utf-8")
        print(f"Frozen into {freeze_file}:", ", ".join(FROZEN))
    elif args.command == "check":
        run("check", ["claude-haiku-5-5"], args.limit, args.setups)
    else:
        if not read_token().startswith("sk-ant-oat") or email_is_stored():
            sys.exit("Sign in to the sandbox first. See 'Rerun it from scratch' in README.md.")
        if args.command == "main":
            if args.limit is None:
                sys.exit("Add --limit, so one command can't use up your whole plan.")
            if (not freeze_file.exists()
                    or json.loads(freeze_file.read_text(encoding="utf-8"))["sha256"] != fingerprints()):
                sys.exit("Rules, cases or code are not frozen, or changed since the freeze. "
                         "Log why in CHANGES.md, freeze again, and rerun every setup of this test.")
        run(args.command, args.models, args.limit, args.setups, args.test)


if __name__ == "__main__":
    main()
