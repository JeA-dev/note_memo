"""색상 팔레트, 폰트 스택, QSS 스타일시트."""

from __future__ import annotations

# 종이 질감의 웜톤 팔레트. 값은 여기 한 곳에서만 정의한다.
PALETTE = {
    "paper": "#FBF8F3",
    "sidebar": "#F2EDE4",
    "border": "#E5DCCE",
    "ink": "#33302B",
    "ink_soft": "#8A8073",
    "ink_faint": "#B3AA9C",
    "accent": "#8C6A4A",
    "accent_soft": "#EFE3D0",
    "fold_line": "#D9CBB6",     # 펼친 구역의 세로선
    "fold_text": "#746A5E",     # 화살표 줄의 글자
    "hover": "#E9E1D4",
}

# 형광펜 3색 (라벨, hex)
HIGHLIGHTS = [
    ("노랑", "#FBEFA8"),
    ("민트", "#C9E7D8"),
    ("핑크", "#F6D0D8"),
]
HIGHLIGHT_COLORS = [c for _, c in HIGHLIGHTS]

# 폰트 스택. 윈도우 기본 탑재 폰트로 폴백하므로 별도 설치가 필요 없다.
SANS_STACK = ["Pretendard", "Malgun Gothic", "맑은 고딕", "Segoe UI"]
SERIF_STACK = ["Nanum Myeongjo", "Batang", "바탕", "Georgia"]

SANS_CSS = ", ".join(f'"{f}"' for f in SANS_STACK) + ", sans-serif"
SERIF_CSS = ", ".join(f'"{f}"' for f in SERIF_STACK) + ", serif"

# 본문에서 고를 수 있는 글꼴. 크기와 마찬가지로 목록을 닫아 두어 문서가 정규화된다.
# 모두 윈도우 10/11 기본 탑재라 다른 컴퓨터에서도 그대로 보인다 (폰트는 번들하지 않는다).
# 키("gothic" 등)를 저장하므로, 나중에 글꼴 스택을 바꿔도 옛 노트가 깨지지 않는다.
DEFAULT_FONT = "gothic"
FONTS = [
    ("gothic",   "고딕",   SANS_STACK),
    ("myeongjo", "명조",   ["Batang", "바탕", "Georgia", "serif"]),
    ("dotum",    "돋움",   ["Dotum", "돋움", "Segoe UI"]),
    # 고정폭. 글자 폭이 일정해 코드·경로를 적기 좋고, 역슬러시가 ₩ 가 아니라 \ 로 보인다.
    # 한글 글리프는 없어서 한글만 대체 글꼴로 그려진다.
    ("code",     "코드",   ["Consolas", "Courier New", "Malgun Gothic", "monospace"]),
]
FONT_KEYS = [key for key, _, _ in FONTS]
FONT_LABELS = {key: label for key, label, _ in FONTS}
_FONT_STACKS = {key: stack for key, _, stack in FONTS}


def font_stack(key: str | None) -> list[str]:
    """글꼴 키에 해당하는 글꼴 스택. 모르는 키는 기본 글꼴로 본다."""
    return _FONT_STACKS.get(key or DEFAULT_FONT, SANS_STACK)


def font_key_for(families: list[str]) -> str:
    """글꼴 스택에서 키를 되찾는다. 목록에 없으면 기본 글꼴."""
    if families:
        head = families[0]
        for key, _, stack in FONTS:
            if stack and stack[0] == head:
                return key
    return DEFAULT_FONT

BODY_PT = 11           # 본문 기본 포인트 크기
# 글자 크기 서식으로 고를 수 있는 값. 임의 크기를 허용하지 않아 문서가 정규화된다.
SIZES = [8, 9, 10, 11, 12, 14, 16, 18, 22, 28]
LINE_HEIGHT_PCT = 170  # 비율 줄간격 (%)
DOC_MARGIN = 44        # QTextDocument 여백
# 본문이 너무 길게 늘어지지 않도록 하는 책 같은 단 폭. 툴바도 이 폭에 맞춰 끝난다.
CONTENT_WIDTH = 780


def body_font():
    """본문 기본 글꼴. 에디터 문서의 기본 폰트로 쓴다.

    앱 전역 폰트는 사이드바·툴바 치수에 맞춰 이보다 한 단계 작다. 그걸 문서가
    물려받으면 크기를 명시하지 않은 글자가 본문 크기보다 작게 그려진다.
    """
    from PySide6.QtGui import QFont

    font = QFont()
    font.setFamilies(SANS_STACK)
    font.setPointSize(BODY_PT)
    return font


def clamp_size(point: int | float | None) -> int:
    """지원하는 크기로 맞춘다. None 이나 범위 밖이면 가장 가까운 값."""
    if not point or point <= 0:
        return BODY_PT
    return min(SIZES, key=lambda s: abs(s - point))


def stylesheet() -> str:
    p = PALETTE
    return f"""
* {{ font-family: {SANS_CSS}; }}

QWidget#Root, QMainWindow {{ background: {p['paper']}; }}

/* ── 사이드바 ───────────────────────────────── */
QWidget#Sidebar {{
    background: {p['sidebar']};
    border-right: 1px solid {p['border']};
}}
QLineEdit#Search {{
    background: {p['paper']};
    border: 1px solid {p['border']};
    border-radius: 8px;
    padding: 7px 10px;
    color: {p['ink']};
    font-size: 12px;
}}
QLineEdit#Search:focus {{ border: 1px solid {p['accent']}; }}

QLabel#SectionLabel {{
    color: {p['ink_soft']};
    font-size: 11px;
    font-weight: 600;
    padding: 2px 4px;
}}

QListWidget#NoteList {{
    background: transparent;
    border: none;
    outline: none;
}}
QListWidget#NoteList::item {{
    color: {p['ink']};
    padding: 7px 9px;
    border-radius: 7px;
    margin: 1px 2px;
}}
QListWidget#NoteList::item:hover {{ background: {p['hover']}; }}
QListWidget#NoteList::item:selected {{
    background: {p['accent_soft']};
    color: {p['ink']};
}}

/* ── 캘린더 ─────────────────────────────────── */
QCalendarWidget {{ background: transparent; }}
QCalendarWidget QWidget#qt_calendar_navigationbar {{
    background: transparent;
    border-bottom: 1px solid {p['border']};
}}
QCalendarWidget QToolButton {{
    background: transparent;
    color: {p['ink']};
    font-size: 12px;
    font-weight: 600;
    border: none;
    padding: 4px 8px;
    border-radius: 6px;
}}
QCalendarWidget QToolButton:hover {{ background: {p['hover']}; }}
QCalendarWidget QToolButton::menu-indicator {{ image: none; }}
QCalendarWidget QSpinBox {{
    background: {p['paper']};
    color: {p['ink']};
    border: 1px solid {p['border']};
}}
/* 뷰의 배경은 transparent 로 두면 검게 칠해지므로 색을 명시한다. */
QCalendarWidget QAbstractItemView {{
    background: {p['sidebar']};
    alternate-background-color: {p['sidebar']};
    outline: none;
    color: {p['ink']};
    selection-background-color: {p['accent']};
    selection-color: #FFFFFF;
    font-size: 12px;
}}
QCalendarWidget QAbstractItemView:!focus {{
    selection-background-color: {p['accent']};
    selection-color: #FFFFFF;
}}
QCalendarWidget QAbstractItemView:disabled {{ color: {p['ink_faint']}; }}
QCalendarWidget QWidget {{ alternate-background-color: {p['sidebar']}; }}

/* ── 날짜 / 제목 섹션 ───────────────────────── */
QWidget#NoteHeader {{
    background: transparent;
    border-bottom: 1px solid {p['border']};
}}
QLabel#DateLabel {{
    font-size: 13px;
    color: {p['ink_soft']};
    padding: 0 2px;
}}
QLineEdit#TitleInput {{
    font-family: {SERIF_CSS};
    font-size: 24px;
    color: {p['ink']};
    background: transparent;
    border: none;
    padding: 0 0 2px 0;
    selection-background-color: {p['accent_soft']};
    selection-color: {p['ink']};
}}
QLineEdit#TitleInput[empty="true"] {{ color: {p['ink_faint']}; }}
QToolButton#DeleteNoteButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    color: {p['ink_soft']};
    padding: 4px 8px;
    font-size: 12px;
}}
QToolButton#DeleteNoteButton:hover {{
    background: #FEE2E2;
    border: 1px solid #FECACA;
    color: #DC2626;
}}
QToolButton#DeleteNoteButton:pressed {{
    background: #FCA5A5;
    color: #B91C1C;
}}
QToolButton#DeleteNoteButton:disabled {{
    color: {p['ink_faint']};
    background: transparent;
    border: 1px solid transparent;
}}
QWidget#Toolbar {{
    background: transparent;
    border-bottom: 1px solid {p['border']};
}}
/* 서식 버튼은 크기를 통일해서 한 줄이 고르게 보이도록 한다. */
QToolButton#FmtButton {{
    background: transparent;
    border: none;
    border-radius: 6px;
    color: {p['ink_soft']};
    /* 여백을 키우면 버튼 수만큼 불어난다. 아랫줄은 이름까지 있어 자리가 빠듯하니
       기본 창 크기(1100px)에서 이름이 다 보이는지 test_font 로 확인할 것. */
    padding: 0 4px;
    font-size: 12px;
    min-width: 16px;
    min-height: 26px;
}}
QToolButton#FmtButton:hover {{ background: {p['hover']}; color: {p['ink']}; }}
QToolButton#FmtButton:checked {{ background: {p['accent_soft']}; color: {p['accent']}; }}
QToolButton#FmtButton:pressed {{ background: {p['accent_soft']}; }}
QToolButton#FmtButton::menu-indicator {{ image: none; }}
QFrame#Sep {{ background: {p['border']}; max-width: 1px; }}

/* 첨부 버튼 */
QToolButton#AttachButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 7px;
    color: {p['ink_soft']};
    padding: 4px 8px;
    font-size: 12px;
}}
QToolButton#AttachButton:hover {{ background: {p['hover']}; color: {p['ink']}; }}
QToolButton#AttachButton:pressed {{ background: {p['accent_soft']}; }}

/* 저장 버튼. 저장할 게 있으면 진해져서 버튼만 봐도 미저장 상태를 알 수 있다. */
QToolButton#SaveButton {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 7px;
    color: {p['ink_faint']};
    padding: 4px 10px;
    font-size: 12px;
}}
QToolButton#SaveButton:hover {{ background: {p['hover']}; color: {p['ink']}; }}
QToolButton#SaveButton[dirty="true"] {{
    background: {p['accent_soft']};
    border: 1px solid {p['border']};
    color: {p['accent']};
    font-weight: 600;
}}
QToolButton#SaveButton[dirty="true"]:hover {{ background: {p['hover']}; }}

/* ── 첨부파일 바 ────────────────────────────── */
QWidget#AttachmentBar {{
    background: transparent;
    border-bottom: 1px solid {p['border']};
}}
QFrame#AttachmentChip {{
    background: {p['sidebar']};
    border: 1px solid {p['border']};
    border-radius: 6px;
}}
QFrame#AttachmentChip:hover {{
    background: {p['hover']};
    border-color: {p['ink_soft']};
}}
QLabel#AttachmentName {{
    color: {p['ink']};
    font-size: 11px;
    font-weight: 500;
}}
QLabel#AttachmentSize {{
    color: {p['ink_soft']};
    font-size: 10px;
}}
QToolButton#AttachmentDelete {{
    background: transparent;
    border: none;
    border-radius: 3px;
    color: {p['ink_faint']};
    font-size: 11px;
    font-weight: bold;
    padding: 0 2px;
    min-width: 14px;
    min-height: 14px;
}}
QToolButton#AttachmentDelete:hover {{
    background: {p['hover']};
    color: #C0392B;
}}
QToolButton#AttachmentInsert {{
    background: transparent;
    border: 1px solid {p['border']};
    border-radius: 3px;
    color: {p['ink_soft']};
    font-size: 9px;
    font-weight: 600;
    padding: 0 3px;
    min-height: 14px;
}}
QToolButton#AttachmentInsert:hover {{
    background: {p['accent_soft']};
    color: {p['accent']};
    border-color: {p['accent']};
}}
QToolButton#AttachmentSummaryTab {{
    background: {p['accent_soft']};
    border: 1px solid {p['border']};
    border-radius: 6px;
    color: {p['accent']};
    font-size: 11px;
    font-weight: 600;
    padding: 3px 8px;
}}
QToolButton#AttachmentSummaryTab:hover {{
    background: {p['hover']};
    border-color: {p['accent']};
    color: {p['ink']};
}}
QFrame#AttachmentPopup {{
    background: {p['paper']};
    border: 1px solid {p['border']};
    border-radius: 8px;
}}
QLabel#AttachmentPopupHeader {{
    color: {p['ink_soft']};
    font-size: 11px;
    font-weight: 600;
    padding: 2px 4px;
}}
QFrame#AttachmentPopupRow {{
    background: {p['sidebar']};
    border: 1px solid {p['border']};
    border-radius: 6px;
}}
QFrame#AttachmentPopupRow:hover {{
    background: {p['hover']};
    border-color: {p['ink_soft']};
}}
QToolButton#AttachmentPopupAction {{
    background: transparent;
    border: 1px solid {p['border']};
    border-radius: 4px;
    color: {p['ink_soft']};
    font-size: 10px;
    padding: 1px 6px;
}}
QToolButton#AttachmentPopupAction:hover {{
    background: {p['accent_soft']};
    color: {p['accent']};
    border-color: {p['accent']};
}}

/* ── 에디터 ─────────────────────────────────── */
QTextEdit#Editor {{
    background: {p['paper']};
    border: none;
    color: {p['ink']};
    selection-background-color: {p['accent_soft']};
    selection-color: {p['ink']};
}}

/* ── 상태 바 ────────────────────────────────── */
QLabel#StatusLabel {{ color: {p['ink_faint']}; font-size: 11px; }}
QPushButton#TodayButton {{
    background: transparent;
    border: 1px solid {p['border']};
    border-radius: 12px;
    color: {p['ink_soft']};
    padding: 4px 14px;
    font-size: 11px;
}}
QPushButton#TodayButton:hover {{ background: {p['hover']}; color: {p['ink']}; }}

/* ── 스크롤바 ───────────────────────────────── */
QScrollBar:vertical {{
    background: transparent; width: 10px; margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {p['border']}; border-radius: 5px; min-height: 30px;
}}
QScrollBar::handle:vertical:hover {{ background: {p['ink_faint']}; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: none; }}
QScrollBar:horizontal {{ height: 0px; }}

QSplitter::handle {{ background: {p['border']}; width: 1px; }}

QMenu {{
    background: {p['paper']};
    border: 1px solid {p['border']};
    border-radius: 8px;
    padding: 4px;
}}
QMenu::item {{ padding: 6px 16px; border-radius: 5px; color: {p['ink']}; }}
QMenu::separator {{ height: 1px; background: {p['border']}; margin: 4px 8px; }}
QMenu::item:selected {{ background: {p['accent_soft']}; }}
"""
