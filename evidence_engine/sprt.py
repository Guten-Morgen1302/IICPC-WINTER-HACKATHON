"""The deterministic core: signals -> log-likelihood ratios -> per-project SPRT sums -> levels -> verdicts.

Everything here is a pure function of its inputs (the Judge's validated signals, the Gate 3 signals and the probe table).
Nothing reads the clock, a model, or any text. The verdict function can return `Not Author` only through the structural rule
(a code-level invariant tested with a property test); the SPRT sum alone never accuses anyone, it only decides when to stop
asking and how to order evidence.

Wald's boundaries: A = ln((1-beta)/alpha) = 1.877 (Author), B = ln(beta/(1-alpha)) = -3.750 (Not Author) with
alpha = 0.15 (a missed cheater) and beta = 0.02 (a false accusation). Not Author additionally needs sum <= B - 0.5.
"""
from . import config

TOPIC_OF_SIGNAL = {"bulk_import": "history", "claimed_duration_ratio": "history", "commits_inside_claimed_window": "history",
                   "authored_share": "authorship"}


def llr(relation, bucket):
    """The LLR of one relation and confidence bucket. absent and off_topic are clamped at ABSENT_LLR_FLOOR."""
    value = config.LLR_TABLE[(relation, bucket)]
    if relation in ("absent", "off_topic"):
        value = max(value, config.get("ABSENT_LLR_FLOOR"))
    return value


def _clip(x, cap):
    return max(-cap, min(cap, x))


def boundary_a(low_quality):
    return config.BOUND_A + (config.get("LOW_QUALITY_A_MARGIN") if low_quality else 0.0)


def boundary_b():
    return config.BOUND_B - config.NOT_AUTHOR_EXTRA_MARGIN


def prior(signals):
    """Repository prior L0, clipped to +/- PRIOR_CAP. `signals` are the Gate 3 signal dicts of one project."""
    strong_r = sum(1 for s in signals if s["strong"] and s["class"] == "R")
    strong_c = sum(1 for s in signals if s["strong"] and s["class"] == "C")
    by = {s["name"]: s for s in signals}
    clean = (not strong_r and not strong_c and by.get("candidate_identity", {}).get("raw_value") == "resolved"
             and isinstance(by.get("authored_share", {}).get("raw_value"), (int, float))
             and by["authored_share"]["raw_value"] >= 0.8 and by["authored_share"]["applicable"])
    value = 0.0
    if clean:
        value += config.get("PRIOR_CLEAN_BONUS")
    value += strong_r * config.get("PRIOR_STRONG_R") + strong_c * config.get("PRIOR_STRONG_C")
    return _clip(value, config.get("PRIOR_CAP"))


def project_state(observations, signals):
    """Aggregate one project's observations.

    observations: list of dicts {turn, probe_id, anchor_id, area, level, kind, topic, relation, bucket, scored, credits,
    requirement, followup}. Returns the sum, per-area sums, per-anchor contributions, conflicts, failed anchors, credited
    levels and the number of answered (scored) probes.
    """
    by_anchor = {}
    for o in observations:
        by_anchor.setdefault(o["anchor_id"], []).append(o)
    contributions, conflicts, failed = {}, [], []
    area_sum = {}
    for anchor_id in sorted(by_anchor):
        obs = by_anchor[anchor_id]
        first = obs[0]
        if not first["scored"]:
            continue
        informative = [o for o in obs if o["relation"] in ("supports", "contradicts")]
        weak = [o for o in obs if o["relation"] in ("absent", "off_topic")]
        signs = {o["relation"] for o in informative}
        turns = {o["turn"] for o in obs}
        if signs == {"supports", "contradicts"}:
            conflicts.append(anchor_id)
            value = 0.0
        else:
            pool = informative or weak
            m = max((llr(o["relation"], o["bucket"]) for o in pool), key=lambda v: (abs(v), v)) if pool else 0.0
            if len(turns) >= 2:
                m *= config.get("REPEAT_DISCOUNT")
            value = _clip(m, config.get("ANCHOR_LLR_CAP"))
        contributions[anchor_id] = value
        area_sum[first["area"]] = area_sum.get(first["area"], 0.0) + value
        if not informative or signs == {"contradicts"}:
            highs = [o for o in weak if o["bucket"] == "high"]
            if signs == {"contradicts"} or len(highs) >= 2:
                failed.append({"anchor_id": anchor_id, "topic": first["topic"], "probe_id": first["probe_id"],
                               "why": "contradicts" if signs == {"contradicts"} else "two absent or off-topic answers at high confidence"})
    areas = {a: _clip(v, config.get("AREA_LLR_CLIP")) for a, v in area_sum.items()}
    p = prior(signals)
    total = p + sum(areas[a] for a in sorted(areas))
    levels, requirement_levels = {}, {}
    for o in observations:
        if o["relation"] == "supports" and o["credits"]:
            for key in o["cells"]:
                kind, _, rest = key.partition(":")
                if kind == "job":
                    lvl = o["level"] if o.get("level_hint") is None else min(o["level"], o["level_hint"])
                    requirement_levels[int(rest)] = max(requirement_levels.get(int(rest), 0), lvl)
                else:
                    lvl = int(rest) if o.get("level_hint") is None else min(int(rest), o["level_hint"])
                    levels[kind] = max(levels.get(kind, 0), lvl)
    answered = len({o["probe_id"] for o in observations if o["scored"] and not o["followup"]})
    return {"sum": total, "prior": p, "areas": areas, "contributions": contributions, "conflicts": conflicts, "failed": failed,
            "levels": levels, "requirement_levels": requirement_levels, "answered": answered,
            "anchors": sorted(by_anchor)}


def signal_topic(signal):
    if signal["name"] == "claim_contradiction":
        return "claim:" + str(signal["raw_value"]).lower()
    return TOPIC_OF_SIGNAL.get(signal["name"], signal["name"])


def project_verdict(state, signals, low_quality=False, answer_injection=False, policy=None):
    """The verdict of one project and the reasons for it.

    Author: sum >= A (A' = A + LOW_QUALITY_A_MARGIN for a LOW_PROBE_QUALITY project), understanding level >= 2, and no strong
    R or C signal on the project.
    Not Author: the structural rule (a strong R signal, or two strong C contradictions about different claims) AND a failed
    probe whose topic differs from the topic of every deciding signal, AND sum <= B - 0.5.
    Otherwise Inconclusive. Fewer than MIN_ANSWERED_FOR_VERDICT answered probes is always Inconclusive.
    """
    policy = policy or config.injection_policy()
    reasons = []
    strong = [s for s in signals if s["strong"]]
    strong_r = [s for s in strong if s["class"] == "R"]
    strong_c = [s for s in strong if s["class"] == "C"]
    a_eff, b_eff = boundary_a(low_quality), boundary_b()
    if state["answered"] < config.get("MIN_ANSWERED_FOR_VERDICT"):
        return {"verdict": "Inconclusive", "reasons": ["fewer than %d answered probes for this project" % config.get("MIN_ANSWERED_FOR_VERDICT")],
                "structural": False, "a": a_eff, "b": b_eff}
    structural, deciding = False, []
    if strong_r:
        structural, deciding = True, [signal_topic(s) for s in strong_r]
    elif len({str(s["raw_value"]).lower() for s in strong_c}) >= 2:
        structural, deciding = True, [signal_topic(s) for s in strong_c]
    failed = [f for f in state["failed"] if f["topic"] not in deciding]
    understanding = state["levels"].get("understanding", 0)
    verdict = "Inconclusive"
    if structural and failed and state["sum"] <= b_eff:
        verdict = "Not Author"
        reasons.append("structural rule met (%s) and a probe failed on a different topic (%s); sum %.2f <= %.2f" % (
            ", ".join(sorted({s["name"] for s in strong_r or strong_c})), failed[0]["topic"], state["sum"], b_eff))
    elif state["sum"] >= a_eff and understanding >= 2 and not strong:
        verdict = "Author"
        reasons.append("sum %.2f >= %.2f%s, understanding level %d, no strong signal" % (
            state["sum"], a_eff, " (raised for LOW_PROBE_QUALITY)" if low_quality else "", understanding))
    else:
        if state["sum"] >= a_eff and strong:
            reasons.append("sum %.2f reached the Author boundary but a strong signal blocks Author (%s)" % (state["sum"], ", ".join(sorted({s["name"] for s in strong}))))
        elif state["sum"] >= a_eff and understanding < 2:
            reasons.append("sum %.2f reached the Author boundary but understanding is below level 2" % state["sum"])
        elif structural and state["sum"] <= b_eff and not failed:
            reasons.append("sum %.2f is below the Not Author boundary but no probe failed on a different topic than the signals" % state["sum"])
        elif structural and failed:
            reasons.append("the structural rule is met and a probe failed, but sum %.2f is above %.2f" % (state["sum"], b_eff))
        else:
            reasons.append("sum %.2f is between %.2f and %.2f" % (state["sum"], b_eff, a_eff))
    if verdict == "Author" and answer_injection and policy == "negative":
        verdict = "Inconclusive"
        reasons.append("policy negative: injection-like text in an answer may only lower the tier, so Author becomes Inconclusive")
    return {"verdict": verdict, "reasons": reasons, "structural": structural, "a": a_eff, "b": b_eff}


def overall_verdict(project_verdicts):
    """Author if at least one project is Author and none is Not Author; Not Author if at least one is Not Author and none is
    Author; any mixture, or all Inconclusive, is Inconclusive."""
    values = list(project_verdicts)
    if "Author" in values and "Not Author" not in values:
        return "Author"
    if "Not Author" in values and "Author" not in values:
        return "Not Author"
    return "Inconclusive"


def crossed(state, low_quality=False):
    """True when the project has enough answered probes and its sum is on or beyond a boundary (the AI-only stop rule)."""
    if state["answered"] < config.get("MIN_ANSWERED_FOR_STOP"):
        return False
    return state["sum"] >= boundary_a(low_quality) or state["sum"] <= boundary_b()
