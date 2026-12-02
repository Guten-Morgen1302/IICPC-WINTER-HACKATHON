"""JSON-lines adapter: stdin requests, stdout replies only, one trace line per call on stderr.

Every method runs inside one wrapper. Protocol misuse returns the documented error
envelope. Any unexpected exception writes its traceback to a file and returns a valid
degraded reply, so no method ever returns nothing and a bad repo never aborts a run.
"""
import json
import os
import sys
import tempfile
import threading
import time
import traceback

from . import config
from .engine import METHODS, NO_LEVEL, TURN_METHODS, Engine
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


def _run_with_watchdog(engine, method, params, watchdog_s):
    """Run one turn method in a worker thread. If it does not finish in `watchdog_s` seconds the caller gets a valid minimal
    reply and the call is cancelled: when the abandoned worker later reaches its commit step it finds its token cancelled and
    changes nothing. Returns (result, fired)."""
    token = engine.new_token(watchdog_s)
    box = {}

    def work():
        engine.local.token = token
        try:
            box["r"] = getattr(engine, method)(**params)
        except BaseException as exc:      # re-raised in the caller so the usual envelope or degraded path applies
            box["e"] = exc

    thread = threading.Thread(target=work, daemon=True)
    thread.start()
    thread.join(watchdog_s)
    if not thread.is_alive():
        if "e" in box:
            raise box["e"]
        return box["r"], False
    with engine.lock:
        if token.done and token.result is not None:
            return token.result, False
        token.cancelled = True
        result = engine.on_watchdog(method, params)
    if result is None:
        result = degraded_reply(engine, method, "WATCHDOG_FIRED")
    return result, True


def handle(engine, request, watchdog_s=None):
    """One request in, one reply dict out. Returns (reply, code)."""
    method = request.get("method") if isinstance(request, dict) else None
    params = request.get("params") if isinstance(request, dict) else None
    try:
        if method not in METHODS:
            raise ProtocolError("PROTOCOL_BAD_PARAMS", "unknown method %r" % (method,))
        if not isinstance(params, dict):
            raise ProtocolError("PROTOCOL_BAD_PARAMS", "params must be an object")
        try:
            if method in TURN_METHODS:
                result, fired = _run_with_watchdog(engine, method, params, config.watchdog_s() if watchdog_s is None else watchdog_s)
                if fired:
                    return {"result": {} if result is None else result}, "WATCHDOG_FIRED"
            else:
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
