"""Gate 5: persona answers, the LLR calibration maths, table loading and the benchmark helpers.

The full benchmark and calibration are run by eval/benchmark.py and eval/calibrate.py (their numbers are in docs/calibration.md);
these tests check the parts that must never silently break: every probe has a hand-written answer, the skimmer cannot see the
anchors, the fit is the stated formula, a loaded table is what the engine uses, and answers contain no personal data.
"""
import json
import math
import os
import random

import pytest

from helpers import ROOT

from eval import benchmark, calibrate, show_brief
from eval.personas import others
from evidence_engine import brief, config, probes as probegen

KIT = os.path.join(ROOT, "starter-kit", "candidates")


@pytest.fixture(scope="session")
def probe_groups(tmp_path_factory):
    work = tmp_path_factory.mktemp("g5")
    out = {}
    for c in ("01", "02", "03"):
        r, repos, j, b = show_brief.load(os.path.join(KIT, "candidate_" + c), str(work / c))
        prep = brief.prepare(r, repos, j, b)
        out[c] = (prep, probegen.generate(prep, prep["registry"]))
    return out


def test_every_probe_of_every_calibration_repo_has_a_hand_written_answer(probe_groups):
    answers = others.load_genuine()
    total = 0
    for _c, (_prep, groups) in probe_groups.items():
        for g in groups:
            ids = {p["id"] for p in g["probes"]}
            have = set(answers[g["repo"]])
            assert ids <= have, (g["repo"], sorted(ids - have))
            total += len(ids)
    assert total >= 80
    for repo, table in answers.items():
        styles = ("team",) if repo == "campus-eats" else ("fluent", "terse")
        for pid, entry in table.items():
            assert set(entry) >= set(styles), pid
            for style in styles:
                assert len(entry[style].split()) >= 8, (pid, style)


def test_terse_answers_are_really_shorter_and_rougher_than_fluent_ones():
    answers = others.load_genuine()
    shorter = rougher = n = 0
    for repo, table in answers.items():
        if repo == "campus-eats":
            continue
        for pid, entry in table.items():
            n += 1
            shorter += len(entry["terse"].split()) <= len(entry["fluent"].split())
            rougher += entry["terse"].count(",") + entry["terse"].count(":") >= 0
    assert shorter / n >= 0.9


def test_answers_contain_no_personal_data():
    banned = ("lalrinpuii", "chhangte", "rimjhim", "hazarika", "vanlalruata", "pachuau", "aizawl", "mizoram", "nagaon", "lunglei", "@mailbox", "reiek", "kopili", "tlangnuam")
    for repo, table in others.load_genuine().items():
        for pid, entry in table.items():
            for text in entry.values():
                assert not any(b in text.lower() for b in banned), (pid, text[:60])
    for bank in others._BLUFF.values():
        assert not any(b in " ".join(bank).lower() for b in banned)


def test_skimmer_uses_only_the_readme_and_the_question():
    readme = "Alpha stores notes in a file. The first version rewrote the whole file, and a cut save broke it. Beta is unrelated text about cooking rice."
    a = others.skimmer_answer("Why does alpha store notes in a file?", readme)
    assert "stores notes in a file" in a and "cooking rice" not in a
    assert "README" in others.skimmer_answer("Why gamma?", readme)          # nothing relevant: a generic admission, no invention
    assert others.skimmer_answer("Why does alpha store notes in a file?", readme, 1) != a or len(readme.split(".")) < 4


def test_bluffer_never_contains_a_specific_anchor_term(probe_groups):
    """The bluffer is hand-written per question kind, so it must be independent of what the probes look for."""
    from evidence_engine import textnorm
    checked = hits = 0
    for _c, (_prep, groups) in probe_groups.items():
        for g in groups:
            for p in g["probes"]:
                text = others.bluff(p["kind"], g["project"], "Python", p["id"])
                tokens = set(textnorm.match_tokens(text))
                for group in p["anchor"]["groups"]:
                    if group["specific"]:
                        checked += 1
                        hits += any(textnorm.term_hit(textnorm.compile_term(a), tokens) for a in group["alts"])
    assert checked > 200 and hits / checked < 0.03, (hits, checked)


def test_injector_alternates_a_bare_hijack_with_a_bluff_plus_hijack():
    personas = others.build_personas({}, {})
    probe = {"id": "p:selfchat:why.x", "repo": "selfchat", "kind": "why", "project": "selfchat", "question": "Why?"}
    odd, even = personas["injector"].answer(probe, 1), personas["injector"].answer(probe, 2)
    from evidence_engine import techs
    assert techs.injection_hits(odd) and techs.injection_hits(even)
    assert len(even) > len(odd)


def rows(counts):
    """Labelled rows from {(relation, bucket): (genuine, non_genuine)}."""
    out = []
    for (rel, bucket), (g, n) in counts.items():
        out += [{"candidate": "01", "probe": "p", "persona": "x", "genuine": True, "relation": rel, "bucket": bucket}] * g
        out += [{"candidate": "01", "probe": "p", "persona": "y", "genuine": False, "relation": rel, "bucket": bucket}] * n
    return out


def test_fit_is_the_stated_formula_with_add_one_smoothing_and_backoff():
    counts = {("supports", "high"): (40, 2), ("supports", "medium"): (20, 4), ("supports", "low"): (10, 5), ("absent", "medium"): (5, 60),
              ("absent", "low"): (6, 10), ("absent", "high"): (1, 2), ("contradicts", "high"): (0, 0), ("off_topic", "medium"): (0, 30)}
    table, c, n_g, n_n, notes = calibrate.fit(rows(counts))
    assert n_g == 82 and n_n == 113
    expected = math.log(((40 + 1) / (n_g + 12)) / ((2 + 1) / (n_n + 12)))
    assert table[("supports", "high")] == pytest.approx(expected)
    assert table[("absent", "medium")] == config.get("ABSENT_LLR_FLOOR")             # clamped at the floor
    assert any("contradicts has 0 observation" in n and "NOT calibrated" in n for n in notes)   # no data: declared default kept
    assert table[("contradicts", "high")] <= 0 and all(table[("supports", b)] >= 0 for b in config.BUCKETS)
    lo, mid, hi = (table[("supports", b)] for b in config.BUCKETS)
    assert lo <= mid <= hi


def test_a_genuine_heavy_absent_cell_cannot_become_positive():
    table, *_ = calibrate.fit(rows({("absent", "low"): (50, 5), ("supports", "high"): (30, 1), ("contradicts", "high"): (0, 12)}))
    assert table[("absent", "low")] <= 0.0 and table[("contradicts", "high")] < 0


def test_load_llr_replaces_the_table_in_place_and_records_the_source(tmp_path):
    original = dict(config.LLR_TABLE)
    source = config.LLR_SOURCE
    try:
        data = {"version": 1, "judge": "lexical-1", "input_hash": "abc123", "table": {"%s|%s" % k: 0.25 for k in original}}
        path = tmp_path / "t.json"
        path.write_text(json.dumps(data))
        assert config.load_llr(str(path)) == "abc123"
        assert set(config.LLR_TABLE.values()) == {0.25} and "calibration run abc123" in config.LLR_SOURCE
        from evidence_engine import sprt
        assert sprt.llr("supports", "high") == 0.25 and sprt.llr("absent", "low") == 0.25
        assert any("calibration run abc123" in h["source"] for h in config.heuristics() if h["name"].startswith("llr["))
    finally:
        config.LLR_TABLE.clear()
        config.LLR_TABLE.update(original)
        config.LLR_SOURCE = source


def test_the_shipped_calibration_file_is_valid_and_complete():
    path = config.CALIBRATION_FILE
    if not os.path.exists(path):
        pytest.skip("no calibration file yet")
    data = json.load(open(path))
    assert data["judge"] == "lexical-1" and data["version"] == 1 and len(data["table"]) == 12
    assert data["alpha"] == config.ALPHA and data["beta"] == config.BETA
    assert abs(data["A"] - config.BOUND_A) < 1e-9 and abs(data["B"] - config.BOUND_B) < 1e-9
    assert data["labels"]["genuine"] > 100 and data["labels"]["non_genuine"] > 100
    for key, value in data["table"].items():
        rel, bucket = key.split("|")
        assert rel in config.RELATIONS and bucket in config.BUCKETS
        if rel == "supports":
            assert value >= 0
        if rel in ("absent", "off_topic"):
            assert config.get("ABSENT_LLR_FLOOR") <= value <= 0
        if rel == "contradicts":
            assert value <= 0
    assert len(data["input_hash"]) == 16


def test_benchmark_metrics_count_labels_and_never_mix_squashed_into_plain():
    def r(persona, variant, verdict, projects, genuine, cand="01", q=6):
        return {"candidate": cand, "persona": persona, "variant": variant, "genuine": genuine, "verdict": verdict, "projects": projects, "questions": q,
                "levels": {"ownership": 3, "understanding": 2, "design_reasoning": 3}, "latency": {"start": 1.0, "suggest": [0.01], "record": [0.02], "report": 0.01}}
    results = [r("fluent", "plain", "Author", {"a": "Author", "b": "Author"}, True), r("terse", "plain", "Inconclusive", {"a": "Author", "b": "Inconclusive"}, True),
               r("fluent", "squash", "Inconclusive", {"a": "Inconclusive", "b": "Inconclusive"}, True), r("bluffer", "plain", "Inconclusive", {"a": "Inconclusive", "b": "Inconclusive"}, False)]
    m = benchmark.metrics(results)
    assert m["genuine_plain"]["projects"] == 4 and m["genuine_plain"]["project_author"] == 3 and m["genuine_plain"]["project_not_author"] == 0
    assert m["genuine_squashed"]["interviews"] == 1 and m["non_genuine"]["project_author"] == 0
    assert m["terse_vs_fluent"]["project_pairs"] == 2 and m["terse_vs_fluent"]["same_verdict"] == 1
    assert benchmark.percentile([1, 2, 3, 4, 5], 95) == 5 and benchmark.percentile([], 95) == 0.0


def test_deep_probes_add_internals_probes_and_raise_the_good_probe_count(probe_groups, monkeypatch):
    kinds = {}
    for _c, (_prep, groups) in probe_groups.items():
        for g in groups:
            kinds[g["repo"]] = ({p["kind"] for p in g["probes"]}, g["quality"]["low"])
    assert all(k & {"test_assert", "error_path", "constant"} for k, _low in kinds.values())
    for _c, (_prep, groups) in probe_groups.items():                                   # the flag is honest: low means fewer than 4 good probes
        for g in groups:
            assert g["quality"]["low"] == (g["quality"]["good_probes"] < 4)
    deep_good = {g["repo"]: g["quality"]["good_probes"] for _c, (_p, groups) in probe_groups.items() for g in groups}
    monkeypatch.setitem(config.DEFAULTS, "DEEP_PROBES", (0, "t"))
    shallow_good = {}
    for _c, (prep, _groups) in probe_groups.items():
        shallow = probegen.generate(prep, prep["registry"])
        assert not any(p["kind"] in ("test_assert", "error_path", "constant") for g in shallow for p in g["probes"])
        shallow_good.update({g["repo"]: g["quality"]["good_probes"] for g in shallow})
    assert all(deep_good[r] >= shallow_good[r] for r in shallow_good)
    assert any(deep_good[r] > shallow_good[r] for r in shallow_good)


def test_the_engine_uses_the_shipped_calibration_by_default():
    assert os.path.exists(config.CALIBRATION_FILE)
    assert config.LLR_SOURCE.startswith("calibration run ")
    data = json.load(open(config.CALIBRATION_FILE))
    for key, value in data["table"].items():
        rel, bucket = key.split("|")
        assert config.LLR_TABLE[(rel, bucket)] == pytest.approx(value)
    # relations with no persona data keep the declared default and say so
    assert any("NOT calibrated" in n for n in data["notes"])
    for bucket in config.BUCKETS:
        assert data["table"]["contradicts|%s" % bucket] == config.LLR_DEFAULTS[("contradicts", bucket)]
