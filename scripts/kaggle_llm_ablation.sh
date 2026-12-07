#!/bin/bash
# Run the Gate 6 `llm` ablation arm on a Kaggle/Colab T4 (GPU), from the uploaded bundle. Needs internet only for the pip wheel and the
# pinned weights; the engine itself runs offline. Output: runs/ablate-llm-gpu.json (download it and put it in runs/ of the repo).
#   Kaggle: Settings -> Accelerator GPU T4 x1, Internet on. Upload gate6-bundle.zip as a dataset, then in a notebook cell:
#   !unzip -q /kaggle/input/<dataset>/gate6-bundle.zip -d /kaggle/working/g6 && bash /kaggle/working/g6/scripts/kaggle_llm_ablation.sh
set -eu
cd "$(dirname "${BASH_SOURCE[0]}")/.."
pip install -q "llama-cpp-python==0.3.38" --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cu124 huggingface_hub==1.31.0 numpy
python scripts/fetch_models.py --only llm --dest models          # SHA-256 verified against scripts/model_hashes.json
git config --global --add safe.directory '*'
export EVIDENCE_MODELS="$PWD/models" PYTHONPATH="$PWD"
python -c "import llama_cpp;print('gpu offload:', llama_cpp.llama_supports_gpu_offload())"
python eval/ablate.py --judge llm --timeout 600 --out runs/ablate-llm-gpu.json
nvidia-smi --query-gpu=memory.used --format=csv || true
