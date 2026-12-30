"""앱 안에서 복사·잘라내기 한 내용이 붙여도 그대로인지 검증.

스샷이 든 글을 잘라내서 옮기는 일이 잦다. 붙인 쪽에서 스샷이나 서식이 빠지면 그대로
내용을 잃는 것이므로, 저장 형식(블록)으로 비교해 하나라도 달라지면 실패하게 한다.

    .venv\\Scripts\\python.exe -m tests.test_copy
"""

from __future__ import annotations

import copy
import datetime as _dt
import json
import os
import random
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QMimeData, Qt  # noqa: E402
from PySide6.QtGui import QColor, QImage, QTextCursor  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from notememo import config  # noqa: E402

_TMP = Path(tempfile.mkdtemp(prefix="notememo-copy-"))
config.DATA_DIR = _TMP
config.NOTES_DIR = _TMP / "notes"
config.IMAGES_DIR = _TMP / "images"
config.ATTACHMENTS_DIR = _TMP / "attachments"

from notememo import folding, storage  # noqa: E402
from notememo import formatting as fmt  # noqa: E402
from notememo.editor import CLIP_MIME  # noqa: E402
from notememo.main_window import MainWindow  # noqa: E402

failures: list[str] = []
DAY = _dt.date(2026, 12, 3)
OTHER = _dt.date(2026, 12, 9)
CTRL = Qt.KeyboardModifier.ControlModifier
MOVE, KEEP = QTextCursor.MoveMode.MoveAnchor, QTextCursor.MoveMode.KeepAnchor


def check(condition: bool, label: str) -> None:
    if not condition:
        failures.append(label)


def settle() -> None:
    for _ in range(3):
        QApplication.processEvents()


def text(value: str, **flags) -> dict:
    return {"text": value, **flags}


def line(*runs, **extra) -> dict:
    runs = [text(r) if isinstance(r, str) else r for r in runs]
    return {"type": "text", **extra, "runs": runs}


def todo(*runs, checked=False, **extra) -> dict:
    return {**line(*runs, **extra), "type": "todo", "checked": checked}


def divider(style: str | None = None) -> dict:
    return {"type": "divider", **({"style": style} if style else {}), "runs": []}


def load(editor, *blocks, day=DAY) -> None:
    editor.load_blocks(day, copy.deepcopy(list(blocks)))
    settle()


def place(editor, block: int, column: int = 0, mode=MOVE) -> None:
    cursor = editor.textCursor()
    target = editor.document().findBlockByNumber(block)
    column = target.length() - 1 if column < 0 else column
    cursor.setPosition(target.position() + column, mode)
    editor.setTextCursor(cursor)


def select(editor, start: tuple[int, int], end: tuple[int, int]) -> None:
    place(editor, *start)
    place(editor, *end, mode=KEEP)


def paste(editor, data) -> None:
    editor.insertFromMimeData(data)
    settle()


def same(editor, expected: list[dict], label: str) -> None:
    got = editor.blocks()
    check(got == expected, f"{label}\n     기대 {expected}\n     결과 {got}")


def spacing_ok(editor) -> bool:
    """스샷 줄과 글 줄의 간격이 다시 열었을 때와 같다."""
    before = [b.blockFormat().lineHeight() for b in folding._blocks(editor.document())]
    editor.load_blocks(editor.date, editor.blocks())
    after = [b.blockFormat().lineHeight() for b in folding._blocks(editor.document())]
    return before[:len(after)] == after[:len(before)]


def main() -> int:
    app = QApplication(sys.argv)
    window = MainWindow()
    window.resize(1100, 700)
    window.show()
    settle()
    editor = window.editor

    image = QImage(300, 120, QImage.Format.Format_RGB32)
    image.fill(QColor("#336699"))
    shot = {"image": storage.save_image(DAY, image)}
    image.fill(QColor("#993366"))
    shot2 = {"image": storage.save_image(DAY, image)}

    rich = [
        line("보통 ", text("굵게", b=True), text(" 큰", sz=18), " 😀 끝"),
        todo("한 일", checked=True), todo("할 일", indent=2),
        {**line("목록"), "type": "bullet"},
        divider("double"),
        line({"star": "clover"}, " 제목"),
        line(shot), line(shot, shot2), line("앞", shot, "뒤"),
        line("가운데", align="center"),
        line(), line("끝"),
    ]

    # --- 전체를 복사해 빈 노트(다른 날짜)에 붙이면 똑같다 ------------------
    load(editor, *rich)
    same(editor, rich, "시험용 노트가 처음부터 다름")
    editor.selectAll()
    everything = editor.createMimeDataFromSelection()
    load(editor, day=OTHER)
    paste(editor, everything)
    same(editor, rich, "전체 복사")
    check(storage.image_path(OTHER, shot["image"]).is_file(), "다른 날짜로 스샷 파일이 안 따라옴")
    check(spacing_ok(editor), "전체 복사: 줄 간격이 다시 연 것과 다름")
    check("\ufffc" not in everything.text() and "굵게" in everything.text(),
          f"다른 프로그램에 붙는 글자 이상: {everything.text()!r}")

    # --- 실제 단축키로 잘라내기 → 붙이기, 되돌리기 -------------------------
    load(editor, *rich)
    select(editor, (6, 0), (8, 0))
    QTest.keyClick(editor, Qt.Key.Key_X, CTRL)
    settle()
    same(editor, rich[:6] + rich[8:], "스샷 줄 잘라내기")
    place(editor, 0)
    QTest.keyClick(editor, Qt.Key.Key_V, CTRL)
    settle()
    same(editor, rich[6:8] + rich[:6] + rich[8:], "잘라낸 스샷을 맨 위에 붙이기")
    editor.undo()
    settle()
    same(editor, rich[:6] + rich[8:], "붙이기 한 번을 Ctrl+Z 한 번으로")
    editor.undo()
    settle()
    same(editor, rich, "잘라내기까지 되돌리기")
    QApplication.clipboard().clear()

    # --- 줄 일부 ------------------------------------------------------
    load(editor, *rich)
    select(editor, (0, 4), (0, 9))
    part = editor.createMimeDataFromSelection()
    load(editor, todo("ab"))
    place(editor, 0, 1)
    paste(editor, part)
    got = editor.blocks()[0]
    check(got["type"] == "todo" and got["runs"][1] == text("게", b=True)
          and "".join(r["text"] for r in got["runs"]).startswith("a게 큰"),
          f"줄 일부를 체크박스 가운데에: {got}")

    # 이모지 뒤를 골라도 글자가 밀리지 않는다 (Qt 위치는 UTF-16 단위)
    load(editor, line("😀가나다"))
    select(editor, (0, 3), (0, 5))
    emoji = editor.createMimeDataFromSelection()
    load(editor)
    paste(editor, emoji)
    same(editor, [line("나다")], "이모지 뒤 일부 복사")

    # --- 줄 전체 하나: 빈 줄이면 모양까지, 글 사이면 내용만 -------------------
    load(editor, todo("할 일", checked=True))
    select(editor, (0, 0), (0, -1))
    whole = editor.createMimeDataFromSelection()
    load(editor, line("위"), line(), line("아래"))
    place(editor, 1)
    paste(editor, whole)
    same(editor, [line("위"), todo("할 일", checked=True), line("아래")], "체크박스 줄을 빈 줄에")
    load(editor, line("위아래"))
    place(editor, 0, 1)
    paste(editor, whole)
    same(editor, [line("위할 일아래")], "체크박스 줄을 글 가운데에")

    # --- 여러 줄을 글 가운데에: 앞뒤 글자와 원래 줄 모양을 지킨다 --------------
    load(editor, line("하나"), todo("둘"), line("셋"))
    select(editor, (0, 0), (2, -1))
    three = editor.createMimeDataFromSelection()
    load(editor, line("앞뒤", align="center"))
    place(editor, 0, 1)
    paste(editor, three)
    same(editor, [line("앞하나", align="center"), todo("둘"), line("셋뒤", align="center")], "여러 줄을 글 가운데에")

    # 줄바꿈까지 고른 줄을 다른 줄 맨 앞에: 그 줄은 모양 그대로 아래로
    load(editor, todo("옮길 줄"), line("x"))
    select(editor, (0, 0), (1, 0))
    moved = editor.createMimeDataFromSelection()
    load(editor, line("제자리", align="right"))
    place(editor, 0)
    paste(editor, moved)
    same(editor, [todo("옮길 줄"), line("제자리", align="right")], "줄째 옮기기")

    # --- 구분선 -------------------------------------------------------
    load(editor, line("a"), divider("bold"), line("b"))
    select(editor, (1, 0), (2, 0))
    rule = editor.createMimeDataFromSelection()
    load(editor, line("앞뒤"))
    place(editor, 0, 1)
    paste(editor, rule)
    same(editor, [line("앞"), divider("bold"), line("뒤")], "구분선을 글 가운데에")
    load(editor, line("위"), divider(), line("아래"))
    place(editor, 1)
    paste(editor, whole)
    got = editor.blocks()
    check([b["type"] for b in got] == ["text", "todo", "divider", "text"], f"구분선 줄에 붙이면 위로: {got}")
    load(editor, line("위"), divider(), line("아래"))
    select(editor, (1, 0), (2, -1))
    paste(editor, three)
    same(editor, [line("위"), line("하나"), todo("둘"), line("셋")], "구분선째 덮어 붙이기")

    for tail in (divider("double"), todo()):
        load(editor, line("끝줄"), tail)
        editor.selectAll()
        ending = editor.createMimeDataFromSelection()
        load(editor)
        paste(editor, ending)
        same(editor, [line("끝줄"), tail], f"{tail['type']} 로 끝나는 노트 전체 복사")

    # --- 스샷을 글 사이에 넣으면 줄 간격도 맞춘다 ----------------------------
    load(editor, line(shot))
    select(editor, (0, 0), (0, 1))
    one = editor.createMimeDataFromSelection()
    load(editor, line("앞뒤"))
    place(editor, 0, 1)
    paste(editor, one)
    same(editor, [line("앞", shot, "뒤")], "스샷 하나를 글 가운데에")
    check(spacing_ok(editor), "스샷을 끼운 줄의 간격이 다시 연 것과 다름")
    load(editor, line({"star": "bulb"}))
    editor.selectAll()
    bulb = editor.createMimeDataFromSelection()
    load(editor, line("보통", text("큰글", sz=18)))
    place(editor, 0, 3)
    paste(editor, bulb)
    same(editor, [line("보통", text("큰", sz=18), {"star": "bulb", "sz": 11}, text("글", sz=18))], "큰 글자 사이에 표시")
    editor.moveCursor(QTextCursor.MoveOperation.End)
    editor.setCurrentCharFormat(fmt.text_char_format(editor))
    load(editor)
    paste(editor, one)
    QTest.keyClicks(editor, "abc")
    same(editor, [line(shot, "abc")], "붙인 스샷 바로 뒤에 타이핑")

    # --- 접기: 숨은 글도 따라오되 풀린 채로, 구역 안에 붙이면 구역이 이어진다 -------
    section = [line("위"), line(fold="closed"), todo("숨은 일", fold="in"), line(shot, fold="in"), line("밖")]
    load(editor, *section)
    editor.selectAll()
    folded = editor.createMimeDataFromSelection()
    load(editor)
    paste(editor, folded)
    same(editor, [line("위"), todo("숨은 일"), line(shot), line("밖")], "접힌 구역 복사")
    load(editor, line(fold="open"), line("가나", fold="in"), line("밖"))
    place(editor, 1, 1)
    paste(editor, three)
    same(editor, [line(fold="open"), line("가하나", fold="in"), todo("둘", fold="in"),
                  line("셋나", fold="in"), line("밖")], "구역 안에 붙이기")

    # --- 서식 없이 붙이기, 바깥 글, 망가진 데이터 ------------------------------
    load(editor)
    QApplication.clipboard().setMimeData(three)
    editor.paste_plain()
    settle()
    same(editor, [line("하나"), line("둘"), line("셋")], "Ctrl+Shift+V")
    QApplication.clipboard().clear()
    web = QMimeData()
    web.setText("바깥 글")
    web.setHtml("<b style='font-size:40px'>바깥 글</b>")
    load(editor)
    paste(editor, web)
    same(editor, [line("바깥 글")], "바깥 글은 글자만")
    for broken in (b"", b"{", b"[]", b'{"blocks":[1]}', b'{"blocks":[],"inline":0,"newline":0}', b"\xff",
                   b'{"blocks":[{"type":"text","runs":[{"text":5}]}],"inline":false,"newline":false}'):
        data = QMimeData()
        data.setText("글자")
        data.setData(CLIP_MIME, broken)
        load(editor)
        paste(editor, data)
        same(editor, [line("글자")], f"망가진 데이터 {broken!r}")
    data = QMimeData()
    data.setData(CLIP_MIME, json.dumps({"inline": False, "newline": False, "blocks": [
        {"type": "text", "runs": [{"image": "../../밖.png"}]}]}).encode())
    load(editor)
    paste(editor, data)
    same(editor, [line({"image": "밖.png"})], "폴더를 벗어나는 스샷 이름")

    # --- 무작위: 어디를 잘라 어디에 붙여도 내용이 늘거나 줄지 않는다 ---------------
    def content(blocks) -> list:
        out = []
        for block in blocks:
            for run in block["runs"]:
                if "text" in run:
                    flags = tuple(sorted((k, v) for k, v in run.items() if k != "text"))
                    out += [(ch, flags) for ch in run["text"]]
                else:
                    out.append(tuple(sorted({"sz": 11, **run}.items(), key=repr) if "star" in run
                                     else sorted(run.items())))
        return sorted(out, key=repr)

    def spot(limit: int) -> int:
        """커서가 갈 수 있는 자리. 이모지 한가운데는 실제로는 고를 수 없다."""
        while True:
            position = rng.randrange(limit + 1)
            if not 0xDC00 <= ord(editor.document().characterAt(position) or "\0") <= 0xDFFF:
                return position

    rng = random.Random(20261230)
    for trial in range(120):
        load(editor, *(section if trial % 4 == 0 else rich))
        before = editor.blocks()
        total = editor.document().characterCount() - 1
        a, b = sorted((spot(total), spot(total)))
        cursor = editor.textCursor()
        cursor.setPosition(a)
        cursor.setPosition(b, KEEP)
        editor.setTextCursor(cursor)
        copied = editor.createMimeDataFromSelection()
        picked = json.loads(copied.data(CLIP_MIME).data())["blocks"] if copied.hasFormat(CLIP_MIME) else []
        target = spot(total)
        cursor.setPosition(target)
        editor.setTextCursor(cursor)
        paste(editor, copied)
        got = editor.blocks()
        check(content(got) == sorted(content(before) + content(picked), key=repr),
              f"무작위 {trial}: 내용이 늘거나 줄어듦 ({a}-{b} -> {target})")
        check(spacing_ok(editor) and editor.blocks() == got, f"무작위 {trial}: 다시 열면 달라짐 ({a}-{b})")

    if failures:
        print("FAIL")
        for item in failures[:25]:
            print(" -", item)
        return 1
    print("OK - 복사·붙여넣기 테스트 통과")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
