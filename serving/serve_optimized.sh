#!/usr/bin/env bash
# Configure and launch single-GPU Fast-RUA after scripts/install.sh server.
set -euo pipefail

case "${1:-}" in
  -h | --help)
    cat << 'HELP'
Usage: WORK_DIR=/path/to/fast-rua-work bash serving/serve_optimized.sh [vLLM options]

GPU_DEVICE selects one GPU by nvidia-smi index or UUID (default: 0).
WORK_DIR is the directory used by the upstream server installer.
MODEL_PATH and DRAFT_MODEL can point to existing local checkpoints.
The default official checkpoints are downloaded into WORK_DIR/checkpoints.
SPEC_METHOD=dflash enables DFlash2; SPEC_METHOD=none runs the prefix-cached baseline.
DFLASH_RUNTIME=auto uses Docker for Spark and tries native before Docker for RTX.
PYTHON_BIN overrides the interpreter in WORK_DIR/envs/server for native serving and downloads.
CPU_OFFLOAD_GB overrides the RTX BF16 weight offload budget; a local quantized model defaults to 0.
HELP
    exit 0
    ;;
esac

: "${WORK_DIR:?Point WORK_DIR to the directory from scripts/install.sh server}"
root=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
work=$(realpath -m "$WORK_DIR")
python=${PYTHON_BIN:-$work/envs/server/bin/python}
device=${GPU_DEVICE:-0}
gpu=$(nvidia-smi --id="$device" --query-gpu=name,uuid --format=csv,noheader)
IFS=',' read -r name uuid <<< "$gpu"
uuid=${uuid// /}
[[ $uuid == GPU-* && $gpu != *$'\n'* ]] || {
  echo "Select one NVIDIA GPU with GPU_DEVICE." >&2
  exit 2
}

case "$name" in
  *GB10*)
    default_runtime=docker
    default_offload=0
    default_context=32768
    default_images=12
    default_utilization=0.70
    ;;
  *RTX\ 4090* | *RTX\ 5090*)
    default_runtime=native
    default_offload=42
    [[ $name != *RTX\ 5090* ]] || default_offload=34
    default_context=16384
    default_images=2
    default_utilization=0.88
    ;;
  *)
    echo "No single-GPU profile for '$name'. Use serving/serve_vllm.sh for custom settings." >&2
    exit 2
    ;;
esac

requested_runtime=${DFLASH_RUNTIME:-auto}
case "$requested_runtime" in
  auto) runtime=$default_runtime ;;
  native | docker) runtime=$requested_runtime ;;
  *)
    echo "DFLASH_RUNTIME expects auto, native or docker." >&2
    exit 2
    ;;
esac
: "${SPEC_METHOD:=dflash}"
[[ $SPEC_METHOD == dflash || $SPEC_METHOD == none ]] || {
  echo "SPEC_METHOD expects dflash or none." >&2
  exit 2
}

model_repo=Haodong082399/Fast-RUA-27B-RL
draft_repo=z-lab/Qwen3.8-27B-DFlash2
model_revision=5b1079a212feeb20c649c516d46acc64227d5a44
draft_revision=50307d4c4cde6860d4eee73e2547cd786fe8e8a4
model=${MODEL_PATH:-$work/checkpoints/Fast-RUA-27B-RL}
draft=${DRAFT_MODEL:-$work/checkpoints/Qwen3.8-27B-DFlash2}

probe_runtime() {
  "$@" - "$SPEC_METHOD" << 'PY'
import sys
from importlib.metadata import version

try:
    if sys.argv[1] == "dflash":
        from vllm import ModelRegistry

        if "DFlash2DraftModel" not in ModelRegistry.get_supported_archs():
            raise RuntimeError("DFlash2DraftModel is absent")
    print(f"Serving runtime: vLLM {version('vllm')}", flush=True)
except Exception as error:
    raise SystemExit(f"Serving preflight failed: {error}") from error
PY
}

if [[ $runtime == native ]] && ! { [[ -x $python ]] && probe_runtime "$python"; }; then
  if [[ $requested_runtime == native ]]; then
    echo "Run scripts/install.sh server with WORK_DIR, or set PYTHON_BIN to a compatible build." >&2
    exit 2
  fi
  echo "The native serving environment is unavailable or incompatible. Trying the pinned Docker image." >&2
  runtime=docker
fi
if [[ $runtime == docker ]]; then
  image=${VLLM_IMAGE:-}
  if [[ -z $image ]]; then
    case "$(uname -m)" in
      aarch64) digest=d835af2c76ac370346ada7d8e8e61152fbf0a401b03f7732be3039fb49951d67 ;;
      x86_64) digest=5db74326d369be645e368454e81e0fd46e5bc0b383996254838bd776ebcd88ae ;;
      *)
        echo "Set VLLM_IMAGE to a DFlash2-capable image for this host." >&2
        exit 2
        ;;
    esac
    # Platform-specific digests from the same vllm-openai qwen4 image index.
    image=vllm/vllm-openai@sha256:$digest
  fi
  docker image inspect "$image" > /dev/null 2>&1 || docker pull "$image"
  probe_runtime docker run --rm --pull never -i --entrypoint python3 "$image"
fi

prepare_checkpoint() {
  local path=$1 repo=$2 revision=$3 supplied=$4
  local complete="$path/.fast-rua-$revision.complete"
  if [[ -s "$path/config.json" ]] && compgen -G "$path/*.safetensors" > /dev/null &&
    [[ -n $supplied || -f "$complete" ]]; then
    return
  fi
  if [[ -n $supplied ]]; then
    echo "Expected config.json and safetensors in $path" >&2
    return 1
  fi
  [[ -x $python ]] || {
    echo "Set PYTHON_BIN to a Python with huggingface_hub or provide local weights." >&2
    return 1
  }
  HF_HUB_OFFLINE=0 "$python" - "$repo" "$revision" "$path" << 'PY'
import sys
from huggingface_hub import snapshot_download

snapshot_download(repo_id=sys.argv[1], revision=sys.argv[2], local_dir=sys.argv[3],
                  allow_patterns=["*.json", "*.jinja", "*.model", "*.safetensors"])
PY
  # An interrupted download must resume even if some checkpoint files exist.
  : > "$complete"
}
prepare_checkpoint "$model" "$model_repo" "$model_revision" "${MODEL_PATH:-}"
if [[ $SPEC_METHOD == dflash ]]; then
  prepare_checkpoint "$draft" "$draft_repo" "$draft_revision" "${DRAFT_MODEL:-}"
fi

# Native paths and Docker mounts both refer to the same local checkpoints.
model=$(realpath "$model")
[[ $SPEC_METHOD == none ]] || draft=$(realpath "$draft")
if [[ $default_offload != 0 && -z ${CPU_OFFLOAD_GB:-} && -x $python ]] &&
  "$python" -c \
    'import json, sys; sys.exit(not json.load(open(sys.argv[1])).get("quantization_config"))' "$model/config.json"; then
  default_offload=0
fi
offload=${CPU_OFFLOAD_GB:-$default_offload}
[[ $offload =~ ^[0-9]+([.][0-9]+)?$ ]] || {
  echo "CPU_OFFLOAD_GB must be nonnegative." >&2
  exit 2
}

export TP_SIZE=1 SPEC_METHOD DFLASH_TUNING=auto
export MAX_MODEL_LEN=${MAX_MODEL_LEN:-$default_context} MAX_IMAGES=${MAX_IMAGES:-$default_images}
export GPU_MEM_UTIL=${GPU_MEM_UTIL:-$default_utilization} MAX_NUM_SEQS=${MAX_NUM_SEQS:-1}
export MAX_NUM_BATCHED_TOKENS=${MAX_NUM_BATCHED_TOKENS:-8192} MAX_NEW_TOKENS=${MAX_NEW_TOKENS:-512}
export NUM_SPECULATIVE_TOKENS=${NUM_SPECULATIVE_TOKENS:-7}
export HOST=${HOST:-127.0.0.1} PORT=${PORT:-18080} SERVED_NAME=${SERVED_NAME:-fast-rua-27b-rl}
export TEMPERATURE=${TEMPERATURE:-0.0} TOP_P=${TOP_P:-1.0} ENABLE_THINKING=${ENABLE_THINKING:-false}
args=(--mm-processor-cache-gb 4 --enable-prompt-tokens-details)
[[ $SPEC_METHOD != none ]] || args+=(--enable-prefix-caching --enable-chunked-prefill)
[[ $offload == 0 ]] || args+=(--cpu-offload-gb "$offload")
printf 'GPU=%s runtime=%s method=%s context=%s images=%s CPU offload=%s GiB\n' \
  "$name" "$runtime" "$SPEC_METHOD" "$MAX_MODEL_LEN" "$MAX_IMAGES" "$offload" >&2

if [[ $runtime == native ]]; then
  if [[ -z ${CUDA_HOME:-} ]]; then
    toolkit=$("$python" -c 'import sysconfig; print(sysconfig.get_path("purelib"))')/nvidia/cu13
    if [[ -x $toolkit/bin/nvcc ]]; then
      export CUDA_HOME=$toolkit
      export PATH="$CUDA_HOME/bin:$PATH"
    fi
  fi
  export CUDA_VISIBLE_DEVICES=$uuid PYTHON_BIN=$python MODEL_PATH=$model DRAFT_MODEL=$draft
  exec bash "$root/serve_vllm.sh" "${args[@]}" "$@"
fi

cache=${DFLASH_CACHE_DIR:-$work/cache/fast-rua-dflash2}
mkdir -p "$cache"
mounts=(--mount "type=bind,src=$root,dst=/serving,readonly"
  --mount "type=bind,src=$model,dst=/model,readonly"
  --mount "type=bind,src=$(realpath "$cache"),dst=/root/.cache")
if [[ $SPEC_METHOD == dflash ]]; then
  mounts+=(--mount "type=bind,src=$draft,dst=/draft,readonly")
fi
exec docker run --rm --pull never --gpus "device=$uuid" --network host --ipc host \
  --entrypoint /bin/bash "${mounts[@]}" \
  -e CUDA_VISIBLE_DEVICES=0 -e MODEL_PATH=/model -e DRAFT_MODEL=/draft \
  -e TP_SIZE -e SPEC_METHOD -e DFLASH_TUNING -e NUM_SPECULATIVE_TOKENS \
  -e HOST -e PORT -e SERVED_NAME -e TEMPERATURE -e TOP_P -e ENABLE_THINKING \
  -e MAX_MODEL_LEN -e MAX_IMAGES -e GPU_MEM_UTIL \
  -e MAX_NUM_SEQS -e MAX_NUM_BATCHED_TOKENS -e MAX_NEW_TOKENS \
  "$image" /serving/serve_vllm.sh "${args[@]}" "$@"
