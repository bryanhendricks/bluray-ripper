from bdrip.backends.libbluray import parse_bd_list_titles
from bdrip.heuristics import detect_main_feature, duplicate_map, play_all_numbers, titles_over
from bdrip.models import Title


def T(number, minutes, clips=(), chapters=10, audio=2):
    return Title(number=number, id=str(number), duration=minutes * 60, clips=tuple(clips),
                 chapters=chapters, audio_count=audio)


def test_movie_disc_picks_longest_and_collapses_duplicate(fixture):
    titles = parse_bd_list_titles(fixture("bd_list_titles_movie.txt"))
    assert duplicate_map(titles) == {2: 1}
    mf = detect_main_feature(titles)
    assert mf.title.number == 1
    assert not mf.ambiguous


def test_decoy_disc_is_ambiguous(fixture):
    titles = parse_bd_list_titles(fixture("bd_list_titles_decoys.txt"))
    mf = detect_main_feature(titles)
    assert mf.ambiguous
    assert len(mf.contenders) == 8
    assert "decoy" in mf.reason
    assert mf.title is not None


def test_same_clips_different_order_flagged():
    titles = [T(1, 100, ["1", "2"]), T(2, 100, ["2", "1"])]
    mf = detect_main_feature(titles)
    assert mf.ambiguous
    assert "different order" in mf.reason


def test_extended_cut_well_apart_is_not_ambiguous():
    titles = [T(1, 120, ["1"]), T(2, 135, ["2"])]
    mf = detect_main_feature(titles)
    assert not mf.ambiguous and mf.title.number == 2


def test_two_cuts_close_in_length_are_ambiguous_and_ranked():
    titles = [T(1, 120, ["1"], chapters=12), T(2, 121, ["2"], chapters=24)]
    mf = detect_main_feature(titles)
    assert mf.ambiguous
    assert mf.title.number == 2  # more chapters wins the suggestion


def test_only_short_titles_still_gives_a_guess():
    mf = detect_main_feature([T(1, 5), T(2, 9)], min_length=20 * 60)
    assert mf.title.number == 2


def test_empty_disc():
    mf = detect_main_feature([])
    assert mf.title is None and mf.ambiguous


def test_tv_disc_all_skips_play_all(fixture):
    titles = parse_bd_list_titles(fixture("bd_list_titles_tv.txt"))
    assert play_all_numbers(titles) == {1}
    picked = titles_over(titles, 20 * 60)
    assert [t.number for t in picked] == [2, 3, 4, 5]


def test_titles_without_clip_info_never_deduped():
    titles = [T(1, 44), T(2, 44)]
    assert [t.number for t in titles_over(titles, 20 * 60)] == [1, 2]
