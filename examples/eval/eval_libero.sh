#!/usr/bin/env bash
# Evaluate a Fast-RUA checkpoint on LIBERO / LIBERO-Robotiq using the 3D rua_harness.
#
# Mode A — One-click (set MODEL_PATH; auto-starts SAM3 + vLLM [default: DFlash2] + gateway;
#   simulator Python/env auto-detected from harness/.venvs/bench-libero or $WORK_DIR/envs/libero):
#   MODEL_PATH=./checkpoints/Fast-RUA-27B-RL \
#   DRAFT_MODEL=./checkpoints/Qwen3.8-27B-DFlash2 \
#   SAM3_CHECKPOINT_PATH=/path/to/sam3.pt \
#   TASK=libero_spatial_t0 SEED=0 bash examples/eval/eval_libero.sh
#
# Mode B — Reuse an already-running server (omit MODEL_PATH; set API_BASE / MODEL):
#   API_BASE=http://127.0.0.1:48710/v1 MODEL=fast-rua-qwen27b \
#   TASK=libero_spatial_t0 SEED=0 bash examples/eval/eval_libero.sh
#
# Batch mode across all LIBERO tasks:
#   MODE=batch RUN_NAME=libero_eval MAX_RUNNING=8 SEEDS="0,1,2" ... bash examples/eval/eval_libero.sh
#
# Batch seeds must fit NumPy's unsigned 32-bit range. Reusing a run name resumes its
# pending queue. An empty queue is generated again once its runner exits.
# For multi-node Ray cluster evaluation across all 4 LIBERO suites, use rl/scripts/eval_libero.sh.
set -euo pipefail

ROOT=$(cd "$(dirname "$0")/../.." && pwd -P)
HARNESS=$ROOT/harness
# shellcheck source=_common.sh
source "$ROOT/examples/eval/_common.sh"
load_harness_env
PYTHON=${RUA_HARNESS_PYTHON:-python3}

MODE=${MODE:-single}                       # single | batch
PROFILE=${PROFILE:-libero}                 # libero | libero_robotiq
DEPTH=${DEPTH:-true}
MAX_TURNS=${MAX_TURNS:-60}
BUDGET_S=${BUDGET_S:-1800}
IMAGES_MAX=${IMAGES_MAX:-20}
IMAGES_LOW=${IMAGES_LOW:-14}
OUT_DIR=${OUT_DIR:-$ROOT/runs/eval_libero}

start_eval_backend_if_needed

export OPENAI_API_KEY=${OPENAI_API_KEY:-local-eval}
export PYTHONPATH="$HARNESS/src${PYTHONPATH:+:$PYTHONPATH}"
export NO_PROXY=${NO_PROXY:-*}
export no_proxy=${no_proxy:-*}

if [[ "$MODE" == "batch" ]]; then
  RUN_NAME=${RUN_NAME:-libero_$(date +%Y%m%d_%H%M%S)}
  MAX_RUNNING=${MAX_RUNNING:-4}
  SEEDS=${SEEDS:-"0"}
  mkdir -p "$HARNESS/logs"
  TODO="$HARNESS/logs/${RUN_NAME}.todo"
  (
    # A drained queue can belong to an active runner waiting on its last attempt.
    flock -n 9 || {
      echo "another runner of $RUN_NAME is running here" >&2
      exit 1
    }
    [[ ! -s "$TODO" ]] || exit 0
    "$PYTHON" - "$SEEDS" "$TODO" << 'PY'
import sys
from pathlib import Path
from rua_harness.benches.libero import protocol as P

try:
    seeds = [int(s) for s in sys.argv[1].split(",") if s.strip()]
    # The simulator passes each seed directly to numpy.random.seed before choosing its initial state.
    if not seeds or any(not 0 <= seed < 2**32 for seed in seeds):
        raise ValueError
except ValueError:
    raise SystemExit("SEEDS must contain integers between 0 and 4294967295") from None
lines = [
    f"libero {P.task_name(suite, index)} {seed}"
    for suite in P.BASES
    for index in range(P.TASKS_PER_SUITE)
    for seed in seeds
]
todo = Path(sys.argv[2])
pending = Path(f"{todo}.new")
pending.write_text("\n".join(lines) + "\n", encoding="utf-8")
pending.replace(todo)
print(f"Wrote {len(lines)} LIBERO episodes to {todo}")
PY
  ) 9> "$HARNESS/logs/${RUN_NAME}.runner.lock"
  export RUA_HARNESS_API=openai
  export RUA_HARNESS_API_BASE="$API_BASE"
  export RUA_HARNESS_MODEL="$MODEL"
  export RUA_HARNESS_SAM3_URL="$SAM3_URL"
  export RUA_HARNESS_RESPONSES=false
  export RUA_HARNESS_STREAM=false
  export RUA_HARNESS_REASONING_EFFORT=""
  export RUA_HARNESS_DEPTH="$DEPTH"
  export RUA_HARNESS_MAX_TURNS="$MAX_TURNS"
  export RUA_HARNESS_BUDGET_S="$BUDGET_S"
  export RUA_HARNESS_IMAGES_MAX="$IMAGES_MAX"
  export RUA_HARNESS_IMAGES_LOW="$IMAGES_LOW"
  export GPUS="${GPUS:-$SIM_GPUS}"
  export RUA_HARNESS_PYTHON="$PYTHON"
  export EXTRA_ARGS="--profile ${PROFILE}${EXTRA_ARGS:+ $EXTRA_ARGS}"
  bash "$HARNESS/scripts/bench_batch.sh" "$RUN_NAME" "$MAX_RUNNING"
  exit $?
fi

TASK=${TASK:-libero_spatial_t0}
SEED=${SEED:-0}
: "${RUA_HARNESS_LIBERO_PYTHON:?LIBERO Python not found (run harness/scripts/setup/setup_libero.sh, set WORK_DIR, or set RUA_HARNESS_LIBERO_PYTHON)}"

CMD=(
  "$PYTHON" -u -m rua_harness.benches.run
  --bench libero
  --task "$TASK"
  --seed "$SEED"
  --profile "$PROFILE"
  --python "$RUA_HARNESS_LIBERO_PYTHON"
  --egl "$EGL"
  --out "$OUT_DIR"
  --set api=openai
  --set "api_base=$API_BASE"
  --set "model=$MODEL"
  --set "sam3_url=$SAM3_URL"
  --set responses=false
  --set stream=false
  --set reasoning_effort=
  --set "depth=$DEPTH"
  --set "max_turns=$MAX_TURNS"
  --set "budget_s=$BUDGET_S"
  --set "images_max=$IMAGES_MAX"
  --set "images_low=$IMAGES_LOW"
)
if [[ -n "${RUA_HARNESS_LIBERO_ENV:-}" ]]; then
  CMD+=(--env-file "$RUA_HARNESS_LIBERO_ENV")
fi

"${CMD[@]}" "$@"
