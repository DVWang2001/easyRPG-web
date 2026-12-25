"""把 dist/ 內容 push 到 gh-pages 分支（GitHub Pages）。

用 git plumbing：以暫存 index 把 dist 當工作樹做出一棵 tree → commit-tree → 直接
force-push 到 refs/heads/gh-pages。全程不切換分支、不動主工作樹與主 index，因此不論
本機是否已存在 gh-pages 分支都能運作（舊作法 `git switch --orphan gh-pages` 在本機
已有該分支時會 fatal: a branch named 'gh-pages' already exists / exit 128）。

只傳有變的檔案（原本每次部署都把整個網站重傳一次）：
  * 新 commit 以遠端目前的 gh-pages 為 parent。沒有 parent 的 commit 跟遠端歷史接不上，
    git 推送時無從判斷遠端已經有哪些檔案，只好全部重傳（1.6 GB 的遊戲庫約 700 MB）。
  * 部署用的 index 固定放在 .git/ 裡沿用，比對時只看大小與修改時間：沒變的檔案不重讀、不重算雜湊。
    （每次用全新的暫存 index 時，3.8 萬個檔每次都要整個讀一遍。）
  * 內容跟遠端一模一樣就不推。

fresh=True：這一次不接舊歷史（整站重傳一次），用來把不該公開的舊檔從 gh-pages 歷史裡拿掉。
"""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

_MSG = "deploy: 更新 GitHub Pages"
_INDEX_NAME = "easyrpg-deploy.index"
# 只看大小與修改時間判斷檔案有沒有變（打包時 copy2 會保留修改時間；Windows 的 ctime 是建立時間，重建檔案就會變）
_STAT_CONFIG = ["-c", "core.checkStat=minimal", "-c", "core.trustctime=false"]


def _plan(branch: str, remote: str) -> list:
    """dry-run 用的指令樣板（tree/commit 為真執行時才產生，這裡用佔位字串）。"""
    ref = f"refs/heads/{branch}"
    return [
        ["git", "ls-remote", remote, ref],
        ["git", "add", "-A"],
        ["git", "write-tree"],
        ["git", "commit-tree", "<tree>", "-p", "<remote gh-pages>", "-m", _MSG],
        ["git", "push", "-f", remote, f"<commit>:{ref}"],
    ]


def deploy_gh_pages(dist, remote: str = "origin", branch: str = "gh-pages",
                    dry_run: bool = False, log=None, fresh: bool = False) -> list:
    dist = Path(dist).resolve()
    ref = f"refs/heads/{branch}"
    if dry_run:
        return _plan(branch, remote)

    done = []

    def run(cmd, capture=False, env=None, check=True):
        if log:
            log("$ " + " ".join(cmd))
        done.append(cmd)
        full = [cmd[0], *_STAT_CONFIG, *cmd[1:]] if cmd[0] == "git" else cmd
        if capture:
            r = subprocess.run(full, env=env, check=check, capture_output=True, text=True)
            return r.stdout.strip() if r.returncode == 0 else None
        subprocess.run(full, env=env, check=check)
        return None

    git_dir = Path(run(["git", "rev-parse", "--absolute-git-dir"], capture=True))
    # 沿用的部署 index；dist 換了位置也沒關係（index 只記相對路徑）
    env = {**os.environ,
           "GIT_INDEX_FILE": str(git_dir / _INDEX_NAME),
           "GIT_WORK_TREE": str(dist)}

    # 遠端目前的 gh-pages；本機沒有那個 commit 就先抓下來（只有第一次或換電腦時會花時間）
    parent = None
    out = run(["git", "ls-remote", remote, ref], capture=True) or ""
    if out and not fresh:
        tip = out.split()[0]
        if run(["git", "cat-file", "-e", tip + "^{commit}"], capture=True, check=False) is None:
            run(["git", "fetch", "--no-tags", remote, f"+{ref}:refs/remotes/{remote}/{branch}"])
        parent = tip

    run(["git", "add", "-A"], env=env)
    tree = run(["git", "write-tree"], capture=True, env=env)
    if parent and run(["git", "rev-parse", parent + "^{tree}"], capture=True) == tree:
        if log:
            log("網站內容跟 GitHub 上的一樣，不用推送。")
        return done

    cmd = ["git", "commit-tree", tree, "-m", _MSG] + (["-p", parent] if parent else [])
    commit = run(cmd, capture=True)
    run(["git", "push", "-f", remote, f"{commit}:{ref}"])
    return done
