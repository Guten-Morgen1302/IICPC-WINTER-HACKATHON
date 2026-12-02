"""JSON-lines adapter: stdin requests, stdout replies only, one trace line per call on stderr.

Every method runs inside one wrapper. Protocol misuse returns the documented error
envelope. Any unexpected exception writes its traceback to a file and returns a valid
degraded reply, so no method ever returns nothing and a bad repo never aborts a run.
"""
import json
import os
import sys
import tempfile
import time
import traceback

from . import config
from .engine import METHODS, NO_LEVEL, Engine
from .errors import ProtocolError


def _trace_dir():
    for candidate in (os.environ.get("EVIDENCE_RUN_DIR"), "/tmp", tempfile.gettempdir()):
        if candidate and os.path.isdir(candidate) and os.access(candidate, os.W_OK):
            return candidate
    return None


def _write_traceback(method):
    """Full traceback to a file when a writable place exists; else a compact one-line form."""
    text = traceback.format_exc()
    folder = _trace_dir()
    if folder is None:
        return "inline: " + " | ".join(text.strip().splitlines()[-2:])
    path = os.path.join(folder, "evidence_engine_traceback_%s_%d.txt" % (method, int(time.time() * 1000)))
    try:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(text)
        return path
    except OSError:
        return "inline: " + " | ".join(text.strip().splitlines()[-2:])


def degraded_reply(engine, method, note):
    """A valid reply for each method, used only after an unexpected exception."""
    if method == "start":
        return {"summary": "Start failed (%s). No projects were prepared." % note, "projects": [],
                "plan": [{"area": area, "focus": "Not prepared."} for area in config.AREAS]}
    if method == "suggest":
        return {"question": None, "reason": "A problem occurred (%s)." % note}
    if method == "asked":
        return {}
    if method == "record":
        return {"assessment": "The answer could not be judged (%s)." % note, "follow_up": None}
    if method == "notes":
        try:
            return {"verified": [], "contradicted": [], "unclear": engine._matrix()}
        except Exception:
            return {"verified": [], "contradicted": [], "unclear": []}
    if method == "report":
        return {"verdict": "Inconclusive", "evidence": [],
                "summary": "The report could not be fully built (%s). Verdict Inconclusive, levels null." % note,
                "projects": [], "skills": {area: dict(NO_LEVEL) for area in config.SKILL_AREAS},
                "job_fit": [], "heuristics": config.heuristics()}
    return {"ranking": []}


def handle(engine, request):
    """One request in, one reply dict out. Returns (reply, code)."""
    method = request.get("method") if isinstance(request, dict) else None
    params = request.get("params") if isinstance(request, dict) else None
    try:
        if method not in METHODS:
            raise ProtocolError("PROTOCOL_BAD_PARAMS", "unknown method %r" % (method,))
        if not isinstance(params, dict):
            raise ProtocolError("PROTOCOL_BAD_PARAMS", "params must be an object")
        try:
            result = getattr(engine, method)(**params)
        except TypeError as exc:
            raise ProtocolError("PROTOCOL_BAD_PARAMS", "%s: %s" % (method, exc))
        return {"result": {} if result is None else result}, None
    except ProtocolError as exc:
        return exc.envelope(), exc.code
    except Exception as exc:
        where = _write_traceback(str(method))
        note = "INTERNAL_ERROR %s, traceback: %s" % (type(exc).__name__, where)
        return {"result": degraded_reply(engine, method, note)}, "INTERNAL_ERROR"


def trace(method, code, seconds):
    line = {"method": method, "code": code, "elapsed_s": round(seconds, 4)}
    sys.stderr.write(json.dumps(line, sort_keys=True) + "\n")
    sys.stderr.flush()


def main():
    engine = Engine()
    for raw in sys.stdin.buffer:
        if not raw.strip():
            continue
        began = time.monotonic()
        try:
            request = json.loads(raw.decode("utf-8"))
        except ValueError:
            request = None
        reply, code = handle(engine, request)
        trace(request.get("method") if isinstance(request, dict) else None, code, time.monotonic() - began)
        # json.dumps writes ASCII only, so any text can be sent.
        sys.stdout.buffer.write(json.dumps(reply).encode("ascii") + b"\n")
        sys.stdout.buffer.flush()
