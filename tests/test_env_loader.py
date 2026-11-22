from scripts._env import load_local_env


def test_local_env_loader(tmp_path, monkeypatch):
    file = tmp_path / ".env"
    file.write_text('MAGIC_TEST_FOO=hello\n# a comment\nMAGIC_TEST_BAR="world"\n')
    monkeypatch.delenv("MAGIC_TEST_FOO", raising=False)
    monkeypatch.delenv("MAGIC_TEST_BAR", raising=False)
    load_local_env(str(file))
    import os
    assert os.getenv("MAGIC_TEST_FOO") == "hello"
    assert os.getenv("MAGIC_TEST_BAR") == "world"
