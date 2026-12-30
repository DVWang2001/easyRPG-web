"""掃描 RPG Maker 2000/2003 遊戲用到的「特殊鍵位」（純函式為主）。

RPG_RT 只有「按鍵輸入處理」事件指令（code 11610）能讀到方向/決定/取消以外的鍵：
Shift、數字 0–9、運算子 + - * / .。本模組直接在 RPG_RT.ldb（公共事件、戰鬥事件）
與 Map*.lmu（地圖事件）的位元組裡找這個指令，依參數判斷勾了哪些鍵。

事件指令在 LCF 檔裡的編碼：code(BER) indent(BER) 字串(BER 長度＋位元組)
參數數(BER) 參數×N(BER)。11610 的 BER 是 0xDA 0x5A。

參數語意比照 EasyRPG Player Game_Interpreter::CommandKeyInputProc：
  - 參數數 ≤ 5：只有方向/決定/取消（無特殊鍵）。
  - 參數數 == 10：RPG2k ≥1.50 格式（2k3 1.05+ 匯入的 2k 事件亦同），p[5]＝Shift。
  - 其餘（2k3）：p[5]＝數字、p[6]＝運算子；參數數 > 10（2k3 ≥1.05）時 p[9]＝Shift。
Ctrl 在 RPG_RT 只是測試遊玩用的穿牆鍵，遊戲事件讀不到，因此不在偵測範圍。
"""
from __future__ import annotations

from pathlib import Path

_SIG = b"\xda\x5a"  # BER(11610)

SHIFT = "shift"
NUMBERS = "numbers"
OPERATORS = "operators"
KINDS = (SHIFT, NUMBERS, OPERATORS)

# 特殊鍵種類 → 觸控按鈕的 KeyboardEvent.code（與 web/touchlayout.js 的 PALETTE 一致）
KEY_CODES = {
    SHIFT: ["ShiftLeft"],
    NUMBERS: ["Digit" + str(n) for n in range(10)],
    OPERATORS: ["NumpadAdd", "NumpadSubtract", "NumpadMultiply", "NumpadDivide", "NumpadDecimal"],
}


def _ber(data: bytes, i: int):
    """從 i 讀一個 BER 整數 → (值, 下一位置)；超界或過長回 (None, i)。"""
    val = 0
    for k in range(5):
        if i + k >= len(data):
            return None, i
        b = data[i + k]
        val = (val << 7) | (b & 0x7F)
        if not b & 0x80:
            return val, i + k + 1
    return None, i


def _parse_at(data: bytes, pos: int):
    """pos 指向 0xDA 0x5A；結構合理則回參數清單，否則 None（防誤判任意位元組）。"""
    i = pos + 2
    indent, i = _ber(data, i)
    if indent is None or indent > 200:
        return None
    slen, i = _ber(data, i)
    if slen != 0:  # 按鍵輸入處理沒有字串參數
        return None
    n, i = _ber(data, i)
    if n is None or not 5 <= n <= 32:
        return None
    params = []
    for _ in range(n):
        v, i = _ber(data, i)
        if v is None:
            return None
        params.append(v)
    if not 1 <= params[0] <= 99999 or params[1] not in (0, 1):
        return None
    return params


def kinds_from_params(params) -> set:
    """依 CommandKeyInputProc 的參數判斷勾了哪些特殊鍵。"""
    n = len(params)
    found = set()
    if n <= 5:
        return found
    if n == 10:
        if params[5]:
            found.add(SHIFT)
        return found
    if params[5]:
        found.add(NUMBERS)
    if n > 6 and params[6]:
        found.add(OPERATORS)
    if n > 10 and params[9] & 1:
        found.add(SHIFT)
    return found


def scan_bytes(data: bytes) -> set:
    found = set()
    pos = data.find(_SIG)
    while pos >= 0:
        params = _parse_at(data, pos)
        if params:
            found |= kinds_from_params(params)
        pos = data.find(_SIG, pos + 1)
    return found


def scan_game(game_folder) -> list:
    """回傳遊戲用到的特殊鍵種類（依 KINDS 順序），如 ["shift", "numbers"]。"""
    folder = Path(game_folder)
    found = set()
    files = [folder / "RPG_RT.ldb"] + sorted(folder.glob("Map*.lmu")) + sorted(folder.glob("map*.lmu"))
    seen = set()
    for f in files:
        key = str(f).lower()
        if key in seen or not f.is_file():
            continue
        seen.add(key)
        try:
            found |= scan_bytes(f.read_bytes())
        except OSError:
            continue
        if len(found) == len(KINDS):
            break
    return [k for k in KINDS if k in found]


def key_codes(kinds) -> list:
    """特殊鍵種類 → 觸控按鈕 code 清單。"""
    return [c for k in kinds for c in KEY_CODES.get(k, [])]
