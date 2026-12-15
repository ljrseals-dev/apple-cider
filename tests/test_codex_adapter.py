import subprocess

from executor.codex_adapter import CodexAdapter, ResponsesProvider


def test_codex_adapter_uses_workspace_sandbox_and_responses_provider(monkeypatch, tmp_path):
    monkeypatch.setenv("APPLE_CIDER_MODEL_API_KEY", "test-secret-not-an-argument")
    monkeypatch.setenv("GH_TOKEN", "must-not-reach-specialist")
    captured = {}

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        captured["kwargs"] = kwargs
        return subprocess.CompletedProcess(cmd, 0, stdout='{"accepted": true}', stderr="")

    monkeypatch.setattr("executor.codex_adapter.subprocess.run", fake_run)
    adapter = CodexAdapter(ResponsesProvider(base_url="https://api.openai.com/v1", model="gpt-6"))
    result = adapter.dispatch_specialist("northstar_repository_architect", {"wo_id": "wo-1"}, str(tmp_path), dry_run=False)
    assert result["accepted"] is True
    cmd = captured["cmd"]
    assert "--ignore-user-config" in cmd
    assert "--sandbox" in cmd and cmd[cmd.index("--sandbox") + 1] == "workspace-write"
    assert "--ask-for-approval" in cmd and cmd[cmd.index("--ask-for-approval") + 1] == "never"
    assert "--cd" in cmd and cmd[cmd.index("--cd") + 1] == str(tmp_path)
    assert cmd[-1] == "-"
    assert "northstar_repository_architect" in captured["kwargs"]["input"]
    assert "test-secret-not-an-argument" not in cmd
    child_env = captured["kwargs"]["env"]
    assert child_env["APPLE_CIDER_MODEL_API_KEY"] == "test-secret-not-an-argument"
    assert "GH_TOKEN" not in child_env
    assert child_env["CODEX_HOME"]


def test_codex_adapter_requires_key_without_leaking_it(monkeypatch, tmp_path):
    monkeypatch.delenv("APPLE_CIDER_MODEL_API_KEY", raising=False)
    adapter = CodexAdapter(ResponsesProvider(base_url="https://api.openai.com/v1", model="gpt-6"))
    result = adapter.dispatch_specialist("specialist", {"wo_id": "wo-2"}, str(tmp_path), dry_run=False)
    assert "missing required environment variable" in result["error"]


def test_build_config_toml_is_multiline_and_secret_free(tmp_path):
    path = tmp_path / "config.toml"
    adapter = CodexAdapter(ResponsesProvider(base_url="https://api.openai.com/v1", model="gpt-6"))
    adapter.build_config_toml(str(path))
    content = path.read_text()
    assert "\\n" not in content
    assert 'model_provider = "apple_cider"' in content
    assert 'env_key = "APPLE_CIDER_MODEL_API_KEY"' in content


def test_provider_rejects_placeholder_configuration():
    import pytest

    with pytest.raises(ValueError, match="placeholder"):
        ResponsesProvider(base_url="https://api.example.com/v1", model="placeholder")
