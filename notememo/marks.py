"""글자처럼 줄 안에 넣는 표시(별표·클로버·전구·책갈피) 그림.

본문과 툴바 아이콘이 같은 그림을 쓴다. 여기 적힌 이름이 노트에 그대로 저장되므로
(`{"star": "clover"}`) 한 번 정한 이름은 바꾸지 말 것. 표시를 더하려면 그리는 함수를
만들어 `MARKS` 에 한 줄 넣으면 된다.
"""

from __future__ import annotations

import math
from functools import lru_cache

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import (
    QColor,
    QIcon,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QPolygonF,
    QTransform,
)

BOX = 48                    # 그림은 모두 48x48 칸에 그린다
RED = "#E61B1B"
DEFAULT = "sketch"


def _pen(color: str, width: float) -> QPen:
    return QPen(QColor(color), width, Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)


def _point(radius: float, turn: float) -> QPointF:
    """가운데에서 radius 만큼 떨어진 점. turn 은 맨 위에서 시작해 한 바퀴가 1."""
    angle = -math.pi / 2 + turn * 2 * math.pi
    return QPointF(BOX / 2 + radius * math.cos(angle), BOX / 2 + radius * math.sin(angle))


def _star(outer: float, inner: float) -> QPolygonF:
    return QPolygonF([_point(outer if i % 2 == 0 else inner, i / 10) for i in range(10)])


def _red_sketch(painter: QPainter) -> None:
    """손글씨로 쓱쓱 그은 별."""
    painter.setPen(_pen(RED, 3.84))
    painter.drawPolyline([_point(21.12, i * 2 / 5) for i in range(6)])


def _red_filled(painter: QPainter) -> None:
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(RED))
    painter.drawPolygon(_star(21.12, 9.12))


def _blue_star(painter: QPainter) -> None:
    painter.setPen(_pen("#2490D6", 3))
    painter.setBrush(QColor("#6CCBFF"))
    painter.drawPolygon(_star(20, 9.2))


def _clover(painter: QPainter) -> None:
    stem = QPainterPath(QPointF(24, 24))
    stem.quadTo(27, 38, 36, 45)
    painter.setPen(_pen("#2F7A3A", 4))
    painter.drawPath(stem)
    leaf = QPainterPath(QPointF(0, 0))
    leaf.cubicTo(-3, -5, -12, -8, -11, -16)
    leaf.cubicTo(-10, -22, -2, -22, 0, -17)
    leaf.cubicTo(2, -22, 10, -22, 11, -16)
    leaf.cubicTo(12, -8, 3, -5, 0, 0)
    painter.setPen(_pen("#2F7A3A", 1.6))
    painter.setBrush(QColor("#4FA657"))
    for angle in (45, 135, 225, 315):
        painter.drawPath(QTransform().translate(23, 22).rotate(angle).map(leaf))


def _bulb(painter: QPainter) -> None:
    glass = QPainterPath(QPointF(17, 33))
    glass.cubicTo(17, 27, 9, 25, 9, 17)
    glass.cubicTo(9, 8, 16, 3, 24, 3)
    glass.cubicTo(32, 3, 39, 8, 39, 17)
    glass.cubicTo(39, 25, 31, 27, 31, 33)
    glass.closeSubpath()
    painter.setPen(_pen("#D07A12", 3))
    painter.setBrush(QColor("#FFE27A"))
    painter.drawPath(glass)
    painter.setPen(_pen("#6B5A48", 4))
    painter.drawLine(QPointF(18, 39), QPointF(30, 39))
    painter.drawLine(QPointF(21, 45), QPointF(27, 45))


def _bookmark(painter: QPainter) -> None:
    painter.setPen(_pen("#6C4C94", 3))
    painter.setBrush(QColor("#8F6CBB"))
    painter.drawPolygon(QPolygonF([
        QPointF(12, 4), QPointF(36, 4), QPointF(36, 44), QPointF(24, 33), QPointF(12, 44),
    ]))


# 저장되는 이름 -> (메뉴에 보이는 이름, 그리는 함수). 메뉴도 이 순서로 나온다.
MARKS = {
    "sketch": ("빨간 빈 별표", _red_sketch),
    "filled": ("빨간 찬 별표", _red_filled),
    "blue": ("파란 별표", _blue_star),
    "clover": ("클로버", _clover),
    "bulb": ("전구", _bulb),
    "bookmark": ("책갈피", _bookmark),
}
STARS = ("sketch", "filled", "blue")        # 메뉴에서 구분선 위에 놓는 것


@lru_cache(maxsize=None)
def image(kind: str, px: int = BOX * 3) -> QImage:
    """투명 바탕의 정사각형 그림. 글자 크기를 키워도 깨지지 않게 크게 그려 둔다."""
    result = QImage(px, px, QImage.Format.Format_ARGB32_Premultiplied)
    result.fill(Qt.GlobalColor.transparent)
    painter = QPainter(result)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(px / BOX, px / BOX)
    MARKS[kind][1](painter)
    painter.end()
    return result


def icon(kind: str, px: int) -> QIcon:
    result = QIcon()
    for scale in (1, 2, 3):                 # 화면 배율이 높아도 또렷하게
        result.addPixmap(QPixmap.fromImage(image(kind, px * scale)))
    return result
