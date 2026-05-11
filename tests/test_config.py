import json

from pa.config import load_config


def test_load_config_reads_global_and_project_config(tmp_path, monkeypatch) -> None:
    home = tmp_path / "home"
    workspace = tmp_path / "workspace"
    (home / ".personal-agent").mkdir(parents=True)
    (workspace / ".pa").mkdir(parents=True)
    (home / ".personal-agent" / "config.json").write_text(
        json.dumps({"ollama_model": "global-model", "network_enabled": True}),
        encoding="utf-8",
    )
    (workspace / ".pa" / "config.json").write_text(
        json.dumps({"ollama_model": "project-model"}),
        encoding="utf-8",
    )
    monkeypatch.setattr("pathlib.Path.home", lambda: home)

    config = load_config(workspace)

    assert config.ollama_model == "project-model"
    assert config.network_enabled is True
    assert len(config.config_sources) == 2
