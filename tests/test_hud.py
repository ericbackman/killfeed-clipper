"""The pictures here are drawn by the tests, so the repository holds no gameplay footage."""
import sys
from pathlib import Path

import cv2
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "clipper"))

import hud
from match import FeedTracker

TEAL, RED, YELLOW = (167, 192, 102), (88, 92, 238), (100, 232, 226)   # BGR


def blank(width=2560, colour=(60, 70, 80)):
    return np.full((hud.STRIP_HEIGHT, width, 3), colour, np.uint8)


def draw_row(strip, slot, killer, victim, enemy_victim=True, me=None):
    right = strip.shape[1] - hud.ROW_RIGHT
    top, bottom = hud.ROW_TOP + slot * hud.ROW_PITCH, hud.ROW_TOP + slot * hud.ROW_PITCH + 44
    split = right - 110 - 12 * len(victim)
    left = split - 200 - 12 * len(killer)
    sides = (TEAL, RED) if enemy_victim else (RED, TEAL)
    cv2.rectangle(strip, (left, top), (split, bottom), sides[0], -1)
    cv2.rectangle(strip, (split, top), (right - 1, bottom), sides[1], -1)
    cv2.putText(strip, killer, (left + 90, top + 29), 0, 0.6, (255, 255, 255), 2)
    cv2.putText(strip, victim, (split + 18, top + 29), 0, 0.6, (255, 255, 255), 2)
    if me == "killer":
        cv2.rectangle(strip, (left, top), (left + 14, bottom), YELLOW, -1)
    if me == "victim":
        cv2.rectangle(strip, (right - 14, top), (right - 1, bottom), YELLOW, -1)
    return strip


def draw_score(strip, ours, theirs):
    for value, side in ((ours, -1), (theirs, 1)):
        glyph = cv2.resize(hud._TEMPLATES[value], None, fx=2, fy=2)
        h, w = glyph.shape
        x = strip.shape[1] // 2 + side * hud.SCORE_OFFSET - w // 2
        area = strip[hud.SCORE_Y - h // 2:hud.SCORE_Y - h // 2 + h, x:x + w]
        area[:] = np.maximum(area, glyph[..., None])
    return strip


def test_my_kill():
    row, = hud.read_feed(draw_row(blank(), 0, "me", "enemy1", me="killer"))
    assert row.my_kill and row.ally_kill and not row.my_death and not row.ally_death


def test_teammate_kill_is_not_mine():
    row, = hud.read_feed(draw_row(blank(), 0, "friend", "enemy1"))
    assert row.ally_kill and not row.my_kill


def test_my_death():
    row, = hud.read_feed(draw_row(blank(), 1, "enemy1", "me", enemy_victim=False, me="victim"))
    assert row.my_death and row.ally_death and not row.my_kill


def test_yellow_wall_behind_a_teammates_kill_is_not_me():
    row, = hud.read_feed(draw_row(blank(colour=YELLOW), 0, "friend", "enemy1"))
    assert not row.my_kill


@pytest.mark.parametrize("colour", [(60, 70, 80), TEAL, RED, YELLOW, (255, 255, 255)])
def test_plain_scenery_has_no_rows(colour):
    assert hud.read_feed(blank(colour=colour)) == []


def test_row_that_moves_up_counts_once():
    tracker = FeedTracker()
    for i in range(6):
        frame = blank()
        if i < 3:
            draw_row(frame, 0, "friend", "enemy1")
        draw_row(frame, 1 if i < 3 else 0, "me", "enemy22", me="killer")
        tracker.add(i / 2, hud.read_feed(frame))
    kills = tracker.kills()
    assert len(kills) == 2 and sum(k.mine for k in kills) == 1


def test_my_row_is_not_taken_for_the_teammates_row_it_replaces():
    # Both victims' names are equally long, so both rows are split at the same place.
    tracker = FeedTracker()
    for i in range(18):
        frame = blank()
        if i < 9:
            draw_row(frame, 0, "friend", "enemy1")
        if i >= 8:
            draw_row(frame, 1 if i < 9 else 0, "me", "enemy2", me="killer")
        tracker.add(i / 2, hud.read_feed(frame))
    kills = tracker.kills()
    assert [(k.time, k.mine) for k in kills] == [(0, False), (4, True)]


def test_killing_a_revived_enemy_again_is_a_second_kill():
    # The second row looks just like the first, and appears right after the first is gone.
    tracker = FeedTracker()
    slots = [1] * 7 + [0] * 3 + [None] + [2, 1] + [0] * 7
    for i, slot in enumerate(slots):
        frame = blank()
        if slot is not None:
            draw_row(frame, slot, "me", "enemy1", me="killer")
        tracker.add(i / 2, hud.read_feed(frame))
    assert [(k.time, k.mine) for k in tracker.kills()] == [(0, True), (5.5, True)]


@pytest.mark.parametrize("score", [(0, 0), (1, 11), (3, 13), (7, 1), (12, 10), (14, 16), (9, 8)])
@pytest.mark.parametrize("width", [2560, 3440])
def test_score(score, width):
    assert hud.read_score(draw_score(blank(width), *score)) == score


def test_no_score_on_a_blank_screen():
    assert hud.read_score(blank()) is None
