"""README 에 넣을 화면 이미지를 만든다.

오프스크린에는 폰트가 없어 글자가 네모로 깨지므로, 아래에서 실제 플랫폼을 직접 지정한다.
환경변수를 미리 넣을 필요는 없다.

    .venv\\Scripts\\python.exe -m tools.make_screenshots

결과: docs\\screenshot-*.png
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ["QT_QPA_PLATFORM"] = "windows"

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtCore import QPoint, Qt  # noqa: E402
from PySide6.QtGui import QFont, QImage, QPainter, QColor  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from tests import preview_shot as sample  # noqa: E402  샘플 노트 재사용
from notememo import theme  # noqa: E402
from notememo.main_window import MainWindow  # noqa: E402

OUT = ROOT / "docs"


def framed(image: QImage, radius: int = 10) -> QImage:
    """가장자리를 둥글게 다듬어 문서에 얹었을 때 깔끔하게 보이게 한다."""
    rounded = QImage(image.size(), QImage.Format.Format_ARGB32)
    rounded.fill(Qt.GlobalColor.transparent)
    painter = QPainter(rounded)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(theme.PALETTE["paper"]))
    painter.drawRoundedRect(rounded.rect(), radius, radius)
    painter.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceIn)
    painter.drawImage(0, 0, image)
    painter.end()
    return rounded


def seed_attachments() -> None:
    """첨부파일 칩이 화면에 보이도록 더미 파일 몇 개를 붙인다."""
    import tempfile

    from notememo import storage

    scratch = Path(tempfile.mkdtemp(prefix="notememo-shot-att-"))
    dummies = [
        ("배포 장애 타임라인.pdf", b"%PDF-1.4\n" + b"0" * 40000),
        ("서버로그_1104.txt", "504 Gateway Timeout x 41\n".encode() * 300),
        ("캐시 설정.yaml", b"cache:\n  invalidate: false\n" * 40),
    ]
    attachments = []
    for name, blob in dummies:
        path = scratch / name
        path.write_bytes(blob)
        meta = storage.save_attachment(sample.TODAY, path)
        if meta:
            attachments.append(meta)

    note = storage.load_note(sample.TODAY)
    storage.save_note(
        sample.TODAY, storage.Note(note.title, note.blocks, attachments)
    )


def fold_shots(app, window) -> list[Path]:
    """접기 구역의 접은 모습과 펼친 모습. 같은 자리를 같은 크기로 잘라 나란히 비교한다."""
    import datetime as _dt

    from notememo import config, storage

    saved = []
    for days, state in ((10, "closed"), (11, "open")):
        date = sample.TODAY - _dt.timedelta(days=days)
        directory = config.image_dir(date)
        directory.mkdir(parents=True, exist_ok=True)
        sample.fake_screenshot().scaledToWidth(
            430, Qt.TransformationMode.SmoothTransformation
        ).save(str(directory / "shot.png"), "PNG")
        storage.save_note(date, storage.Note("접기", [
            {"type": "text", "runs": [{"text": "배포 장애 기록", "b": True, "sz": 22}]},
            {"type": "text", "fold": state, "runs": []},
            {"type": "text", "fold": "in", "runs": [{"text": "캐시 무효화 단계가 빠져 있었다"}]},
            {"type": "todo", "fold": "in", "checked": False, "runs": [{"text": "알림 임계값 조정"}]},
            {"type": "text", "fold": "in", "runs": [{"image": "shot.png"}]},
            {"type": "text", "runs": [{"text": "오후 회의 메모"}]},
        ]))
        window.go_to(date)
        app.processEvents()
        window.editor._refit_images()
        app.processEvents()
        path = OUT / f"screenshot-fold-{state}.png"
        ratio = window.devicePixelRatioF()
        shot = window.editor.viewport().grab().toImage()
        shot.copy(0, int(20 * ratio), int(520 * ratio), int(400 * ratio)).save(str(path), "PNG")
        saved.append(path)
    return saved


def marks_shot(app, window) -> Path:
    """별표·표시 목록을 연 모습과, 제목과 줄 앞에 넣은 모습을 한 장에 담는다."""
    import datetime as _dt

    from notememo import marks, storage

    date = sample.TODAY - _dt.timedelta(days=12)
    lines = [
        ("clover", "함수와 매개변수", 18),
        ("sketch", "return 이 없으면 None 이 돌아온다", None),
        ("blue", "매개변수에 기본값을 줄 수 있다", None),
        ("bulb", "print 와 return 은 다르다", None),
        ("bookmark", "재귀 함수는 내일 다시 보기", None),
    ]
    blocks = []
    for kind, text, size in lines:
        big = {"sz": size} if size else {}
        bold = {"b": True} if size else {}
        blocks.append({"type": "text", "runs": [
            {"star": kind, **big}, {"text": f" {text}", **big, **bold}]})
    storage.save_note(date, storage.Note("함수 정리", blocks))
    window.go_to(date)
    button = window.toolbar.star
    button.setIcon(marks.icon("clover", button.iconSize().width()))
    app.processEvents()

    # 메뉴를 실제로 띄우면 화면에 뜨는 창이라 함께 찍히지 않는다. 따로 그려 얹는다.
    menu = button.menu()
    menu.ensurePolished()
    menu.resize(menu.sizeHint())
    menu.setActiveAction(next(a for a in menu.actions() if a.text() == marks.MARKS["clover"][0]))
    popup = menu.grab()
    shot = window.grab()
    painter = QPainter(shot)
    painter.drawPixmap(button.mapTo(window, QPoint(0, button.height() + 2)), popup)
    painter.end()

    toolbar = window.toolbar
    corner = toolbar.mapTo(window, QPoint(0, 0))
    ratio = shot.devicePixelRatio()
    path = OUT / "screenshot-marks.png"
    framed(shot.toImage().copy(
        int((corner.x() + 2) * ratio), int(corner.y() * ratio), int(664 * ratio), int(352 * ratio)
    )).save(str(path), "PNG")
    return path


def main() -> int:
    app = QApplication(sys.argv)
    font = QFont()
    font.setFamilies(theme.SANS_STACK)
    font.setPointSize(theme.BODY_PT - 1)
    app.setFont(font)
    app.setStyleSheet(theme.stylesheet())

    sample.seed()
    seed_attachments()
    window = MainWindow()
    window.resize(1180, 900)
    window.show()
    app.processEvents()
    window.go_to(sample.TODAY)
    app.processEvents()
    window.editor._refit_images()
    app.processEvents()

    OUT.mkdir(parents=True, exist_ok=True)
    shot = window.grab().toImage()

    saved = []
    # 전체 화면
    path = OUT / "screenshot-main.png"
    framed(shot).save(str(path), "PNG")
    saved.append(path)

    # 서식 툴바만 크게 (버튼이 작아 전체 샷에서는 잘 안 보인다)
    toolbar = window.toolbar
    top_left = toolbar.mapTo(window, toolbar.rect().topLeft())
    strip = shot.copy(top_left.x(), top_left.y(), toolbar.width(), toolbar.height())
    path = OUT / "screenshot-toolbar.png"
    strip.scaled(
        strip.width() * 2, strip.height() * 2,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    ).save(str(path), "PNG")
    saved.append(path)

    # 저장 버튼의 미저장 상태
    window.toolbar.set_dirty(True)
    app.processEvents()
    dirty = window.grab().toImage()
    button = window.toolbar.save
    corner = button.mapTo(window, button.rect().topLeft())
    strip = dirty.copy(corner.x() - 8, corner.y() - 6, button.width() + 16, button.height() + 12)
    path = OUT / "screenshot-save.png"
    strip.scaled(
        strip.width() * 3, strip.height() * 3,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    ).save(str(path), "PNG")
    saved.append(path)

    saved.extend(fold_shots(app, window))
    saved.append(marks_shot(app, window))

    window.close()
    for path in saved:
        print(f"{path.relative_to(ROOT)}  ({path.stat().st_size / 1024:.0f}KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
