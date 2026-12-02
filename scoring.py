"""Shared scoring, dice, display, and board mechanics for Jackpot."""

from collections import Counter
import os
import sys

LINE_SCORES = {
    'C': {3: 30, 4: 60, 5: 120},
    'O': {3: 40, 4: 80, 5: 160},
    'B': {3: 50, 4: 100, 5: 200},
    'M': {3: 100, 4: 200, 5: 400},
}

TILE_BASE_VALUES = {'M': 100, 'B': 50, 'O': 40, 'C': 30}
# Exact probability that a single 4-die roll includes each tile in tile_choices (out of 1,296 outcomes)
TILE_PROBABILITIES = {
    'C': 656 / 1296,
    'O': 466 / 1296,
    'B': 466 / 1296,
    'M': 304 / 1296,
}
INITIAL_SUPPLY = {'C': 35, 'O': 28, 'B': 28, 'M': 21}
BONUS_SCORE = [30, 60, 120]

# Die face mappings for 1-6:
# White: 2 Orange, 2 Bell, 1 Cherry, 1 Money
WHITE_DIE_FACES = ('O', 'B', 'C', 'O', 'B', 'M')
# Yellow: 3 Cherry, 1 Orange, 1 Bell, 1 Money
YELLOW_DIE_FACES = ('C', 'O', 'C', 'B', 'C', 'M')
TILE_ORDER = ('C', 'O', 'B', 'M')

TILE_ANSI_COLORS = {
    'C': '\u001b[31m',
    'O': '\u001b[38;5;208m',
    'B': '\u001b[34m',
    'M': '\u001b[32m',
}
ANSI_RESET = '\u001b[0m'

LINES = [
    ('Row3', [(3, 0), (3, 1), (3, 2)]),
    ('Row4', [(4, 0), (4, 1), (4, 2), (4, 3)]),
    ('Row5', [(5, 0), (5, 1), (5, 2), (5, 3), (5, 4)]),
    ('DL3',  [(3, 0), (4, 1), (5, 2)]),
    ('DL3a', [(5, 0), (4, 1), (3, 2)]),
    ('DL4',  [(2, 0), (3, 1), (4, 2), (5, 3)]),
    ('DL5',  [(1, 0), (2, 1), (3, 2), (4, 3), (5, 4)]),
]


def supports_color():
    """Return True if ANSI colors should be emitted to stdout."""
    return os.environ.get('NO_COLOR') is None and hasattr(sys.stdout, 'isatty') and sys.stdout.isatty()


def format_tile(tile):
    """Return a tile symbol, colored with ANSI escapes when supported."""
    if supports_color() and tile in TILE_ANSI_COLORS:
        return f"{TILE_ANSI_COLORS[tile]}{tile}{ANSI_RESET}"
    return str(tile)


def format_tiles(tiles):
    """Format a tile or sequence of tiles for terminal display."""
    if isinstance(tiles, str):
        return format_tile(tiles)
    inner = ", ".join(f"'{format_tile(t)}'" for t in tiles)
    return f"[{inner}]"


def clear_screen():
    """Clear the terminal screen without spawning a subprocess on POSIX terminals."""
    if not (hasattr(sys.stdout, 'isatty') and sys.stdout.isatty()):
        return
    if os.name == 'nt':
        os.system('cls')
    else:
        sys.stdout.write('\033[2J\033[H')
        sys.stdout.flush()


def sound_bell():
    """Emit a terminal bell if stdout is an interactive terminal."""
    if hasattr(sys.stdout, 'isatty') and sys.stdout.isatty():
        sys.stdout.write('\a')
        sys.stdout.flush()


def create_empty_board():
    """Return a fresh empty 5-row triangular rack plus pit slot at (5, 5)."""
    return [
        ['1 2 3 4 5 6'],
        ['_'],
        ['_', '_'],
        ['_', '_', '_'],
        ['_', '_', '_', '_'],
        ['_', '_', '_', '_', '_', '_'],
    ]


def evaluate_dice_roll(white_dice, yellow_dice):
    """Evaluate 2 white and 2 yellow die numbers (1-6) into (dice, tile_choices, double_tiles, empty_pit)."""
    dice = [WHITE_DIE_FACES[d - 1] for d in white_dice] + [YELLOW_DIE_FACES[d - 1] for d in yellow_dice]
    counts = Counter(dice)
    double_tiles = False
    empty_pit = False

    if any(c == 4 for c in counts.values()):
        double_tiles = True
        empty_pit = True
        tile_choices = list(TILE_ORDER)
    elif any(c == 3 for c in counts.values()):
        empty_pit = True
        tile_choices = [t for t in TILE_ORDER if counts[t] == 3]
    elif any(c == 2 for c in counts.values()):
        tile_choices = [t for t in TILE_ORDER if counts[t] == 2]
    else:
        tile_choices = list(TILE_ORDER)

    return dice, tile_choices, double_tiles, empty_pit


def copy_board(board):
    """Return a deep copy of the board grid."""
    return [row[:] for row in board]


def empty_cells_count(board):
    """Count empty playable cells on board (excluding the pit at (5, 5))."""
    return (
        board[1].count('_')
        + board[2].count('_')
        + board[3].count('_')
        + board[4].count('_')
        + board[5][:5].count('_')
    )


def get_valid_cols(board):
    """Return 1-indexed valid columns that currently have at least one empty cell.
    Column 6 corresponds to the pit slot at (5, 5).
    """
    valid_col = [c + 1 for c in range(5) if any(board[r][c] == '_' for r in range(c + 1, 6))]
    if board[5][5] == '_':
        valid_col.append(6)
    return valid_col


def drop_tile(board, col_1_indexed, tile):
    """Drop a tile into a column with gravity from bottom (row 5) up.
    Column 6 places into the pit (board[5][5]).
    Returns (success, row, col).
    """
    if col_1_indexed == 6:
        if board[5][5] == '_':
            board[5][5] = tile
            return True, 5, 5
        return False, -1, -1
    col = col_1_indexed - 1
    if col < 0 or col > 4:
        return False, -1, -1
    for row in range(5, col, -1):
        if board[row][col] == '_':
            board[row][col] = tile
            return True, row, col
    return False, -1, -1


def count_board_tiles(board):
    """Count tiles placed on the rack (excluding the pit at (5, 5))."""
    c_cnt = o_cnt = b_cnt = m_cnt = 0
    for r in range(1, 6):
        row = board[r]
        limit = 5 if r == 5 else len(row)
        for c in range(limit):
            tile = row[c]
            if tile == 'C':
                c_cnt += 1
            elif tile == 'O':
                o_cnt += 1
            elif tile == 'B':
                b_cnt += 1
            elif tile == 'M':
                m_cnt += 1
    return {'C': c_cnt, 'O': o_cnt, 'B': b_cnt, 'M': m_cnt}


def calculate_rack_bonus(counts):
    """Calculate rack bonus score based on tile counts:
    - 9 or more of any tile: +100
    - 8 of a tile: +70 (plus +50 if another tile has 7)
    - 7 of a tile: +50 (plus +50 if another tile has 7)
    """
    sorted_counts = sorted(counts.values(), reverse=True)
    top = sorted_counts[0] if sorted_counts else 0
    second = sorted_counts[1] if len(sorted_counts) > 1 else 0

    bonus = 0
    if top >= 9:
        bonus += 100
    elif top == 8:
        bonus += 70
        if second == 7:
            bonus += 50
    elif top == 7:
        bonus += 50
        if second == 7:
            bonus += 50
    return bonus


def _score_line_3(a, b, c):
    if a == b == c and a in LINE_SCORES:
        return LINE_SCORES[a][3]
    return 0


def _score_line_4(a, b, c, d):
    if b == c and b in LINE_SCORES:
        if a == b and c == d:
            return LINE_SCORES[b][4]
        if a == b or c == d:
            return LINE_SCORES[b][3]
    return 0


def _score_line_5(a, b, c, d, e):
    if c not in LINE_SCORES:
        return 0, False
    if a == b == c == d == e:
        return LINE_SCORES[c][5], True
    if (a == b == c == d) or (b == c == d == e):
        return LINE_SCORES[c][4], False
    if (a == b == c) or (b == c == d) or (c == d == e):
        return LINE_SCORES[c][3], False
    return 0, False


def score_board_and_counts(board):
    """Calculate total score, jackpot flags, and tile counts in a single pass.
    Returns (score, jackpot_H, jackpot_D, counts).
    """
    r1 = board[1]
    r2 = board[2]
    r3 = board[3]
    r4 = board[4]
    r5 = board[5]

    score = 0
    # Horizontal consecutive tiles: Row3, Row4, Row5
    score += _score_line_3(r3[0], r3[1], r3[2])
    score += _score_line_4(r4[0], r4[1], r4[2], r4[3])
    s5_h, jackpot_H = _score_line_5(r5[0], r5[1], r5[2], r5[3], r5[4])
    score += s5_h

    # Diagonal consecutive tiles: DL3, DL3a, DL4, DL5
    score += _score_line_3(r3[0], r4[1], r5[2])
    score += _score_line_3(r5[0], r4[1], r3[2])
    score += _score_line_4(r2[0], r3[1], r4[2], r5[3])
    s5_d, jackpot_D = _score_line_5(r1[0], r2[1], r3[2], r4[3], r5[4])
    score += s5_d

    counts = count_board_tiles(board)
    score += calculate_rack_bonus(counts)
    return score, jackpot_H, jackpot_D, counts


def score_board(board):
    """Calculate total score for a board along with horizontal/diagonal jackpot flags.
    Returns (score, jackpot_H, jackpot_D).
    """
    score, jackpot_H, jackpot_D, _ = score_board_and_counts(board)
    return score, jackpot_H, jackpot_D
