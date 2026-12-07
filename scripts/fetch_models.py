"""Fetch the pinned model weights for the Gate 6 Judges into models/ (build time only; the container has no network at run time).

    python scripts/fetch_models.py [--only encoder,nli,llm] [--dest models] [--verify-only]

Every file is pinned by repository revision (a full commit hash) and by SHA-256 of the exact bytes. A file whose hash does
not match is deleted and the script exits 1: weights are never used unverified. The Dockerfile runs this once at build time;
for an offline build, copy a previously fetched models/ directory into the build context and the script only verifies it.
"""
import argparse
import hashlib
import os
import sys

MODELS = {
    "encoder": {
        "repo": "sentence-transformers/all-MiniLM-L6-v2", "revision": "1110a243fdf4706b3f48f1d95db1a4f5529b4d41",
        "files": ["config.json", "model.safetensors", "modules.json", "sentence_bert_config.json", "special_tokens_map.json",
                  "tokenizer.json", "tokenizer_config.json", "vocab.txt", "1_Pooling/config.json", "config_sentence_transformers.json"],
    },
    "nli": {
        "repo": "cross-encoder/nli-deberta-v3-xsmall", "revision": "a150876415327c80daeff35ca6f68f5ed8cf5c24",
        "files": ["added_tokens.json", "config.json", "model.safetensors", "special_tokens_map.json", "spm.model", "tokenizer.json", "tokenizer_config.json"],
    },
    "llm": {
        "repo": "Qwen/Qwen3-4B-GGUF", "revision": "bc640142c66e1fdd12af0bd68f40445458f3869b",
        "files": ["Qwen3-4B-Q4_K_M.gguf"],
    },
}
HASHES_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "model_hashes.json")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--only", default=",".join(MODELS))
    ap.add_argument("--dest", default="models")
    ap.add_argument("--verify-only", action="store_true")
    ap.add_argument("--pin", action="store_true", help="write the SHA-256 of what is on disk to scripts/model_hashes.json (first fetch only)")
    args = ap.parse_args(argv[1:])
    import json
    pinned = json.load(open(HASHES_FILE)) if os.path.exists(HASHES_FILE) else {}
    bad = 0
    for key in args.only.split(","):
        spec = MODELS[key]
        root = os.path.join(args.dest, key)
        for name in spec["files"]:
            path = os.path.join(root, *name.split("/"))
            if not os.path.exists(path):
                if args.verify_only:
                    print("MISSING %s/%s" % (key, name))
                    bad += 1
                    continue
                from huggingface_hub import hf_hub_download
                hf_hub_download(spec["repo"], name, revision=spec["revision"], local_dir=root)
            digest = sha256(path)
            tag = "%s/%s" % (key, name)
            if args.pin:
                pinned[tag] = digest
            elif tag not in pinned or pinned[tag] != digest:
                print("HASH MISMATCH %s: %s" % (tag, digest))
                os.remove(path)
                bad += 1
                continue
            print("ok %s %s" % (tag, digest[:12]))
    if args.pin:
        json.dump(pinned, open(HASHES_FILE, "w"), indent=1, sort_keys=True)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
