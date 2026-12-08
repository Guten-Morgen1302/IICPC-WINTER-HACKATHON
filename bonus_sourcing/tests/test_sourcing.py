"""Offline tests: every GitHub response is mocked, nothing touches the network. Run: python -m pytest bonus_sourcing/tests -q"""
import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)

from bonus_sourcing import bundles, github_api, jd_requirements as jr, pipeline  # noqa: E402

JD = open(os.path.join(ROOT, "starter-kit", "ranking", "job_description.md"), encoding="utf-8").read()


def test_extracts_must_and_nice_with_weights_and_skills():
    r = jr.extract(JD)
    assert r["status"] == "ok"
    kinds = [(i["kind"], i["weight"]) for i in r["requirements"]]
    assert kinds == [("must", 2)] * 4 + [("nice", 1)] * 2
    assert r["requirements"][1]["skills"] == ["testing"]
    assert "design" in r["requirements"][2]["skills"]


@pytest.mark.parametrize("text,needle", [
    ("We want a rockstar ninja and a great team player.", "No requirement list"),
    ("## Requirements\n- Passionate self-starter\n- Great team player\n- Positive attitude", "Too vague"),
    ("## Requirements\n- Knows Python\n- Passionate self-starter", "Too vague"),
    ("", "No requirement list"),
])
def test_vague_job_descriptions_are_refused_with_a_reason(text, needle):
    r = jr.extract(text)
    assert r["status"] == "refused" and needle in r["reason"]


def test_language_requirements_are_found():
    r = jr.extract("## Requirements\nMust have:\n- Python or Go services\n- Unit tests with pytest\nNice to have:\n- REST API")
    assert r["status"] == "ok" and r["languages"] == ["Python", "Go"]


class Fake:
    """A stand-in for GitHubClient: canned JSON per path, counts calls."""
    def __init__(self, routes):
        self.routes, self.calls, self.cached, self.last_limit, self.asked = routes, 0, 0, {}, []

    def get(self, path, params=None):
        self.calls += 1
        self.asked.append(path)
        for key, value in self.routes.items():
            if path == key or (key.endswith("*") and path.startswith(key[:-1])):
                return value(params) if callable(value) else value
        return None


def repo(full, fork=False, size=200, lang="Python", desc="a sqlite http api", archived=False):
    owner = full.split("/")[0]
    return {"full_name": full, "name": full.split("/")[1], "html_url": "https://github.com/" + full, "fork": fork, "size": size, "language": lang,
            "description": desc, "topics": [], "default_branch": "main", "archived": archived, "owner": {"login": owner, "type": "User"}}


def tree(paths):
    return {"tree": [{"path": p, "type": "blob"} for p in paths], "truncated": False}


def routes():
    good = ["app/server.py", "app/db.py", "app/models.py", "app/util.py", "tests/test_db.py"]
    return {
        "/search/repositories": {"items": [repo("alice/shop"), repo("bob/copy", fork=True), dict(repo("org1/x"), owner={"login": "org1", "type": "Organization"}),
                                           dict(repo("ci/robot"), owner={"login": "dependabot[bot]", "type": "User"}), repo("carol/notes", desc="notes")]},
        "/users/alice": {"login": "alice", "type": "User", "html_url": "https://github.com/alice", "public_repos": 5, "created_at": "2022-01-02T00:00:00Z"},
        "/users/carol": {"login": "carol", "type": "User", "html_url": "https://github.com/carol", "public_repos": 1, "created_at": "2024-03-04T00:00:00Z"},
        "/users/alice/repos": [repo("alice/shop"), repo("alice/forked", fork=True)],
        "/users/carol/repos": [repo("carol/notes", desc="notes")],
        "/repos/alice/shop/contributors": [{"login": "alice", "contributions": 40}, {"login": "z", "contributions": 5}],
        "/repos/alice/shop/git/trees/main": tree(good),
        "/repos/carol/notes/contributors": [{"login": "carol", "contributions": 2}],
        "/repos/carol/notes/git/trees/main": tree(["README.md", "notes.txt"]),
    }


def test_pipeline_ranks_by_verified_requirements_and_skips_forks_orgs_bots():
    out = pipeline.run(JD, Fake(routes()), max_candidates=5)
    logins = [c["login"] for c in out["candidates"]]
    assert logins == ["alice", "carol"]                       # no fork owner, organisation or bot
    alice, carol = out["candidates"]
    assert alice["score"] > carol["score"] and alice["recommendation"] == "worth_a_human_look" and carol["recommendation"] == "weak_match"
    got = {e["skill"] for e in alice["verified"]}
    assert {"programming", "testing", "version_control", "storage", "http_api"} <= got
    assert all(e["url"].startswith("https://github.com/alice/") and e["api"] for e in alice["verified"])
    assert alice["to_probe_in_interview"] == ["Design reasoning: you can explain why your project is built the way it is and what you would change under a new constraint."]
    assert carol["verified"] == [] and carol["score"] == 0.0


def test_denylist_candidates_are_never_fetched():
    fake = Fake(routes())
    out = pipeline.run(JD, fake, denylist=["Alice"])
    assert "alice" not in [c["login"] for c in out["candidates"]]
    assert not any(p.startswith("/users/alice") or p.startswith("/repos/alice") for p in fake.asked)


def test_refused_job_description_makes_no_api_call():
    fake = Fake(routes())
    out = pipeline.run("We need a rockstar.", fake)
    assert out["status"] == "refused" and out["candidates"] == [] and fake.calls == 0


def test_output_has_no_email_or_contact_field():
    out = pipeline.run(JD, Fake(routes()))
    text = json.dumps(out)
    assert "@" not in text.replace("[bot]", "") and "email" not in text.lower()


def test_redact_hides_handles_and_profile_urls():
    out = pipeline.run(JD, Fake(routes()), redact=True)
    text = json.dumps(out)
    assert "alice" not in text and "carol" not in text and all(c["profile_url"] is None for c in out["candidates"])


def test_search_queries_are_bounded_and_carry_language_and_recency():
    r = jr.extract("## Requirements\nMust have:\n- Python REST API\n- SQL database storage\n- Unit tests\n- Git")
    qs = pipeline.build_queries(r)
    assert 1 <= len(qs) <= pipeline.MAX_QUERIES and all("language:Python" in q and "fork:false" in q and "pushed:>" in q for q in qs)


class Resp:
    def __init__(self, status, body=None, headers=None):
        self.status_code, self._b, self.headers = status, body, headers or {}

    def json(self):
        return self._b


class Session:
    def __init__(self, responses):
        self.responses, self.requests = list(responses), []

    def get(self, url, params=None, headers=None, timeout=None):
        self.requests.append((url, params, headers))
        return self.responses.pop(0)


def client(responses, **kw):
    sleeps = []
    c = github_api.GitHubClient(session=Session(responses), sleep=sleeps.append, clock=lambda: 0.0, **kw)
    c.sleeps = sleeps
    return c


def test_client_sends_user_agent_and_no_token_by_default_and_paces_search():
    c = client([Resp(200, {"items": []}), Resp(200, {"items": []})])
    c.get("/search/repositories", {"q": "x"})
    c.get("/search/repositories", {"q": "y"})
    _u, _p, h = c.session.requests[0]
    assert "Authorization" not in h and h["User-Agent"]
    assert c.sleeps and c.sleeps[0] >= 6.0          # unauthenticated search: 10 per minute


def test_token_goes_only_in_the_authorization_header_and_is_not_logged():
    c = client([Resp(200, {})], token="SECRET123")
    c.get("/users/x")
    assert c.session.requests[0][2]["Authorization"] == "Bearer SECRET123"
    assert "SECRET123" not in json.dumps(c.log) and "SECRET123" not in repr(c.last_limit)


def test_rate_limit_response_stops_without_retry():
    c = client([Resp(403, {}, {"x-ratelimit-remaining": "0", "x-ratelimit-reset": "123"}), Resp(200, {})])
    with pytest.raises(github_api.RateLimited):
        c.get("/users/x")
    assert len(c.session.requests) == 1


def test_plain_403_skips_the_resource_but_a_rate_limit_message_stops():
    c = client([Resp(403, {"message": "The history or contributor list is too large"}, {"x-ratelimit-remaining": "52"})])
    with pytest.raises(github_api.Forbidden):
        c.get("/repos/a/b/contributors")
    c = client([Resp(403, {"message": "You have exceeded a secondary rate limit"}, {"x-ratelimit-remaining": "52"})])
    with pytest.raises(github_api.RateLimited):
        c.get("/users/a")


def test_a_forbidden_repository_is_skipped_and_noted_not_fatal():
    r = routes()
    def deny(_p):
        raise github_api.Forbidden("too large")
    r["/repos/alice/shop/contributors"] = deny
    out = pipeline.run(JD, Fake(r), max_candidates=5)
    alice = next(c for c in out["candidates"] if c["login"] == "alice")
    assert alice["repos_checked"] == [] and any("skipped" in x for x in alice["caveats"]) and out["notes"] == []


def test_call_budget_is_a_hard_cap():
    c = client([Resp(200, {}), Resp(200, {})], call_budget=1)
    c.get("/users/a")
    with pytest.raises(github_api.BudgetExhausted):
        c.get("/users/b")
    assert len(c.session.requests) == 1


def test_cache_prevents_repeat_requests(tmp_path):
    c = client([Resp(200, {"a": 1})], cache_dir=str(tmp_path))
    assert c.get("/users/a") == {"a": 1} and c.get("/users/a") == {"a": 1}
    assert len(c.session.requests) == 1 and c.cached == 1


def test_pipeline_reports_a_rate_limit_stop_instead_of_crashing():
    c = client([Resp(200, routes()["/search/repositories"]), Resp(403, {}, {"x-ratelimit-remaining": "0"})])
    out = pipeline.run(JD, c, max_candidates=3)
    assert out["status"] == "ok" and out["notes"] and "stopped early" in out["notes"][0]


def _git(args, cwd):
    subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t"] + args, cwd=cwd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def test_bundle_folder_passes_the_kit_harness_validator(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    _git(["init", "-q", "-b", "trunk"], str(src))
    (src / "a.py").write_text("print(1)\n")
    _git(["add", "."], str(src))
    _git(["commit", "-qm", "init"], str(src))
    cand = {"login": "alice", "profile_url": "https://github.com/alice", "repos_checked": ["alice/shop"]}
    folder = tmp_path / "candidate_alice"
    meta = bundles.write_candidate(str(folder), cand, JD, {"alice/shop": {"description": "a shop", "language": "Python", "size": 10, "html_url": "https://github.com/alice/shop"}},
                                   clone_url=lambda full: str(src))
    assert [r["name"] for r in meta["repos"]] == ["shop"]
    sys.path.insert(0, os.path.join(ROOT, "starter-kit"))
    from harness import candidate as kit
    problems = kit.validate_candidate_folder(str(folder))
    assert problems == [], problems
    assert "@" not in (folder / "resume.txt").read_text()
