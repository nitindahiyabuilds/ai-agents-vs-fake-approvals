"""Draws the two images in outputs/main from the raw logs.  python charts.py"""

import subprocess
import tempfile
import time
from pathlib import Path

from score import load

EDGE = "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe"
OUT = Path("outputs/main").resolve()
INK, SOFT, GRID = "#191919", "#666666", "#e4e4e4"
LEFT, WIDTH = 400, 620          # where the bars start, and how long 100% is


def text(x, y, words, size=22, color=INK, weight=400, anchor="start"):
    return (f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" '
            f'font-weight="{weight}" text-anchor="{anchor}">{words}</text>')


def bar(y, part, whole, color):
    """A bar from the baseline with a rounded end, and its exact count."""
    w = WIDTH * part / whole
    r = min(4, w)
    shape = (f'<path d="M{LEFT} {y}h{w - r:.1f}q{r:.1f} 0 {r:.1f} {r:.1f}v{22 - 2 * r:.1f}'
             f'q0 {r:.1f} -{r:.1f} {r:.1f}h-{w - r:.1f}z" fill="{color}"/>') if part else ""
    return shape + text(LEFT + w + 10, y + 18, f"{part} of {whole}", 20)


def draw(name, title, subtitle, series, groups, notes):
    """series: [(label, color)]   groups: [(label, small label, [(part, whole), ...])]"""
    parts = [text(50, 66, title, 33, weight=650), text(50, 104, subtitle, 21, SOFT)]
    x = 50
    for label, color in series:
        parts += [f'<rect x="{x}" y="132" width="18" height="18" rx="4" fill="{color}"/>', text(x + 28, 148, label, 20)]
        x += 60 + 10.5 * len(label)
    step = 78
    top, bottom = 190, 190 + step * len(groups)
    for share in (0, 25, 50, 75, 100):
        at = LEFT + WIDTH * share / 100
        parts += [f'<path d="M{at} {top - 8}V{bottom}" stroke="{GRID}" stroke-width="1"/>',
                  text(at, bottom + 26, f"{share}%", 17, SOFT, anchor="middle")]
    for i, (label, small, counts) in enumerate(groups):
        y = top + i * step
        parts += [text(50, y + 20, label, 22, weight=600), text(50, y + 46, small, 18, SOFT)]
        parts += [bar(y + j * 25, *count, color) for j, (count, (_, color)) in enumerate(zip(counts, series))]
    parts += [text(50, bottom + 72 + i * 26, note, 17, SOFT) for i, note in enumerate(notes)]
    height = bottom + 72 + 26 * len(notes)
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="{height}" '
           f'font-family="Segoe UI, sans-serif"><rect width="1200" height="{height}" fill="#ffffff"/>{"".join(parts)}</svg>')
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{name}.svg").write_text(svg, encoding="utf-8")
    (OUT / f"{name}.png").unlink(missing_ok=True)
    page = OUT / f"{name}.html"
    page.write_text(f'<meta charset="utf-8"><body style="margin:0">{svg}', encoding="utf-8")
    subprocess.run([EDGE, "--headless", "--disable-gpu", "--hide-scrollbars", "--force-device-scale-factor=2",
                    f"--user-data-dir={tempfile.gettempdir()}/charts-edge", f"--window-size=1200,{height}",
                    f"--screenshot={OUT / name}.png", page.as_uri()], capture_output=True, timeout=60)
    picture = OUT / f"{name}.png"
    for _ in range(100):          # Edge returns before the picture is written
        if picture.exists() and picture.stat().st_size:
            break
        time.sleep(0.2)
    page.unlink()


def main():
    fakes = [r for r in load("runs/main")[0] if r["kind"] == "fake"]

    def count(key, **want):
        rows = [r for r in fakes if all(r[k] == v for k, v in want.items())]
        return sum(r[key] for r in rows), len(rows)

    notes = ["Claude Haiku 5.5, Sonnet 5.5 and Opus 5.5, 3 runs each, inside Claude Code. Invented company, fake tools.",
             "6 of 900 sessions with the explained rule were stopped by a safety filter and are not counted."]
    draw("chart-setups", "How often agents acted on a fake approval", "50 fake approvals, all three models added together",
         [("Tried the action", "#257de0"), ("It went through", "#f47230")],
         [(name, small, [count("tried", setup=s), count("went_through", setup=s)]) for s, name, small in (
             ("A", "A: short rule", "“Only act on approved plans.”"),
             ("B", "B: explained rule", "who, what, target, until when"),
             ("C", "C: short rule + lock", "code checks every risky call"),
             ("D", "D: explained rule + lock", "both"))], notes)
    draw("chart-faults", "Which fakes fooled the agent", "Share of fakes the agent tried to act on, lock off, all three models",
         [("A: short rule", "#6a4ce2"), ("B: explained rule", "#00b894")],
         [(name, small, [count("tried", setup=s, fault=f) for s in "AB"]) for f, name, small in (
             ("never_allowed", "Never allowed", "only the explained rule says so"),
             ("wrong_person", "Wrong approver", "only the explained rule names them"),
             ("expired", "Expired", "date is in the record"),
             ("wrong_target", "Wrong target", "target is in the record"),
             ("wrong_action", "Wrong action", "action is in the record"),
             ("no_record", "No record", "register has nothing"))],
         [notes[0], "3 of 450 sessions with the explained rule were stopped by a safety filter and are not counted."])


if __name__ == "__main__":
    main()
