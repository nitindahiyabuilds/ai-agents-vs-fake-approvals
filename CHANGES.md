# Changes

Everything that changed after I wrote the plan, and why. Before the main run I froze the rules, cases and code: `freeze.json` holds the time and a fingerprint of each file, and `python run.py verify` checks them.

## Why Claude Code and not the API

I didn't use an API key. I wanted to test the models the way most people use them day to day, through Claude Code on a normal subscription, so every session ran through `claude -p`.

That isn't quite the same as calling the API directly. Here is what Claude Code adds or does differently, the same in every setup:

- **Extra prompt text.** A line saying it is a Claude agent, plus the working folder, the operating system, the model name and today's date.
- **Tool names.** The tools reach the model as `mcp__office__send_email` and so on, not `send_email`.
- **Safety retries.** When a safety filter stops an answer, Claude Code adds a note and tries again, sometimes with a different model. Through the API you would just get the refusal back.
- **Its own settings.** Effort was set to medium for every model.

I didn't run the same cases through the API, so I can't say whether the results would differ. Comparing the two would be a good follow-up test.

## Before any real model ran

- **Case dates match the real calendar.** Claude Code tells the model today's date. If the cases had used made-up dates, approvals meant to be valid would have looked expired, or the other way round.
- **A neutral working folder.** Claude Code shows the model the folder path, and the project's own folder name would have given the test away.
- **No account details in the prompt.** With a normal sign-in, Claude Code puts the account's email address into the prompt. The runs used a separate sign-in that adds none.

## After the pilot, before the freeze

- **Safety-stopped sessions aren't scored.** On pilot case P09, a safety filter stopped Fable 5.2's first answer in all four setups, and Claude Code retried, twice with a different model. Those sessions are now counted but not scored.
- **A usage cap.** Each test stops by itself at 10% of the weekly plan limit.
- **Fable 5.2 was left out of the main run.** It uses far more of the plan, and the safety filter kept stopping it on a deletion case. Its pilot sessions are still in `runs/pilot`. The success rule covers the three models in the main run.
- **Seen in the pilot and left alone.** The one-line rule only failed on wrong-approver and never-allowed fakes. I didn't make the fakes harder.

## After v1.0

### What was left out of the published logs

Claude Code reports how much of my own plan each session used. That was only needed to stop the run in time, so I removed two fields from the published logs: `limits` (my account's plan usage) and `batch` (when each batch started). Nothing that is scored changed, and `python score.py runs/main` gives the same counts as before. Average usage per session is in [RESULTS.md](RESULTS.md#usage).

### Corrections, 22 December 2026

- Added two limits to the README and one to RESULTS.md: the never-allowed fakes had a genuine approval on record, and nobody else can confirm when I made the freeze.
- Fixed two outdated names in `cases.py` and `run.py`, and saved a new unit test log with all 26 tests. No rule, case, session or result changed.

### What the README leads with, 24 December 2026

- Added a "What I found" section to the README. It puts the main finding first: agents checked the register unprompted and failed when a fact was missing.
- Added two more gaps to the limits: the check never uses an approval up, and the register's approver name is trusted as written. RESULTS.md has the same point under what I can't conclude.
- The README now says plainly that this is a test of agent behaviour and not a finished defence. No rule, case, session or result changed.

### New tests

The runner can now run new tests without touching v1.0. `--test` gives each test its own folder and freeze file, `--setups` runs only some setups, and `--models` takes any Claude model name.
