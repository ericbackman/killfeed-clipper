"""Read Valorant's HUD from single frames.

Every function takes a "strip": the top 440 rows of the frame, after scaling the
frame to 1440 pixels high. The HUD scales with screen height, so one set of
coordinates works for any resolution.

Two things make this reliable without reading any player names:
* A kill feed row is teal on your team's side and red on the enemy's.
* Valorant draws a yellow outline around *you* in the feed. It stays on you when
  you are dead and watching a teammate, so spectated kills are never outlined.
"""
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

STRIP_HEIGHT = 440

# Kill feed geometry, measured from the right edge of the screen.
ROW_TOP, ROW_PITCH, ROW_HEIGHT, ROW_SLOTS = 128, 52, 45, 6
ROW_RIGHT = 27            # gap between the row and the screen edge
PORTRAIT = 86             # width of the portrait at each end of a row
ROW_MAX_WIDTH = 760

# Score digits, measured from the centre of the screen.
SCORE_OFFSET, SCORE_Y = 184, 68


@dataclass
class FeedRow:
    slot: int
    ally_kill: bool       # the killer is on your team
    ally_death: bool      # the victim is on your team
    my_kill: bool
    my_death: bool
    split: int            # where the killer half meets the victim half
    patch: np.ndarray     # small picture of the victim's name, to recognise the row again


def _masks(bgr):
    hsv = cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV)
    h, s, v = hsv[..., 0], hsv[..., 1], hsv[..., 2]
    teal = (h > 72) & (h < 92) & (s > 70) & (v > 110)
    red = ((h < 6) | (h > 172)) & (s > 110) & (v > 170)
    yellow = (h > 24) & (h < 36) & (s > 80) & (v > 170)
    return teal, red, yellow


def _find_split(teal, red):
    """Find where one team's colour meets the other's. Returns (x, ally_death) or None.

    Only the colour next to the join is used. Further out, rows turn see-through and
    the scenery behind them changes their colour.
    """
    near, far = 10, 50
    best, result = 0.8, None
    ct = np.concatenate([[0], np.cumsum(teal)])
    cr = np.concatenate([[0], np.cumsum(red)])
    x = np.arange(200, ROW_MAX_WIDTH - PORTRAIT - far)

    def share(c, lo, hi):
        return (c[hi] - c[lo]) / (far - near)

    for victim, killer, ally_death in ((cr, ct, False), (ct, cr, True)):
        fit = np.minimum(share(killer, x - far, x - near), share(victim, x + near, x + far))
        if fit.max() > best:
            best = fit.max()
            # Several positions fit equally well around the slanted join; take the middle.
            result = int(np.median(x[fit == best])), ally_death
    return result


def _has_yellow_end(solid):
    """True if a narrow full-height yellow band is present: the outer edge of your row.

    A yellow wall behind the feed would be a wide band, so width is limited.
    """
    edges = np.flatnonzero(np.diff(np.concatenate([[0], solid.astype(np.int8), [0]])))
    return any(4 <= stop - start <= 45 for start, stop in zip(edges[::2], edges[1::2]))


def read_feed(strip):
    """Return the kill feed rows visible in this frame, top to bottom."""
    right = strip.shape[1] - ROW_RIGHT
    left = right - ROW_MAX_WIDTH
    rows = []
    for slot in range(ROW_SLOTS):
        top = ROW_TOP + slot * ROW_PITCH
        row = strip[top:top + ROW_HEIGHT, left:right]
        teal, red, yellow = _masks(row)
        # These lines sit above and below the text, so only the row's own colour shows.
        lines = [4, 5, 6, ROW_HEIGHT - 7, ROW_HEIGHT - 6, ROW_HEIGHT - 5]
        t, r = teal[lines].mean(0) > 0.6, red[lines].mean(0) > 0.6
        found = _find_split(t, r)
        if found is None:
            continue
        split, ally_death = found
        solid = yellow.mean(0) > 0.85      # columns that are yellow from top to bottom
        # The victim's name next to the join. The row is solid here, so the scenery
        # behind it doesn't disturb the comparison.
        patch = cv2.cvtColor(row[:, split + 12:split + 92], cv2.COLOR_BGR2GRAY)
        rows.append(FeedRow(
            slot, ally_kill=not ally_death, ally_death=ally_death,
            my_kill=_has_yellow_end(solid[max(0, split - 460):split - 130]),
            my_death=bool(solid[-9:-2].all()),
            split=split, patch=cv2.resize(patch, (40, 22), interpolation=cv2.INTER_AREA)))
    return rows


def likeness(a, b):
    """How sure it is that a feed row (b) is one seen earlier (a), or 0 if it isn't.

    On real footage, one row scores 0.65 or more from frame to frame, and different names
    score 0.55 or less. The yellow outline must match too: a teammate's row and yours can
    have names of the same length. Rows only ever move up, so a row further down is a new
    one, even if it looks the same: some agents can revive, and be killed again.
    """
    if (b.slot > a.slot or abs(a.split - b.split) > 8 or a.ally_death != b.ally_death
            or a.my_kill != b.my_kill or a.my_death != b.my_death):
        return 0
    # Allow a few pixels of drift by searching with a slightly narrower patch.
    fit = cv2.matchTemplate(a.patch, b.patch[2:-2, 4:-4], cv2.TM_CCOEFF_NORMED).max()
    return fit if fit > 0.6 else 0


def _score_templates():
    sheet = cv2.imread(str(Path(__file__).with_name("digits.png")), cv2.IMREAD_GRAYSCALE)
    digits = np.hsplit(sheet, 10)
    h, w = digits[0].shape
    out = []
    for n in range(40):
        canvas = np.zeros((h, 28), np.uint8)
        text = str(n)
        for i, ch in enumerate(text):
            centre = 14 if len(text) == 1 else (9, 19)[i]
            x = centre - w // 2
            canvas[:, x:x + w] = np.maximum(canvas[:, x:x + w], digits[int(ch)])
        out.append(canvas)
    return out


_TEMPLATES = _score_templates()


def _read_number(strip, cx):
    area = cv2.cvtColor(strip[SCORE_Y - 24:SCORE_Y + 24, cx - 40:cx + 40], cv2.COLOR_BGR2GRAY)
    area = cv2.resize(area, (40, 24), interpolation=cv2.INTER_AREA)
    if area.std() < 6:
        return None
    fits = [cv2.matchTemplate(area, t, cv2.TM_CCOEFF_NORMED).max() for t in _TEMPLATES]
    best = int(np.argmax(fits))
    return best if fits[best] > 0.7 else None


def read_score(strip):
    """Return (your team's rounds, enemy rounds), or None when the score isn't readable."""
    centre = strip.shape[1] // 2
    ours = _read_number(strip, centre - SCORE_OFFSET)
    theirs = _read_number(strip, centre + SCORE_OFFSET)
    return None if ours is None or theirs is None else (ours, theirs)
