# Fast-RUA Local Serving & Real-Robot Deployment (`serving/`)

Provides local OpenAI-compatible serving for `Qwen3.8-27B` checkpoints with **DFlash2 speculative decoding by default (`SPEC_METHOD=dflash`)**, plus optional **vLLM native MTP (`SPEC_METHOD=mtp`)** or **standard vLLM (`SPEC_METHOD=none`)**.

## Scripts
- `serve_vllm.sh`: Multi-GPU (`TP=2`) vLLM serving in non-thinking tool-calling mode (`qwen3_xml` parser, `enable_thinking=false`). Supports `SPEC_METHOD=dflash` (**default**, requires `DRAFT_MODEL=/path/to/Qwen3.8-27B-DFlash2`), `SPEC_METHOD=mtp` (requires a checkpoint that retains MTP head weights), and `SPEC_METHOD=none` (standard vLLM).
- `serve_dflash.py`: Python launcher with `--spec-method {dflash,mtp,none}` (**default: `dflash`**), prefix caching, chunked prefill, and CUDA graph tuning for sub-second (`<1 s`) real-robot inference.
- `local_gateway.py`: Lightweight local HTTP capture gateway forwarding harness episode requests with deterministic `chat_template_kwargs={"enable_thinking": false}`, `stream=false`, and configurable `temperature` / `top_p`.

## Decoding Settings
- **Default (`SPEC_METHOD=dflash`)**: DFlash2 speculative decoding (`num_speculative_tokens=7`, `DRAFT_MODEL=./checkpoints/Qwen3.8-27B-DFlash2`). Download [`z-lab/Qwen3.8-27B-DFlash2`](https://huggingface.co/z-lab/Qwen3.8-27B-DFlash2) locally first (`huggingface-cli download z-lab/Qwen3.8-27B-DFlash2 --local-dir ./checkpoints/Qwen3.8-27B-DFlash2`; serving scripts run offline by default and do not auto-download). Compatible with all released `Fast-RUA-27B-SFT`, `Fast-RUA-27B-RL`, and `Fast-RUA-27B-Real` checkpoints.
- **Alternative (`SPEC_METHOD=mtp`)**: vLLM native MTP (`num_speculative_tokens=3`) for checkpoints that retain built-in MTP weights in their safetensors (includes an automatic preflight check).
- **Alternative (`SPEC_METHOD=none`)**: Standard vLLM without speculative decoding.
- **Simulation benchmarks (default in `examples/eval/`)**: `TEMPERATURE=1.0`, `TOP_P=0.95` (matches `src/fast_rua/configs/embodied.yaml`).
- **Real-robot FR3 deployment (default in `examples/eval/eval_franka_real.sh`)**: `TEMPERATURE=0.35`, `TOP_P=0.9` (avoids repetitive loops when recovering from joint limits on long-horizon tasks such as Tower of Hanoi; set `TEMPERATURE=0.0 TOP_P=1.0` for greedy debugging).
- **Context budget**: setting `max_tokens=2048`–`4096` prevents very long multi-turn trajectories (~100 turns) from exceeding the context window.

## One-command DFlash2 serving on a single GPU

Follow the upstream [Installation guide](../docs/getting_started/installation.md)
for the `server` target, then start the optimized launcher with the same
`WORK_DIR`:

```bash
export WORK_DIR=/path/to/fast-rua-work
bash scripts/install.sh server
bash serving/serve_optimized.sh
```

The optimized launcher selects one GPU, prepares the pinned
Fast-RUA-27B-RL and Qwen3.8-27B-DFlash2 checkpoints in
`$WORK_DIR/checkpoints` if needed, and serves on `127.0.0.1:18080`. For
existing checkpoints, set `MODEL_PATH` and `DRAFT_MODEL` to their local
directories before running it. A first run with fresh checkpoints needs
network access and disk space for approximately 60 GB of weights.

| GPU | Default runtime | Context / max images | Default BF16 weight offload |
| --- | --- | --- | --- |
| DGX Spark (GB10) | Pinned ARM64 vLLM image | 32,768 / 12 | 0 GiB |
| RTX 4090 (24 GB) | Installed server environment, pinned x86-64 image if it fails preflight | 16,384 / 2 | 42 GiB |
| RTX 5090 (32 GB) | Installed server environment, pinned x86-64 image if it fails preflight | 16,384 / 2 | 34 GiB |

Docker paths require Docker and NVIDIA Container Toolkit. The RTX defaults
offload BF16 weights because the target and draft together exceed either
card's VRAM. Use a host with sufficient RAM for the offload budget, model
loading and the rest of the system. CPU weight offload uses PCIe bandwidth.
If you already have a compatible VRAM-fitting quantized Fast-RUA checkpoint
with a DFlash2-compatible output head, set `MODEL_PATH` to it and
`CPU_OFFLOAD_GB=0`. The Spark path has passed GPU smoke testing. The RTX
profiles have launch-argument coverage and still need end-to-end validation
on their respective GPUs.

The launcher enables prefix caching, chunked prefill, a 4 GiB multimodal
processor cache, and DFlash2 with seven draft tokens. It uses one
concurrent sequence, BF16 compute, deterministic sampling and a 512-token
output limit by default. For a prefix-cached autoregressive control on the
same settings, run:

```bash
SPEC_METHOD=none bash serving/serve_optimized.sh
```

Use `GPU_DEVICE` to select a GPU by index or UUID, `PORT` to change the
loopback port, and `DFLASH_RUNTIME=native` or `DFLASH_RUNTIME=docker` to
choose a runtime explicitly. `PYTHON_BIN` selects an alternative native
environment and `VLLM_IMAGE` selects an alternative Docker image. The
launcher checks DFlash2 registration before loading the checkpoints.
It does not install or upgrade packages in the upstream environment.

For direct use of `serve_vllm.sh`, set `DFLASH_TUNING=auto` on
DFlash2-capable builds that reject `--mamba-cache-mode align`. This
delegates cache layout, checkpoint loading and CUDA graph tuning to vLLM.
The default `DFLASH_TUNING=preset` keeps the existing tuning options.

### Measured latency on DGX Spark

In a separate offline LIBERO replay with the configuration above, enabling
DFlash2 (K=7) with prefix caching reduced mean time to a complete, validated
Python tool call from **24.33 s to 8.97 s (2.71×, 63.1% lower latency)**.
The baseline used standard autoregressive decoding with prefix caching. Both
arms used the same BF16 checkpoint, 39 identical image/text requests, one
request at a time, and three runs per arm. The mean is over per-request
medians. All 117 requests per arm produced valid tool calls. The 37 turns
with equal generated token counts still showed a 2.67× speedup.
This is a measurement of enabling DFlash2 on this setup. The `auto` option
exposes the compatible settings in the launcher.
