"""별표·표시(클로버·전구·책갈피) 검증.

표시 이름은 노트에 그대로 저장된다. 넣은 표시가 저장·되돌리기를 거쳐도 다른
표시로 바뀌지 않는지, 단축키가 마지막에 고른 표시를 넣는지 본다.

    .venv\\Scripts\\python.exe -m tests.test_marks
"""

from __future__ import annotations

import datetime as _dt
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSize, Qt  # noqa: E402
from PySide6.QtGui import QTextCursor  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from notememo import config  # noqa: E402

_TMP = Path(tempfile.mkdtemp(prefix="notememo-marks-"))
config.DATA_DIR = _TMP
config.NOTES_DIR = _TMP / "notes"
config.IMAGES_DIR = _TMP / "images"
config.ATTACHMENTS_DIR = _TMP / "attachments"

from notememo import marks, theme  # noqa: E402
from notememo import formatting as fmt  # noqa: E402
from notememo.main_window import MainWindow  # noqa: E402

failures: list[str] = []
DAY = _dt.date(2026, 12, 3)
CTRL_ALT = Qt.KeyboardModifier.ControlModifier | Qt.KeyboardModifier.AltModifier


def check(condition: bool, label: str) -> None:
    if not condition:
        failures.append(label)


def stars(editor) -> list[str]:
    return [run["star"] for block in editor.blocks() for run in block.get("runs", []) if "star" in run]


def icon_bytes(icon) -> bytes:
    image = icon.pixmap(QSize(16, 16)).toImage()
    return bytes(image.constBits())


def main() -> int:
    app = QApplication(sys.argv)
    app.setStyleSheet(theme.stylesheet())
    window = MainWindow()
    window.resize(1100, 700)
    window.show()
    app.processEvents()
    editor, toolbar = window.editor, window.toolbar
    kinds = list(marks.MARKS)

    # 이미 저장된 노트가 쓰는 이름이다. 바꾸면 옛 노트의 별표가 달라진다.
    check({"sketch", "filled"} <= set(kinds), "옛 빨간 별표 이름이 사라짐")
    check(kinds[:3] == list(marks.STARS), "별표 묶음이 메뉴 앞쪽에 있지 않음")
    pictures = {bytes(marks.image(kind).constBits()) for kind in kinds}
    check(len(pictures) == len(kinds), "그림이 같은 표시가 있음")

    # --- 메뉴 ---------------------------------------------------------
    actions = toolbar.star.menu().actions()
    check([a.text() for a in actions if not a.isSeparator()] == [m[0] for m in marks.MARKS.values()],
          f"메뉴 항목 이상: {[a.text() for a in actions]}")
    check([i for i, a in enumerate(actions) if a.isSeparator()] == [3], "구분선 위치 이상")

    # --- 처음 단축키는 빨간 빈 별표 -------------------------------------
    window.go_to(DAY)
    QTest.keyClick(editor, Qt.Key.Key_S, CTRL_ALT)
    check(stars(editor) == ["sketch"], f"처음 단축키가 빨간 빈 별표가 아님: {stars(editor)}")

    # --- 메뉴로 넣고, 단축키는 마지막에 고른 표시 --------------------------
    for offset, action in enumerate(a for a in actions if not a.isSeparator()):
        kind = kinds[offset]
        window.go_to(DAY + _dt.timedelta(days=offset + 1))
        action.trigger()
        editor.insertPlainText("제목")
        check(icon_bytes(toolbar.star.icon()) == icon_bytes(marks.icon(kind, 16)),
              f"{kind}: 버튼 그림이 안 바뀜")
        QTest.keyClick(editor, Qt.Key.Key_Return)
        QTest.keyClick(editor, Qt.Key.Key_S, CTRL_ALT)
        check(stars(editor) == [kind, kind], f"{kind}: 메뉴·단축키 결과 {stars(editor)}")
        check(editor.blocks()[0]["runs"][1].get("text") == " 제목", f"{kind}: 뒤 글자 이상")

        # 저장한 파일과 다시 연 노트
        before = editor.blocks()
        window.save()
        saved = json.loads(config.note_path(editor.date).read_text(encoding="utf-8"))
        check(saved["blocks"][0]["runs"][0]["star"] == kind, f"{kind}: 파일에 다르게 저장됨")
        window.go_to(DAY)
        window.go_to(DAY + _dt.timedelta(days=offset + 1))
        check(editor.blocks() == before, f"{kind}: 다시 열면 달라짐")

        # 되돌리기·다시 하기
        editor.moveCursor(QTextCursor.MoveOperation.End)
        toolbar.insert_star(kind)
        after = stars(editor)
        editor.undo()
        check(stars(editor) == [kind, kind], f"{kind}: 되돌리기 이상")
        editor.redo()
        check(stars(editor) == after == [kind] * 3, f"{kind}: 다시 하기 이상")

    # --- 큰 글자에서는 표시도 커진다 --------------------------------------
    window.go_to(DAY + _dt.timedelta(days=32))
    toolbar.apply_size(18)
    toolbar.insert_star("clover")
    check(editor.blocks()[0]["runs"][0].get("sz") == 18, "큰 글자에서 표시 크기가 안 따라감")

    # 큰 글씨로 시작하는 줄에 든 보통 크기 표시가 다시 열면 커지던 문제
    editor.load_blocks(DAY, [{"type": "text", "runs": [{"text": "큰글", "sz": 18}, {"star": "bulb", "sz": 11}]}])
    before = editor.blocks()
    editor.load_blocks(DAY, before)
    check(editor.blocks() == before and before[0]["runs"][1].get("sz") == 11, f"표시 크기가 달라짐: {before}")
    editor.load_blocks(DAY, [{"type": "text", "runs": [
        {"text": "보통"}, {"text": "큰글", "sz": 18}, {"star": "bulb", "sz": 11}]}])
    before = editor.blocks()
    editor.load_blocks(DAY, before)
    check(editor.blocks() == before and before[0]["runs"][2].get("sz") == 11, f"앞 글자 크기를 따라감: {before}")

    # --- 모르는 이름(더 새 버전의 노트)이 있어도 열린다 ----------------------
    editor.load_blocks(DAY, [{"type": "text", "runs": [{"star": "모름"}, {"text": " 글"}]}])
    check(stars(editor) == [marks.DEFAULT], "모르는 표시를 기본 별표로 못 바꿈")
    check(fmt.STAR_PREFIX == "builtin:star_", "내장 그림 이름이 바뀜 (스샷으로 오인된다)")

    if failures:
        print("FAIL")
        for item in failures:
            print(" -", item)
        return 1
    print("OK - 별표·표시 테스트 통과")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
