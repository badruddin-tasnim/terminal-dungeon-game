"""OS concept: Terminal Display I/O and Screen Buffer Management."""

import curses
from typing import Any


WALL_ICON = "▓"

COLOR_MAP: dict[str, int] = {
    "text": curses.COLOR_WHITE,
    "wall": curses.COLOR_BLUE,
    "player": curses.COLOR_GREEN,
    "enemy": curses.COLOR_RED,
    "key": curses.COLOR_YELLOW,
    "coin": curses.COLOR_YELLOW,
    "trap": curses.COLOR_MAGENTA,
    "exit": curses.COLOR_CYAN,
    "title": curses.COLOR_CYAN,
}

BOLD_COLORS = {"player", "enemy", "key", "coin", "trap", "exit", "title"}


class Renderer:
    """Encapsulates curses terminal rendering using (x, y) coordinates."""

    def __init__(self, stdscr: Any) -> None:
        self.stdscr = stdscr

        # Hide the cursor
        try:
            curses.curs_set(0)
        except curses.error:
            pass

        # Set up color table
        self.colors: dict[str, int] = {}
        self._init_colors()

    def _init_colors(self) -> None:
        has_colors = False
        try:
            has_colors = curses.has_colors()
        except curses.error:
            has_colors = False

        if has_colors:
            try:
                curses.start_color()
            except curses.error:
                pass

            use_default = False
            try:
                curses.use_default_colors()
                use_default = True
            except curses.error:
                use_default = False

            bg = -1 if use_default else curses.COLOR_BLACK

            for pair_id, (name, fg) in enumerate(COLOR_MAP.items(), start=1):
                extra = curses.A_BOLD if name in BOLD_COLORS else 0
                try:
                    curses.init_pair(pair_id, fg, bg)
                    self.colors[name] = curses.color_pair(pair_id) | extra
                except curses.error:
                    try:
                        curses.init_pair(pair_id, fg, curses.COLOR_BLACK)
                        self.colors[name] = curses.color_pair(pair_id) | extra
                    except curses.error:
                        self.colors[name] = curses.A_NORMAL | extra
        else:
            for name in COLOR_MAP:
                self.colors[name] = curses.A_NORMAL

    def size(self) -> tuple[int, int]:
        """Return the terminal screen dimensions as (width, height)."""
        height, width = self.stdscr.getmaxyx()
        return (width, height)

    def begin_frame(self) -> None:
        """Clear the frame buffer before rendering."""
        self.stdscr.erase()

    def end_frame(self) -> None:
        """Push buffered changes to the terminal display."""
        self.stdscr.refresh()

    def put(self, x: int, y: int, text: str, color: str | int = "text") -> None:
        """Render text at (x, y) coordinate, converting to curses (row, col)."""
        if isinstance(color, str):
            attr = self.colors.get(color, self.colors.get("text", curses.A_NORMAL))
        else:
            attr = color

        try:
            # Curses expects (row, column) = (y, x)
            self.stdscr.addstr(y, x, str(text), attr)
        except curses.error:
            pass

    def put_center(self, y: int, text: str, color: str | int = "text") -> None:
        """Render text horizontally centered on row y."""
        width, _ = self.size()
        x = max(0, (width - len(str(text))) // 2)
        self.put(x, y, text, color)

    def draw_level(
        self,
        level: Any,
        cam_x: int = 0,
        cam_y: int = 0,
        view_w: int | None = None,
        view_h: int | None = None,
    ) -> None:
        """Draw the visible viewport of level.grid, then living items and enemies."""
        max_w = level.width if view_w is None else min(view_w, max(0, level.width - cam_x))
        max_h = level.height if view_h is None else min(view_h, max(0, level.height - cam_y))

        for sy in range(max_h):
            row = level.grid[cam_y + sy]
            row_slice = row[cam_x : cam_x + max_w]
            line = "".join(WALL_ICON if ch == "#" else ch for ch in row_slice)
            self.put(0, sy, line, color="wall")

        items = getattr(level, "items", []) or []
        enemies = getattr(level, "enemies", []) or []
        for entity in items + enemies:
            if getattr(entity, "alive", False):
                sx = entity.x - cam_x
                sy = entity.y - cam_y
                if 0 <= sx < max_w and 0 <= sy < max_h:
                    self.put(sx, sy, entity.char, color=entity.color)

    def draw_player(self, player: Any, cam_x: int = 0, cam_y: int = 0) -> None:
        """Draw the player entity using its coordinates, character, and color."""
        char = getattr(player, "char", "☻")
        color = getattr(player, "color", "player")
        self.put(player.x - cam_x, player.y - cam_y, char, color=color)

