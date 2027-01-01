#!/usr/bin/env bash
# setup.sh <rebl|gui-explorer|reasoningbank>: the tool's own code at a fixed version, from its authors' page, and a Python of its
# own. None of it is kept in this repository (ReBL names no licence). The place is $PARITY_TOOL_HOME.
set -euo pipefail
tool="$1"; home="${PARITY_TOOL_HOME:?the folder for the tool}"
case "$tool" in
  rebl) url=https://github.com/datareviewtest/ReBL.git commit=8c9ce57ff445261a0c40cecb7bb0fb7c17ea2b13 ;;
  gui-explorer) url=https://github.com/JiuTian-VL/GUI-explorer.git commit=01338e8ccc1c21d9897642ba197c6ac177e90118 ;;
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
[ "$tool" != reasoningbank ] || exit 0 # only its prompts are used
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
