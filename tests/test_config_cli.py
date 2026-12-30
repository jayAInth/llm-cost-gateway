from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest
from conftest import LARGE, SMALL, Running, ask

from llm_gateway import cli
from llm_gateway.config import ConfigError, Settings

LIVE = {"LLM_BASE_URL": "http://localhost:1/v1/", "LLM_API_KEY": "secret-value"}


def test_live_settings_come_from_the_environment() -> None:
    settings = Settings.load(env=LIVE)
    assert settings.endpoints["small"].base_url == "http://localhost:1/v1"
    assert settings.tiers["large"].model == LARGE
    assert "secret-value" not in repr(settings)


def test_model_overrides() -> None:
    settings = Settings.load(env={**LIVE, "LLM_MODEL": "one", "LLM_MODEL_LARGE": "big"})
    assert [t.model for t in settings.tiers.values()] == ["one", "one", "big"]


@pytest.mark.parametrize(
    ("env", "part"),
    [({}, "--demo"), ({"LLM_BASE_URL": "http://x"}, "LLM_API_KEY")],
)
def test_missing_endpoint_is_explained(env: dict[str, str], part: str) -> None:
    with pytest.raises(ConfigError, match=part):
        Settings.load(env=env)


def test_serve_without_an_endpoint_ends_with_a_message(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    assert cli.main(["serve"]) == 2
    assert "LLM_BASE_URL" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("change", "part"),
    [
        (("[tiers.small]", "[tiers.tiny]"), "exactly these tiers"),
        (("timeout_seconds = 60", "timeout_seconds = 0"), "timeout_seconds"),
        (("ttl_seconds", "ttl"), "cache.ttl"),
        (("[gateway]", "[gateway"), "Cannot read"),
    ],
)
def test_broken_config_is_explained(tmp_path: Path, change: tuple[str, str], part: str) -> None:
    source = Path(cli.__file__).with_name("default_config.toml").read_text()
    path = tmp_path / "config.toml"
    path.write_text(source.replace(*change))
    with pytest.raises(ConfigError, match=part):
        Settings.load(path, env=LIVE)


def test_tier_can_use_its_own_provider(tmp_path: Path) -> None:
    source = Path(cli.__file__).with_name("default_config.toml").read_text()
    extra = 'base_url = "http://other/v1"\napi_key_env = "OTHER_KEY"\n'
    path = tmp_path / "config.toml"
    path.write_text(source.replace("[tiers.large]\n", "[tiers.large]\n" + extra))
    settings = Settings.load(path, env={**LIVE, "OTHER_KEY": "k2"})
    assert settings.endpoints["large"].host == "other"
    assert settings.endpoints["small"].host == "localhost"


def test_key_commands(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    db = ["--database", str(tmp_path / "keys.db")]
    assert cli.main(["keys", "create", "shop", "--monthly-budget-usd", "2.5", *db]) == 0
    first_line, secret, _ = capsys.readouterr().out.splitlines()
    key_id = first_line.split()[0]
    stored = sqlite3.connect(tmp_path / "keys.db").execute("SELECT * FROM keys").fetchone()
    assert secret not in map(str, stored), "only the hash is stored"
    cli.main(["keys", "list", *db])
    assert "$2.50" in capsys.readouterr().out
    assert cli.main(["keys", "revoke", key_id, *db]) == 0
    assert cli.main(["keys", "revoke", "key_nope", *db]) == 1


@pytest.mark.parametrize("value", ["-1", "abc", "nan", "inf"])
def test_budget_must_be_a_sensible_amount(value: str) -> None:
    with pytest.raises(SystemExit):
        cli.main(["keys", "create", "x", f"--monthly-budget-usd={value}"])


def test_traces_use_genai_names_and_hold_no_prompt(gw: Running) -> None:
    gw.upstream.faults[SMALL] = 500
    gw.post(ask("secret question"))
    gw.last_decision()
    spans = {s.name: s for s in gw.spans.get_finished_spans()}
    failed, served = spans[f"chat {SMALL}"], spans["chat claude-sonnet-5-6"]
    request = spans["POST /v1/chat/completions"]
    assert failed.attributes and served.attributes and request.attributes and failed.parent
    assert failed.attributes["error.type"] == "server_error"
    assert served.attributes["gen_ai.operation.name"] == "chat"
    assert served.attributes["gen_ai.usage.output_tokens"] == 25
    assert served.attributes["gen_ai.response.finish_reasons"] == ("stop",)
    assert failed.parent.span_id == request.context.span_id
    assert request.attributes["gateway.tier.served"] == "medium"
    assert "secret question" not in "".join(s.to_json() for s in spans.values())
