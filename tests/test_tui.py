from pathlib import Path
from typing import Optional

from pa.config import AppConfig
from pa.ui.session import AgentSession
from pa.ui.tui import CursesInterface


class FakeScreen:
    def __init__(self, height: int, width: int):
        self.height = height
        self.width = width
        self.cells: dict[tuple[int, int], str] = {}
        self.cursor: Optional[tuple[int, int]] = None
        self.refreshed = False

    def erase(self) -> None:
        self.cells.clear()

    def getmaxyx(self) -> tuple[int, int]:
        return self.height, self.width

    def addstr(self, y: int, x: int, text: str) -> None:
        for offset, char in enumerate(text):
            if 0 <= y < self.height and 0 <= x + offset < self.width:
                self.cells[(y, x + offset)] = char

    def move(self, y: int, x: int) -> None:
        self.cursor = (y, x)

    def refresh(self) -> None:
        self.refreshed = True

    def line(self, y: int) -> str:
        return "".join(self.cells.get((y, x), " ") for x in range(self.width)).rstrip()

    def text(self) -> str:
        return "\n".join(self.line(y) for y in range(self.height))


def test_tui_draws_small_terminal_message(tmp_path: Path) -> None:
    tui = CursesInterface(AgentSession(AppConfig(workspace=tmp_path)))
    screen = FakeScreen(10, 50)

    tui._draw(screen)

    assert "Terminal too small" in screen.text()
    assert "Minimum size" in screen.text()
    assert screen.refreshed


def test_tui_draws_panels_and_file_tree_from_top(tmp_path: Path) -> None:
    for index in range(20):
        (tmp_path / f"file_{index:02}.txt").write_text("x\n", encoding="utf-8")
    tui = CursesInterface(AgentSession(AppConfig(workspace=tmp_path)))
    screen = FakeScreen(24, 100)

    tui._draw(screen)
    output = screen.text()

    assert "Files" in output
    assert "Agent" in output
    assert "Runtime" in output
    assert tmp_path.name[:18] in output
    assert "file_00.txt" in output


def test_tui_prompt_shows_tail_of_long_input(tmp_path: Path) -> None:
    tui = CursesInterface(AgentSession(AppConfig(workspace=tmp_path)))
    tui.input_buffer = "x" * 120 + "tail"

    prompt = tui._prompt_text(24)

    assert prompt.startswith("pa> ...")
    assert prompt.endswith("tail")
    assert len(prompt) <= 24


def test_tui_command_recall_tracks_submitted_commands(tmp_path: Path) -> None:
    tui = CursesInterface(AgentSession(AppConfig(workspace=tmp_path)))
    tui.input_buffer = "status"

    tui._submit()
    tui._recall_command(-1)

    assert tui.input_buffer == "status"
