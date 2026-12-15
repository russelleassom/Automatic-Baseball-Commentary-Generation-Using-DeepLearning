from mlb_bias.sources import names

PEOPLE = [
    {"id": 1, "role": "player", "full_name": "Jacob Misiorowski", "first": "Jacob", "last": "Misiorowski",
     "use_name": "Jacob", "nick": "Miz", "team_id": 10},
    {"id": 2, "role": "player", "full_name": "Cooper Pratt", "first": "Cooper", "last": "Pratt",
     "use_name": "Cooper", "nick": "", "team_id": 11},
    {"id": 3, "role": "player", "full_name": "Mason Miller", "first": "Mason", "last": "Miller",
     "use_name": "Mason", "nick": "", "team_id": 12},
    {"id": 4, "role": "player", "full_name": "Jo Miller", "first": "Jo", "last": "Miller",
     "use_name": "Jo", "nick": "", "team_id": 11},
    {"id": 5, "role": "player", "full_name": "Eugenio Suárez", "first": "Eugenio", "last": "Suárez",
     "use_name": "Eugenio", "nick": "", "team_id": 11},
]


def W(text):
    return [{"start": i, "word": w} for i, w in enumerate(text.split())]


def test_full_and_last():
    m = names.find_mentions(W("Cooper Pratt lines it and Pratt runs"), PEOPLE)
    assert [(x["match"], x["player_id"]) for x in m] == [("full", 2), ("last", 2)]


def test_ambiguous_last_name_then_full_name_resolves():
    m = names.find_mentions(W("Miller throws and Mason Miller smiles"), PEOPLE)
    assert m[0]["match"] == "ambiguous" and m[0]["candidate_ids"] == [3, 4]
    assert m[1]["match"] == "full" and m[1]["player_id"] == 3


def test_fuzzy_only_for_rare_tokens():
    m = names.find_mentions(W("Misiorovski pitches"), PEOPLE, common={})
    assert m and m[0]["match"] == "fuzzy" and m[0]["player_id"] == 1
    m = names.find_mentions(W("Misiorovski pitches"), PEOPLE, common={"misiorovski": 500})
    assert not m


def test_accents_and_first_name():
    m = names.find_mentions(W("Suarez Eugenio"), PEOPLE)
    assert [x["player_id"] for x in m] == [5, 5]


def test_unmatched_candidates():
    words = W("Then Hayashi steps in and Hayashi swings")
    out = names.unmatched_candidates(words, [], PEOPLE, common={})
    assert ("hayashi", 2) in out


def test_in_game_player_preferred_for_shared_last_name():
    people = [dict(p) for p in PEOPLE]
    people[2]["in_game"] = True    # Mason Miller pitched; Jo Miller did not
    people[3]["in_game"] = False
    m = names.find_mentions(W("Miller throws"), people)
    assert m[0]["match"] == "last" and m[0]["player_id"] == 3


def test_mis_heard_names_match_by_sound():
    people = [{"id": 9, "role": "player", "full_name": "Drew Rasmussen", "first": "Drew", "last": "Rasmussen",
               "use_name": "Drew", "nick": "", "team_id": 1}]
    m = names.find_mentions(W("Rasmmanson steps"), people, common={})
    assert m and m[0]["player_id"] == 9


def test_ordinary_words_and_bench_players_are_not_fuzzy_matched():
    people = [{"id": 7, "role": "player", "full_name": "Brandon Sproat", "first": "Brandon", "last": "Sproat",
               "use_name": "Brandon", "nick": "", "team_id": 1, "in_game": True},
              {"id": 8, "role": "player", "full_name": "Luke Adams", "first": "Luke", "last": "Adams",
               "use_name": "Luke", "nick": "", "team_id": 1, "in_game": False}]
    assert not names.find_mentions(W("great support there"), people, common={})   # real English word
    assert not names.find_mentions(W("Adames steps in"), people, common={})        # only a bench player is close


def test_alias_reject_and_confirm():
    people = [{"id": 1, "role": "player", "full_name": "Jake Bauers", "first": "Jake", "last": "Bauers",
               "use_name": "Jake", "nick": "", "team_id": 1, "in_game": True},
              {"id": 2, "role": "player", "full_name": "Corbin Burnes", "first": "Corbin", "last": "Burnes",
               "use_name": "Corbin", "nick": "", "team_id": None, "in_game": False}]
    m = names.find_mentions(W("Burnes deals"), people, common={}, aliases={"burnes": 2})
    # an exact last-name match on Burnes (id 2) wins before aliases are consulted
    assert m and m[0]["player_id"] == 2
    assert not names.find_mentions(W("Bowers walkoff"), people, common={}, aliases={"walkoff": None})
