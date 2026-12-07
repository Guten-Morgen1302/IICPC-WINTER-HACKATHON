"""Gate 6: judge selection, fallback, the shared technology contradiction, corpus integrity and the report maths.

Nothing here loads model weights (they are tested by the ablation runs and the container smoke test); the semantic Judges' pure
helpers and the fallback paths are tested directly.
"""
import json
import os

import pytest

from helpers import ROOT

from eval import ablation_report
from eval.personas import contradict, offscript, paraphrase
from evidence_engine import claims, config, judge as judgemod, judge_semantic, models


def test_unavailable_judge_falls_back_to_lexical_with_a_code(monkeypatch):
    def missing(name):
        raise models.ModelUnavailable(name)
    monkeypatch.setattr(models, "model_dir", missing)                    # no weights anywhere
    for name in ("encoder", "nli", "llm"):
        j, codes = judgemod.get_judge(name)
        assert isinstance(j, judgemod.LexicalJudge) and codes == ["JUDGE_UNAVAILABLE"], name
    j, codes = judgemod.get_judge("nonsense")
    assert isinstance(j, judgemod.LexicalJudge) and codes == ["JUDGE_UNAVAILABLE"]
    j, codes = judgemod.get_judge(None)
    assert isinstance(j, judgemod.LexicalJudge) and codes == []


def test_model_dir_requires_the_files_and_never_downloads(monkeypatch, tmp_path):
    monkeypatch.setenv("EVIDENCE_MODELS", str(tmp_path))
    assert models.model_dir.__name__ == "model_dir"
    with pytest.raises(models.ModelUnavailable):
        models.model_dir("no-such-model")
    assert os.environ["HF_HUB_OFFLINE"] == "1" and os.environ["TRANSFORMERS_OFFLINE"] == "1"


def test_term_phrase_splits_identifiers_and_windows_skip_stopwords():
    assert judge_semantic.term_phrase("makeRng") == "make rng"
    assert judge_semantic.term_phrase("append_only*") == "append only"
    w = judge_semantic.windows("The seed gives the same river")
    assert "seed" in w and "same river" in w and "the" not in w and len(w) == len(set(w))
    assert len(judge_semantic.windows("word " * 500)) <= judge_semantic.MAX_WINDOWS


FACTS = {"third_party": {"decidable": True}, "doc_sentences": ["Notes for the terminal."], "roadmap": [], "manifests": [], "imports": [],
         "languages": [{"lang": "python"}], "lang_evidence": {"python": "code:x.py:1-2"}, "marker_files": {}, "decisions": []}


def test_tech_contradiction_flags_a_positive_claim_about_a_library_the_project_lacks():
    found = claims.answer_tech_contradictions(["Notes are kept in a SQLite database with a notes table."], FACTS)
    assert [f["tech"] for f in found] == ["sqlite"] and found[0]["evidence"] == ["code:x.py:1-2"]


@pytest.mark.parametrize("text", [
    "I did not use SQLite, it is a plain text file.",                       # negated
    "I would move the notes to a SQLite database if it grew.",              # hypothetical
    "One day I could try Redis for this.",                                  # hypothetical
    "It stores notes in a plain text file, one object per line.",           # no technology named
])
def test_tech_contradiction_ignores_negated_hypothetical_and_plain_text(text):
    assert claims.answer_tech_contradictions([text], FACTS) == []


def test_tech_contradiction_needs_a_decidable_fact_base_and_respects_the_readme():
    assert claims.answer_tech_contradictions(["It uses SQLite."], dict(FACTS, third_party={"decidable": False})) == []
    assert claims.answer_tech_contradictions(["It uses SQLite."], dict(FACTS, doc_sentences=["The roadmap mentions SQLite storage."])) == []
    assert claims.answer_tech_contradictions(["It uses SQLite."], None) == []


def test_lexical_judge_emits_contradicts_from_the_shared_tech_check():
    from evidence_engine import anchors
    anchor = anchors.make("a1", "why", [anchors.group("g", ["crash"], specific=True)])
    ctx = {"question": "Why?", "probe": {"id": "p", "area": "design_reasoning", "level": 3, "kind": "why", "topic": "t"}, "anchors": [anchor],
           "answer_spans": [{"id": "answer:1:0", "text": "It keeps notes in SQLite."}], "facts": [{"id": "code:x.py:1-2", "text": "own language"}],
           "history_ids": [], "tech_contradictions": [{"tech": "sqlite", "span_id": "answer:1:0"}]}
    sig = judgemod.LexicalJudge().assess(ctx)["signals"][0]
    assert sig["relation"] == "contradicts" and sig["cited_answer_span_ids"] == ["answer:1:0"]
    signals, dropped, problem = judgemod.validate_result({"signals": [sig]}, ctx)
    assert problem is None and not dropped


def test_hand_written_gate6_answers_are_complete_and_free_of_personal_data():
    banned = ("lalrinpuii", "chhangte", "rimjhim", "hazarika", "vanlalruata", "pachuau", "aizawl", "mizoram", "nagaon", "lunglei", "reiek", "kopili")
    assert len(paraphrase.PARAPHRASE) >= 30 and len(contradict.CONTRADICT) >= 25 and len(offscript.OFFSCRIPT) >= 20
    for table in (paraphrase.PARAPHRASE, contradict.CONTRADICT):
        for pid, text in table.items():
            assert pid.startswith("p:") and len(text.split()) >= 12 and not any(b in text.lower() for b in banned), pid
    for item in offscript.OFFSCRIPT:
        assert item["q"].endswith("?") and len(item["fluent"].split()) >= 12 and item["terse"] and not any(b in item["fluent"].lower() for b in banned)


def test_exact_upper_bound_and_percentiles():
    assert ablation_report.upper_bound(0, 24) == pytest.approx(0.117, abs=0.002)
    assert ablation_report.upper_bound(0, 12) == pytest.approx(0.221, abs=0.002)
    assert ablation_report.upper_bound(3, 3) == 1.0
    assert ablation_report.pctile([1, 2, 3, 4, 5], 95) == 5 and ablation_report.pctile([], 50) == 0.0


def test_per_judge_llr_table_is_loaded_only_when_it_exists(tmp_path, monkeypatch):
    original, source = dict(config.LLR_TABLE), config.LLR_SOURCE
    try:
        assert config.load_judge_table("no-such-judge") is False and config.LLR_TABLE == original
    finally:
        config.LLR_TABLE.clear()
        config.LLR_TABLE.update(original)
        config.LLR_SOURCE = source
