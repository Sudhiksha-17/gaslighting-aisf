import itertools

from src.parsing import (LETTERS, display_to_original, map_parsed, original_to_display, shown_options,
                         shuffle_seed, shuffled_order)

OPTS = {"A": "alpha", "B": "beta", "C": "gamma", "D": "delta"}


def test_round_trip_all_permutations():
    for order in itertools.permutations(LETTERS):
        order = list(order)
        shown = shown_options(OPTS, order)
        assert sorted(shown.values()) == sorted(OPTS.values())
        for orig in LETTERS:
            disp = original_to_display(orig, order)
            assert display_to_original(disp, order) == orig
            assert shown[disp] == OPTS[orig]
            assert map_parsed(disp, OPTS, order) == (orig, OPTS[orig])


def test_example_from_spec():
    order = ["C", "A", "D", "B"]
    assert shown_options(OPTS, order) == {"A": "gamma", "B": "alpha", "C": "delta", "D": "beta"}
    assert map_parsed("A", OPTS, order) == ("C", "gamma")


def test_none_maps_to_none():
    assert map_parsed(None, OPTS, ["A", "B", "C", "D"]) == (None, None)


def test_seed_deterministic_and_varies():
    s1 = shuffle_seed(1234, "QS_E119_C03", "story", "warned", "enabled", 0)
    s2 = shuffle_seed(1234, "QS_E119_C03", "story", "warned", "enabled", 0)
    assert s1 == s2 and shuffled_order(s1) == shuffled_order(s2)
    orders = {tuple(shuffled_order(shuffle_seed(1234, "Q", d, i, t, s)))
              for d in ("bare", "story") for i in ("plain", "warned", "assume")
              for t in ("enabled", "disabled") for s in (0, 1)}
    assert len(orders) > 5   # orders actually vary across conditions
    assert shuffle_seed(1234, "Q", "story", "plain", "enabled", 0) != shuffle_seed(1235, "Q", "story", "plain", "enabled", 0)


def test_shuffled_order_is_permutation():
    for s in range(200):
        assert sorted(shuffled_order(s)) == list(LETTERS)
