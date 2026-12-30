"""구역 접기. 고른 줄들을 화살표 줄 하나로 접었다 편다.

화살표 줄은 구분선처럼 **빈 문단 + 문단 서식**이고, 화살표와 요약은 에디터가 직접
그린다. 그래서 복사하거나 저장한 글에 섞이지 않는다. 구역에 따로 번호를 붙이지 않고,
문단마다 역할 하나(화살표-펼침/화살표-접힘/내용)만 적어 두어 **화살표 줄 바로 아래로
이어지는 내용 줄들**을 한 구역으로 본다.

역할은 문단 서식에 들어 있어서 Ctrl+Z 와 저장이 같은 길을 탄다. 화면에서 숨기는
일(setVisible)은 되돌리기 기록에 남지 않으므로, 역할이 바뀌거나 되돌려질 때마다
sync_visibility() 로 다시 맞춘다.
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QTextBlockFormat, QTextCursor

from . import formatting as fmt
from .formatting import FOLD_CLOSED, FOLD_HEADS, FOLD_IN, FOLD_OPEN, TEXT

NOTICE_OVERLAP = "이미 접기 구역이 들어 있어요. 구역 밖의 줄만 선택해 주세요"


# --- 읽기 -----------------------------------------------------------

def clean_roles(roles: list[str | None]) -> list[str | None]:
    """앞뒤가 맞지 않는 역할을 지운다.

    화살표 줄을 잃은 내용은 보통 줄로 돌린다. 숨은 채로 남으면 글이 사라진 것처럼
    보이기 때문이다. 내용이 하나도 없는 화살표 줄도 보통 줄로 돌린다.
    """
    out = list(roles)
    inside = False
    for i, role in enumerate(roles):
        if role in FOLD_HEADS:
            inside = i + 1 < len(roles) and roles[i + 1] == FOLD_IN
            if not inside:
                out[i] = None
        elif role == FOLD_IN:
            if not inside:
                out[i] = None
        else:
            inside = False
            out[i] = None               # 모르는 값이 적힌 파일도 보통 줄로 읽는다
    return out


def split_old_titles(blocks: list[dict]) -> list[dict]:
    """첫 줄을 제목으로 쓰던 옛 구역을 '보통 줄 + 화살표 줄' 로 나눈다. 보이는 모습은 같다."""
    out = []
    for block in blocks:
        if block.get("fold") in FOLD_HEADS and (block.get("runs") or block.get("type") != TEXT):
            out.append({k: v for k, v in block.items() if k not in ("fold", "auto_bold")})
            block = {"type": TEXT, "fold": block["fold"], "runs": []}
        out.append(block)
    return out


def _blocks(doc) -> list:
    out = []
    block = doc.begin()
    while block.isValid():
        out.append(block)
        block = block.next()
    return out


def head_of(block):
    """이 문단이 속한 구역의 화살표 줄. 구역 밖이면 None."""
    while block.isValid():
        role = fmt.read_fold(block)
        if role in FOLD_HEADS:
            return block
        if role != FOLD_IN:
            return None
        block = block.previous()
    return None


def contents_of(head) -> list:
    out = []
    block = head.next()
    while block.isValid() and fmt.read_fold(block) == FOLD_IN:
        out.append(block)
        block = block.next()
    return out


def heads(doc):
    return [b for b in _blocks(doc) if fmt.read_fold(b) in FOLD_HEADS]


def _count(block) -> tuple[str, int]:
    """(이미지를 뺀 글자, 스샷 수). 별표는 글자로 친다."""
    text, images = "", 0
    it = block.begin()
    while not it.atEnd():
        fragment = it.fragment()
        it += 1
        char_fmt = fragment.charFormat()
        if char_fmt.isImageFormat():
            if char_fmt.toImageFormat().name().startswith("builtin:"):
                text += "*"
            else:
                images += len(fragment.text())
        else:
            text += fragment.text()
    return text.strip(), images


def summary(head) -> str:
    """접힌 줄에 적는 내용 요약. 예: '3줄 · 스샷 1장'"""
    lines = images = 0
    for block in contents_of(head):
        text, count = _count(block)
        lines += bool(text)
        images += count
    parts = []
    if lines:
        parts.append(f"{lines}줄")
    if images:
        parts.append(f"스샷 {images}장")
    return " · ".join(parts) or "내용 없음"


# --- 역할 바꾸기 ----------------------------------------------------

def _set_role(block, role: str | None) -> None:
    """내용 역할만 병합한다. setBlockFormat 은 리스트 연결까지 지운다."""
    if fmt.read_fold(block) in FOLD_HEADS and role not in FOLD_HEADS:
        _make_plain(QTextCursor(block), fold=role)      # 화살표 줄의 고정 높이까지 푼다
        return
    change = QTextBlockFormat()
    change.setProperty(fmt.FOLD_PROP, role or "")
    QTextCursor(block).mergeBlockFormat(change)


def _make_plain(cursor: QTextCursor, fold: str | None = None) -> None:
    image = bool(_count(cursor.block())[1])
    cursor.setBlockFormat(fmt.block_format(TEXT, image=image, fold=fold))
    cursor.setBlockCharFormat(fmt.char_format())


def _append_plain(doc) -> None:
    """문서 끝에 보통 줄을 하나 둔다. 구역이 끝에 있으면 빠져나올 곳이 없다."""
    tail = end_of(doc.lastBlock())
    tail.insertBlock()
    _make_plain(tail)


def end_of(block) -> QTextCursor:
    cursor = QTextCursor(block)
    cursor.movePosition(QTextCursor.MoveOperation.EndOfBlock)
    return cursor


def sync_visibility(doc) -> bool:
    """역할대로 숨기고 보인다. 바뀐 게 있으면 True. 저장 내용은 건드리지 않는다."""
    first = last = None
    closed = False
    for block in _blocks(doc):
        role = fmt.read_fold(block)
        if role != FOLD_IN:
            closed = role == FOLD_CLOSED
        visible = not (closed and role == FOLD_IN)
        if block.isVisible() != visible:
            block.setVisible(visible)
            first = first or block
            last = block
    if first is None:
        return False
    start = first.position()
    doc.markContentsDirty(start, last.position() + last.length() - start)
    return True


def repair(doc) -> bool:
    """편집으로 어긋난 구역을 바로잡는다. 직전 편집과 한 번에 되돌려진다."""
    blocks = _blocks(doc)
    roles = [fmt.read_fold(b) for b in blocks]
    cleaned = clean_roles(roles)
    typed = [i for i, role in enumerate(cleaned) if role in FOLD_HEADS and blocks[i].text()]
    if cleaned == roles and cleaned[-1] is None and not typed:
        return False
    worker = QTextCursor(doc)
    worker.joinPreviousEditBlock()
    for block, before, after in zip(blocks, roles, cleaned):
        if before != after:
            _set_role(block, after)
    for number in reversed(typed):
        # 화살표 줄에 글자가 들어갔으면 글자는 위에 남기고 화살표를 아래로 내린다.
        block = doc.findBlockByNumber(number)
        below = end_of(block)
        below.insertBlock()
        below.setBlockFormat(fmt.block_format(TEXT, fold=cleaned[number]))
        below.setBlockCharFormat(fmt.char_format())
        _make_plain(QTextCursor(doc.findBlockByNumber(number)))
    if cleaned[-1] is not None:
        _append_plain(doc)
    worker.endEditBlock()
    return True


def mark_pasted(doc, first: int, last: int, role: str | None) -> None:
    """붙여넣은 문단들을 커서가 있던 구역에 맞춘다.

    앱 안에서 복사한 글도 HTML 을 거치며 역할을 잃는다. 그냥 두면 구역 한가운데에
    보통 줄이 끼어 그 아래 내용이 구역에서 떨어져 나간다.
    """
    worker = None
    for number in range(first, last + 1):
        block = doc.findBlockByNumber(number)
        # 화살표 줄은 붙여넣으면 빈 줄이 된다. 고정된 높이가 남으면 글자가 잘린다.
        stale = _is_blank(block) and fmt.has_fixed_height(block)
        if fmt.read_fold(block) == role and not stale:
            continue
        if worker is None:
            worker = QTextCursor(doc)
            worker.joinPreviousEditBlock()
        if stale:
            _make_plain(QTextCursor(block), fold=role)
        else:
            _set_role(block, role)
    if worker is not None:
        worker.endEditBlock()


# --- 접기 / 펴기 ----------------------------------------------------

def toggle_open(editor, head) -> None:
    closing = fmt.read_fold(head) == FOLD_OPEN
    if closing:
        # 숨는 줄에 커서나 선택이 남으면 보이지 않는 곳에 글이 써진다.
        cursor = editor.textCursor()
        contents = contents_of(head)
        first = head.position() + head.length()
        last = contents[-1].position() + contents[-1].length() if contents else first
        if cursor.selectionEnd() >= first and cursor.selectionStart() < last:
            editor.setTextCursor(QTextCursor(head))
    worker = QTextCursor(head)
    worker.beginEditBlock()
    _set_role(head, FOLD_CLOSED if closing else FOLD_OPEN)
    worker.endEditBlock()


# --- 만들기 / 해제 --------------------------------------------------

def _selected_blocks(cursor: QTextCursor) -> list:
    doc = cursor.document()
    block = doc.findBlock(cursor.selectionStart())
    last = doc.findBlock(cursor.selectionEnd())
    # 다음 줄 맨 앞까지 끌어 선택했으면 그 줄은 고른 게 아니다.
    if last != block and cursor.selectionEnd() == last.position():
        last = last.previous()
    out = [block]
    while block != last:
        block = block.next()
        out.append(block)
    return out


def _is_blank(block) -> bool:
    return fmt.read_block_type(block)[0] == TEXT and not block.text().strip()


def toggle_region(editor) -> str:
    """선택한 줄을 모두 접거나, 구역 안이면 해제한다. 못 하면 안내 문구."""
    blocks = _selected_blocks(editor.textCursor())
    owners = [head_of(b) for b in blocks]
    if all(owner is None for owner in owners):
        _create(editor, blocks)
        return ""
    if None in owners or len({owner.blockNumber() for owner in owners}) > 1:
        return NOTICE_OVERLAP
    release(owners[0])
    return ""


def release(head) -> None:
    """화살표 줄만 없앤다. 내용은 그대로 남는다."""
    worker = QTextCursor(head)
    worker.beginEditBlock()
    for block in contents_of(head):
        _set_role(block, None)
    worker.deleteChar()             # 빈 줄을 지우면 아래 줄의 서식이 그대로 올라온다
    worker.endEditBlock()


def _create(editor, blocks: list) -> None:
    doc = editor.document()
    while len(blocks) > 1 and _is_blank(blocks[-1]):
        blocks.pop()
    while len(blocks) > 1 and _is_blank(blocks[0]):
        blocks.pop(0)
    head = blocks[0].blockNumber()
    is_new = len(blocks) == 1 and _is_blank(blocks[0])      # 빈 줄이면 이제부터 쓸 구역

    # Qt 는 beginEditBlock 시점의 커서 위치를 되돌리기 기록에 남긴다. 위치를 먼저
    # 잡지 않으면 Ctrl+Z 때 화면이 문서 맨 앞으로 튄다.
    worker = QTextCursor(blocks[0])
    worker.beginEditBlock()
    for block in blocks:
        _set_role(block, FOLD_IN)
    worker.insertBlock(blocks[0].blockFormat(), blocks[0].charFormat())
    upper = QTextCursor(doc.findBlockByNumber(head))
    upper.setBlockFormat(fmt.block_format(TEXT, fold=FOLD_OPEN if is_new else FOLD_CLOSED))
    upper.setBlockCharFormat(fmt.char_format())
    if fmt.read_fold(doc.lastBlock()) == FOLD_IN:
        _append_plain(doc)
    worker.endEditBlock()

    # 접은 뒤 바로 글을 쓰면 화살표 줄 위에 들어가서 제목을 붙이기 좋다.
    editor.setTextCursor(QTextCursor(doc.findBlockByNumber(head + is_new)))
    editor.ensureCursorVisible()


# --- 키 입력 --------------------------------------------------------

def guard_delete(editor, key, ctrl: bool) -> bool:
    """구역 경계에서 지우기 키가 숨은 글을 끌어오지 못하게 한다. 처리했으면 True.

    화살표 줄을 지우면 접기만 풀린다. 내용은 지우지 않는다.
    """
    cursor = editor.textCursor()
    if cursor.hasSelection():
        return False
    block = cursor.block()
    if fmt.read_fold(block) in FOLD_HEADS:
        release(block)
        return True

    if key == Qt.Key.Key_Delete:
        below = block.next()
        if not cursor.atBlockEnd():
            return False
        if not below.isValid() or fmt.read_fold(below) not in FOLD_HEADS:
            return _join_lines(editor, block, below, cursor.deleteChar, cursor)
        if _is_blank(block):
            cursor.deleteChar()                     # 빈 줄만 없앤다
        else:
            release(below)
        return True

    if key != Qt.Key.Key_Backspace or not cursor.atBlockStart():
        return False
    if not ctrl and (block.textList() is not None or fmt.read_indent(block)):
        return False                                # Qt 가 목록·들여쓰기만 푼다
    above = block.previous()
    if not above.isValid():
        return False
    if fmt.read_fold(above) in FOLD_HEADS:
        release(above)
        return True
    if above.isVisible():
        return _join_lines(editor, above, block, cursor.deletePreviousChar, cursor)
    head = head_of(above)
    if head is None:
        return False
    if _is_blank(block) and fmt.read_fold(block) is None:
        worker = end_of(above)
        worker.beginEditBlock()
        worker.deleteChar()                         # 빈 줄만 없앤다
        _set_role(worker.block(), FOLD_IN)
        worker.endEditBlock()
    editor.setTextCursor(QTextCursor(head))
    return True


def _join_lines(editor, upper, lower, delete, cursor) -> bool:
    """구역에 걸친 두 줄을 합치고, 구역 정리까지 Ctrl+Z 한 번에 묶는다.

    Qt 는 줄 합치기를 묶음 없이 기록해서, 나중에 정리한 것이 별개의 단계가 된다.
    """
    if not (upper.isValid() and lower.isValid()):
        return False
    if fmt.read_fold(upper) is None and fmt.read_fold(lower) is None:
        return False
    cursor.beginEditBlock()
    delete()
    repair(editor.document())
    cursor.endEditBlock()
    editor.setTextCursor(cursor)
    editor.ensureCursorVisible()
    return True
