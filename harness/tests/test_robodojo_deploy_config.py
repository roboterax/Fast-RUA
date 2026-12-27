from pathlib import Path

import yaml

from rua_harness.runtime.episode import Settings

DEPLOY_YML = Path(__file__).parents[1] / "xpolicylab" / "RuaHarness" / "deploy.yml"


def test_robodojo_deploy_enables_score_ladder_by_default(monkeypatch):
    monkeypatch.delenv("RUA_HARNESS_LADDER", raising=False)
    monkeypatch.delenv("RUA_HARNESS_SKILLS", raising=False)
    cfg = yaml.safe_load(DEPLOY_YML.read_text(encoding="utf-8"))

    settings = Settings.from_config(cfg)

    assert settings.ladder is True
    assert settings.ladder == Settings().ladder
    assert settings.skills is False


def test_robodojo_deploy_ladder_can_be_disabled_via_env(monkeypatch):
    monkeypatch.setenv("RUA_HARNESS_LADDER", "false")
    cfg = yaml.safe_load(DEPLOY_YML.read_text(encoding="utf-8"))

    assert Settings.from_config(cfg).ladder is False
