"""마우스로 누르거나 끌 때 화면이 튀지 않는지 검증.

스샷 위의 커서는 높이가 스샷만 해서, Qt 가 그 커서를 다 보여 주려고 스크롤하면
누르는 순간 화면이 스샷 끝까지 튄다. 화면 밖으로 끌 때의 자동 스크롤은 남아야 한다.

    .venv\\Scripts\\python.exe -m tests.test_scroll
"""

from __future__ import annotations

import datetime as _dt
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QCursor, QImage, QMouseEvent, QTextCursor  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from notememo import config  # noqa: E402

_TMP = Path(tempfile.mkdtemp(prefix="notememo-scroll-"))
config.DATA_DIR = _TMP
config.NOTES_DIR = _TMP / "notes"
config.IMAGES_DIR = _TMP / "images"
config.ATTACHMENTS_DIR = _TMP / "attachments"

from notememo import theme  # noqa: E402
from notememo.main_window import MainWindow  # noqa: E402

failures: list[str] = []
LEFT = Qt.MouseButton.LeftButton
NO_BUTTON = Qt.MouseButton.NoButton


def check(condition: bool, label: str) -> None:
    if not condition:
        failures.append(label)


def mouse(editor, kind, x, y, button, buttons) -> None:
    port = editor.viewport()
    pos = QPointF(x, y)
    QApplication.sendEvent(port, QMouseEvent(
        kind, pos, QPointF(port.mapToGlobal(pos)), button, buttons,
        Qt.KeyboardModifier.NoModifier))
    QApplication.processEvents()


def press(editor, x, y) -> None:
    mouse(editor, QEvent.Type.MouseButtonPress, x, y, LEFT, LEFT)


def move(editor, x, y) -> None:
    mouse(editor, QEvent.Type.MouseMove, x, y, NO_BUTTON, LEFT)


def release(editor, x, y) -> None:
    mouse(editor, QEvent.Type.MouseButtonRelease, x, y, LEFT, NO_BUTTON)


def clear_selection(editor) -> None:
    cursor = editor.textCursor()
    cursor.clearSelection()
    editor.setTextCursor(cursor)


def fill(window) -> None:
    """글과, 화면보다 큰 것까지 섞인 스샷이 번갈아 나오는 긴 노트."""
    editor = window.editor
    for index, height in enumerate((300, 1100, 450, 900, 600, 1200)):
        cursor = editor.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        editor.setTextCursor(cursor)
        for line in range(4):
            editor.textCursor().insertText(f"메모 {index}-{line}")
            editor.textCursor().insertBlock()
        image = QImage(700, height, QImage.Format.Format_RGB32)
        image.fill(QColor(60, 80, 100))
        editor.insert_image(image)
    editor.textCursor().insertText("마지막 줄")
    QApplication.processEvents()


def check_presses_and_drags(editor) -> None:
    bar = editor.verticalScrollBar()
    height = editor.viewport().height()
    right = editor.viewport().width() - 60
    check(bar.maximum() > height * 3, "시험용 노트가 충분히 길지 않음")
    for start in range(0, bar.maximum() + 1, max(1, bar.maximum() // 14)):
        for first, last in ((40, height - 10), (height - 40, 10)):
            clear_selection(editor)
            bar.setValue(start)
            QApplication.processEvents()
            press(editor, 60, first)      # 스샷 왼쪽 끝에서 오른쪽 끝으로 비스듬히
            check(bar.value() == start, f"누를 때 튐: {start} -> {bar.value()}")
            moved = set()
            for step in range(1, 9):
                move(editor, 60 + (right - 60) * step // 8, first + (last - first) * step // 8)
                moved.add(bar.value())
            check(moved == {start}, f"끄는 중 튐: {start} -> {sorted(moved)}")
            release(editor, right, last)
            check(bar.value() == start, f"뗄 때 튐: {start} -> {bar.value()}")
            check(editor.textCursor().hasSelection(), f"끌어도 선택이 안 됨: {start}")


def check_click_inside_selection(editor) -> None:
    """이미 선택한 곳을 누르면 뗄 때 커서가 옮겨진다. 그때도 튀면 안 된다."""
    bar = editor.verticalScrollBar()
    for start in range(200, bar.maximum(), max(1, bar.maximum() // 10)):
        editor.selectAll()
        bar.setValue(start)
        QApplication.processEvents()
        press(editor, 300, 60)
        release(editor, 300, 60)
        check(bar.value() == start, f"선택한 곳을 누르고 뗄 때 튐: {start} -> {bar.value()}")
        check(not editor.textCursor().hasSelection(), "눌러도 선택이 안 풀림")


def check_auto_scroll(editor) -> None:
    """화면 아래·위로 벗어나게 끌면 계속 스크롤되고 선택도 따라 늘어난다."""
    bar = editor.verticalScrollBar()
    height = editor.viewport().height()
    for name, start, first, outside in (
        ("아래", 0, 40, height + 40), ("위", bar.maximum(), height - 40, -40),
    ):
        clear_selection(editor)
        bar.setValue(start)
        QApplication.processEvents()
        press(editor, 300, first)
        QCursor.setPos(editor.viewport().mapToGlobal(QPoint(300, outside)))
        move(editor, 300, outside)
        until = time.monotonic() + 0.8
        values = [bar.value()]
        while time.monotonic() < until:
            QApplication.processEvents()
            values.append(bar.value())
            time.sleep(0.002)
        move(editor, 300, height // 2)        # 화면 안으로 돌아오면 멈춘다
        stopped = bar.value()
        selected = len(editor.textCursor().selectedText())
        release(editor, 300, height // 2)
        distance = abs(values[-1] - start)
        jump = max(abs(b - a) for a, b in zip(values, values[1:]))
        check(distance > 200, f"{name}로 끌어도 자동 스크롤이 안 됨: {distance}px")
        check(jump <= 200, f"자동 스크롤이 {name}로 갈 때 튐: {jump}px")
        check(selected > 5, f"{name}로 자동 스크롤할 때 선택이 안 늘어남")
        for _ in range(20):
            QApplication.processEvents()
            time.sleep(0.005)
        check(bar.value() == stopped, f"화면 안으로 돌아와도 {name} 스크롤이 안 멈춤")


def main() -> int:
    app = QApplication(sys.argv)
    app.setStyleSheet(theme.stylesheet())
    window = MainWindow()
    window.resize(1100, 700)
    window.show()
    app.processEvents()
    editor = window.editor
    editor.load_blocks(_dt.date(2026, 12, 3), [])
    fill(window)

    check_presses_and_drags(editor)
    check_click_inside_selection(editor)
    check_auto_scroll(editor)

    # 글을 쓸 때는 지금처럼 커서를 따라가야 한다.
    editor.moveCursor(QTextCursor.MoveOperation.End)
    editor.verticalScrollBar().setValue(0)
    editor.insertPlainText("끝에 덧붙임")
    editor.ensureCursorVisible()
    check(editor.verticalScrollBar().value() > 0, "글을 써도 화면이 커서를 안 따라감")

    if failures:
        print("FAIL")
        for item in dict.fromkeys(failures):
            print(" -", item)
        return 1
    print("OK - 마우스로 누르고 끌 때 화면 고정 테스트 통과")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
