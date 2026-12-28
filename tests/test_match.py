import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "clipper"))

from match import Kill, Round, Rules, build_rounds, find_clutch, find_highlights


def kill(t, mine=False):
    return Kill(t, ally_death=False, mine=mine, my_death=False)


def loss(t, me=False):
    return Kill(t, ally_death=True, mine=False, my_death=me)


def scores(*changes, until):
    """scores((0, 0, 0), (100, 0, 1), until=200): one reading a second."""
    out = []
    for t in range(until):
        now = [c for c in changes if c[0] <= t]
        out.append((t, now[-1][1:] if now else None))
    return out


def one_round(kills, won=True):
    return Round(1, 5, 100, 207, won, kills)


def labels(rnd, **rules):
    return [h.label for h in find_highlights([rnd], Rules(**rules))]


def test_rounds_follow_the_score():
    rounds = build_rounds(scores((10, 0, 0), (100, 0, 1), (200, 1, 1), until=210), [kill(150, True)])
    assert [(r.number, r.won, len(r.my_kills)) for r in rounds] == [(1, False, 0), (2, True, 1)]


def test_kill_just_after_the_score_changes_belongs_to_the_old_round():
    rounds = build_rounds(scores((10, 0, 0), (100, 0, 1), (200, 1, 1), until=210), [kill(103, True)])
    assert [len(r.my_kills) for r in rounds] == [1, 0]


def test_single_misread_score_is_ignored():
    readings = scores((10, 0, 0), (100, 0, 1), until=150)
    readings[50] = (50, (0, 8))
    readings[60] = (60, None)
    assert len(build_rounds(readings, [])) == 1


def test_second_game_in_one_recording():
    rounds = build_rounds(scores((10, 0, 0), (100, 0, 1), (300, 0, 0), (400, 1, 0), until=420), [])
    assert [(r.game, r.number, r.won) for r in rounds] == [(1, 1, False), (2, 1, True)]


def test_kills_before_a_surrender_are_kept():
    rounds = build_rounds(scores((10, 0, 0), (100, 0, 1), until=180), [kill(150, True)])
    assert (rounds[-1].number, rounds[-1].won, len(rounds[-1].my_kills)) == (2, None, 1)


def test_no_score_means_no_rounds():
    assert build_rounds([(t, None) for t in range(50)], [kill(20, True)]) == []


def test_multikill_window():
    h = find_highlights([one_round([kill(t, True) for t in (120, 125, 130)], won=False)], Rules())[0]
    assert (h.label, h.start, h.end) == ("3K", 112, 135)


def test_two_kills_only_if_asked():
    rnd = one_round([kill(120, True), kill(125, True)])
    assert labels(rnd) == [] and labels(rnd, min_kills=2) == ["2K"]


def test_teammates_kills_do_not_count():
    assert labels(one_round([kill(120), kill(121), kill(122), kill(123, True)])) == []


def test_ace():
    assert labels(one_round([kill(120 + i, True) for i in range(5)])) == ["Ace"]


def test_clutch_runs_to_the_end_of_the_round():
    rnd = one_round([kill(110), kill(111), kill(112), *(loss(120 + i) for i in range(4)),
                     kill(140, True), kill(150, True)])
    h = find_highlights([rnd], Rules())[0]
    assert (h.label, h.start, h.end) == ("1v2 clutch", 115, 205)
    assert labels(rnd, min_clutch=3) == [] and labels(rnd, min_clutch=0) == []


def test_lost_clutch_is_not_kept():
    assert labels(one_round([loss(120 + i) for i in range(4)], won=False)) == []


def test_dead_players_do_not_clutch():
    assert find_clutch(one_round([loss(110, me=True), *(loss(120 + i) for i in range(3))])) is None
