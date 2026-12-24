"""Make a skill-free copy of an existing action dataset before rebuilding its length index."""

import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from sft.scripts.export_episodes_to_sft import strip_task_notes


def prepare(source: Path, output: Path) -> int:
    """Stream the original splits, sharing images but never reusing offsets or lengths."""
    if output.exists():
        raise FileExistsError(output)
    output.parent.mkdir(parents=True, exist_ok=True)
    changed = 0
    with TemporaryDirectory(dir=output.parent) as work:
        tmp = Path(work)
        for name in ("train.jsonl", "val.jsonl"):
            if name == "val.jsonl" and not (source / name).exists():
                continue
            with (source / name).open("rb") as rows, (tmp / name).open("wb") as out:
                for line in rows:
                    if line.strip():
                        row = json.loads(line)
                        if strip_task_notes(row["messages"]):
                            line = (json.dumps(row, ensure_ascii=False, separators=(",", ":")) + "\n").encode()
                            changed += 1
                    out.write(line)
        images = source / "images"
        if images.is_dir():
            (tmp / "images").symlink_to(images.resolve(), target_is_directory=True)
        tmp.rename(output)
    return changed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True, help="New directory for the cleaned splits.")
    args = parser.parse_args()
    changed = prepare(args.data_dir, args.output_dir)
    print(f"Stripped task notes from {changed} decisions. Rebuild the training index with python -m sft.action_index.")


if __name__ == "__main__":
    main()
