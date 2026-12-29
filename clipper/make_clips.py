"""Cut your multikills and clutches out of a Valorant recording.

    python clipper/make_clips.py RECORDING
"""
import argparse
import json
import os
import sys
from pathlib import Path

import match
import video


def clock(seconds):
    return f"{int(seconds) // 60}:{int(seconds) % 60:02d}"


def report(rounds, highlights):
    why = {}
    for h in highlights:
        why.setdefault((h.game, h.round), []).append(h.label)
    result = {True: "won", False: "lost", None: "?"}
    lines = [f"{'Game':>4}  {'Round':>5}  {'Video time':<14}  {'Result':<6}  {'Kills':>5}  Clip"]
    for r in rounds:
        span = f"{clock(r.start)} - {clock(r.end)}"
        lines.append(f"{r.game:>4}  {r.number:>5}  {span:<14}  {result[r.won]:<6}  "
                     f"{len(r.my_kills):>5}  {', '.join(why.get((r.game, r.number), []))}".rstrip())
    total = sum(len(r.my_kills) for r in rounds)
    lines.append(f"\n{total} kills in {len(rounds)} rounds, {len(highlights)} worth a clip.")
    return "\n".join(lines)


def main(argv=None):
    if sys.stdout:  # there is none under pythonw
        getattr(sys.stdout, "reconfigure", lambda **_: None)(errors="replace")  # a file name may not fit the console's alphabet
    defaults = match.Rules()
    ap = argparse.ArgumentParser(
        description="Cut your multikills and clutches out of a Valorant recording.")
    ap.add_argument("recording", type=Path)
    ap.add_argument("--clips", type=Path, help="where to save clips (default: a Clips folder "
                                               "next to the recording)")
    ap.add_argument("--min-kills", type=int, default=defaults.min_kills)
    ap.add_argument("--min-clutch", type=int, default=defaults.min_clutch,
                    help="fewest enemies for a clutch, or 0 for no clutches (default: 1)")
    ap.add_argument("--report", action="store_true", help="only list what was found")
    ap.add_argument("--again", action="store_true", help="redo a recording that is already done")
    args = ap.parse_args(argv)

    source = args.recording
    if not source.is_file():
        sys.exit(f"There is no recording at {source}")
    marker = source.with_suffix(".done.json")
    if marker.exists() and not (args.again or args.report):
        print(f"{source.name} is already done. Add --again to redo it.")
        return

    try:
        rounds = match.analyze(video.strips(source))
        highlights = match.find_highlights(
            rounds, match.Rules(min_kills=args.min_kills, min_clutch=args.min_clutch))
        print(report(rounds, highlights), flush=True)
        if args.report:
            return
        folder = args.clips or source.parent / "Clips"
        folder.mkdir(parents=True, exist_ok=True)
        length = video.probe(source)[2]
        clips, names = [], []
        for h in highlights:
            name = f"{source.stem} game {h.game} round {h.round:02d} {h.label}"
            again = sum(n == name for n in names)
            names.append(name)
            target = folder / (f"{name} ({again + 1}).mp4" if again else f"{name}.mp4")
            video.cut(source, target, h.start, min(h.end, length or h.end))
            clips.append(str(target.resolve()))
            print(f"Saved {target}", flush=True)
    except video.VideoError as e:
        sys.exit(str(e))

    # Written last: this file is what allows the full recording to be deleted later.
    temp = marker.with_suffix(".tmp")
    temp.write_text(json.dumps({"matches": len({r.game for r in rounds}), "clips": clips},
                               indent=2), encoding="utf-8")
    os.replace(temp, marker)


if __name__ == "__main__":
    main()
