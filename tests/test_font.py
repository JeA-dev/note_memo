"""본문 글꼴 선택 검증.

글꼴은 크기와 마찬가지로 **닫힌 목록**이라, 목록 밖의 글꼴이 문서에 들어오면
안 되고 저장·복원에서 사라져도 안 된다. 툴바가 본문 단 폭을 넘겨 글자가 '...'
로 잘리지 않는지도 함께 본다 (버튼 하나만 늘어도 쉽게 넘친다).

    .venv\\Scripts\\python.exe -m tests.test_font
"""

from __future__ import annotations

import datetime as _dt
import os
import sys
import tempfile
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "windows"     # 글자 폭을 재야 한다

from PySide6.QtGui import QTextCursor  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from notememo import config  # noqa: E402

_TMP = Path(tempfile.mkdtemp(prefix="notememo-font-"))
config.DATA_DIR = _TMP
config.NOTES_DIR = _TMP / "notes"
config.IMAGES_DIR = _TMP / "images"
config.ATTACHMENTS_DIR = _TMP / "attachments"

from notememo import formatting as fmt  # noqa: E402
from notememo import theme  # noqa: E402
from notememo.main_window import MainWindow  # noqa: E402

failures: list[str] = []
BACKSLASH = chr(0x5C)


def check(condition: bool, label: str) -> None:
    if not condition:
        failures.append(label)


def plain(text: str) -> str:
    """콘솔이 못 찍는 글자를 뺀다.

    버튼 이름에는 드롭다운 표시 '▾'(U+25BE) 가 섞여 있는데, cp949 콘솔에서는
    그대로 찍으면 실패 메시지를 출력하다가 UnicodeEncodeError 로 죽는다.
    """
    encoding = sys.stdout.encoding or "utf-8"
    return text.encode(encoding, "ignore").decode(encoding).strip()


def runs_of(editor) -> list[dict]:
    return [r for b in editor.blocks() for r in b.get("runs", []) if r.get("text")]


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyleSheet(theme.stylesheet())
    win = MainWindow()
    win.resize(1100, 700)          # 기본 창 크기
    win.show()
    app.processEvents()
    editor = win.editor

    # --- 고른 글꼴이 저장되고 다시 열어도 남는가 -------------------------
    for key, label, _stack in theme.FONTS:
        cursor = editor.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        editor.setTextCursor(cursor)
        fmt.set_font(editor, key)
        editor.setCurrentCharFormat(fmt.char_format(font=key))
        cursor = editor.textCursor()
        cursor.insertText(f"{label} C:{BACKSLASH}Users")
        cursor.insertBlock()
        editor.setTextCursor(cursor)
    app.processEvents()

    saved = runs_of(editor)
    keys = [r.get("ff") for r in saved]
    expected = [None if k == theme.DEFAULT_FONT else k for k, _, _ in theme.FONTS]
    check(keys == expected, f"저장된 글꼴 키가 다름: {keys} (기대 {expected})")

    blocks = editor.blocks()
    editor.load_blocks(_dt.date(2026, 12, 3), blocks)
    app.processEvents()
    check([r.get("ff") for r in runs_of(editor)] == expected,
          "다시 열었을 때 글꼴이 사라짐")

    # 기본 글꼴은 키를 적지 않는다 (옛 노트와 호환되고 파일도 가벼워진다)
    check(saved[0].get("ff") is None, "기본 글꼴인데 ff 키가 붙었다")

    # --- 목록 밖 글꼴은 들어오지 못한다 ----------------------------------
    fmt.set_font(editor, "마음대로지은이름")
    check(fmt.current_font(editor) == theme.DEFAULT_FONT,
          "목록에 없는 글꼴 키가 그대로 먹혔다")
    for run in runs_of(editor):
        check(run.get("ff") in (None, *theme.FONT_KEYS),
              f"목록 밖 글꼴이 저장됨: {run.get('ff')!r}")

    # --- 글꼴은 글자 단위라 한 줄에 섞일 수 있어야 한다 -------------------
    editor.clear()
    cursor = editor.textCursor()
    editor.setCurrentCharFormat(fmt.char_format())
    cursor.insertText("경로는 ")
    cursor.setCharFormat(fmt.char_format(font="code"))
    cursor.insertText(f"C:{BACKSLASH}Users")
    cursor.setCharFormat(fmt.char_format())
    cursor.insertText(" 입니다")
    editor.setTextCursor(cursor)
    mixed = [(r.get("ff"), r.get("text")) for r in runs_of(editor)]
    check([f for f, _ in mixed] == [None, "code", None],
          f"한 줄 안에서 글꼴이 섞이지 않음: {mixed}")

    # --- 툴바가 기본 창 크기에서 잘리지 않는가 ---------------------------
    row = win.toolbar.row
    clipped = []
    for i in range(row.count()):
        widget = row.itemAt(i).widget()
        if widget is None or type(widget).__name__ == "QWidget":
            continue          # 구분선은 늘었다 줄었다 해도 된다
        if widget.width() < widget.sizeHint().width():
            clipped.append(plain(widget.text()) or type(widget).__name__)
    check(not clipped,
          f"기본 창(1100px)에서 툴바 버튼이 잘림: {clipped}")

    if failures:
        print("FAIL")
        for line in failures:
            print("  -", line)
        return 1
    print(f"OK - 글꼴 {len(theme.FONTS)}종이 저장·복원되고 툴바도 잘리지 않는다")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
