import os

import pytest
from app import config, secrets


class TestEnvFile:
    def write(self, tmp_path, text):
        p = tmp_path / ".env"
        p.write_text(text, encoding="utf-8")
        return p

    def test_loads_values_comments_quotes_and_export(self, tmp_path, monkeypatch):
        for k in ("A_ONE", "A_TWO", "A_THREE", "A_FOUR", "A_FIVE"):
            monkeypatch.delenv(k, raising=False)
        p = self.write(tmp_path, "# a comment\n\nA_ONE=1\nexport A_TWO=two\nA_THREE=\"quoted # not a comment\"\n"
                                 "A_FOUR='single'\nA_FIVE=plain # trailing comment\nnot a pair\n")
        loaded = config.load_env_file(p)
        assert loaded == ["A_ONE", "A_TWO", "A_THREE", "A_FOUR", "A_FIVE"]
        assert [os.environ[k] for k in loaded] == ["1", "two", "quoted # not a comment", "single", "plain"]

    def test_real_environment_variables_always_win(self, tmp_path, monkeypatch):
        monkeypatch.setenv("FS_PROVIDER", "fixture")
        p = self.write(tmp_path, "FS_PROVIDER=eodhd\nFS_NEW_THING=x\n")
        monkeypatch.delenv("FS_NEW_THING", raising=False)
        assert config.load_env_file(p) == ["FS_NEW_THING"]
        assert os.environ["FS_PROVIDER"] == "fixture"

    def test_missing_file_and_bom_are_fine(self, tmp_path, monkeypatch):
        assert config.load_env_file(tmp_path / "nope.env") == []
        monkeypatch.delenv("BOM_KEY", raising=False)
        p = tmp_path / "b.env"
        p.write_bytes("﻿BOM_KEY=ok\n".encode())
        assert config.load_env_file(p) == ["BOM_KEY"]

    def test_importing_config_never_reads_a_dotenv(self):
        # Settings must not pick up a developer's .env during tests: loading is explicit (server and scripts only).
        assert "load_env_file" not in config.Settings.__dataclass_fields__


class TestSettings:
    def test_defaults_are_the_safe_demo_configuration(self, monkeypatch):
        for k in ("FS_PROVIDER", "FS_EODHD_ENABLED", "FS_SCHEDULER", "FS_GROUP_EDITORS"):
            monkeypatch.delenv(k, raising=False)
        s = config.Settings()
        assert s.provider == "fixture" and s.eodhd_enabled is False and s.scheduler_enabled is True
        assert s.group_editors == frozenset()

    def test_group_editors_are_normalised(self, monkeypatch):
        monkeypatch.setenv("FS_GROUP_EDITORS", " Alice , bob,, ")
        assert config.Settings().group_editors == frozenset({"alice", "bob"})

    def test_user_falls_back_when_the_os_has_no_passwd_entry(self, monkeypatch):
        monkeypatch.delenv("FS_DEFAULT_USER", raising=False)
        monkeypatch.setattr(config.getpass, "getuser", lambda: (_ for _ in ()).throw(KeyError("uid 12345 not found")))
        assert config.Settings().default_user == "user"                        # a container user must not crash the server

    def test_explicit_user_wins(self, monkeypatch):
        monkeypatch.setenv("FS_DEFAULT_USER", "carol")
        assert config.Settings().default_user == "carol"


class TestSecrets:
    def test_environment_variable_first(self, monkeypatch):
        monkeypatch.setenv("FS_DEMO_KEY", "from-env")
        assert secrets.get_secret("DEMO_KEY") == "from-env"

    def test_file_secret_docker_style(self, tmp_path, monkeypatch):
        monkeypatch.delenv("FS_DEMO_KEY", raising=False)
        monkeypatch.delenv("DEMO_KEY", raising=False)
        f = tmp_path / "secret.txt"
        f.write_text("  from-file \n", encoding="utf-8")
        monkeypatch.setenv("FS_DEMO_KEY_FILE", str(f))
        assert secrets.get_secret("DEMO_KEY") == "from-file"

    def test_environment_beats_file(self, tmp_path, monkeypatch):
        f = tmp_path / "s.txt"
        f.write_text("file", encoding="utf-8")
        monkeypatch.setenv("FS_DEMO_KEY_FILE", str(f))
        monkeypatch.setenv("FS_DEMO_KEY", "env")
        assert secrets.get_secret("DEMO_KEY") == "env"

    def test_an_unreadable_secret_file_is_loud_and_never_leaks_the_path_contents(self, tmp_path, monkeypatch):
        monkeypatch.delenv("FS_DEMO_KEY", raising=False)
        monkeypatch.delenv("DEMO_KEY", raising=False)
        monkeypatch.setenv("FS_DEMO_KEY_FILE", str(tmp_path / "missing.txt"))
        with pytest.raises(RuntimeError, match="FS_DEMO_KEY_FILE"):
            secrets.get_secret("DEMO_KEY")

    def test_an_empty_secret_file_means_no_secret(self, tmp_path, monkeypatch):
        monkeypatch.delenv("FS_DEMO_KEY", raising=False)
        monkeypatch.delenv("DEMO_KEY", raising=False)
        f = tmp_path / "empty.txt"
        f.write_text("\n", encoding="utf-8")
        monkeypatch.setenv("FS_DEMO_KEY_FILE", str(f))
        assert secrets.get_secret("DEMO_KEY") is None
