import keyscan


def _cmd(params, indent=0):
    """編出一條 11610 事件指令（參數都 <128，BER 即單一位元組）。"""
    return b"\xda\x5a" + bytes([indent, 0, len(params)]) + bytes(params)


def test_2k_150_shift():
    data = b"junk" + _cmd([5, 1, 0, 1, 1, 1, 0, 0, 0, 0]) + b"tail"
    assert keyscan.scan_bytes(data) == {"shift"}


def test_2k3_105_numbers_ops_shift():
    p = [7, 1, 0, 1, 1, 1, 1, 0, 0, 1, 0, 0, 0, 0]
    assert keyscan.scan_bytes(_cmd(p)) == {"shift", "numbers", "operators"}


def test_basic_command_has_no_special():
    assert keyscan.scan_bytes(_cmd([3, 1, 1, 1, 1])) == set()


def test_rejects_garbage():
    # 有字串長度、參數數不合理 → 不算
    assert keyscan.scan_bytes(b"\xda\x5a\x00\x03abc\x0a" + bytes(10)) == set()
    assert keyscan.scan_bytes(b"\xda\x5a\x00\x00\x02\x01\x01") == set()


def test_scan_game_and_codes(tmp_path):
    (tmp_path / "RPG_RT.ldb").write_bytes(_cmd([1, 1, 0, 1, 1, 1, 0, 0, 0, 0]))
    (tmp_path / "Map0001.lmu").write_bytes(_cmd([1, 1, 0, 1, 1, 1, 0, 0, 0]))
    kinds = keyscan.scan_game(tmp_path)
    assert kinds == ["shift", "numbers"]
    codes = keyscan.key_codes(kinds)
    assert codes[0] == "ShiftLeft" and codes[1:] == ["Digit%d" % n for n in range(10)]


def test_missing_folder(tmp_path):
    assert keyscan.scan_game(tmp_path / "nope") == []
