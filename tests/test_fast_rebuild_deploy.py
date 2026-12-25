"""部署變慢的守門測試：重新打包不該重寫沒變的檔案，部署只該傳有變的檔案。"""
import os
import subprocess
from pathlib import Path

import pytest

import deploy
import easyrpg_web_build
import staging


def _game(root: Path, n=3):
    root.mkdir(parents=True, exist_ok=True)
    (root / "RPG_RT.ldb").write_bytes(b"ldb")
    (root / "RPG_RT.lmt").write_bytes(b"lmt")
    (root / "RPG_RT.ini").write_text("[RPG_RT]\n")
    pics = root / "Picture"
    pics.mkdir(exist_ok=True)
    for i in range(n):
        (pics / f"p{i}.png").write_bytes(os.urandom(64) + bytes([i]))
    return root


def _ids(dest: Path):
    """每個檔案的 (檔案 id, 修改時間)；檔案被刪掉重建或重新複製，id 或時間就會變。"""
    return {p.relative_to(dest).as_posix(): (p.stat().st_ino, p.stat().st_mtime_ns)
            for p in dest.rglob("*") if p.is_file()}


# ---------------------------------------------------------------- staging

def test_restage_leaves_unchanged_files_alone(tmp_path):
    game = _game(tmp_path / "game")
    dest = tmp_path / "dest"
    staging.stage_game(game, dest)
    before = _ids(dest)
    staging.stage_game(game, dest)
    assert _ids(dest) == before


def test_restage_copies_changed_and_removes_deleted_files(tmp_path):
    game = _game(tmp_path / "game")
    dest = tmp_path / "dest"
    staging.stage_game(game, dest)
    (game / "Picture" / "p0.png").write_bytes(b"changed!")
    (game / "Picture" / "p1.png").unlink()
    (game / "Picture" / "new.png").write_bytes(b"new")
    staging.stage_game(game, dest)
    assert (dest / "Picture" / "p0.png").read_bytes() == b"changed!"
    assert not (dest / "Picture" / "p1.png").exists()
    assert (dest / "Picture" / "new.png").read_bytes() == b"new"


def test_restage_overwrites_readonly_target(tmp_path):
    game = _game(tmp_path / "game")
    dest = tmp_path / "dest"
    staging.stage_game(game, dest)
    os.chmod(dest / "RPG_RT.ldb", 0o444)
    (game / "RPG_RT.ldb").write_bytes(b"ldb v2")
    staging.stage_game(game, dest)
    assert (dest / "RPG_RT.ldb").read_bytes() == b"ldb v2"


def test_windows_programs_are_not_published(tmp_path):
    """網頁版用不到 .exe/.dll，還曾把被防毒判定為木馬的 help.exe 公開出去。
    只留引擎會讀的 RPG_RT.exe。"""
    game = _game(tmp_path / "game")
    (game / "RPG_RT.exe").write_bytes(b"MZ main")
    (game / "Player.exe").write_bytes(b"MZ easyrpg")
    (game / "help.exe").write_bytes(b"MZ help")
    (game / "Harmony.dll").write_bytes(b"MZ dll")
    (game / "Accessories").mkdir()
    (game / "Accessories" / "puzzle.exe").write_bytes(b"MZ extra")
    dest = tmp_path / "dest"
    staging.stage_game(game, dest)
    assert sorted(p.name for p in dest.rglob("*.exe")) == ["RPG_RT.exe"]
    assert not list(dest.rglob("*.dll"))


def test_renamed_main_exe_is_kept_when_there_is_no_rpg_rt(tmp_path):
    game = _game(tmp_path / "game")
    (game / "MyGame.exe").write_bytes(b"MZ main")
    (game / "Player.exe").write_bytes(b"MZ easyrpg")
    dest = tmp_path / "dest"
    staging.stage_game(game, dest)
    assert sorted(p.name for p in dest.rglob("*.exe")) == ["MyGame.exe"]


# ---------------------------------------------------------------- build

def test_rebuild_keeps_game_files_and_drops_removed_games(tmp_path):
    tarball = tmp_path / "player.tar.gz"
    _fake_player_tarball(tarball)
    a = _game(tmp_path / "A")
    b = _game(tmp_path / "B")
    out = tmp_path / "dist"
    kw = dict(app_icon=None, soundfont=None, out=out,
              player_cache=tmp_path / "cache", player_url=tarball.resolve().as_uri())
    easyrpg_web_build.build_library(games=[{"folder": a, "label": "A"}, {"folder": b, "label": "B"}], **kw)
    assert len(list((out / "games").iterdir())) == 2
    before = _ids(out / "games")
    easyrpg_web_build.build_library(games=[{"folder": a, "label": "A"}], **kw)
    after = _ids(out / "games")
    kept = [k for k in before if k in after and not k.endswith("index.json")]
    assert kept, "game A must still be there"
    assert all(before[k] == after[k] for k in kept), "unchanged game files must not be rewritten"
    assert len(list((out / "games").iterdir())) == 1, "game B must be removed"
    assert (out / "play.html").exists() and (out / "index.html").exists()


def _fake_player_tarball(path: Path):
    import io
    import tarfile
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name, data in [
            ("index.html", b'<html><head><title>EasyRPG Player</title></head><body><script async type="text/javascript" src="index.js"></script><script>createEasyRpgPlayer({ game: undefined, saveFs: undefined });</script></body></html>'),
            ("index.js", b"// js"),
            ("index.wasm", b"\0asm"),
        ]:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    path.write_bytes(buf.getvalue())


# ---------------------------------------------------------------- deploy

def _git(*args, cwd):
    return subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True, text=True).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    remote = tmp_path / "remote.git"
    _git("init", "--bare", "-q", str(remote), cwd=tmp_path)
    work = tmp_path / "work"
    work.mkdir()
    _git("init", "-q", cwd=work)
    _git("config", "user.email", "t@example.com", cwd=work)
    _git("config", "user.name", "t", cwd=work)
    _git("remote", "add", "origin", str(remote), cwd=work)
    return work, remote


def test_second_deploy_sends_only_the_changed_file(repo, monkeypatch):
    """第一次部署後，只改一個檔再部署：遠端只該收到那個檔（加上 tree 與 commit）。
    舊作法每次都做沒有 parent 的 commit，git 無從得知遠端已有哪些檔，整個網站重傳。"""
    work, remote = repo
    dist = work / "dist"
    dist.mkdir()
    for i in range(150):                    # 超過 receive.unpackLimit（100）：整包收下
        (dist / f"f{i}.bin").write_bytes(os.urandom(256))
    monkeypatch.chdir(work)
    deploy.deploy_gh_pages(dist)
    first = _git("rev-parse", "refs/heads/gh-pages", cwd=remote)

    (dist / "f0.bin").write_bytes(b"changed")
    deploy.deploy_gh_pages(dist)
    second = _git("rev-parse", "refs/heads/gh-pages", cwd=remote)

    assert _git("rev-parse", f"{second}^", cwd=remote) == first
    stats = dict(line.split(": ") for line in _git("count-objects", "-v", cwd=remote).splitlines())
    # 少於 unpackLimit 的推送會拆成散裝物件；整站重傳則會多一個 pack
    assert int(stats["packs"]) == 1, stats
    assert int(stats["count"]) <= 4, stats


def test_deploy_with_no_changes_does_not_push(repo, monkeypatch):
    work, remote = repo
    dist = work / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("x")
    monkeypatch.chdir(work)
    deploy.deploy_gh_pages(dist)
    first = _git("rev-parse", "refs/heads/gh-pages", cwd=remote)
    deploy.deploy_gh_pages(dist)
    assert _git("rev-parse", "refs/heads/gh-pages", cwd=remote) == first


def test_fresh_deploy_drops_the_old_history(repo, monkeypatch):
    work, remote = repo
    dist = work / "dist"
    dist.mkdir()
    (dist / "secret.exe").write_bytes(b"MZ")
    monkeypatch.chdir(work)
    deploy.deploy_gh_pages(dist)
    (dist / "secret.exe").unlink()
    (dist / "index.html").write_text("x")
    deploy.deploy_gh_pages(dist, fresh=True)
    tip = _git("rev-parse", "refs/heads/gh-pages", cwd=remote)
    assert _git("rev-list", "--count", tip, cwd=remote) == "1"
    assert "secret.exe" not in _git("ls-tree", "-r", "--name-only", tip, cwd=remote)
