# Copyright (c) 2026 Peter Kokosharov <peter.kokosharov@gmail.com>
# SPDX-License-Identifier: MIT
# AI models: claude-sonnet-5-5, claude-opus-5-5
"""The puzzle gadget: the sliding-tile game with fifteen tiles on a 4 x 4 board.

``PuzzleBoard`` is the pure model. Tiles are numbers 1 to 15 and ``0`` is the gap; the
solved board has the tiles in order with the gap in the bottom right corner. ``move(row,
col)`` slides the clicked tile towards the gap when both lie in one row or one column
(every tile between them moves along, as a hand pushing a row would); anything else
returns False and changes nothing. ``shuffle`` makes legal single slides only, so a
shuffled board can always be solved.

``PuzzleView`` shows the board. Arrow keys slide the tile on the far side of the gap into
it (Left: the tile right of the gap moves left); a mouse click moves that tile; ``N``
starts a new shuffled game.
"""

from __future__ import annotations

import random
from collections.abc import Sequence

from py_vision_free.events import Event, EventKind, Mod
from py_vision_free.geometry import Rect
from py_vision_free.screen import DrawContext
from py_vision_free.views import Option, View
from py_vision_free.window import Window

SIZE = 4
CELL_W = 4
CELL_H = 2
SHUFFLE_STEPS = 300
VIEW_WIDTH = 22  # the board is 16 wide; the status line needs more


class PuzzleBoard:
    def __init__(self, tiles: Sequence[int] | None = None):
        size = SIZE * SIZE
        flat = list(tiles) if tiles is not None else [*range(1, size), 0]
        if sorted(flat) != list(range(size)):
            raise ValueError("tiles must be the numbers 0 to 15, each once")
        self._tiles = flat
        self.moves = 0

    @property
    def tiles(self) -> tuple[int, ...]:
        return tuple(self._tiles)

    def tile_at(self, row: int, col: int) -> int:
        return self._tiles[row * SIZE + col]

    @property
    def gap(self) -> tuple[int, int]:
        return divmod(self._tiles.index(0), SIZE)

    @property
    def solved(self) -> bool:
        return self._tiles == [*range(1, SIZE * SIZE), 0]

    def move(self, row: int, col: int) -> bool:
        """Slide the tile at (row, col) and any tiles between it and the gap."""
        if not (0 <= row < SIZE and 0 <= col < SIZE) or self.tile_at(row, col) == 0:
            return False
        if not self._slide(row, col):
            return False
        self.moves += 1
        return True

    def _slide(self, row: int, col: int) -> bool:
        gap_row, gap_col = self.gap
        if row == gap_row:
            step = (0, 1 if col > gap_col else -1)
        elif col == gap_col:
            step = (1 if row > gap_row else -1, 0)
        else:
            return False
        r, c = gap_row, gap_col
        while (r, c) != (row, col):
            nr, nc = r + step[0], c + step[1]
            self._tiles[r * SIZE + c] = self._tiles[nr * SIZE + nc]
            r, c = nr, nc
        self._tiles[row * SIZE + col] = 0
        return True

    def shuffle(self, rng: random.Random, steps: int = SHUFFLE_STEPS) -> None:
        """Mix the board with legal single slides; the move count restarts at 0."""
        came_from: tuple[int, int] | None = None
        done = 0
        while done < steps or self.solved:
            gap_row, gap_col = self.gap
            options = [(gap_row + dr, gap_col + dc)
                       for dr, dc in ((1, 0), (-1, 0), (0, 1), (0, -1))
                       if 0 <= gap_row + dr < SIZE and 0 <= gap_col + dc < SIZE]
            options = [o for o in options if o != came_from]
            pick = rng.choice(options)
            came_from = (gap_row, gap_col)
            self._slide(*pick)
            done += 1
        self.moves = 0


class PuzzleView(View):
    def __init__(self, bounds: Rect, board: PuzzleBoard | None = None,
                 rng: random.Random | None = None):
        super().__init__(bounds)
        self.options |= Option.SELECTABLE
        self.rng = rng or random.Random()
        self.board = board or PuzzleBoard()
        if board is None:
            self.board.shuffle(self.rng)

    def status(self) -> str:
        if self.board.solved and self.board.moves:
            n = self.board.moves
            return f"Solved in {n} move{'s' if n != 1 else ''}"
        return f"Moves: {self.board.moves}  N: new"

    def draw(self, ctx: DrawContext) -> None:
        base = self.get_style("window")
        tile = self.get_style("button")
        ctx.fill(Rect(0, 0, self.bounds.width, self.bounds.height), " ", base)
        for row in range(SIZE):
            for col in range(SIZE):
                number = self.board.tile_at(row, col)
                if number:
                    ctx.write_text(col * CELL_W, row * CELL_H, f"{number:^{CELL_W - 1}}", tile)
        ctx.write_text(0, SIZE * CELL_H, self.status(), base)

    def handle_event(self, ev: Event) -> None:
        if ev.kind == EventKind.KEY and not ev.mods & (Mod.CTRL | Mod.ALT):
            gap_row, gap_col = self.board.gap
            target = {"Left": (gap_row, gap_col + 1), "Right": (gap_row, gap_col - 1),
                      "Up": (gap_row + 1, gap_col), "Down": (gap_row - 1, gap_col)}.get(ev.key)
            if target is not None:
                self.board.move(*target)
            elif (ev.text or ev.key) in ("n", "N"):
                self.board.shuffle(self.rng)
            else:
                return
            self.draw_view()
            ev.clear()
        elif ev.kind == EventKind.MOUSE_DOWN:
            origin = self.abs_origin()
            dx, dy = ev.mouse.x - origin.x, ev.mouse.y - origin.y
            if 0 <= dx < SIZE * CELL_W and 0 <= dy < SIZE * CELL_H:
                self.board.move(dy // CELL_H, dx // CELL_W)
                self.draw_view()
                ev.clear()


class PuzzleWindow(Window):
    TITLE = "Puzzle"

    def __init__(self, x: int, y: int, rng: random.Random | None = None):
        super().__init__(Rect(x, y, x + VIEW_WIDTH + 2, y + SIZE * CELL_H + 4), self.TITLE,
                         zoomable=False, resizable=False)
        self.view = PuzzleView(Rect(1, 1, 1 + VIEW_WIDTH, 2 + SIZE * CELL_H), rng=rng)
        self.insert(self.view)
        self.focus_child(self.view)
