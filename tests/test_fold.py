"""구역 접기 검증.

가장 무서운 건 **숨은 글이 조용히 바뀌거나 사라지는 것**이다. 접힌 경계에서 지우기,
커서 이동, 붙여넣기, 되돌리기를 해도 숨은 글이 그대로인지 본다.

    .venv\\Scripts\\python.exe -m tests.test_fold
"""

from __future__ import annotations

import datetime as _dt
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEvent, QMimeData, QPoint, Qt  # noqa: E402
from PySide6.QtGui import QImage, QInputMethodEvent, QKeyEvent, QTextCursor  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from notememo import config  # noqa: E402

_TMP = Path(tempfile.mkdtemp(prefix="notememo-fold-"))
config.DATA_DIR = _TMP
config.NOTES_DIR = _TMP / "notes"
config.IMAGES_DIR = _TMP / "images"
config.ATTACHMENTS_DIR = _TMP / "attachments"

from notememo import folding, storage  # noqa: E402
from notememo import formatting as fmt  # noqa: E402
from notememo.main_window import MainWindow  # noqa: E402

failures: list[str] = []
DAY = _dt.date(2026, 12, 3)
K = Qt.Key
NONE = Qt.KeyboardModifier.NoModifier
CTRL = Qt.KeyboardModifier.ControlModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier


def check(condition: bool, label: str) -> None:
    if not condition:
        failures.append(label)


def settle() -> None:
    """미뤄 둔 구역 정리까지 끝낸다."""
    for _ in range(3):
        QApplication.processEvents()


def press(editor, key, mod=NONE, text: str = "") -> None:
    editor.keyPressEvent(QKeyEvent(QEvent.Type.KeyPress, key, mod, text))
    settle()


def enter(editor) -> None:
    press(editor, K.Key_Return, text="\r")


def line(text: str, fold: str | None = None, kind: str = "text", **run) -> dict:
    block = {"type": kind}
    if fold:
        block["fold"] = fold
    if kind == "todo":
        block["checked"] = False
    block["runs"] = [{"text": text, **run}] if text else []
    return block


def load(editor, *blocks) -> None:
    editor.load_blocks(DAY, list(blocks))
    settle()


def head(state: str = "closed") -> dict:
    return {"type": "text", "fold": state, "runs": []}


def shape(editor) -> list[tuple[str, str | None, bool]]:
    """(글자, 역할, 보이는가). 화살표 줄은 >, 스샷은 #, 구분선은 --- 로 적는다."""
    out = []
    block = editor.document().begin()
    while block.isValid():
        role = fmt.read_fold(block)
        text = block.text().replace("\ufffc", "#")
        if role in fmt.FOLD_HEADS:
            text = ">" + text
        elif fmt.read_block_type(block)[0] == fmt.DIVIDER:
            text = "---"
        out.append((text, role, block.isVisible()))
        block = block.next()
    return out


def texts(editor) -> list[str]:
    return [t for t, _, _ in shape(editor)]


def roles(editor) -> list[str | None]:
    return [r for _, r, _ in shape(editor)]


def seen(editor) -> list[str]:
    return [t for t, _, visible in shape(editor) if visible]


def put(editor, number: int, end: bool = False) -> None:
    block = editor.document().findBlockByNumber(number)
    editor.setTextCursor(folding.end_of(block) if end else QTextCursor(block))


def select(editor, first: int, last: int) -> None:
    doc = editor.document()
    cursor = QTextCursor(doc.findBlockByNumber(first))
    cursor.setPosition(
        folding.end_of(doc.findBlockByNumber(last)).position(), QTextCursor.MoveMode.KeepAnchor
    )
    editor.setTextCursor(cursor)


def fold(editor, first: int, last: int) -> None:
    select(editor, first, last)
    editor.toggle_fold_region()
    settle()


def where(editor) -> tuple[int, int]:
    cursor = editor.textCursor()
    return cursor.blockNumber(), cursor.positionInBlock()


def click_row(editor, index: int = 0, double: bool = False) -> None:
    pos = editor._fold_row_rect(folding.heads(editor.document())[index]).center().toPoint()
    action = QTest.mouseDClick if double else QTest.mouseClick
    action(editor.viewport(), Qt.MouseButton.LeftButton, NONE, pos)
    settle()


def shot(size: int = 40) -> QImage:
    image = QImage(size, size, QImage.Format.Format_RGB32)
    image.fill(0xFF3366AA)
    return image


def section(state: str = "closed") -> list[dict]:
    return [line("앞"), head(state), line("가", "in"), line("나", "in"), line("뒤")]


ALL = ["앞", ">", "가", "나", "뒤"]
FOLDED = ["앞", ">", "뒤"]
PLAIN = [line("앞"), line("가"), line("나"), line("뒤")]


def undo_restores(editor, before: list[dict], label: str) -> None:
    editor.undo()
    settle()
    check(editor.blocks() == before, f"{label}: Ctrl+Z 한 번에 안 돌아감 {shape(editor)}")


def test_create(editor) -> None:
    load(editor, *PLAIN)
    fold(editor, 1, 2)
    check(shape(editor) == [("앞", None, True), (">", "closed", True), ("가", "in", False),
                            ("나", "in", False), ("뒤", None, True)], f"만들기: {shape(editor)}")
    check([b["runs"] for b in editor.blocks()] == [[{"text": "앞"}], [], [{"text": "가"}], [{"text": "나"}],
                                                 [{"text": "뒤"}]], "접으면서 글자 서식이 바뀜")
    undo_restores(editor, PLAIN, "만들기")
    check(seen(editor) == ["앞", "가", "나", "뒤"], f"되돌렸는데 숨은 줄이 남음: {seen(editor)}")
    editor.redo()
    settle()
    check(seen(editor) == FOLDED, f"다시 실행이 안 됨: {seen(editor)}")

    # 꾸민 줄, 목록, 스샷, 구분선이 첫 줄이어도 똑같이 전부 들어간다
    for kind in (line("큰 제목", sz=28, b=True), line("할 일", kind="todo"), line("점", kind="bullet"),
                 {"type": "divider", "runs": []}, {"type": "text", "align": "center", "runs": [{"text": "x"}]}):
        load(editor, kind, line("가"), line("뒤"))
        before = editor.blocks()
        fold(editor, 0, 1)
        check(seen(editor) == [">", "뒤"], f"첫 줄이 남음: {shape(editor)}")
        got = [{k: v for k, v in b.items() if k != "fold"} for b in editor.blocks()[1:]]
        check(got == before, f"접으면서 첫 줄이 바뀜: {got}")
        undo_restores(editor, before, f"첫 줄 {kind['type']}")
    load(editor, line("앞"), line("뒤"))
    put(editor, 1)
    editor.insert_image(shot())
    settle()
    number = texts(editor).index("#")
    fold(editor, number, number)
    check("#" not in seen(editor) and folding.summary(folding.heads(editor.document())[0]) == "스샷 1장",
          f"스샷만 접기: {shape(editor)}")

    # 거꾸로 끌어 선택하거나 다음 줄 맨 앞까지 선택해도 같다
    load(editor, *PLAIN)
    doc = editor.document()
    cursor = QTextCursor(doc.findBlockByNumber(3))
    cursor.setPosition(doc.findBlockByNumber(1).position(), QTextCursor.MoveMode.KeepAnchor)
    editor.setTextCursor(cursor)
    editor.toggle_fold_region()
    check(seen(editor) == FOLDED, f"거꾸로 선택하면 다르게 묶임: {shape(editor)}")

    # 빈 줄에서 누르면 바로 쓸 수 있는 새 구역이 된다
    load(editor, line("앞"), line(""), line("뒤"))
    put(editor, 1)
    editor.toggle_fold_region()
    settle()
    check(shape(editor) == [("앞", None, True), (">", "open", True), ("", "in", True), ("뒤", None, True)]
          and where(editor) == (2, 0), f"빈 줄에서 만들기: {shape(editor)} {where(editor)}")

    # 노트 전체를 접으면 아래에 쓸 줄이 있어야 한다
    load(editor, line("가"), line("나"))
    fold(editor, 0, 1)
    check(shape(editor)[-1] == ("", None, True), f"노트 끝 구역 아래에 쓸 줄이 없음: {shape(editor)}")


def test_type_after_fold(editor) -> None:
    """접은 직후 글을 쓰면 화살표 줄 위에 들어간다. 한글 입력도 같다."""
    want = ["앞", "제", ">", "가", "나", "뒤"]
    for how in ("키보드", "한글"):
        load(editor, *PLAIN)
        fold(editor, 1, 2)
        if how == "키보드":
            press(editor, K.Key_A, text="제")
        else:
            QApplication.sendEvent(editor, QInputMethodEvent("ㅈ", []))
            done = QInputMethodEvent("", [])
            done.setCommitString("제")
            QApplication.sendEvent(editor, done)
            settle()
        check(texts(editor) == want and roles(editor) == [None, None, "closed", "in", "in", None],
              f"접은 뒤 {how} 입력: {shape(editor)}")
    load(editor, *section())
    put(editor, 1)
    enter(editor)
    check(texts(editor) == ["앞", "", ">", "가", "나", "뒤"] and where(editor) == (1, 0),
          f"화살표 줄에서 Enter: {shape(editor)}")
    load(editor, *section())
    put(editor, 1)
    fmt.set_size(editor, 22)
    press(editor, K.Key_A, text="A")
    check(editor.blocks()[1]["runs"] == [{"text": "A", "sz": 22}], f"크기를 고르고 입력: {editor.blocks()[1]}")

    # 화살표 줄부터 골라 덮어써도 숨은 곳에 글이 들어가지 않는다
    for first, last in ((1, 1), (0, 1), (1, 2), (0, 2)):
        load(editor, *section())
        before = editor.blocks()
        select(editor, first, last)
        press(editor, K.Key_A, text="Z")
        check(any("Z" in text for text in seen(editor)) and not any(
            t != ">" and r in fmt.FOLD_HEADS for t, r, _ in shape(editor)),
            f"{first}~{last} 덮어쓰기: {shape(editor)}")
        undo_restores(editor, before, f"{first}~{last} 덮어쓰기")


def test_release_and_nesting(editor) -> None:
    for number in (1, 2):
        load(editor, *section("open"))
        put(editor, number)
        editor.toggle_fold_region()
        settle()
        check(editor.blocks() == PLAIN and seen(editor) == ["앞", "가", "나", "뒤"],
              f"해제하면 접기 전과 같아야 함: {editor.blocks()}")
    for first in (line("할 일", kind="todo"), line("큰", sz=28, b=True), {"type": "divider", "runs": []}):
        load(editor, first, line("가"), line("뒤"))
        before = editor.blocks()
        fold(editor, 0, 1)
        editor.toggle_fold_region()         # 커서가 화살표 줄에 있어 바로 해제된다
        settle()
        check(editor.blocks() == before, f"접었다 해제하니 달라짐: {editor.blocks()}")

    notices = []
    editor.notice.connect(notices.append)
    load(editor, *section())
    before = editor.blocks()
    fold(editor, 0, 4)
    check(editor.blocks() == before and len(notices) == 1, f"겹치는 구역을 막지 않음: {notices}")
    editor.notice.disconnect(notices.append)


def test_toggle(win, editor) -> None:
    load(editor, *section())
    saved = editor.blocks()
    height = editor.document().size().height()
    click_row(editor)
    check(seen(editor) == ALL, f"화살표 줄을 눌러도 안 펴짐: {seen(editor)}")
    check(editor.document().size().height() > height, "펼쳤는데 문서 높이가 그대로")
    click_row(editor)
    check(seen(editor) == FOLDED and editor.blocks() == saved, "접었다 폈더니 달라짐")
    click_row(editor, double=True)
    check(seen(editor) == ALL, "더블클릭의 두 번째 누름이 무시됨")

    load(editor, *section("open"))
    put(editor, 3)
    click_row(editor)
    check(where(editor) == (1, 0), f"접은 뒤 커서가 숨은 줄에 남음: {where(editor)}")
    win.save()
    click_row(editor)
    check(win._save_timer.isActive(), "접었다 펴도 자동저장이 걸리지 않음")


def test_cursor(editor) -> None:
    load(editor, *section())
    put(editor, 1)
    for key, mod, want in ((K.Key_Right, NONE, (4, 0)), (K.Key_Left, NONE, (1, 0)),
                           (K.Key_Down, NONE, (4, 0)), (K.Key_Up, NONE, (1, 0))):
        press(editor, key, mod)
        check(where(editor) == want, f"{key}: 커서 {where(editor)} (기대 {want})")
    press(editor, K.Key_Right, CTRL)
    check(editor.textCursor().block().isVisible(), "Ctrl+→ 가 숨은 줄에 멈춤")
    put(editor, 1)
    press(editor, K.Key_Right, SHIFT)
    check(where(editor)[0] == 4 and editor.textCursor().hasSelection(), "Shift+→ 선택이 깨짐")


def test_delete_keys(editor) -> None:
    def case(blocks, number, end, key, mod, want, label) -> None:
        load(editor, *blocks)
        before = editor.blocks()
        put(editor, number, end)
        press(editor, key, mod)
        check(texts(editor) == want, f"{label}: {shape(editor)}")
        check(folding.clean_roles(roles(editor)) == roles(editor), f"{label}: 역할이 어긋남 {shape(editor)}")
        if editor.blocks() != before:
            undo_restores(editor, before, label)

    free = ["앞", "가", "나", "뒤"]
    for mod in (NONE, CTRL):
        for state in ("closed", "open"):
            for key in (K.Key_Backspace, K.Key_Delete):
                case(section(state), 1, False, key, mod, free, f"{state} 화살표 줄에서 지우기")
            case(section(state), 0, True, K.Key_Delete, mod, free, f"{state} 윗줄 끝에서 Delete")
        case(section("open"), 2, False, K.Key_Backspace, mod, free, "첫 내용 줄에서 Backspace")
        case(section(), 4, False, K.Key_Backspace, mod, ALL, "구역 다음 줄에서 Backspace")
        check(where(editor) == (1, 0), f"구역 다음 줄에서 Backspace 뒤 커서: {where(editor)}")

    blank = [line(""), *section()[1:]]
    case(blank, 0, False, K.Key_Delete, NONE, ALL[1:], "화살표 위 빈 줄 지우기")
    for last in ("나", ""):
        load(editor, head(), line("가", "in"), line(last, "in"), line(""), line("뒤"))
        put(editor, 3)
        press(editor, K.Key_Backspace)
        check(shape(editor) == [(">", "closed", True), ("가", "in", False), (last, "in", False),
                                ("뒤", None, True)], f"구역 다음 빈 줄 Backspace: {shape(editor)}")

    load(editor, head("open"), line("가", "in"))
    press(editor, K.Key_Backspace)
    check(shape(editor)[-1] == ("", None, True), f"구역에서 빠져나올 줄이 없음: {shape(editor)}")

    # 구역 마지막 줄에 노트의 마지막 줄을 붙여도 Ctrl+Z 가 막히지 않는다
    for number, end, key in ((3, True, K.Key_Delete), (4, False, K.Key_Backspace)):
        case(section("open"), number, end, key, NONE, ["앞", ">", "가", "나뒤", ""], "마지막 줄 합치기")

    load(editor, *section())
    saved = editor.blocks()
    editor.selectAll()
    press(editor, K.Key_Delete)
    undo_restores(editor, saved, "전체 삭제")
    check(seen(editor) == FOLDED, f"전체 삭제를 되돌리니 숨은 줄이 드러남: {shape(editor)}")


def test_edit_inside(editor) -> None:
    """구역 안에서 하는 서식 변경이 구역을 끊지 않는다."""
    actions = {
        "체크박스": lambda: fmt.toggle_block_type(editor, fmt.TODO),
        "목록": lambda: fmt.toggle_block_type(editor, fmt.BULLET),
        "들여쓰기": lambda: fmt.step_indent(editor, 1),
        "정렬": lambda: fmt.set_alignment(editor, "center"),
        "구분선": lambda: fmt.insert_divider(editor, "solid"),
        "스샷": lambda: editor.insert_image(shot()),
        "별표": lambda: fmt.insert_red_star(editor),
        "Enter 두 번": lambda: (enter(editor), enter(editor)),
    }
    for name, action in actions.items():
        load(editor, *section("open"))
        put(editor, 3, end=True)
        action()
        settle()
        got = roles(editor)
        check(got[:2] == [None, "open"] and got[-1] is None and set(got[2:-1]) == {"in"},
              f"내용에서 {name}: 구역이 깨짐 {shape(editor)}")

        # 화살표 줄에서 하면 구역은 그대로고, 넣은 것은 위에 보인다
        load(editor, *section())
        put(editor, 1)
        action()
        settle()
        check(texts(editor)[-4:] == ALL[1:] and roles(editor)[-4:] == ["closed", "in", "in", None]
              and all(v for _, _, v in shape(editor)[:-3]), f"화살표 줄에서 {name}: {shape(editor)}")

    # 전체를 골라 서식을 바꿔도 화살표 줄은 변하지 않는다
    for action in (actions["체크박스"], actions["들여쓰기"], lambda: fmt.set_size(editor, 28)):
        load(editor, *section())
        editor.selectAll()
        action()
        settle()
        rows = [editor._block_rect(editor.document().findBlockByNumber(i)).top() for i in (1, 4)]
        gap = round(rows[1] - rows[0])
        check(roles(editor)[1:4] == ["closed", "in", "in"] and gap == fmt.FOLD_ROW_HEIGHT + 6,
              f"전체 서식 변경: {shape(editor)} 화살표 줄 자리 {gap}")


def test_paste(editor) -> None:
    multi = QMimeData()
    multi.setText("x\ny")
    for state in ("open", "closed"):
        load(editor, *section(state))
        put(editor, 1)
        editor.insertFromMimeData(multi)
        settle()
        check(texts(editor) == ["앞", "x", "y", ">", "가", "나", "뒤"] and "y" in seen(editor),
              f"{state} 화살표 줄에 붙여넣기: {shape(editor)}")
    load(editor, *section())
    select(editor, 1, 1)
    cursor = editor.textCursor()
    cursor.movePosition(QTextCursor.MoveOperation.End, QTextCursor.MoveMode.KeepAnchor)
    editor.setTextCursor(cursor)
    editor.insertFromMimeData(multi)
    settle()
    check(seen(editor)[:3] == ["앞", "x", "y"], f"구역째 덮어 붙여넣기: {shape(editor)}")

    # 앱 안에서 접힌 구역을 복사하면 숨은 글도 따라오고, 화살표나 요약은 섞이지 않는다
    load(editor, *section())
    editor.selectAll()
    copied = editor.createMimeDataFromSelection()
    check(copied.text().split() == ["앞", "가", "나", "뒤"], f"복사한 글: {copied.text()!r}")
    load(editor, line("끝"))
    editor.moveCursor(QTextCursor.MoveOperation.End)
    editor.insertFromMimeData(copied)
    settle()
    check("".join(texts(editor)) == "끝앞가나뒤" and len(seen(editor)) == len(texts(editor)),
          f"구역 밖에 붙여넣기: {shape(editor)}")
    fixed = [b for b in folding._blocks(editor.document()) if fmt.has_fixed_height(b)]
    check(not fixed, "붙여넣은 빈 줄에 화살표 줄의 고정 높이가 남음")

    load(editor, *section("open"))
    before = editor.blocks()
    put(editor, 2, end=True)
    editor.insertFromMimeData(copied)
    settle()
    got = roles(editor)
    check(got[:2] == [None, "open"] and set(got[2:-1]) == {"in"} and got[-1] is None,
          f"내용에 서식 있는 글 붙여넣기: {shape(editor)}")
    undo_restores(editor, before, "붙여넣기")


def test_paint(editor) -> None:
    """접힌 구역의 구분선이 엉뚱한 곳에 그려지지 않고, 화살표 줄이 글자와 겹치지 않는다."""
    drawn = []
    original = editor._draw_divider_line
    editor._draw_divider_line = lambda *args: drawn.append(args)
    try:
        for state, expected in (("closed", 0), ("open", 1)):
            load(editor, head(state), {"type": "divider", "fold": "in", "runs": []}, line("뒤"))
            drawn.clear()
            editor.viewport().grab()
            check(len(drawn) == expected, f"{state}: 구분선이 {len(drawn)}번 그려짐 (기대 {expected})")
    finally:
        editor._draw_divider_line = original
    for state, below in (("closed", 4), ("open", 2)):
        load(editor, *section(state))
        rect = [editor._block_rect(editor.document().findBlockByNumber(i)) for i in (0, below)]
        row = editor._fold_row_rect(editor.document().findBlockByNumber(1))
        check(rect[0].bottom() <= row.top() and row.bottom() <= rect[1].top(),
              f"{state}: 화살표 줄이 글자와 겹침")


def test_save(win, editor) -> None:
    win.go_to(DAY)
    note = [line("큰 제목", sz=28, b=True), head(), line("숨은글", "in"), line("할 일", "in", kind="todo"),
            {"type": "divider", "style": "bold", "fold": "in", "runs": []}, line("뒤"),
            head("open"), line("끝", "in")]
    load(editor, *note)
    check(editor.blocks() == note, f"저장 왕복이 다름: {editor.blocks()}")
    check(folding.summary(folding.heads(editor.document())[0]) == "2줄", "요약 줄 수가 다름")
    win.save()
    win.go_to(DAY + _dt.timedelta(days=1))
    win.go_to(DAY)
    settle()
    check(editor.blocks() == note, "다른 날짜에 다녀오니 구역이 달라짐")
    check(seen(editor) == ["큰 제목", ">", "뒤", ">", "끝", ""], f"접힘 상태가 복원되지 않음: {seen(editor)}")
    check(not win._save_timer.isActive(), "열기만 했는데 저장이 걸림")
    check(DAY in storage.search("숨은글"), "접힌 글이 검색되지 않음")

    load(editor, head("open"), line("", "in"))
    check([b.get("fold") for b in editor.blocks()] == ["open", "in"], "빈 구역이 저장에서 빠짐")
    load(editor, line("가", "in"), head(), line("뒤"), line("x", "이상한값"))
    check(roles(editor) == [None] * 4 and len(seen(editor)) == 4, f"망가진 구역: {shape(editor)}")

    # 첫 줄을 제목으로 쓰던 옛 형식은 '제목 줄 + 화살표 줄' 로 열려 보이는 모습이 같다
    load(editor, line("제목", "closed", b=True), line("가", "in"), line("할 일", "open", kind="todo"),
         line("나", "in"), line("뒤"))
    check(editor.blocks() == [line("제목", b=True), head(), line("가", "in"), line("할 일", kind="todo"),
                              head("open"), line("나", "in"), line("뒤")], f"옛 형식 변환: {editor.blocks()}")

    load(editor, head("open"), line("가", "in"), line("뒤"))
    put(editor, 1, end=True)
    editor.insert_image(shot(900))
    settle()
    click_row(editor)
    check(folding.summary(folding.heads(editor.document())[0]) == "1줄 · 스샷 1장", "스샷 요약")
    win.resize(840, 600)
    settle()
    editor._refit_images()
    settle()
    check(seen(editor) == [">", "뒤"], f"창 크기를 바꾸니 숨은 줄이 드러남: {shape(editor)}")
    win.resize(1100, 700)


def test_toolbar(win, editor) -> None:
    load(editor, *section())
    put(editor, 1)
    win.toolbar.sync()
    check(win.toolbar.fold.isChecked() and "해제" in win.toolbar.fold.toolTip(), "구역 안인데 버튼이 꺼져 있음")
    put(editor, 0)
    win.toolbar.sync()
    check(not win.toolbar.fold.isChecked(), "구역 밖인데 버튼이 켜져 있음")
    put(editor, 1)
    win.toolbar.fold.click()
    settle()
    check(editor.blocks() == PLAIN, "버튼으로 해제되지 않음")


def main() -> int:
    app = QApplication.instance() or QApplication(sys.argv)
    win = MainWindow()
    win.resize(1100, 700)
    win.show()
    app.processEvents()
    editor = win.editor

    test_create(editor)
    test_type_after_fold(editor)
    test_release_and_nesting(editor)
    test_toggle(win, editor)
    test_cursor(editor)
    test_delete_keys(editor)
    test_edit_inside(editor)
    test_paste(editor)
    test_paint(editor)
    test_save(win, editor)
    test_toolbar(win, editor)

    if failures:
        print("FAIL")
        for text in failures:
            print("  -", text)
        return 1
    print("OK - 구역을 접고 펴고 고쳐도 숨은 글이 그대로 남는다")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
