# Coordinates and `Rect`

Every view is placed with a `Rect`. This page is the one place that explains it.

## A Rect is two corners, not x / y / width / height

`Rect(x1, y1, x2, y2)` names the top-left corner `(x1, y1)` and the corner just past the
bottom-right one `(x2, y2)`. It is half-open: it covers the columns `x1 .. x2 - 1` and the rows
`y1 .. y2 - 1`. So

    width  = x2 - x1
    height = y2 - y1

Example: `Rect(2, 16, 12, 18)` is 10 columns wide and 2 rows high:

    column:  0 1 2 3 4 5 6 7 8 9 10 11 12
    row 16:      # # # # # # # # #  #
    row 17:      # # # # # # # # #  #
    row 18:                              <- y2 = 18 is not covered
                                   ^ x2 = 12 is not covered

A one-row button 10 wide at column 2, row 16 is therefore `Rect(2, 16, 12, 17)`, not
`Rect(2, 16, 10, 1)` (that would be an empty rectangle: `x2 < x1`).

If you think in sizes, use the helper that already exists:

    Rect.from_size(2, 16, 10, 1)    # == Rect(2, 16, 12, 17)

Two rectangles side by side share an edge value: `Rect(0, 0, 10, 1)` and `Rect(10, 0, 20, 1)`
touch but do not overlap. `r.contains_xy(x, y)` is true for `x1 <= x < x2`, `y1 <= y < y2`.

## Coordinates are relative to the owner

A view's bounds are in its owner's coordinates: `(0, 0)` is the owner's top-left cell. A window's
own frame takes row 0, the last row, column 0 and the last column, so the free area inside a window
of size `w x h` is `Rect(1, 1, w - 1, h - 1)` (`window.interior()` returns exactly that).

    win = Window(Rect(10, 2, 50, 12), "Find")   # 40 x 10 on the desktop
    inner = win.interior()                     # Rect(1, 1, 39, 9)
    win.insert(InputLine(Rect(2, 2, 30, 3)))   # one row inside the window
    win.insert(Button(Rect.from_size(2, 6, 10, 1), "O~K~", Command.OK))

A scroll bar sits next to its view: for a list `Rect(1, 1, 30, 9)` the vertical bar is
`Rect(30, 1, 31, 9)` (one column wide, same rows) and a horizontal one `Rect(1, 9, 30, 10)`.

## Useful methods

- `width`, `height`, `origin`, `is_empty()`
- `move(dx, dy)`: the same size elsewhere; `grow(dx, dy)`: larger (or smaller) on every side
- `intersect(other)`, `union(other)`, `contains(point)`, `contains_xy(x, y)`
- `Rect.from_size(x, y, width, height)`

`Rect` is a frozen dataclass: methods return a new rectangle, and it is safe as a default
argument.
