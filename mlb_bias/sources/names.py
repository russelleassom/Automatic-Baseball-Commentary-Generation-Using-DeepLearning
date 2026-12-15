"""Find player/umpire mentions in caption text, using only the people in that game.

Pure logic (no network) so it is unit-testable. Match types, strongest first:
  full   first + last name together ("Cooper Pratt")
  last   exact last name (unique in the game)
  first  exact first/use/nick name, unique in the game, >= 4 letters ("Shohei")
  fuzzy  similar to exactly one last name in the game, for rare tokens only (mis-heard names)
Tokens that fit two people (same last name) are reported as ambiguous with both ids."""
import re
import unicodedata
from collections import Counter
from difflib import SequenceMatcher

try:                                    # ordinary English words must never be "fuzzy-matched" to a surname
    from wordfreq import zipf_frequency
except ImportError:                     # pragma: no cover
    zipf_frequency = None

TOKEN = re.compile(r"[A-Za-zÀ-ÿ'’\-]+")


def norm(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z]", "", s)


def build_index(people):
    """last -> [ids], first -> [ids], plus lookup of id -> person."""
    by_last, by_first, by_id = {}, {}, {}
    for p in people:
        by_id[p["id"]] = p
        last_parts = [norm(x) for x in re.split(r"[\s\-]+", p["last"]) if norm(x)]
        # "De La Cruz" is also commonly just "Cruz"; "Jr." style suffixes are ignored
        keys = {norm(p["last"])} | ({last_parts[-1]} if last_parts and last_parts[-1] not in ("jr", "sr", "ii", "iii") else set())
        for k in keys:
            if len(k) >= 3:
                by_last.setdefault(k, []).append(p["id"])
        for f in (p["first"], p["use_name"], p["nick"]):
            f = norm(f)
            if len(f) >= 4:
                by_first.setdefault(f, [])
                if p["id"] not in by_first[f]:
                    by_first[f].append(p["id"])
    return by_last, by_first, by_id


def _skeleton(n):
    """Rough sound skeleton so mis-heard names compare well: drop vowels, merge similar consonants, collapse repeats."""
    n = n.replace("ph", "f").replace("ck", "k").replace("c", "k").replace("z", "s").replace("w", "v").replace("y", "i")
    n = n[0] + re.sub(r"[aeiouh]", "", n[1:])
    return re.sub(r"(.)\1+", r"\1", n)


def _ratio(a, b):
    """Plain similarity, or sound-skeleton similarity when the first letter matches and lengths are close."""
    plain = SequenceMatcher(None, a, b).ratio()
    if a[0] == b[0] and abs(len(a) - len(b)) <= 3:
        skel = SequenceMatcher(None, _skeleton(a), _skeleton(b)).ratio()
        if skel >= 0.85:
            return max(plain, skel)
    return plain


def find_mentions(words, people, common=None, fuzzy_cutoff=0.8, rare_max=25, zipf_max=3.0, aliases=None):
    """words: [{start, word}] in time order. Returns a list of mention dicts.

    common: Counter of token frequencies over the whole corpus; fuzzy matching only applies to
    tokens seen <= rare_max times (frequent words are real words, not mis-heard names)."""
    by_last, by_first, by_id = build_index(people)
    # mis-hearings are of people in the game (or managers); bench/40-man players only match exactly
    fuzzy_keys = [k for k, ids in by_last.items()
                  if any(by_id[i].get("in_game", True) or by_id[i]["role"] == "manager" for i in ids)]
    aliases = aliases or {}   # {"heard spelling": player_id or None (= not a name)}, confirmed by a human
    toks = []
    for w in words:
        raw = w["word"]
        if not TOKEN.search(raw) or re.search(r"['’](ll|d|re|ve|m|t)\b", raw):
            continue                      # contractions are never names
        toks.append((w["start"], raw, norm(re.sub(r"['’]s\b", "", raw))))   # "Mitchell's" -> mitchell
    out, i = [], 0
    while i < len(toks):
        t, raw, n = toks[i]
        if not n:
            i += 1; continue
        # 1. first + last
        if i + 1 < len(toks) and n in by_first:
            n2 = toks[i + 1][2]
            ids = [pid for pid in by_first[n] if n2 in by_last and pid in by_last[n2]]
            if len(ids) == 1:
                out.append(_m(t, f"{raw} {toks[i+1][1]}", by_id[ids[0]], "full")); i += 2; continue
        # 2. exact last name
        if n in by_last:
            ids = by_last[n]
            if len(ids) > 1:   # prefer the player who actually appeared in this game
                ing = [i for i in ids if by_id[i].get("in_game")]
                ids = ing if len(ing) == 1 else ids
            if len(ids) == 1:
                out.append(_m(t, raw, by_id[ids[0]], "last"))
            else:
                out.append(_m(t, raw, None, "ambiguous", ids))
            i += 1; continue
        # 3. exact first/nick name
        if n in by_first and len(by_first[n]) == 1:
            out.append(_m(t, raw, by_id[by_first[n][0]], "first")); i += 1; continue
        # 4a. human-confirmed alias for a mis-heard spelling
        if n in aliases:
            if aliases[n] in by_id:
                out.append(_m(t, raw, by_id[aliases[n]], "alias"))
            i += 1; continue
        # 4b. fuzzy last name (rare tokens only)
        if (len(n) >= 5 and (common is None or common.get(n, 0) <= rare_max)
                and not (zipf_frequency and zipf_frequency(n, "en") >= zipf_max)):
            scored = sorted(((_ratio(n, k), k) for k in fuzzy_keys), reverse=True)
            if scored and scored[0][0] >= fuzzy_cutoff and (len(scored) == 1 or scored[0][0] - scored[1][0] >= 0.05):
                ids = by_last[scored[0][1]]
                if len(ids) == 1:
                    out.append(_m(t, raw, by_id[ids[0]], "fuzzy", score=round(scored[0][0], 2)))
        i += 1
    return out


def _m(t, text, person, kind, ids=None, score=None):
    d = {"time": t, "text": text, "match": kind}
    if person:
        d.update(player_id=person["id"], name=person["full_name"], role=person["role"], team_id=person["team_id"])
    if ids:
        d["candidate_ids"] = ids
    if score:
        d["score"] = score
    return d


def unmatched_candidates(words, mentions, people, common, extra_known=(), min_count=2, rare_max=60):
    """Rare tokens that look like proper names (capitalised mid-sentence, rarely seen lower-case) but matched nobody."""
    matched_times = {m["time"] for m in mentions}
    cap = Counter()
    prev = ""
    for w in words:
        raw = re.sub(r"[^A-Za-z'’\-]", "", w["word"])
        sentence_start = (not prev) or prev.rstrip()[-1:] in ".?!"
        if len(raw) >= 4 and raw[0].isupper() and not sentence_start and w["start"] not in matched_times:
            cap[norm(raw)] += 1
        prev = w["word"]
    idx = build_index(people)
    known = set(idx[0]) | set(idx[1]) | set(extra_known)
    return sorted(((k, c) for k, c in cap.items()
                   if c >= min_count and common.get(k, 0) <= rare_max and k not in known
                   and common.get(k, 0) < 3 * c        # mostly lower-case elsewhere => ordinary word
                   and not (zipf_frequency and zipf_frequency(k, "en") >= 3.5)),
                  key=lambda x: -x[1])
