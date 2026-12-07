"""Offline model access for the Gate 6 Judges: pinned weights from a local directory, never from the network.

Weights live in `<models dir>/<encoder|nli|llm>/` (fetched at build time by scripts/fetch_models.py, SHA-256 verified; see the
Dockerfile). The directory is `$EVIDENCE_MODELS`, else `/app/models`, else `<repo>/models`. Every loader refuses to run if the
files are missing (ModelUnavailable), and the Hugging Face libraries are forced offline before they are imported, so a missing
file can never turn into a download. One CPU thread is used for torch so results do not depend on the machine's core count.
"""
import hashlib
import json
import os
import threading

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
os.environ.setdefault("OMP_NUM_THREADS", "1")


class ModelUnavailable(Exception):
    """The weights, or a library needed to run them, are not present."""


def model_dir(name):
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    for root in (os.environ.get("EVIDENCE_MODELS"), "/app/models", os.path.join(here, "models")):
        if root and os.path.isdir(os.path.join(root, name)):
            return os.path.join(root, name)
    raise ModelUnavailable("model files for '%s' not found (set EVIDENCE_MODELS or run scripts/fetch_models.py)" % name)


def weights_hash(name):
    """A short hash of the pinned file hashes of one model (from scripts/model_hashes.json), recorded in the report."""
    path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts", "model_hashes.json")
    try:
        data = json.load(open(path))
    except (IOError, OSError, ValueError):
        return "unpinned"
    items = sorted((k, v) for k, v in data.items() if k.startswith(name + "/"))
    return hashlib.sha256(json.dumps(items).encode("utf-8")).hexdigest()[:16] if items else "unpinned"


_LOCK = threading.Lock()
_CACHE = {}


def _torch():
    try:
        import torch
    except ImportError as exc:
        raise ModelUnavailable("torch is not installed: %s" % exc)
    torch.set_num_threads(1)
    return torch


class Encoder(object):
    """Sentence encoder (all-MiniLM-L6-v2): mean pooling, unit length, 128 tokens at most. Embeddings are cached per text."""

    def __init__(self):
        torch = _torch()
        from transformers import AutoModel, AutoTokenizer
        path = model_dir("encoder")
        self.torch = torch
        self.tok = AutoTokenizer.from_pretrained(path, local_files_only=True)
        self.model = AutoModel.from_pretrained(path, local_files_only=True).eval()
        self.cache = {}

    def embed(self, texts):
        torch = self.torch
        if len(self.cache) > 4000:
            self.cache.clear()
        todo = [t for t in dict.fromkeys(texts) if t not in self.cache]
        for i in range(0, len(todo), 64):
            batch = todo[i:i + 64]
            enc = self.tok(batch, padding=True, truncation=True, max_length=128, return_tensors="pt")
            with torch.no_grad():
                out = self.model(**enc).last_hidden_state
            mask = enc["attention_mask"].unsqueeze(-1).to(out.dtype)
            pooled = (out * mask).sum(1) / mask.sum(1).clamp(min=1e-9)
            pooled = torch.nn.functional.normalize(pooled, dim=1)
            for text, vec in zip(batch, pooled):
                self.cache[text] = vec
        return [self.cache[t] for t in texts]

    def sim_matrix(self, left, right):
        """Cosine similarity matrix (len(left) x len(right)) as nested Python floats."""
        if not left or not right:
            return [[] for _ in left]
        a = self.torch.stack(self.embed(left))
        b = self.torch.stack(self.embed(right))
        return (a @ b.T).tolist()


class NLI(object):
    """Cross-encoder NLI (nli-deberta-v3-xsmall). `probs(pairs)` -> [(contradiction, entailment, neutral)] for (premise, hypothesis)."""

    def __init__(self):
        torch = _torch()
        from transformers import AutoModelForSequenceClassification, AutoTokenizer
        path = model_dir("nli")
        self.torch = torch
        self.tok = AutoTokenizer.from_pretrained(path, local_files_only=True)
        self.model = AutoModelForSequenceClassification.from_pretrained(path, local_files_only=True).eval()
        labels = {int(k): v.lower() for k, v in self.model.config.id2label.items()}
        self.order = [next(i for i, v in labels.items() if v == name) for name in ("contradiction", "entailment", "neutral")]
        self.cache = {}

    def probs(self, pairs):
        torch = self.torch
        if len(self.cache) > 4000:
            self.cache.clear()
        todo = [p for p in dict.fromkeys(pairs) if p not in self.cache]
        for i in range(0, len(todo), 16):
            batch = todo[i:i + 16]
            enc = self.tok([p for p, _h in batch], [h for _p, h in batch], padding=True, truncation=True, max_length=256, return_tensors="pt")
            with torch.no_grad():
                logits = self.model(**enc).logits
            prob = torch.softmax(logits, dim=1)[:, self.order].tolist()
            for pair, row in zip(batch, prob):
                self.cache[pair] = tuple(row)
        return [self.cache[p] for p in pairs]


def get_encoder():
    with _LOCK:
        if "encoder" not in _CACHE:
            _CACHE["encoder"] = Encoder()
        return _CACHE["encoder"]


def get_nli():
    with _LOCK:
        if "nli" not in _CACHE:
            _CACHE["nli"] = NLI()
        return _CACHE["nli"]

