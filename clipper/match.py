"""Turn frame-by-frame HUD readings into rounds, kills and highlights."""
from dataclasses import dataclass, field

import hud

ROUND_END_TAIL = 7      # seconds between the score changing and the next buy phase
ROW_GAP = 2             # a feed row unseen for this long is gone
MIN_SIGHTINGS = 3       # ignore anything seen in fewer frames than this


@dataclass
class Rules:
    min_kills: int = 3            # keep rounds with at least this many of your kills
    min_clutch: int = 1           # 1 keeps won 1v1s, 2 keeps only 1v2 and harder, 0 turns it off
    before: float = 8             # seconds kept before the first key moment
    after: float = 5              # seconds kept after the last one


@dataclass
class Kill:
    time: float
    ally_death: bool
    mine: bool                    # you got the kill
    my_death: bool


@dataclass
class Round:
    game: int                     # 1 for the first game in the recording
    number: int
    start: float
    end: float
    won: bool | None              # None if the score never changed, e.g. after a surrender
    kills: list[Kill] = field(default_factory=list)

    @property
    def my_kills(self):
        return [k.time for k in self.kills if k.mine]


@dataclass
class Highlight:
    game: int
    round: int
    label: str
    start: float
    end: float


class FeedTracker:
    """Follows each feed row while it is on screen, so that it counts once."""

    def __init__(self):
        self._tracks = []

    def add(self, time, rows):
        free = [t for t in self._tracks if time - t["last"] <= ROW_GAP]
        # Best matches first, so a row that moved up isn't given to the row it replaced.
        pairs = [(hud.likeness(t["row"], row), i, j)
                 for i, t in enumerate(free) for j, row in enumerate(rows)]
        matched = {}    # row number: track number
        for score, i, j in sorted(pairs, reverse=True):
            if score and j not in matched and i not in matched.values():
                matched[j] = i
        for j, row in enumerate(rows):
            if j in matched:
                track = free[matched[j]]
            else:
                track = {"first": time, "seen": 0, "kill": 0, "death": 0}
                self._tracks.append(track)
            track.update(last=time, row=row)
            track["seen"] += 1
            track["kill"] += row.my_kill
            track["death"] += row.my_death

    def kills(self):
        return [Kill(t["first"], t["row"].ally_death,
                     mine=t["kill"] * 2 > t["seen"] and not t["row"].ally_death,
                     my_death=t["death"] * 2 > t["seen"] and t["row"].ally_death)
                for t in self._tracks if t["seen"] >= MIN_SIGHTINGS]


def build_rounds(scores, kills):
    """scores: [(time, (ours, theirs) or None)]. Returns every round in the recording."""
    rounds, game, current, start, last_seen = [], 0, None, 0.0, 0.0
    previous = None

    def leftover():
        # Kills after the last score change: a surrender, or a recording that stopped early.
        if current and any(start <= k.time <= last_seen + ROW_GAP for k in kills):
            rounds.append(Round(game, sum(current) + 1, start, last_seen + ROW_GAP, None))

    readable = [(t, s) for t, s in scores if s]
    for time, score in readable:
        # A score must be read twice in a row before it counts.
        first, previous = previous, (time, score)
        if first is None or first[1] != score:
            continue
        time = first[0]
        if current is None or sum(score) < sum(current):
            leftover()
            game, current, start = game + 1, score, time
        elif score != current:
            ours, theirs = score[0] - current[0], score[1] - current[1]
            if ours < 0 or theirs < 0:
                continue
            won = None if ours and theirs else ours > 0
            rounds.append(Round(game, sum(score), start, time + ROUND_END_TAIL, won))
            current, start = score, time + ROUND_END_TAIL
        last_seen = max(last_seen, previous[0])
    leftover()
    for r in rounds:
        r.kills = sorted((k for k in kills if r.start <= k.time < r.end), key=lambda k: k.time)
    return rounds


def find_clutch(rnd):
    """Return (enemies left, time) for the moment you became last alive, or None."""
    allies = enemies = 0
    for k in rnd.kills:
        if k.my_death:
            return None
        allies += k.ally_death
        enemies += not k.ally_death
        if allies == 4:
            return (5 - enemies, k.time) if enemies < 5 else None
    return None


def _kill_groups(mine, rules):
    """Split one or two kills that are far apart, so "clip every kill" gives short clips.

    Three kills or more stay together: the whole round is the highlight.
    """
    if rules.min_kills > 1 or len(mine) != 2 or mine[1] - mine[0] <= rules.before + rules.after:
        return [mine]
    return [[t] for t in mine]


def find_highlights(rounds, rules):
    """Pick the moments to clip. Clips never share footage: ones that would are joined."""
    out = []
    for r in rounds:
        found = []
        mine = r.my_kills
        if len(mine) >= rules.min_kills:
            for group in _kill_groups(mine, rules):
                found.append(("Ace" if len(group) >= 5 else f"{len(group)}K", group[0], group[-1]))
        clutch = find_clutch(r) if r.won and rules.min_clutch else None
        if clutch and clutch[0] >= rules.min_clutch:
            # Run to the end of the round, so a defuse that wins it is included.
            found.append((f"1v{clutch[0]} clutch", clutch[1], r.end - ROUND_END_TAIL))
        clips = []
        for label, first, last in sorted(found, key=lambda f: f[1]):
            start, end = max(0.0, first - rules.before), last + rules.after
            if clips and start < clips[-1].end:
                clips[-1].label += f" + {label}"
                clips[-1].end = max(clips[-1].end, end)
            else:
                clips.append(Highlight(r.game, r.number, label, start, end))
        out += clips
    return out


def analyze(frames):
    """Read (seconds, strip) pairs and return the rounds played."""
    tracker, scores, next_score = FeedTracker(), [], 0.0
    for time, strip in frames:
        tracker.add(time, hud.read_feed(strip))
        if time >= next_score:
            scores.append((time, hud.read_score(strip)))
            next_score = time + 1
    return build_rounds(scores, tracker.kills())
