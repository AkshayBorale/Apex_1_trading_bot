import os
import stat
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest

import app.config as config


pytestmark = pytest.mark.skipif(os.name != "posix", reason="HMAC custody hardening requires POSIX")


@pytest.fixture
def isolated_key_path(monkeypatch, tmp_path):
    key_path = tmp_path / "audit_hmac.key"
    os.chmod(tmp_path, 0o700)
    monkeypatch.setattr(config, "_get_hmac_key_path", lambda: key_path)
    return key_path


def _with_uid(info, uid):
    return SimpleNamespace(
        st_mode=info.st_mode, st_uid=uid, st_size=info.st_size,
        st_nlink=info.st_nlink, st_dev=info.st_dev, st_ino=info.st_ino,
    )


def test_hmac_key_is_private_and_stable(isolated_key_path):
    first = config.get_hmac_key()
    second = config.get_hmac_key()

    assert len(first) == 32
    assert second == first
    assert stat.S_IMODE(isolated_key_path.stat().st_mode) == 0o600
    assert stat.S_IMODE(isolated_key_path.parent.stat().st_mode) == 0o700
    assert isolated_key_path.stat().st_nlink == 1


def test_symlinked_key_file_is_rejected_without_changing_target(isolated_key_path, tmp_path):
    target = tmp_path / "attacker-controlled.key"
    target.write_bytes(b"A" * 32)
    os.chmod(target, 0o644)
    isolated_key_path.symlink_to(target)

    with pytest.raises(RuntimeError, match="symlink|inaccessible"):
        config.get_hmac_key()

    assert target.read_bytes() == b"A" * 32
    assert stat.S_IMODE(target.stat().st_mode) == 0o644


def test_symlinked_key_directory_is_rejected(monkeypatch, tmp_path):
    home = tmp_path / "home"
    home.mkdir(mode=0o700)
    real_directory = tmp_path / "real-key-directory"
    real_directory.mkdir(mode=0o700)
    (home / ".config").symlink_to(real_directory, target_is_directory=True)
    monkeypatch.setattr(config.Path, "home", lambda: home)

    with pytest.raises(RuntimeError):
        config.get_hmac_key()


def test_group_or_world_writable_config_directory_is_rejected(monkeypatch, tmp_path):
    home = tmp_path / "home"
    home.mkdir(mode=0o700)
    config_directory = home / ".config"
    config_directory.mkdir(mode=0o700)
    os.chmod(config_directory, 0o777)
    monkeypatch.setattr(config.Path, "home", lambda: home)

    with pytest.raises(RuntimeError, match="config directory"):
        config.get_hmac_key()


def test_insecure_key_directory_mode_is_rejected(isolated_key_path):
    os.chmod(isolated_key_path.parent, 0o755)

    with pytest.raises(RuntimeError, match="exact mode 0700"):
        config.get_hmac_key()


def test_insecure_existing_key_file_mode_is_rejected(isolated_key_path):
    isolated_key_path.write_bytes(b"K" * 32)
    os.chmod(isolated_key_path, 0o644)

    with pytest.raises(RuntimeError, match="exact mode 0600"):
        config.get_hmac_key()


def test_malformed_existing_key_is_rejected(isolated_key_path):
    isolated_key_path.write_bytes(b"short")
    os.chmod(isolated_key_path, 0o600)

    with pytest.raises(RuntimeError, match="Invalid HMAC key length"):
        config.get_hmac_key()


def test_fifo_key_file_is_rejected_without_blocking(isolated_key_path):
    os.mkfifo(isolated_key_path, 0o600)

    with pytest.raises(RuntimeError, match="regular file"):
        config.get_hmac_key()


def test_key_file_with_unexpected_owner_is_rejected(isolated_key_path, monkeypatch):
    config.get_hmac_key()
    key_stat = isolated_key_path.stat()
    real_fstat = os.fstat

    def fstat_with_foreign_key_owner(fd):
        info = real_fstat(fd)
        if info.st_dev == key_stat.st_dev and info.st_ino == key_stat.st_ino:
            return _with_uid(info, os.getuid() + 1)
        return info

    monkeypatch.setattr(config.os, "fstat", fstat_with_foreign_key_owner)
    with pytest.raises(RuntimeError, match="HMAC key has unexpected owner"):
        config.get_hmac_key()


def test_key_directory_with_unexpected_owner_is_rejected(isolated_key_path, monkeypatch):
    directory_stat = isolated_key_path.parent.stat()
    real_fstat = os.fstat

    def fstat_with_foreign_directory_owner(fd):
        info = real_fstat(fd)
        if (info.st_dev == directory_stat.st_dev and info.st_ino == directory_stat.st_ino
                and stat.S_ISDIR(info.st_mode)):
            return _with_uid(info, os.getuid() + 1)
        return info

    monkeypatch.setattr(config.os, "fstat", fstat_with_foreign_directory_owner)
    with pytest.raises(RuntimeError, match="HMAC key directory has unexpected owner"):
        config.get_hmac_key()


def test_stale_temp_links_are_handled_without_accepting_unrelated_files(isolated_key_path):
    canonical_key = config.get_hmac_key()
    unrelated_temp = isolated_key_path.parent / (config._HMAC_TEMP_PREFIX + "unrelated" + config._HMAC_TEMP_SUFFIX)
    unrelated_temp.write_bytes(b"U" * 32)
    os.chmod(unrelated_temp, 0o600)

    published_temp_link = isolated_key_path.parent / (config._HMAC_TEMP_PREFIX + "published" + config._HMAC_TEMP_SUFFIX)
    os.link(isolated_key_path, published_temp_link)
    assert isolated_key_path.stat().st_nlink == 2

    assert config.get_hmac_key() == canonical_key
    assert not published_temp_link.exists()
    assert unrelated_temp.read_bytes() == b"U" * 32
    assert isolated_key_path.stat().st_nlink == 1


def test_concurrent_key_creation_publishes_one_complete_key(isolated_key_path):
    with ThreadPoolExecutor(max_workers=32) as pool:
        keys = list(pool.map(lambda _: config.get_hmac_key(), range(128)))

    assert len(set(keys)) == 1
    assert len(keys[0]) == 32
    assert isolated_key_path.read_bytes() == keys[0]
    assert isolated_key_path.stat().st_nlink == 1


@pytest.mark.parametrize("flag_name", ["O_NOFOLLOW", "O_DIRECTORY"])
def test_unsupported_filesystem_flags_fail_closed(monkeypatch, flag_name):
    monkeypatch.delattr(config.os, flag_name)

    with pytest.raises(RuntimeError, match="requires POSIX"):
        config._directory_open_flags()
