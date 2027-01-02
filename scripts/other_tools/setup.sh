#!/usr/bin/env bash
# setup.sh <rebl|gui-explorer|scengen|reasoningbank>: the tool's own code at a fixed version, from its authors'
# page, and a Python of its own. None of it is kept in this repository (ReBL names no licence). The place is $PARITY_TOOL_HOME.
set -euo pipefail
tool="$1"; home="${PARITY_TOOL_HOME:?the folder for the tool}"; here="$(cd "$(dirname "$0")" && pwd)"
case "$tool" in
  rebl) url=https://github.com/datareviewtest/ReBL.git commit=8c9ce57ff445261a0c40cecb7bb0fb7c17ea2b13 ;;
  gui-explorer) url=https://github.com/JiuTian-VL/GUI-explorer.git commit=01338e8ccc1c21d9897642ba197c6ac177e90118 ;;
  scengen) url=https://github.com/TASIRGroup/ScenGen.git commit=17cb3384d12d63a9bd7f0f09ec47d33f570e1fac ;;
  reasoningbank) url=https://github.com/google-research/reasoning-bank.git commit=ed80611788292ea739f1effd31f16c53823b8a0d ;;
  *) echo "unknown tool: $tool"; exit 2 ;;
esac
mkdir -p "$home"; cd "$home"
if [ ! -d source ]; then
  git init -q source; git -C source remote add origin "$url"
  for try in 1 2 3; do git -C source fetch -q --depth 1 origin "$commit" && break; [ "$try" = 3 ] && exit 1; sleep 10; done
  git -C source checkout -q FETCH_HEAD
fi
[ "$(git -C source rev-parse HEAD)" = "$commit" ]
if [ "$tool" = reasoningbank ]; then
  # Of its requirements only what its agent loads; no browser.
  python3 -m venv uv; uv/bin/pip --quiet --disable-pip-version-check install uv
  uv/bin/uv venv --quiet --python 3.12 venv
  uv/bin/uv pip install --quiet --python venv/bin/python "browsergym-core==0.14.1" "browsergym-experiments==0.14.1" \
    "langchain>=0.3.26,<2" "langchain-anthropic>=0.3.19,<2" "langchain-community>=0.3.26,<1" "langchain-openai>=1.1.11,<2" \
    "openai>=2.26.0,<3" google-genai transformers tiktoken joblib pyyaml "uiautomator2>=3.2.5,<4"
  PARITY_TOOL_SOURCE="$home/source" OPENAI_API_KEY=none venv/bin/python "$here/reasoningbank_adapter.py" prepare > prepare.txt 2>&1 || { tail -c 3000 prepare.txt; exit 1; }
  exit 0
fi
if [ "$tool" = scengen ]; then
  # Its requirements.txt, with two changes: paddlepaddle 2.4.2 is offered no more, 2.6.2 is the oldest 2.x that is (it only runs
  # the text model, which stays the same); httpx and numpy from the time of the others, which newer ones break.
  python3 -m venv uv; uv/bin/pip --quiet --disable-pip-version-check install uv
  uv/bin/uv venv --quiet --python 3.9 venv
  uv/bin/uv pip install --quiet --python venv/bin/python "openai==1.1.1" "paddlepaddle==2.6.2" "paddleocr==2.7.0.3" \
    "opencv-python==4.6.0.66" "opencv-contrib-python==4.6.0.66" "httpx<0.28" "numpy<1.24" setuptools "uiautomator2>=3.2.5,<4"
  ldconfig -p | grep -q libGL.so.1 || sudo apt-get install -yq libgl1 >/dev/null
  PARITY_TOOL_SOURCE="$home/source" PARITY_SERIAL="" PARITY_PACKAGE="" OPENAI_API_KEY=none \
    venv/bin/python "$here/scengen_adapter.py" prepare > prepare.txt 2>&1 || { tail -c 3000 prepare.txt; exit 1; }
  exit 0
fi
python3 -m venv venv
pip="venv/bin/pip --quiet --disable-pip-version-check"
if [ "$tool" = rebl ]; then
  # ReBL names no versions: openai before 1.0 is the one its calls are written for
  $pip install "openai==0.28.1" "uiautomator2>=3.2.5,<4" pandas openpyxl tiktoken python-dotenv
else
  touch source/.env # it insists on the file; the settings come from the adapter
  $pip install "torch>=2.4" "torchvision>=0.19" --index-url https://download.pytorch.org/whl/cpu
  grep -vE '^(torch|torchvision|torchaudio|opencv-contrib-python-headless|transformers)([>=]|$)' source/requirements.txt > wanted.txt
  # Its list leaves openai out, and names no version of transformers: from 5 on a picture's features come in another form, which
  # its code does not read.
  $pip install -r wanted.txt opencv-contrib-python-headless openai "transformers>=4.51,<5"
  venv/bin/python - <<'PY'
from huggingface_hub import snapshot_download
snapshot_download("google/siglip-so400m-patch14-384", ignore_patterns=["*.msgpack", "*.h5", "*.bin"])
PY
fi
