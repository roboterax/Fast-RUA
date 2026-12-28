import json
import sys

import pytest
from sft.scripts.export_episodes_to_sft import main, strip_task_notes
from sft.scripts.strip_task_notes import prepare

CARD = "# Task card\n\nInstruction: put the bowl away.\n\n## How this task is scored\n\nPlace the bowl."
NOTES = "\n\n## Notes for this task\n\nApproach from above.\n\n## Typical step costs\n\nAllow 20 steps."
BUDGET = "\n\nYou have up to 60 replies and 30 minutes for this episode; the simulation stands still while you think.\n"


def test_export_matches_card_without_skills(tmp_path, monkeypatch):
    episode = tmp_path / "episode"
    episode.mkdir()
    (episode / "result.json").write_text('{"success": true}')
    call = {"name": "python", "arguments": {"code": "robot.look()"}}
    transcript = [
        {"role": "system", "content": "System"},
        {"role": "user", "content": CARD + NOTES + BUDGET},
        {"role": "assistant", "tool_calls": [{"id": "a", "function": call}]},
        {"role": "tool", "tool_call_id": "a", "content": "ok"},
        {"role": "user", "content": CARD + NOTES + BUDGET},
        {"role": "assistant", "tool_calls": [{"id": "b", "function": call}]},
    ]

    def export(name, *flags):
        out = tmp_path / name
        (episode / "transcript.json").write_text(json.dumps(transcript))
        monkeypatch.setattr(sys, "argv", ["export", "--episodes-dir", str(episode), "--output-dir", str(out), *flags])
        main()
        stats = json.loads((out / "export_summary.json").read_text())["stats"]
        return (out / "train.jsonl").read_bytes(), stats["stripped_task_notes_turns"]

    cleaned, count = export("clean")
    assert count == 2
    original, count = export("original", "--keep-task-notes")
    assert count == 0
    assert json.loads(original.splitlines()[0])["messages"][1] == transcript[1]
    transcript[1]["content"] = CARD + BUDGET
    assert export("without_skills") == (cleaned, 0)
    assert json.loads(cleaned.splitlines()[1])["messages"][4] == transcript[4]


def test_rewrite_preserves_splits_images_and_targets(tmp_path):
    source, output = tmp_path / "source", tmp_path / "clean"
    (source / "images").mkdir(parents=True)
    (source / "images/start.jpg").write_bytes(b"start")
    (source / "train.index.jsonl").write_text("stale")
    parts = [{"type": "text", "text": CARD + NOTES + BUDGET}, {"type": "image", "image": "images/start.jpg"}]
    messages = [
        {"role": "system", "content": "System"},
        {"role": "user", "content": parts},
        {"role": "assistant", "content": "target"},
    ]
    row = {"id": "a", "images": ["images/start.jpg"], "messages": messages}
    raw = json.dumps(row).encode() + b"\n"
    (source / "train.jsonl").write_bytes(raw)
    parts[0]["text"] = CARD + BUDGET
    val = json.dumps(dict(row, id="b")).encode() + b"\r\n"
    (source / "val.jsonl").write_bytes(val)

    assert prepare(source, output) == 1
    assert (source / "train.jsonl").read_bytes() == raw
    assert json.loads((output / "train.jsonl").read_bytes()) == row
    assert (output / "val.jsonl").read_bytes() == val
    assert (output / "images/start.jpg").read_bytes() == b"start"
    assert not (output / "train.index.jsonl").exists()
    with pytest.raises(FileExistsError):
        prepare(source, output)


@pytest.mark.parametrize("text", ["Another message" + NOTES + BUDGET, CARD + NOTES, CARD + BUDGET])
def test_leave_unrecognized_text_alone(text):
    messages = [{"role": "system", "content": "System"}, {"role": "user", "content": text}]
    assert not strip_task_notes(messages)
    assert messages[1]["content"] == text
