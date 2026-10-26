from bdrip.backends.libbluray import parse_bd_list_titles
from bdrip.heuristics import detect_main_feature, duplicate_map, play_all_numbers, titles_over
from bdrip.models import Title


def T(number, minutes, clips=(), chapters=10, audio=2, clip_count=None):
    return Title(number=number, id=str(number), duration=minutes * 60, clips=tuple(clips),
                 chapters=chapters, audio_count=audio, clip_count=clip_count)


def test_movie_disc_picks_longest(fixture):
    mf = detect_main_feature(parse_bd_list_titles(fixture("bd_list_titles_movie.txt")))
    assert mf.title.number == 1
    assert not mf.ambiguous


def test_identical_clip_sequence_collapses_duplicate():
    titles = [T(1, 130, ["55"]), T(2, 130, ["55"]), T(3, 12, ["100"])]
    assert duplicate_map(titles) == {2: 1}
    mf = detect_main_feature(titles)
    assert mf.title.number == 1 and not mf.ambiguous


def test_hint_orders_ambiguous_contenders():
    titles = [T(1, 120, chapters=24), T(2, 121, chapters=12)]
    assert detect_main_feature(titles).title.number == 1
    mf = detect_main_feature(titles, hint=2)
    assert mf.ambiguous and mf.title.number == 2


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


def test_tv_disc_all_skips_play_all_by_duration(fixture):
    titles = parse_bd_list_titles(fixture("bd_list_titles_tv.txt"))
    assert play_all_numbers(titles) == {1}
    picked = titles_over(titles, 20 * 60)
    assert [t.number for t in picked] == [2, 3, 4, 5]


def test_tv_disc_all_skips_play_all_by_clip_ids():
    titles = [T(1, 176, ["11", "12", "13", "14"])] + [T(n, 44, [str(9 + n)]) for n in (2, 3, 4, 5)]
    assert play_all_numbers(titles) == {1}


def test_duration_play_all_needs_matching_clip_count():
    # 3 clips can't be made from two 1-clip titles, even though the durations add up
    titles = [T(1, 88, clip_count=3), T(2, 44, clip_count=1), T(3, 44, clip_count=1)]
    assert play_all_numbers(titles) == set()
    titles[0].clip_count = 2
    assert play_all_numbers(titles) == {1}


def test_duration_play_all_ignores_unrelated_long_title():
    titles = [T(1, 126, clip_count=1), T(2, 60, clip_count=1), T(3, 66, clip_count=1)]
    assert play_all_numbers(titles) == set()  # a single-clip title is never a play-all


def test_menu_loop_is_never_the_main_feature():
    loop = T(1, 137, clip_count=408, chapters=816)
    feature = T(2, 126, clip_count=1, chapters=15)
    mf = detect_main_feature([loop, feature])
    assert mf.title is feature and not mf.ambiguous


def test_titles_without_clip_info_never_deduped():
    titles = [T(1, 44), T(2, 44)]
    assert [t.number for t in titles_over(titles, 20 * 60)] == [1, 2]
