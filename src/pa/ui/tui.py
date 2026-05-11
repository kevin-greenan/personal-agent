from __future__ import annotations

import curses
import textwrap
from typing import Optional, Sequence

from pa.ui.session import AgentSession


class CursesInterface:
    def __init__(self, session: AgentSession):
        self.session = session
        self.history: list[str] = ["personal-agent session. Type `help` for commands, `/status` works too."]
        self.command_history: list[str] = []
        self.command_cursor: Optional[int] = None
        self.input_buffer = ""
        self.scroll_offset = 0

    def run(self) -> None:
        curses.wrapper(self._main)

    def _main(self, stdscr) -> None:
        try:
            curses.curs_set(1)
        except curses.error:
            pass
        stdscr.nodelay(False)
        while True:
            self._draw(stdscr)
            try:
                key = stdscr.get_wch()
            except KeyboardInterrupt:
                return
            if key in ("\n", "\r"):
                should_exit = self._submit()
                if should_exit:
                    return
            elif key in ("\b", "\x7f", curses.KEY_BACKSPACE):
                self.input_buffer = self.input_buffer[:-1]
                self.command_cursor = None
            elif key == "\x15":
                self.input_buffer = ""
                self.command_cursor = None
            elif key == "\x17":
                self.input_buffer = self.input_buffer.rstrip().rsplit(" ", 1)[0]
                self.command_cursor = None
            elif key == curses.KEY_PPAGE:
                self._scroll(10)
            elif key == curses.KEY_NPAGE:
                self._scroll(-10)
            elif key == curses.KEY_UP:
                self._recall_command(-1)
            elif key == curses.KEY_DOWN:
                self._recall_command(1)
            elif key == curses.KEY_F5:
                self._submit_command("approve latest", label="F5 approve latest")
            elif key == curses.KEY_F6:
                self._submit_command("deny latest", label="F6 deny latest")
            elif key == curses.KEY_RESIZE:
                continue
            elif isinstance(key, str) and key.isprintable():
                self.input_buffer += key

    def _submit(self) -> bool:
        command = self.input_buffer.strip()
        self.input_buffer = ""
        if not command:
            return False
        self.command_history.append(command)
        self.command_cursor = None
        self.history.append(f"> {command}")
        output, should_exit = self.session.handle(command)
        if output == "__clear__":
            self.history.clear()
            self.scroll_offset = 0
            return False
        if output:
            self.history.extend(output.splitlines())
        self.scroll_offset = 0
        return should_exit

    def _submit_command(self, command: str, label: Optional[str] = None) -> bool:
        self.history.append(f"> {label or command}")
        output, should_exit = self.session.handle(command)
        if output == "__clear__":
            self.history.clear()
            self.scroll_offset = 0
            return False
        if output:
            self.history.extend(output.splitlines())
        self.scroll_offset = 0
        return should_exit

    def _draw(self, stdscr) -> None:
        stdscr.erase()
        height, width = stdscr.getmaxyx()
        if height < 12 or width < 60:
            self._safe_addstr(stdscr, 0, 0, "Terminal too small for personal-agent UI.")
            self._safe_addstr(stdscr, 1, 0, "Minimum size: 60 columns x 12 rows.")
            stdscr.refresh()
            return

        layout = self._layout(height, width)
        left_w = layout["left_w"]
        main_x = layout["main_x"]
        main_w = layout["main_w"]
        runtime_h = layout["runtime_h"]
        top_h = layout["top_h"]

        self._panel(stdscr, 0, 0, top_h, left_w, "Files")
        title = "Agent" if self.scroll_offset == 0 else f"Agent +{self.scroll_offset}"
        self._panel(stdscr, 0, main_x, top_h, main_w, title)
        self._panel(stdscr, height - runtime_h, 0, runtime_h, width, "Runtime")

        self._write_lines(stdscr, 1, 1, left_w - 2, top_h - 2, self.session.file_tree(), tail=False)
        history_h = top_h - 4
        self._write_lines(stdscr, 1, main_x + 1, main_w - 2, history_h, self._visible_history(main_w - 2, history_h), tail=False)
        prompt = self._prompt_text(main_w - 2)
        input_y = top_h - 2
        self._safe_addstr(stdscr, input_y - 1, main_x + 1, "-" * (main_w - 2))
        self._safe_addstr(stdscr, input_y, main_x + 1, prompt[: main_w - 2].ljust(main_w - 2))
        self._safe_addstr(stdscr, input_y + 1, main_x + 1, "F5 approve  F6 deny  PgUp/PgDn scroll  Ctrl+U clear".ljust(main_w - 2)[: main_w - 2])
        self._write_runtime_bar(stdscr, height - runtime_h + 1, 1, width - 2)
        stdscr.move(input_y, min(main_x + 1 + len(prompt), main_x + main_w - 2))
        stdscr.refresh()

    def _layout(self, height: int, width: int) -> dict[str, int]:
        left_w = max(24, min(width // 4, 42))
        return {
            "left_w": left_w,
            "main_x": left_w + 1,
            "main_w": width - left_w - 1,
            "runtime_h": 4,
            "top_h": height - 4,
        }

    def _prompt_text(self, width: int) -> str:
        prefix = "pa> "
        available = max(1, width - len(prefix))
        if len(self.input_buffer) <= available:
            return prefix + self.input_buffer
        return prefix + "..." + self.input_buffer[-max(1, available - 3) :]

    def _scroll(self, amount: int) -> None:
        max_offset = max(0, len(self._wrapped_history(80)) - 1)
        self.scroll_offset = max(0, min(max_offset, self.scroll_offset + amount))

    def _recall_command(self, direction: int) -> None:
        if not self.command_history:
            return
        if self.command_cursor is None:
            self.command_cursor = len(self.command_history)
        self.command_cursor = max(0, min(len(self.command_history), self.command_cursor + direction))
        if self.command_cursor == len(self.command_history):
            self.input_buffer = ""
        else:
            self.input_buffer = self.command_history[self.command_cursor]

    def _wrapped_history(self, width: int) -> list[str]:
        lines: list[str] = []
        for item in self.history:
            wrapped = textwrap.wrap(
                item,
                width=max(10, width),
                subsequent_indent="  " if item.startswith(("- ", "> ")) else "",
                break_long_words=False,
                break_on_hyphens=False,
            ) or [""]
            lines.extend(wrapped)
        return lines

    def _visible_history(self, width: int, height: int) -> list[str]:
        lines = self._wrapped_history(width)
        if self.scroll_offset <= 0:
            return lines[-height:]
        end = max(0, len(lines) - self.scroll_offset)
        start = max(0, end - height)
        return lines[start:end]

    def _panel(self, stdscr, y: int, x: int, height: int, width: int, title: str) -> None:
        for col in range(x, min(x + width, stdscr.getmaxyx()[1])):
            self._safe_addstr(stdscr, y, col, "-")
            self._safe_addstr(stdscr, y + height - 1, col, "-")
        for row in range(y, min(y + height, stdscr.getmaxyx()[0])):
            self._safe_addstr(stdscr, row, x, "|")
            self._safe_addstr(stdscr, row, x + width - 1, "|")
        self._safe_addstr(stdscr, y, x + 2, f" {title} ")

    def _write_lines(self, stdscr, y: int, x: int, width: int, height: int, lines: Sequence[str], tail: bool = True) -> None:
        if height <= 0 or width <= 0:
            return
        all_lines = list(lines)
        visible = all_lines[-height:] if tail else all_lines[:height]
        for offset, line in enumerate(visible):
            self._safe_addstr(stdscr, y + offset, x, self._fit_text(line, width).ljust(width))

    def _fit_text(self, text: str, width: int) -> str:
        if len(text) <= width:
            return text
        if width <= 1:
            return text[:width]
        if width <= 3:
            return text[:width]
        return text[: max(1, width - 3)] + "..."

    def _write_runtime_bar(self, stdscr, y: int, x: int, width: int) -> None:
        stats = self.session.runtime_stats()
        midpoint = (len(stats) + 1) // 2
        rows = [stats[:midpoint], stats[midpoint:]]
        for offset, row in enumerate(rows):
            text = "  |  ".join(row)
            self._safe_addstr(stdscr, y + offset, x, text[:width].ljust(width))

    def _safe_addstr(self, stdscr, y: int, x: int, text: str) -> None:
        max_y, max_x = stdscr.getmaxyx()
        if 0 <= y < max_y and 0 <= x < max_x:
            try:
                stdscr.addstr(y, x, text[: max_x - x])
            except curses.error:
                pass
