"""Ask the common settings in plain words and save them to config.toml. Run by settings.bat."""
import os
import re
from pathlib import Path

from settings import CONFIG_FILE, load


def ask_number(question: str, now: int, highest: int, ask=input) -> int:
    while True:
        answer = ask(f"{question}\n  Now: {now}. Type a number, or press Enter to keep it: ").strip()
        if not answer:
            return now
        if answer.isascii() and answer.isdigit() and 1 <= int(answer) <= highest:
            return int(answer)
        print(f"  Please type a whole number from 1 to {highest}.\n")


def ask_yes_no(question: str, now: bool, ask=input) -> bool:
    while True:
        answer = ask(f"{question}\n  Now: {'yes' if now else 'no'}. "
                     "Type yes or no, or press Enter to keep it: ").strip().lower()
        if not answer:
            return now
        if answer in ("y", "yes", "n", "no"):
            return answer.startswith("y")
        print("  Please type yes or no.\n")


def with_values(text: str, values: dict[str, int | bool]) -> str:
    """Change settings in the file's text and leave everything else, notes included, alone."""
    for name, value in values.items():
        written = str(value).lower()  # Python's True is true in TOML
        text, found = re.subn(rf"(?m)^([ \t]*{name}[ \t]*=[ \t]*)[^#\s]+", rf"\g<1>{written}", text)
        if not found:
            text = f"{text.rstrip()}\n\n{name} = {written}\n"
    return text


def save(path: Path, values: dict[str, int | bool]) -> None:
    """Check the new file before it replaces the old one."""
    draft = path.with_suffix(".new.toml")
    try:
        draft.write_text(with_values(path.read_text(encoding="utf-8-sig"), values), encoding="utf-8")
        load(draft)
        os.replace(draft, path)
    finally:
        draft.unlink(missing_ok=True)


def main(path: Path = CONFIG_FILE, ask=input) -> None:
    now = load(path)
    print("Killfeed Clipper settings\n")
    kills = ask_number("How many kills in one round make a clip?\n"
                       "  1 = every kill, 3 = triple kills and better, 5 = only aces",
                       now.clip_kills, 5, ask)
    print()
    clutches = ask_yes_no("Also clip the clutches you win, however few kills they had?",
                          now.clip_clutches, ask)
    print()
    keep = ask_number("How many games of full recordings should stay on your PC?\n"
                      "  Each game takes about 6 to 13 GB. Your clips are always kept.",
                      now.keep_matches, 1000, ask)
    save(path, {"clip_kills": kills, "clip_clutches": clutches, "keep_matches": keep})
    print("\nSaved. This is used from the next time you close Valorant.")
    if keep < now.keep_matches:
        print(f"Recordings older than your last {keep} games will be deleted then.")


if __name__ == "__main__":
    try:
        main()
    except (EOFError, KeyboardInterrupt):
        print("\nNothing was changed.")
