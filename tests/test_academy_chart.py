"""標記圖：瀏覽器送回來的標記要先檢查。"""
from academy_chart import EMPTY, clean_marks, neck_value


def test_clean_marks_rejects_bad_values():
    m = clean_marks({"pivots": [[1, 10.0, "H"], [1, 11.0, "L"], [99, 5.0, "L"], ["x", 1, "H"], [2, float("nan"), "L"]],
                     "neck": "1", "confirm": 5, "invalid": True, "neck_line": [[0, 1.0], [0, 2.0]]}, 10)
    assert m["pivots"] == [(1, 11.0, "L")] and m["neck"] is None and m["confirm"] == 5 and m["invalid"] is None and m["neck_line"] is None
    assert clean_marks(None, 10) == EMPTY


def test_neck_line_value_extends_to_decision():
    m = clean_marks({"neck_line": [[8, 104.0], [2, 100.0]]}, 10)
    assert m["neck_line"] == [(2, 100.0), (8, 104.0)]
    assert neck_value(m, 9) == 100 + 4 / 6 * 7
    assert neck_value({"neck": 99.0}, 9) == 99.0
