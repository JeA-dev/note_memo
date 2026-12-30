"""QTextDocument <-> 블록 JSON 양방향 변환.

데이터 유실 위험이 가장 큰 지점이므로 왕복 동일성을 tests/test_serializer.py 로 검증한다.

이미지는 **블록 안의 run** 이다. 한 문단에 스샷을 둘 나란히 놓을 수 있어야 하므로
이미지를 독립 블록으로 두지 않는다 (그러면 저장할 때마다 줄이 나뉘어 버린다).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

from PySide6.QtCore import QUrl
from PySide6.QtGui import QImage, QTextCursor, QTextDocument, QTextImageFormat

from . import folding
from . import formatting as fmt
from . import theme
from .formatting import IMAGE, TEXT, TODO

ImageLoader = Callable[[str], "QImage | None"]

# 이미지를 못 찾았을 때 쓸 자리표시자 크기
_MISSING_W, _MISSING_H = 320, 90


# --- 이미지 ---------------------------------------------------------

def image_format(name: str, image: QImage | None, max_width: int, dpr: float = 1.0) -> QTextImageFormat:
    """디스크 원본은 그대로 두고 표시 크기만 본문 폭에 맞춘다."""
    image_fmt = QTextImageFormat()
    image_fmt.setName(name)
    if image is None or image.isNull() or image.width() <= 0 or image.height() <= 0:
        image_fmt.setWidth(_MISSING_W)
        image_fmt.setHeight(_MISSING_H)
        return image_fmt

    # 고DPI 화면에서 캡쳐한 스샷이 화면에서 보이던 크기로 들어오도록 DPR로 나눈다.
    natural = image.width() / max(dpr, 1.0)
    width = max(1.0, min(natural, float(max_width)))
    image_fmt.setWidth(width)
    image_fmt.setHeight(round(image.height() * width / image.width()))
    return image_fmt


def register_image(doc: QTextDocument, name: str, image: QImage | None) -> None:
    if image is not None and not image.isNull():
        doc.addResource(QTextDocument.ResourceType.ImageResource, QUrl(name), image)


def insert_image_run(
    cursor: QTextCursor,
    name: str,
    image: QImage | None,
    max_width: int,
    dpr: float = 1.0,
) -> None:
    """커서 위치에 이미지만 넣는다. 문단 서식은 건드리지 않는다."""
    register_image(cursor.document(), name, image)
    cursor.insertImage(image_format(name, image, max_width, dpr))


def insert_image_paragraph(
    cursor: QTextCursor,
    name: str,
    image: QImage | None,
    max_width: int,
    dpr: float = 1.0,
    align: str = fmt.LEFT,
    indent: int = 0,
) -> None:
    """이미지 하나만 있는 문단을 만든다 (붙여넣기 경로)."""
    fmt.restyle(cursor, TEXT, image=True, align=align, indent=indent)
    insert_image_run(cursor, name, image, max_width, dpr)


# --- 문서 -> 블록 ---------------------------------------------------

def _read_block(block, start: int | None = None, end: int | None = None) -> dict[str, Any]:
    """문단 하나. start·end(문서 위치)를 주면 그 사이의 내용만 담는다."""
    block_type, checked = fmt.read_block_type(block)
    runs = _read_runs(block, start, end)
    if any("sz" in run for run in runs):
        # 크기가 없는 표시는 읽을 때 옆 글자 크기를 따라간다. 본문 크기라고 적어 둔다.
        for run in runs:
            if "star" in run:
                run.setdefault("sz", theme.BODY_PT)
    return _make_block(
        block_type,
        checked,
        fmt.read_align(block),
        fmt.read_indent(block),
        runs,
        style=fmt.read_divider_style(block) if block_type == fmt.DIVIDER else fmt.DEFAULT_DIVIDER_STYLE,
        fold=fmt.read_fold(block),
    )


def _read_runs(block, start: int | None = None, end: int | None = None) -> list[dict[str, Any]]:
    runs: list[dict[str, Any]] = []
    it = block.begin()
    while not it.atEnd():
        fragment = it.fragment()
        it += 1
        if not fragment.isValid():
            continue
        text = _clip(fragment, start, end)
        if not text:
            continue

        char_fmt = fragment.charFormat()
        if char_fmt.isImageFormat():
            name = char_fmt.toImageFormat().name()
            if not name:
                continue
            if name.startswith(fmt.STAR_PREFIX):
                run: dict[str, Any] = {"star": name.removeprefix(fmt.STAR_PREFIX)}
                point = round(char_fmt.fontPointSize())
                if point > 0 and point != theme.BODY_PT:
                    run["sz"] = theme.clamp_size(point)
            else:
                run = {"image": name}
            # 같은 이미지가 연달아 있으면 Qt 가 한 프래그먼트로 묶는다.
            # 프래그먼트의 글자 수(각 U+FFFC)가 곧 이미지 개수다.
            runs.extend(dict(run) for _ in text)
            continue

        # U+2028(소프트 줄바꿈)은 그대로 둬야 왕복 시 문단이 쪼개지지 않는다.
        flags = fmt.read_char_flags(char_fmt)
        if runs and "text" in runs[-1] and _same_flags(runs[-1], flags):
            runs[-1]["text"] += text          # 인접 run 병합
        else:
            runs.append({"text": text, **flags})
    return runs


def _clip(fragment, start: int | None, end: int | None) -> str:
    text = fragment.text()
    if start is None:
        return text
    low = max(0, start - fragment.position())
    high = min(fragment.length(), end - fragment.position())
    if low >= high:
        return ""
    # Qt 의 위치는 UTF-16 단위다. 파이썬 글자 수로 자르면 이모지 뒤에서 어긋난다.
    return text.encode("utf-16-le")[low * 2:high * 2].decode("utf-16-le", "ignore")


def document_to_blocks(doc: QTextDocument) -> list[dict[str, Any]]:
    """문단 하나가 블록 하나. 이미지는 등장 순서대로 run 이 된다."""
    out: list[dict[str, Any]] = []

    block = doc.begin()
    while block.isValid():
        out.append(_read_block(block))
        block = block.next()

    # 편집 직후라 아직 바로잡지 못한 구역이 있어도 파일에는 올바르게 적는다.
    for item, role in zip(out, folding.clean_roles([b.get("fold") for b in out])):
        if role is None:
            item.pop("fold", None)
    return _trim_trailing_empty(folding.split_old_titles(out))


def _make_block(
    block_type: str,
    checked: bool,
    align: str,
    indent: int,
    runs: list[dict],
    style: str = fmt.DEFAULT_DIVIDER_STYLE,
    fold: str | None = None,
) -> dict[str, Any]:
    block: dict[str, Any] = {"type": block_type}
    if fold:
        block["fold"] = fold
    if block_type == fmt.DIVIDER:
        if style != fmt.DEFAULT_DIVIDER_STYLE:
            block["style"] = style
        block["runs"] = []
        return block
    if block_type == TODO:
        block["checked"] = checked
    if align != fmt.LEFT:       # 기본값은 키를 빼서 파일을 깔끔하게 유지한다
        block["align"] = align
    if indent:
        block["indent"] = indent
    block["runs"] = [dict(run) for run in runs]
    return block


def _same_flags(run: dict[str, Any], flags: dict[str, Any]) -> bool:
    return {k: v for k, v in run.items() if k != "text"} == flags


def has_image(block: dict[str, Any]) -> bool:
    return any(run.get("image") for run in block.get("runs", []))


def _is_empty(block: dict[str, Any]) -> bool:
    """글자도 이미지도 별표도 없는 문단."""
    return not any(run.get("text") or run.get("image") or run.get("star") for run in block.get("runs", []))


def _trim_trailing_empty(blocks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """끝에 남은 빈 문단을 잘라낸다.

    체크박스와 목록, 접기 구역은 사용자가 일부러 만든 구조라서 비어 있어도 남긴다.
    """
    while (blocks and blocks[-1].get("type") == TEXT and _is_empty(blocks[-1])
           and not blocks[-1].get("fold")):
        blocks.pop()
    return blocks


# --- 블록 -> 문서 ---------------------------------------------------

def normalize_block(block: dict[str, Any]) -> dict[str, Any]:
    """옛 형식의 독립 이미지 블록을 이미지 run 하나를 가진 문단으로 바꾼다."""
    if block.get("type") != IMAGE:
        return block
    moved = {k: v for k, v in block.items() if k not in ("type", "file", "runs")}
    moved["type"] = TEXT
    moved["runs"] = [{"image": block.get("file") or ""}]
    return moved


def _apply_block(cursor: QTextCursor, block: dict[str, Any], fold: str | None) -> None:
    """커서가 있는 문단을 block 의 모양으로 만든다. 내용은 넣지 않는다."""
    block_type = block.get("type", TEXT)
    # setBlockFormat이 리스트 연결(objectIndex)을 지우므로 반드시 createList보다 먼저.
    cursor.setBlockFormat(fmt.block_format(
        block_type,
        bool(block.get("checked", False)),
        image=has_image(block),
        align=block.get("align", fmt.LEFT),
        indent=fmt.clamp_indent(block.get("indent")),
        divider_style=block.get("style", fmt.DEFAULT_DIVIDER_STYLE),
        fold=fold,
    ))
    if block_type in fmt.LIST_TYPES:
        cursor.createList(fmt.list_format())
    base = fmt.char_format(size=_first_size(block))
    cursor.setBlockCharFormat(base)
    cursor.setCharFormat(base)


def _first_size(block: dict[str, Any]) -> int | None:
    return next((run.get("sz") for run in block.get("runs", []) if "text" in run), None)


def _insert_runs(
    cursor: QTextCursor, block: dict[str, Any], image_loader: ImageLoader, max_width: int, dpr: float
) -> None:
    for run in block.get("runs", []):
        if run.get("star"):
            fmt.insert_star_run(
                cursor, star_type=run["star"], size=run.get("sz") or _first_size(block)
            )
        elif run.get("image"):
            name = run["image"]
            insert_image_run(cursor, name, image_loader(name), max_width, dpr)
        elif run.get("text"):
            cursor.insertText(run["text"], fmt.char_format(**fmt.flags_to_kwargs(run)))


def blocks_to_document(
    doc: QTextDocument,
    blocks: list[dict[str, Any]],
    image_loader: ImageLoader,
    max_width: int,
    dpr: float = 1.0,
) -> None:
    """문서를 blocks 내용으로 교체한다. 되돌리기 스택과 수정 플래그도 초기화한다."""
    doc.clear()
    fmt.register_star_resources(doc)
    cursor = QTextCursor(doc)
    cursor.beginEditBlock()

    blocks = folding.split_old_titles(blocks)
    roles = folding.clean_roles([block.get("fold") for block in blocks])
    if roles and roles[-1] is not None:
        # 구역이 노트 끝에 있으면 그 아래에 이어 쓸 보통 줄이 있어야 한다.
        blocks = [*blocks, {"type": TEXT, "runs": []}]
        roles.append(None)

    first = True
    for raw, role in zip(blocks, roles):
        block = normalize_block(raw)
        if not first:
            cursor.insertBlock()
        first = False

        _apply_block(cursor, block, role)
        _insert_runs(cursor, block, image_loader, max_width, dpr)

    cursor.endEditBlock()
    folding.sync_visibility(doc)
    doc.clearUndoRedoStacks()
    doc.setModified(False)


# --- 복사 / 붙여넣기 --------------------------------------------------

def selection_to_clip(cursor: QTextCursor) -> dict[str, Any] | None:
    """선택한 부분을 노트와 같은 블록 형식으로 담는다. 담을 게 없으면 None.

    inline: 첫 줄이 줄의 일부라서, 붙일 때 그 줄의 모양(체크박스 등)은 따라가지 않는다.
    newline: 마지막에 줄바꿈까지 골랐다.
    """
    start, end = cursor.selectionStart(), cursor.selectionEnd()
    doc = cursor.document()
    first, last = doc.findBlock(start), doc.findBlock(end)
    # 노트 끝의 구분선·빈 체크박스는 글자가 없어 '줄바꿈까지 고른 것' 과 위치가 같다.
    # 더 고를 자리가 없으니 그 줄까지 고른 것으로 본다.
    whole_end = last == doc.lastBlock() and fmt.read_block_type(last)[0] != TEXT
    newline = first != last and end == last.position() and not whole_end
    inline = start != first.position() or (first == last and end < last.position() + last.length() - 1)

    blocks = []
    block = first
    while block.isValid():
        if not (newline and block == last):
            item = _read_block(block, start, end)
            role = item.pop("fold", None)
            if role in fmt.FOLD_HEADS:      # 접기는 풀어서 넣는다. 화살표 줄은 내용이 아니다
                inline = inline and block != first
            else:
                for run in item["runs"]:
                    if "star" in run:       # 크기를 적지 않으면 붙이는 자리의 글자 크기를 따라간다
                        run.setdefault("sz", theme.BODY_PT)
                blocks.append(item)
        if block == last:
            break
        block = block.next()
    return {"blocks": blocks, "inline": inline, "newline": newline} if blocks else None


def parse_clip(data: bytes) -> dict[str, Any] | None:
    """클립보드에서 온 데이터. 다른 프로그램도 넣을 수 있으므로 모양을 확인한다."""
    try:
        clip = json.loads(data.decode("utf-8"))
        blocks = clip["blocks"]
        for block in blocks:
            for run in block["runs"]:
                if not all(isinstance(run.get(key, ""), str) for key in ("text", "image", "star")):
                    return None
                if "image" in run:          # 폴더를 벗어나는 이름을 막는다
                    run["image"] = Path(run["image"]).name
        return {"blocks": blocks, "inline": bool(clip["inline"]),
                "newline": bool(clip["newline"])} if blocks else None
    except (ValueError, KeyError, TypeError, AttributeError):
        return None


def insert_clip(
    cursor: QTextCursor,
    clip: dict[str, Any],
    image_loader: ImageLoader,
    max_width: int,
    dpr: float = 1.0,
    fold: str | None = None,
) -> None:
    """커서 자리에 끼워 넣는다. 원래 줄의 앞뒤 글자와 모양은 지킨다."""
    blocks = clip["blocks"]
    # 구분선은 빈 줄이어야 하므로 뒤 글자가 붙지 않게 새 줄을 연다.
    newline = clip["newline"] or blocks[-1].get("type") == fmt.DIVIDER

    cursor.beginEditBlock()
    cursor.removeSelectedText()
    line = cursor.block()
    if fmt.read_block_type(line)[0] == fmt.DIVIDER or fmt.read_fold(line) in fmt.FOLD_HEADS:
        _apply_block(cursor, {"type": TEXT}, fold)      # 구분선째 골라 덮어쓴 경우
    first = cursor.blockNumber()
    origin = _read_block(cursor.block())
    before, after = not cursor.atBlockStart(), not cursor.atBlockEnd()
    blank = origin["type"] == TEXT and not before and not after
    # 뒤 글자가 아래 줄로 내려간다면, 줄 맨 앞에 붙이는 첫 줄도 제 모양을 가질 수 있다.
    pushed = after and (newline or len(blocks) > 1)

    for index, block in enumerate(blocks):
        if index:
            cursor.insertBlock()
            joins = after and not newline and index == len(blocks) - 1
            _apply_block(cursor, origin if joins else block, fold)
        elif block.get("type") == fmt.DIVIDER and not blank and not (pushed and not before):
            cursor.insertBlock()
            _apply_block(cursor, block, fold)
        elif not clip["inline"] and not before and (blank or pushed):
            _apply_block(cursor, block, fold)
        _insert_runs(cursor, block, image_loader, max_width, dpr)
    if newline:
        cursor.insertBlock()
        _apply_block(cursor, origin, fold)

    # 글자와 섞인 줄은 스샷이 생기거나 빠졌을 수 있다. 줄 간격이 그에 따라 다르다.
    for number in {first, cursor.blockNumber()}:
        merged = cursor.document().findBlockByNumber(number)
        item = _read_block(merged)
        if item["type"] != fmt.DIVIDER and has_image(item) != fmt.has_image_spacing(merged):
            _apply_block(QTextCursor(merged), item, fold)
    cursor.endEditBlock()
