import os
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).parents[2]
COMMON_SH = REPO_ROOT / "examples" / "eval" / "_common.sh"


def _make_fake_nvidia_smi(tmp_path: Path, count: int = 8) -> Path:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    script = bin_dir / "nvidia-smi"
    gpus = "\n".join(str(i) for i in range(count))
    script.write_text(f"#!/usr/bin/env bash\nprintf '%s\\n' '{gpus}'\n", encoding="utf-8")
    script.chmod(0o755)
    return bin_dir


def _resolve_gpus(tmp_path: Path, cuda_visible_devices: str | None) -> dict[str, str]:
    bin_dir = _make_fake_nvidia_smi(tmp_path)
    env = {
        "PATH": f"{bin_dir}:{os.environ.get('PATH', '/usr/bin:/bin')}",
        "HOME": str(tmp_path),
    }
    if cuda_visible_devices is not None:
        env["CUDA_VISIBLE_DEVICES"] = cuda_visible_devices
    cmd = (
        f'source "{COMMON_SH}" && _resolve_eval_gpus && '
        'printf "VLLM_GPUS=%s\\nSIM_GPUS=%s\\nEGL=%s\\nSAM3_GPU=%s\\nGPU_MEM_UTIL=%s\\n" '
        '"$VLLM_GPUS" "$SIM_GPUS" "$EGL" "$SAM3_GPU" "$GPU_MEM_UTIL"'
    )
    out = subprocess.check_output(["bash", "-c", cmd], env=env, text=True)
    return dict(line.split("=", 1) for line in out.strip().splitlines())


def test_resolve_eval_gpus_respects_two_card_cuda_visible_devices(tmp_path: Path):
    got = _resolve_gpus(tmp_path, "1,2")
    assert got == {
        "VLLM_GPUS": "1",
        "SIM_GPUS": "2",
        "EGL": "2",
        "SAM3_GPU": "2",
        "GPU_MEM_UTIL": "0.85",
    }


def test_resolve_eval_gpus_respects_single_nonzero_gpu(tmp_path: Path):
    got = _resolve_gpus(tmp_path, "3")
    assert got == {
        "VLLM_GPUS": "3",
        "SIM_GPUS": "3",
        "EGL": "3",
        "SAM3_GPU": "3",
        "GPU_MEM_UTIL": "0.65",
    }


def test_resolve_eval_gpus_respects_three_card_cuda_visible_devices(tmp_path: Path):
    got = _resolve_gpus(tmp_path, "2, 5, 6")
    assert got == {
        "VLLM_GPUS": "2,5",
        "SIM_GPUS": "6",
        "EGL": "6",
        "SAM3_GPU": "6",
        "GPU_MEM_UTIL": "0.85",
    }


def test_resolve_eval_gpus_falls_back_to_nvidia_smi_when_unset(tmp_path: Path):
    got = _resolve_gpus(tmp_path, None)
    assert got["VLLM_GPUS"] == "0,1"
    assert got["SIM_GPUS"] == "2,3,4,5,6,7"
    assert got["EGL"] == "2"
    assert got["SAM3_GPU"] == "2"


def test_batch_gpus_respects_cuda_visible_devices(tmp_path: Path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    smi = bin_dir / "nvidia-smi"
    smi.write_text(
        "#!/usr/bin/env bash\n"
        'if [[ "$*" == *"memory.total"* ]]; then\n'
        "  printf '0, GPU-0, 81920, 0, 81920\\n1, GPU-1, 81920, 0, 81920\\n2, GPU-2, 81920, 0, 81920\\n'\n"
        'elif [[ "$*" == *"compute-apps"* ]]; then\n'
        "  true\n"
        "else\n"
        "  printf '0\\n1\\n2\\n'\n"
        "fi\n",
        encoding="utf-8",
    )
    smi.chmod(0o755)
    env_file = tmp_path / "env.sh"
    env_file.write_text("", encoding="utf-8")
    env = {
        "PATH": f"{bin_dir}:{os.environ.get('PATH', '/usr/bin:/bin')}",
        "HOME": str(tmp_path),
        "RUA_HARNESS_ENV": str(env_file),
        "CUDA_VISIBLE_DEVICES": "1,2",
    }
    batch_sh = REPO_ROOT / "harness" / "scripts" / "batch.sh"
    out = subprocess.check_output(["bash", str(batch_sh), "--gpus"], env=env, text=True)
    lines = {line.split()[0]: line for line in out.splitlines() if line.strip() and line.split()[0].isdigit()}
    assert "(not in GPUS)" in lines["0"]
    assert "launch ok" in lines["1"]
    assert "launch ok" in lines["2"]
