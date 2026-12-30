"""필기 영역. 캡쳐 붙여넣기, 이미지 폭 맞춤, 체크박스 클릭을 담당한다."""

from __future__ import annotations

import datetime as _dt
import json

from PySide6.QtCore import QEvent, QMimeData, QPointF, QRectF, QTimer, QUrl, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QFont,
    QImage,
    QPainter,
    QPen,
    QPolygonF,
    QTextCursor,
)
from PySide6.QtWidgets import QTextEdit

from . import folding
from . import formatting as fmt
from . import serializer, storage, theme

CLIP_MIME = "application/x-notememo-blocks"     # 앱 안에서 복사한 내용
MARKER_HIT_WIDTH = 26       # 체크박스 클릭으로 인정할 왼쪽 여백 폭

# QTextEdit 기본 Ctrl+B/I/U 대신 우리 토글을 써서 서식 화이트리스트를 유지한다.
_CHAR_TOGGLES = {
    Qt.Key.Key_B: fmt.toggle_bold,
    Qt.Key.Key_I: fmt.toggle_italic,
    Qt.Key.Key_U: fmt.toggle_underline,
}


class NoteEditor(QTextEdit):
    """날짜 하나에 대응하는 필기 영역."""

    imagePasted = Signal()
    filesDropped = Signal(list)
    notice = Signal(str)            # 상태 표시줄에 잠깐 보여줄 안내
    markRequested = Signal()        # 단축키로 별표·표시 넣기

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("Editor")
        self.setAcceptRichText(True)
        self.setFrameShape(QTextEdit.Shape.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # Tab 은 포커스 이동이 아니라 들여쓰기로 쓴다 (keyPressEvent 에서 처리).
        self.setTabChangesFocus(False)
        self.setPlaceholderText("오늘 무슨 일이 있었나요?  ( Win+Shift+S 로 캡쳐한 뒤 Ctrl+V )")

        self._date: _dt.date = _dt.date.today()
        self._force_plain = False
        self._suspend_autosave = False
        self._right_margin = -1

        self.document().setDocumentMargin(theme.DOC_MARGIN)
        self._pin_document_font()
        fmt.register_star_resources(self.document())
        self.setCurrentCharFormat(fmt.char_format())

        self._refit_timer = QTimer(self)
        self._refit_timer.setSingleShot(True)
        self._refit_timer.setInterval(150)
        self._refit_timer.timeout.connect(self._refit_images)

        self._hover_fold = -1           # 마우스가 올라간 화살표 줄의 문단 번호
        self._last_visible_pos = 0
        self.viewport().setMouseTracking(True)
        # 어긋난 구역은 편집이 완전히 끝난 다음에 고친다. 편집 도중에 끼어들면
        # Qt 가 하던 작업이 꼬인다.
        self._fold_timer = QTimer(self)
        self._fold_timer.setSingleShot(True)
        self._fold_timer.setInterval(0)
        self._fold_timer.timeout.connect(self._repair_folds)

        self.document().contentsChanged.connect(self._on_contents_changed)
        self.cursorPositionChanged.connect(self._leave_hidden_block)

    # --- 상태 --------------------------------------------------------

    @property
    def date(self) -> _dt.date:
        return self._date

    @property
    def autosave_suspended(self) -> bool:
        return self._suspend_autosave

    def load_blocks(self, date: _dt.date, blocks: list[dict]) -> None:
        """해당 날짜의 본문을 문서에 채운다. 자동저장은 트리거하지 않는다.

        블록은 윈도우가 읽어서 넘겨준다 (제목까지 필요해 파일을 한 번만 읽는다).
        """
        self._date = date
        self._suspend_autosave = True
        try:
            serializer.blocks_to_document(
                self.document(),
                blocks,
                self._load_image,
                self.content_width(),
                self.devicePixelRatioF(),
            )
        finally:
            self._suspend_autosave = False
        self.setCurrentCharFormat(fmt.char_format())
        self.moveCursor(QTextCursor.MoveOperation.End)
        self._refresh_check_styles()

    def blocks(self) -> list[dict]:
        return serializer.document_to_blocks(self.document())

    def _pin_document_font(self) -> None:
        """문서 기본 폰트를 본문 크기로 못박는다.

        앱 전역 폰트는 사이드바·툴바 치수에 맞춰 본문보다 한 단계 작다.
        QTextEdit 는 위젯 폰트가 바뀔 때마다 그 값을 문서 기본 폰트로 밀어 넣으므로,
        그대로 두면 크기를 명시하지 않은 글자가 툴바 표시(11)보다 작게 그려진다.
        """
        wanted = theme.body_font()
        if self.document().defaultFont() != wanted:
            self.document().setDefaultFont(wanted)

    def changeEvent(self, event) -> None:  # noqa: N802
        super().changeEvent(event)
        # 스타일시트가 적용되면 위젯 폰트가 바뀌고, 그때 문서 기본 폰트도 덮어써진다.
        if event.type() == QEvent.Type.FontChange:
            self._pin_document_font()

    def content_width(self) -> int:
        """본문 텍스트가 실제로 쓸 수 있는 픽셀 폭.

        세로 스크롤바가 아직 없으면 그 폭을 미리 빼둔다. 그러지 않으면 스샷을 넣어
        스크롤바가 생기는 순간 이미지가 본문 폭을 넘어 가로 스크롤이 생긴다.
        """
        scrollbar = self.verticalScrollBar()
        reserved = 0 if scrollbar.isVisible() else scrollbar.sizeHint().width()
        usable = (
            self.viewport().width()
            - 2 * int(self.document().documentMargin())
            - reserved
            - 4
        )
        return max(160, usable)

    def _load_image(self, name: str) -> QImage | None:
        path = storage.image_path(self._date, name)
        if not path.is_file():
            return None
        image = QImage(str(path))
        return None if image.isNull() else image

    # --- 캡쳐 붙여넣기 ------------------------------------------------

    def canInsertFromMimeData(self, source) -> bool:  # noqa: N802
        return (source.hasImage() or source.hasUrls() or source.hasFormat(CLIP_MIME)
                or super().canInsertFromMimeData(source))

    def createMimeDataFromSelection(self) -> QMimeData:  # noqa: N802
        """복사·잘라내기·끌어 옮기기. 다른 프로그램용 글자와 함께 노트 형식도 담는다.

        Qt 가 담는 HTML 만으로는 체크박스·구분선·스샷을 되살릴 수 없다.
        """
        original = super().createMimeDataFromSelection()
        data = QMimeData()
        # 스샷과 표시 자리의 U+FFFC 는 다른 프로그램에서 깨진 네모로 보인다.
        data.setText(original.text().replace("\ufffc", ""))
        data.setHtml(original.html())
        clip = serializer.selection_to_clip(self.textCursor())
        if clip:
            data.setData(CLIP_MIME, json.dumps(clip, ensure_ascii=False).encode("utf-8"))
        return data

    def insertFromMimeData(self, source) -> None:  # noqa: N802
        if source.hasImage():                       # 캡쳐도구 Ctrl+V - 핵심 경로
            image = QImage(source.imageData())
            if not image.isNull():
                self.insert_image(image)
                return

        if source.hasUrls():                        # 이미지 또는 파일 복사/드래그
            local_files = [url.toLocalFile() for url in source.urls() if url.isLocalFile()]
            if local_files:
                self.filesDropped.emit(local_files)
                return

        # 글자를 붙여넣을 때도 구분선 줄이면 그 위에 넣는다. 그냥 두면 Qt 가 구분선
        # 블록에 글자를 채워 넣어서 **구분선이 사라진다**.
        fmt.open_line_above_divider(self)

        block = self.document().findBlock(self.textCursor().selectionStart())
        first, role = block.blockNumber(), fmt.read_fold(block)
        if role in fmt.FOLD_HEADS:
            role = None                             # 화살표 줄까지 골라 덮어쓰면 접기를 푼다
        self._insert_text_or_rich(source, role)
        folding.mark_pasted(
            self.document(), first, self.textCursor().block().blockNumber(), role
        )

    def _insert_text_or_rich(self, source, role: str | None) -> None:
        if source.hasFormat(CLIP_MIME) and not self._force_plain:
            clip = serializer.parse_clip(source.data(CLIP_MIME).data())
            if clip:
                self._insert_clip(clip, role)
                return

        # 외부 HTML은 우리 스키마 밖의 서식을 끌고 오므로 평문으로만 받는다.
        # 서식은 text_char_format 으로 받는다. currentCharFormat() 을 그대로 쓰면
        # 커서가 이미지 바로 뒤일 때 글자가 이미지 서식으로 들어가 사라져 버린다.
        self.textCursor().insertText(source.text(), fmt.text_char_format(self))

    def _insert_clip(self, clip: dict, role: str | None) -> None:
        names = {run["image"] for block in clip["blocks"] for run in block["runs"] if run.get("image")}
        for name in names:                          # 다른 날짜에서 복사한 스샷은 파일도 가져온다
            storage.adopt_image(self._date, name)
        cursor = self.textCursor()
        serializer.insert_clip(
            cursor, clip, self._load_image, self.content_width(), self.devicePixelRatioF(), role
        )
        self.setTextCursor(cursor)
        self.setCurrentCharFormat(fmt.text_char_format(self))
        self.ensureCursorVisible()
        if names:
            self.imagePasted.emit()

    def paste_plain(self) -> None:
        self._force_plain = True
        try:
            self.paste()
        finally:
            self._force_plain = False

    def insert_image(self, image: QImage) -> None:
        """스샷을 디스크에 저장하고 커서 위치에 인라인 삽입한다."""
        name = storage.save_image(self._date, image)
        if not name:
            return

        cursor = self.textCursor()
        cursor.beginEditBlock()
        # 구분선 줄에서는 구분선 **위에** 넣는다. 그냥 두면 insertBlock() 이 구분선
        # 서식을 물려줘서, 구분선이 위에 남고 스샷이 그 아래로 떨어진다. 구분선을
        # 미리 그어 놓고 위를 채우는 쓰기 방식이 깨진다. Enter 와 같은 규칙이다.
        # 접기 화살표 줄에서도 같다.
        if fmt.open_line_above_divider(self):
            cursor.setPosition(self.textCursor().position())
        block_type, _ = fmt.read_block_type(cursor.block())
        if cursor.block().text() or block_type != fmt.TEXT:
            cursor.insertBlock()                    # 이미지는 항상 독립 문단으로
        serializer.insert_image_paragraph(
            cursor, name, image, self.content_width(), self.devicePixelRatioF()
        )
        cursor.insertBlock()                        # 스샷 뒤에 바로 이어서 타이핑
        fmt.restyle(cursor, fmt.TEXT)
        cursor.setCharFormat(fmt.char_format())
        cursor.endEditBlock()

        self.setTextCursor(cursor)
        self.setCurrentCharFormat(fmt.char_format())
        self.ensureCursorVisible()
        self.imagePasted.emit()

    # --- 이미지 폭 재조정 ---------------------------------------------

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._apply_side_margins()
        self._refit_timer.start()

    def _apply_side_margins(self) -> None:
        """본문 폭은 유지하되 남는 공간을 전부 오른쪽에 둔다.

        전체 화면에서 가운데로 몰리면 위쪽 날짜·제목·툴바와 왼쪽 끝이 어긋나 보인다.
        왼쪽을 비우지 않아야 본문이 헤더와 같은 선에서 시작한다.
        """
        scrollbar = self.verticalScrollBar().sizeHint().width()
        right = max(0, self.width() - scrollbar - theme.CONTENT_WIDTH)
        if right != self._right_margin:
            self._right_margin = right
            self.setViewportMargins(0, 0, right, 0)

    def _refit_images(self) -> None:
        """표시 크기만 본문 폭에 맞춰 갱신한다. 디스크 원본과 저장 내용은 그대로."""
        max_width = self.content_width()
        doc = self.document()
        updates = []

        block = doc.begin()
        while block.isValid():
            it = block.begin()
            while not it.atEnd():
                fragment = it.fragment()
                it += 1
                char_fmt = fragment.charFormat()
                if not char_fmt.isImageFormat():
                    continue
                image_fmt = char_fmt.toImageFormat()
                name = image_fmt.name()
                if not name or name.startswith("builtin:"):
                    continue
                target = serializer.image_format(
                    name, self._load_image(name), max_width, self.devicePixelRatioF()
                )
                if abs(target.width() - image_fmt.width()) > 0.5:
                    updates.append((fragment.position(), target))
            block = block.next()

        if not updates:
            return

        self._suspend_autosave = True
        try:
            cursor = QTextCursor(doc)
            cursor.beginEditBlock()
            for position, image_fmt in updates:
                cursor.setPosition(position)
                cursor.setPosition(position + 1, QTextCursor.MoveMode.KeepAnchor)
                cursor.setCharFormat(image_fmt)
            cursor.endEditBlock()
        finally:
            self._suspend_autosave = False

    # --- 체크박스 -----------------------------------------------------

    def _marker_rect_hit(self, pos) -> bool:
        """클릭이 체크박스 마커 영역(문단 텍스트 왼쪽 들여쓰기)에 들어왔는가."""
        cursor = self.cursorForPosition(pos)
        block_type, _ = fmt.read_block_type(cursor.block())
        if block_type != fmt.TODO:
            return False
        start = QTextCursor(cursor.block())
        text_left = self.cursorRect(start).left()
        return text_left - MARKER_HIT_WIDTH <= pos.x() < text_left

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            head = self._fold_head_at(event.position())
            if head is not None:
                folding.toggle_open(self, head)
                event.accept()
                return
        if event.button() == Qt.MouseButton.LeftButton and self._marker_rect_hit(event.position().toPoint()):
            fmt.toggle_checked(self.cursorForPosition(event.position().toPoint()).block())
            self._refresh_check_styles()
            event.accept()
            return
        # 스샷 위에 놓인 커서는 높이가 스샷만 하다. Qt 는 커서가 다 보이게 스크롤하므로
        # 일부만 보이는 스샷을 누르면 그 끝까지 화면이 튄다. 누른 곳은 이미 보이는
        # 자리라 따라갈 필요가 없으니 화면을 제자리에 둔다.
        scrollbar = self.verticalScrollBar()
        value = scrollbar.value()
        super().mousePressEvent(event)
        scrollbar.setValue(value)

    # --- 구역 접기 ---------------------------------------------------

    def toggle_fold_region(self) -> None:
        """선택한 줄을 접기 구역으로 묶거나, 구역 안이면 해제한다."""
        message = folding.toggle_region(self)
        if message:
            self.notice.emit(message)

    def _on_contents_changed(self) -> None:
        folding.sync_visibility(self.document())    # 되돌리기는 숨김 상태를 모른다
        self._refresh_check_styles()
        self._fold_timer.start()

    def _repair_folds(self) -> None:
        # 되돌리는 중에 정리하면 되돌린 것이 도로 생겨 Ctrl+Z 가 거기서 막힌다.
        if not self.document().isRedoAvailable():
            folding.repair(self.document())
        self._leave_hidden_block()

    def _leave_hidden_block(self) -> None:
        """커서가 접힌 내용 안으로 들어가면 가던 방향의 보이는 줄로 내보낸다."""
        cursor = self.textCursor()
        block = cursor.block()
        if block.isVisible():
            self._last_visible_pos = cursor.position()
            return
        forward = cursor.position() > self._last_visible_pos
        target = block
        while forward and target.isValid() and not target.isVisible():
            target = target.next()
        if forward and target.isValid():
            position = target.position()
        else:
            head = folding.head_of(block)
            if head is None:
                return
            position = head.position()
        mode = (QTextCursor.MoveMode.KeepAnchor if cursor.hasSelection()
                else QTextCursor.MoveMode.MoveAnchor)
        cursor.setPosition(position, mode)
        self.setTextCursor(cursor)

    def _block_rect(self, block) -> QRectF:
        """문단이 화면에서 차지하는 자리 (여백 제외, viewport 좌표)."""
        rect = self.document().documentLayout().blockBoundingRect(block)
        return rect.translated(
            -self.horizontalScrollBar().value(), -self.verticalScrollBar().value()
        )

    def _fold_row_rect(self, head) -> QRectF:
        left = float(self.document().documentMargin())
        top = self._block_rect(head).top()
        return QRectF(left - 4, top, self.content_width() + 4, fmt.FOLD_ROW_HEIGHT)

    def _fold_head_at(self, pos):
        for head in folding.heads(self.document()):
            if self._fold_row_rect(head).contains(QPointF(pos)):
                return head
        return None

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        super().mouseMoveEvent(event)
        dragging = event.buttons() != Qt.MouseButton.NoButton
        self._set_hover_fold(None if dragging else self._fold_head_at(event.position()))

    def viewportEvent(self, event) -> bool:  # noqa: N802
        if event.type() == QEvent.Type.Leave:
            self._set_hover_fold(None)
        return super().viewportEvent(event)

    def _set_hover_fold(self, head) -> None:
        number = -1 if head is None else head.blockNumber()
        if number == self._hover_fold:
            return
        self._hover_fold = number
        self.viewport().setCursor(
            Qt.CursorShape.IBeamCursor if head is None else Qt.CursorShape.PointingHandCursor
        )
        self.viewport().update()

    def _paint_folds(self) -> None:
        """화살표 줄과, 펼친 내용 왼쪽의 세로선."""
        heads = folding.heads(self.document())
        if not heads:
            return
        painter = QPainter(self.viewport())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = QFont(theme.body_font())
        font.setPointSizeF(theme.BODY_PT - 1.5)
        painter.setFont(font)

        for head in heads:
            row = self._fold_row_rect(head)
            is_open = fmt.read_fold(head) == fmt.FOLD_OPEN
            if head.blockNumber() == self._hover_fold:
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(theme.PALETTE["accent_soft"]))
                painter.drawRoundedRect(row, 5, 5)

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme.PALETTE["accent"]))
            x, y = row.left() + 10, row.center().y()
            if is_open:
                points = [QPointF(x - 4.5, y - 2.5), QPointF(x + 4.5, y - 2.5), QPointF(x, y + 3.5)]
            else:
                points = [QPointF(x - 2.5, y - 4.5), QPointF(x - 2.5, y + 4.5), QPointF(x + 3.5, y)]
            painter.drawPolygon(QPolygonF(points))

            painter.setPen(QColor(theme.PALETTE["fold_text"]))
            painter.drawText(
                row.adjusted(22, 0, 0, 0),
                int(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft),
                "접기" if is_open else folding.summary(head),
            )

            contents = folding.contents_of(head) if is_open else []
            if contents:
                pen = QPen(QColor(theme.PALETTE["fold_line"]))
                pen.setWidthF(2.0)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                painter.setPen(pen)
                line_x = float(self.document().documentMargin()) - 14
                painter.drawLine(
                    QPointF(line_x, row.top() + 4),
                    QPointF(line_x, self._block_rect(contents[-1]).bottom()),
                )
        painter.end()

    # --- 그리기 ------------------------------------------------------

    def _refresh_check_styles(self) -> None:
        """완료된 항목을 흐린 취소선으로 보이게 한다.

        문서를 수정하지 않는 뷰 전용 표시라서 저장 내용에는 영향이 없다.
        """
        selections = []
        doc = self.document()
        block = doc.begin()
        while block.isValid():
            block_type, checked = fmt.read_block_type(block)
            if block_type == fmt.TODO and checked and block.length() > 1:
                selection = QTextEdit.ExtraSelection()
                cursor = QTextCursor(doc)
                cursor.setPosition(block.position())
                cursor.setPosition(
                    block.position() + block.length() - 1, QTextCursor.MoveMode.KeepAnchor
                )
                selection.cursor = cursor
                selection.format.setForeground(QColor(theme.PALETTE["ink_faint"]))
                selection.format.setFontStrikeOut(True)
                selections.append(selection)
            block = block.next()
        self.setExtraSelections(selections)

    def paintEvent(self, event) -> None:  # noqa: N802
        super().paintEvent(event)
        self._paint_dividers()
        self._paint_folds()

    def _paint_dividers(self) -> None:
        """구분선 블록의 가로선을 본문 폭에 맞춰 그린다."""
        doc = self.document()
        content_w = self.content_width()
        left = float(doc.documentMargin())
        right = left + content_w
        viewport_h = self.viewport().height()

        painter = QPainter(self.viewport())
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        block = doc.begin()
        while block.isValid():
            block_type, _ = fmt.read_block_type(block)
            if block_type == fmt.DIVIDER and not block.text() and block.isVisible():
                center_y = float(self.cursorRect(QTextCursor(block)).center().y())
                if -20 <= center_y <= viewport_h + 20:
                    style = fmt.read_divider_style(block)
                    self._draw_divider_line(painter, left, right, center_y, style)
            block = block.next()

        painter.end()

    def _draw_divider_line(
        self, painter: QPainter, left: float, right: float, y: float, style: str
    ) -> None:
        if style == "solid":
            pen = QPen(QColor(theme.PALETTE["border"]))
            pen.setWidthF(1.2)
            pen.setStyle(Qt.PenStyle.SolidLine)
            painter.setPen(pen)
            painter.drawLine(QPointF(left, y), QPointF(right, y))
        elif style == "bold":
            pen = QPen(QColor(theme.PALETTE["ink_soft"]))
            pen.setWidthF(2.0)
            pen.setStyle(Qt.PenStyle.SolidLine)
            painter.setPen(pen)
            painter.drawLine(QPointF(left, y), QPointF(right, y))
        elif style == "double":
            pen = QPen(QColor(theme.PALETTE["border"]))
            pen.setWidthF(1.0)
            pen.setStyle(Qt.PenStyle.SolidLine)
            painter.setPen(pen)
            painter.drawLine(QPointF(left, y - 1.5), QPointF(right, y - 1.5))
            painter.drawLine(QPointF(left, y + 1.5), QPointF(right, y + 1.5))
        else:  # "dashed"
            pen = QPen(QColor(theme.PALETTE["ink_faint"]))
            pen.setWidthF(1.2)
            pen.setStyle(Qt.PenStyle.CustomDashLine)
            pen.setDashPattern([4, 3])
            painter.setPen(pen)
            painter.drawLine(QPointF(left, y), QPointF(right, y))

    # --- 키 입력 -----------------------------------------------------

    def keyPressEvent(self, event) -> None:  # noqa: N802
        modifiers = event.modifiers()
        ctrl = modifiers & Qt.KeyboardModifier.ControlModifier
        shift = modifiers & Qt.KeyboardModifier.ShiftModifier

        # Ctrl+V 를 길게 누르면 키 반복이 그대로 붙여넣기로 이어져, 같은 스샷이
        # 여러 장 들어가고 디스크에도 PNG 가 그만큼 쌓인다. 큰 스샷을 저장하는
        # 동안 화면이 잠깐 멈추면 그 사이 반복 입력이 쌓여 더 잘 터진다.
        # 글자 반복은 그대로 두고 붙여넣기만 막는다.
        if ctrl and event.key() == Qt.Key.Key_V and event.isAutoRepeat():
            return
        if ctrl and shift and event.key() == Qt.Key.Key_V:
            self.paste_plain()
            return
        if ctrl and not shift and event.key() in _CHAR_TOGGLES:
            _CHAR_TOGGLES[event.key()](self)
            return
        if ctrl and shift and event.key() == Qt.Key.Key_X:
            fmt.toggle_strike(self)
            return
        if ctrl and shift and event.key() == Qt.Key.Key_D:
            fmt.insert_divider(self)
            return
        alt = modifiers & Qt.KeyboardModifier.AltModifier
        if (ctrl and alt and event.key() == Qt.Key.Key_S) or (ctrl and shift and event.key() == Qt.Key.Key_P):
            self.markRequested.emit()       # 마지막에 고른 표시는 툴바가 안다
            return
        # Shift+Tab 은 보통 Key_Backtab 으로 오지만 플랫폼에 따라 Key_Tab+Shift 로도
        # 온다. 내어쓰기를 먼저 걸러야 들여쓰기로 잘못 잡히지 않는다.
        if not ctrl and (event.key() == Qt.Key.Key_Backtab
                         or (event.key() == Qt.Key.Key_Tab and shift)):
            fmt.step_indent(self, -1)
            return
        if event.key() == Qt.Key.Key_Tab and not ctrl:
            fmt.step_indent(self, 1)
            return
        if event.key() == Qt.Key.Key_Space and not ctrl and fmt.try_autoformat(self):
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            # Shift+Enter 는 구분선 블록에 줄바꿈 문자를 넣어 구분선을 지워버리므로
            # 같이 가로챈다. 구분선 위에 빈 줄을 만드는 동작으로 통일한다.
            if fmt.try_divider_enter(self):
                return
            if not shift:
                if fmt.try_divider_autoformat_on_enter(self):
                    return
                if fmt.try_list_exit(self):
                    return
                if fmt.try_empty_line_enter(self):
                    return

        if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            if folding.guard_delete(self, event.key(), bool(ctrl)):
                return

        if not ctrl and event.text() and event.text().isprintable():
            if fmt.open_line_above_fold(self):
                cur = self.textCursor()
                cur.joinPreviousEditBlock()         # 줄 열기와 글자를 한 번에 되돌린다
                cur.insertText(event.text(), self.currentCharFormat())
                cur.endEditBlock()
                self.setTextCursor(cur)
                return

        # 구분선 블록에서 글자를 입력하면 일반 본문 문단으로 전환
        cur = self.textCursor()
        cur_block = cur.block()
        if (
            fmt.read_block_type(cur_block)[0] == fmt.DIVIDER
            and not cur_block.text()
            and not (ctrl or (modifiers & Qt.KeyboardModifier.AltModifier))
            and event.text()
            and event.text().isprintable()
        ):
            fmt.restyle(cur, fmt.TEXT)
            cur.setCharFormat(fmt.char_format())
            self.setTextCursor(cur)

        super().keyPressEvent(event)

    def inputMethodEvent(self, event) -> None:  # noqa: N802
        """한글은 keyPressEvent 를 거치지 않고 여기로 들어온다."""
        if event.preeditString() or event.commitString():
            fmt.open_line_above_fold(self)
        super().inputMethodEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        head = self._fold_head_at(event.position())
        if head is not None:           # 빠르게 두 번 누르면 두 번 접었다 편 것
            folding.toggle_open(self, head)
            event.accept()
            return
        cursor = self.cursorForPosition(event.position().toPoint())
        name = self._image_name_at(cursor)
        if name:
            path = storage.image_path(self._date, name)
            if path.is_file():
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
                event.accept()
                return
        super().mouseDoubleClickEvent(event)

    def _image_name_at(self, cursor: QTextCursor) -> str | None:
        for probe in (cursor.position(), cursor.position() + 1):
            check = QTextCursor(self.document())
            check.setPosition(max(0, probe))
            char_fmt = check.charFormat()
            if char_fmt.isImageFormat():
                name = char_fmt.toImageFormat().name()
                if name and not name.startswith("builtin:"):
                    return name
        return None
