"""把遊戲資料夾 staging 進輸出夾：套排除規則、注入 SF2、選灌 RTP。

重新打包時不整個刪掉再複製：大小與修改時間都相同的檔案直接沿用（1.6 GB 的遊戲庫
每次全部重寫很慢，部署時 git 也得重新讀遍每個檔），來源已刪掉的檔案才從輸出夾移除。
"""
from __future__ import annotations

import fnmatch
import os
import shutil
import stat
from pathlib import Path

DEFAULT_IGNORE = ("*.bak", "*.trans", "index.json", "Thumbs.db", ".DS_Store", "gencache*")
SOUNDFONT_NAME = "easyrpg.soundfont"
MAIN_EXE = "rpg_rt.exe"
EASYRPG_WINDOWS_PLAYER = "player.exe"


def _ignored(rel_posix: str, name: str, ignore_globs, exclude_set) -> bool:
    if rel_posix in exclude_set:
        return True
    return any(fnmatch.fnmatch(name, pat) for pat in ignore_globs)


def _ancestors(rel: Path):
    parts = rel.parts
    for i in range(1, len(parts)):
        yield Path(*parts[:i]).as_posix()


def _windows_program_skipped(rel: Path, root_has_main_exe: bool) -> bool:
    """網頁版跑不了 Windows 程式，也不該把它們公開到網站上。
    只留引擎會讀的主程式（讀 EXFONT 與引擎版本）：根目錄的 RPG_RT.exe；
    遊戲沒有 RPG_RT.exe（主程式改過名）時留根目錄其他 exe，但 EasyRPG 自己的 Player.exe 不留。"""
    name = rel.name.lower()
    if name.endswith(".dll"):
        return True
    if not name.endswith(".exe"):
        return False
    if len(rel.parts) > 1:
        return True
    if name == MAIN_EXE:
        return False
    return root_has_main_exe or name == EASYRPG_WINDOWS_PLAYER


def _same_file(src_stat, target: Path) -> bool:
    try:
        t = target.stat()
    except OSError:
        return False
    # copy2 會帶上修改時間；FAT/網路磁碟只到 2 秒精度，容許 2 秒誤差
    return t.st_size == src_stat.st_size and abs(t.st_mtime - src_stat.st_mtime) < 2


def _make_writable(path: Path):
    try:
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
    except OSError:
        pass


def _copy_file(src: Path, target: Path):
    """來源沒變就不動；有變才複製（RPG Maker 素材常帶唯讀屬性，覆蓋前先解除）。"""
    st = src.stat()
    if _same_file(st, target):
        return
    if target.exists():
        _make_writable(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(src, target)


def _copy_tree(src: Path, dest: Path, ignore_globs, exclude_set, written: set, skip=frozenset()):
    root_has_main_exe = any(p.is_file() and p.name.lower() == MAIN_EXE for p in src.iterdir())
    for item in src.rglob("*"):
        rel = item.relative_to(src)
        rel_posix = rel.as_posix()
        if rel_posix in skip or _ignored(rel_posix, item.name, ignore_globs, exclude_set):
            continue
        if any(anc in exclude_set for anc in _ancestors(rel)):
            continue
        target = dest / rel
        if item.is_dir():
            target.mkdir(parents=True, exist_ok=True)
        else:
            if _windows_program_skipped(rel, root_has_main_exe):
                continue
            _copy_file(item, target)
            written.add(rel_posix)


def _remove_stale(dest: Path, keep: set):
    """輸出夾裡這次沒產生的檔案（來源已刪、改了排除規則…）刪掉，再清空資料夾。"""
    for p in sorted(dest.rglob("*"), key=lambda x: len(x.parts), reverse=True):
        rel = p.relative_to(dest).as_posix()
        if p.is_dir():
            try:
                p.rmdir()                 # 只刪空的
            except OSError:
                pass
        elif rel not in keep:
            _make_writable(p)
            p.unlink()


def stage_game(game_dir, dest, *, ignore_globs=DEFAULT_IGNORE,
               exclude_paths=(), soundfont=None, rtp=None) -> None:
    game_dir = Path(game_dir)
    dest = Path(dest)
    if dest.exists() and not dest.is_dir():
        dest.unlink()
    dest.mkdir(parents=True, exist_ok=True)
    exclude_set = {Path(p).as_posix() for p in exclude_paths}
    written: set = set()

    if rtp:
        # 遊戲自己有的檔案蓋過 RTP：直接略過 RTP 那份，否則每次重打包都會先寫 RTP 版再寫回遊戲版
        own = {q.relative_to(game_dir).as_posix() for q in game_dir.rglob("*") if q.is_file()}
        _copy_tree(Path(rtp), dest, ignore_globs, exclude_set, written, skip=own)
    _copy_tree(game_dir, dest, ignore_globs, exclude_set, written)

    if soundfont:
        _copy_file(Path(soundfont), dest / SOUNDFONT_NAME)
        written.add(SOUNDFONT_NAME)

    _remove_stale(dest, written)
