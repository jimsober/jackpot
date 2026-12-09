#!/usr/bin/env python3

import random
import os
import sys
import math
import argparse
import json
import logging
from datetime import datetime
import getpass
import time
from functools import lru_cache

from shared_logger import get_logger, _load_config
from high_scores import ensure_high_scores_file, record_high_score, print_leaderboard
from scoring import (
    LINE_SCORES,
    TILE_BASE_VALUES,
    TILE_PROBABILITIES,
    LINES,
    INITIAL_SUPPLY,
    BONUS_SCORE,
    TILE_ORDER,
    clear_screen,
    sound_bell,
    format_tile,
    format_tiles,
    create_empty_board,
    evaluate_dice_roll,
    copy_board,
    empty_cells_count,
    get_valid_cols,
    drop_tile,
    score_board,
    score_board_and_counts,
    _score_line_3,
    _score_line_4,
    _score_line_5,
)


class QuitGame(Exception):
    """Raised when the human player chooses to quit mid-game."""

# Configuration persisted in config.json
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(SCRIPT_DIR, 'config.json')


def load_config():
    return _load_config()


def save_config(cfg):
    try:
        with open(CONFIG_FILE, 'w') as f:
            json.dump(cfg, f, indent=2)
    except (OSError, IOError) as e:
        LOGGER.error(f"Failed to save config: {e}")


CONFIG = load_config()

BOT_PACING = CONFIG.get("botPacing", "step")
try:
    BOT_PACING_SECONDS = float(BOT_PACING)
except (ValueError, TypeError):
    BOT_PACING_SECONDS = None  # means 'step' mode

BOT_TURN_PAUSE = CONFIG.get("botTurnPause", 2.0)
try:
    BOT_TURN_PAUSE_SECONDS = float(BOT_TURN_PAUSE)
except (ValueError, TypeError):
    BOT_TURN_PAUSE_SECONDS = 2.0

BOT_DEFENSE_ALPHA = float(CONFIG.get("botDefenseAlpha", 0.0) or 0.0)


def _read_input(prompt, allow_quit=True):
    """Read a line from stdin, raising QuitGame when the player enters 'Q'."""
    val = input(prompt)
    if allow_quit and val.strip().upper() == 'Q':
        LOGGER.info("User chose to quit via 'Q'")
        raise QuitGame()
    return val


def bot_pause():
    """Pause according to bot pacing setting: numeric seconds -> sleep, 'step' -> wait for Enter, 0 -> instant."""
    if BOT_PACING_SECONDS is None:
        # step mode
        try:
            _read_input("Press <Enter> to continue (or Q to quit): ", allow_quit=True)
        except EOFError:
            pass
    else:
        if BOT_PACING_SECONDS > 0:
            time.sleep(BOT_PACING_SECONDS)
        # if 0.0 -> instant


def bot_turn_pause():
    """Independent pause at end of a bot's turn, controlled by botTurnPause (seconds). 0 or negative -> no pause; 'step' is ignored here."""
    try:
        secs = float(BOT_TURN_PAUSE_SECONDS)
    except (ValueError, TypeError):
        secs = 0.0
    if secs and secs > 0:
        time.sleep(secs)


LOGGER = get_logger("jackpot")


class _ActiveLevel(str):
    @property
    def name(self):
        return str(self)


active_level = _ActiveLevel(logging.getLevelName(LOGGER.getEffectiveLevel()))


def initialize_game(num_players):
    game = {}
    player_bonus = {}
    player = random.randint(1, num_players)
    for i in range(num_players):
        game.update({i: [0, 0, 0]})
        player_bonus.update({i: [0, 0, 0]})
    return game, player_bonus, player


def initialize_rack(num_players):
    return [create_empty_board() for _ in range(num_players)]


def initialize_round(num_players):
    cherry_tiles = INITIAL_SUPPLY['C']
    orange_tiles = INITIAL_SUPPLY['O']
    bell_tiles = INITIAL_SUPPLY['B']
    money_tiles = INITIAL_SUPPLY['M']
    h_jkpt = {}
    d_jkpt = {}
    cont_round = {}
    preferences = {}
    for i in range(0, num_players):
        h_jkpt.update({i: False})
        d_jkpt.update({i: False})
        cont_round.update({i: True})
        preferences.update({i: ['_', '_', '_']})
    return h_jkpt, d_jkpt, cont_round, preferences, cherry_tiles, orange_tiles, bell_tiles, money_tiles


def empty_cells(player):
    return empty_cells_count(rack[player - 1])


def rack_score(player):
    return score_board(rack[player - 1])


def describe_roll(dice, choices, doubles, empty, pit_tile='_'):
    """Return a short human-readable summary of special roll conditions.
    Only include 'Pit unlocked!' if pit_tile is not empty ('_').
    """
    if doubles:
        msg = "4-of-a-kind! Doubles (2 placements)"
        if pit_tile != '_':
            msg += " + Pit unlocked!"
        return msg
    if empty:
        if pit_tile != '_':
            return "3-of-a-kind! Pit unlocked!"
        return ""
    if len(choices) == 4:
        return "All different! Choose any tile."
    if len(choices) == 2:
        return "Two pairs! Choose either tile."
    return ""


def _wait_for_enter(prompt="Press <Enter> to continue (or Q to quit): ", allow_quit=True):
    """Wait for Enter while allowing 'Q' to quit and gracefully handling EOF."""
    try:
        _read_input(prompt, allow_quit=allow_quit)
        return True
    except QuitGame:
        raise
    except EOFError:
        return False
    except Exception as e:
        LOGGER.error(f"Error waiting for input: {e}")
        return False


def print_colored_supply(supply_dict):
    """Print supply counts with colored tiles for visualization."""
    lines = []
    for tile in TILE_ORDER:
        count = supply_dict.get(tile, 0)
        max_cnt = INITIAL_SUPPLY[tile]
        label = f"  {format_tile(tile)} ({count:>2}/{max_cnt}):"
        if count > 0:
            tiles_str = " ".join(format_tile(tile) for _ in range(count))
            lines.append(f"{label} {tiles_str}")
        else:
            lines.append(f"{label} (empty)")
    print("\n".join(lines))


def _format_board_lines(board):
    """Return formatted display lines for a single player's rack with Pit separator."""
    lines = ["1 2 3 4 5 | Pit"]
    for row in range(1, 6):
        cells = board[row]
        if row == 5:
            main = " ".join(format_tile(v) if v in TILE_ORDER else v for v in cells[:5])
            pit = format_tile(cells[5]) if cells[5] in TILE_ORDER else cells[5]
            lines.append(f"{main} | {pit}")
        else:
            lines.append(" ".join(format_tile(v) if v in TILE_ORDER else v for v in cells))
    return lines


def _format_scoreboard_lines(n_plrs, game_dict, bonus_dict):
    """Format the 3-round scoreboard table with labeled round and bonus rows."""
    total = [0] * n_plrs
    out = ["Round  " + "  ".join(f"Player {i + 1:>2}" for i in range(n_plrs))]
    for rnd in range(3):
        row_scores = []
        row_bonuses = []
        for plr in range(n_plrs):
            g_val = game_dict[plr][rnd]
            b_val = bonus_dict[plr][rnd]
            total[plr] += g_val + b_val
            row_scores.append(f"{g_val:>9}")
            row_bonuses.append(f"{b_val:>9}")
        out.append(f"  {rnd + 1}    " + "  ".join(row_scores))
        out.append("  +B   " + "  ".join(row_bonuses))
    out.append("Total  " + "  ".join(f"{t:>9}" for t in total))
    out.append("")
    return out


def print_rack(h, d, round, player, cherry_tiles, orange_tiles, bell_tiles, money_tiles, last_action=None):
    clear_screen()
    game_dict = globals().get('game', {})
    bonus_dict = globals().get('player_bonus', {})
    n_plrs = len(game_dict) if game_dict else (len(rack) if 'rack' in globals() and rack else 1)
    if not game_dict:
        game_dict = {i: [0, 0, 0] for i in range(n_plrs)}
    if not bonus_dict:
        bonus_dict = {i: [0, 0, 0] for i in range(n_plrs)}

    print("\n".join(_format_scoreboard_lines(n_plrs, game_dict, bonus_dict)))

    # Print supply with numeric counts and colored tiles
    print_colored_supply({'C': cherry_tiles, 'O': orange_tiles, 'B': bell_tiles, 'M': money_tiles})

    board_lines = _format_board_lines(rack[player - 1])
    score, jackpot_H, jackpot_D = rack_score(player)
    if 'game' in globals() and game and (player - 1) in game:
        game[player - 1][round - 1] = score

    footer = [
        "",
        f"Round {round} > Player {player}",
        "",
        *board_lines,
        "",
        f"Score: {score}",
        "",
    ]
    if last_action:
        footer.extend(last_action)
        footer.append("")
    print("\n".join(footer), end='')

    if jackpot_H and not h[player - 1]:
        sound_bell()
        print("Jackpot!!! (Horizontal)\n")
        if player == 1:
            LOGGER.info(f"Player {player} hit horizontal jackpot")
            _wait_for_enter("Press <Enter> to continue (or Q to quit): ")
            print()
        else:
            bot_pause()
            LOGGER.info(f"Player {player} hit horizontal jackpot")
        h[player - 1] = True
    elif jackpot_D and not d[player - 1]:
        sound_bell()
        print("Jackpot!!! (Diagonal)\n")
        if player == 1:
            LOGGER.info(f"Player {player} hit diagonal jackpot")
            _wait_for_enter("Press <Enter> to continue (or Q to quit): ")
            print()
        else:
            bot_pause()
            LOGGER.info(f"Player {player} hit diagonal jackpot")
        d[player - 1] = True

    return h, d


def score_rack(round, rack, game, player_bonus, forfeit, supply=None):
    clear_screen()
    n_plrs = len(game) if game else len(rack)
    print("\n".join(_format_scoreboard_lines(n_plrs, game, player_bonus)))

    if supply is None:
        supply = {
            'C': globals().get('cherry_tiles', 0),
            'O': globals().get('orange_tiles', 0),
            'B': globals().get('bell_tiles', 0),
            'M': globals().get('money_tiles', 0),
        }
    print_colored_supply(supply)

    print(f"\nRound {round} > All Players\n")

    col_width = 18
    # Plain-text visual widths per row in _format_board_lines:
    # row 0: "1 2 3 4 5 | Pit" (15), row 1: 1, row 2: 3, row 3: 5, row 4: 7, row 5: "x x x x x | p" (13)
    plain_widths = [15, 1, 3, 5, 7, 13]
    player_boards = [_format_board_lines(rack[plr]) for plr in range(n_plrs)]
    for row in range(6):
        row_parts = []
        for plr in range(n_plrs):
            pad = col_width - plain_widths[row]
            row_parts.append(player_boards[plr][row] + (" " * pad))
        print("".join(row_parts))

    print()
    print("".join(f"{'Player ' + str(plr + 1):<{col_width}}" for plr in range(n_plrs)))
    print("".join(f"{'Round: ' + str(game[plr][round - 1]):<{col_width}}" for plr in range(n_plrs)))
    print("".join(f"{'Bonus: ' + str(player_bonus[plr][round - 1]):<{col_width}}" for plr in range(n_plrs)))
    print()

    # Removed duplicated full racks display and heading here per instructions

    if round < 3 and not forfeit:
        try:
            forfeit_input = _read_input(f"Press <Enter> to begin round {round + 1} or Q to quit: ", allow_quit=True)
        except QuitGame:
            LOGGER.info("User chose to quit during round score screen")
            return True
        except EOFError:
            return True
        except Exception as e:
            LOGGER.error(f"Error reading input: {e}")
            forfeit_input = ''
        if forfeit_input.strip().upper() == 'Q':
            LOGGER.info("User chose to quit during round score screen")
            forfeit = True
        else:
            forfeit = False
    return forfeit


def col_choices(player, rack_data=None):
    r = rack_data if rack_data is not None else globals().get('rack')
    if r is not None and player - 1 < len(r):
        return get_valid_cols(r[player - 1])
    return []


def roll_dice():
    white_dice = [random.randint(1, 6), random.randint(1, 6)]
    yellow_dice = [random.randint(1, 6), random.randint(1, 6)]
    return evaluate_dice_roll(white_dice, yellow_dice)


def handle_pit_action(player, round, choices, valid_cols, h_jkpt, d_jkpt, roll, swap, cherry_tiles, orange_tiles, bell_tiles, money_tiles, doubles=False):
    """
    Handle all pit tile actions (use, remove, swap, keep) for a player.
    Returns updated valid_cols, h_jkpt, d_jkpt, swap flag, and supply counts.
    """
    print(f"Your tile selection: {format_tiles(choices)}\n")
    LOGGER.info(f"Player {player} pit options: current={rack[player-1][5][5]}, choices={choices}")
    input_err = True
    while input_err:
        try:
            use_pit = _read_input("Use (U), Remove (R), Swap (S), or Keep (K) pit tile ['%s'] (or Q to quit): " % rack[player-1][5][5])
        except QuitGame:
            raise
        except EOFError:
            LOGGER.warning("EOF reading pit action input; keeping pit tile")
            break
        except Exception as e:
            LOGGER.error(f"Error reading pit action input: {e}")
            continue
        print()
        use_pit_upper = use_pit.strip().upper()
        if use_pit_upper == "U":
            rack_cols = [c for c in valid_cols if c != 6]
            if not rack_cols:
                sound_bell()
                print("No open rack columns (1-5) available to play the pit tile.")
                _wait_for_enter()
                print()
                continue
            LOGGER.info(f"Player {player} uses pit tile {rack[player-1][5][5]}")
            input_err = False
            undo_tile = rack[player-1][5][5]
            rack[player-1][5][5] = '_'
            undo, cherry_tiles, orange_tiles, bell_tiles, money_tiles = place_tile(
                player, round, h_jkpt, d_jkpt, undo_tile, rack_cols, empty_cells(player),
                True, True, cherry_tiles, orange_tiles, bell_tiles, money_tiles)
            if undo:
                input_err = True
                rack[player-1][5][5] = undo_tile
            else:
                valid_cols = col_choices(player)
                (h_jkpt, d_jkpt) = print_rack(h_jkpt, d_jkpt, round, player,
                                              cherry_tiles, orange_tiles, bell_tiles, money_tiles)
                if empty_cells(player) > 0:
                    print(f"Your roll: {format_tiles(roll)}\n")
                    if doubles and empty_cells(player) > 0:
                        sound_bell()
                        print("Doubles!\n")
        elif use_pit_upper == "R":
            LOGGER.info(f"Player {player} removes pit tile {rack[player-1][5][5]}")
            input_err = False
            cherry_tiles, orange_tiles, bell_tiles, money_tiles = transact(
                rack[player-1][5][5], 'POSITIVE', cherry_tiles, orange_tiles, bell_tiles, money_tiles)
            rack[player-1][5][5] = '_'
            valid_cols = col_choices(player)
            (h_jkpt, d_jkpt) = print_rack(h_jkpt, d_jkpt, round, player,
                                          cherry_tiles, orange_tiles, bell_tiles, money_tiles)
            print(f"Your roll: {format_tiles(roll)}\n")
            if doubles:
                sound_bell()
                print("Doubles!\n")
        elif use_pit_upper == "S":
            # Swap means: return current pit tile to supply, then place ONE of the rolled tiles into the pit.
            # Filter rolled choices by supply availability so we don't go negative.
            available_swap_choices = [c for c in choices if check_supply(c, cherry_tiles, orange_tiles, bell_tiles, money_tiles)]
            if not available_swap_choices:
                sound_bell()
                LOGGER.warning("Cannot swap pit tile: none of the rolled tiles are available in supply")
                print("None of the rolled tiles are available in the supply to swap into the pit.")
                _wait_for_enter()
                print()
            else:
                # Choose which rolled tile to place into pit (must be from available_swap_choices)
                canceled = False
                if len(available_swap_choices) == 1:
                    new_tile = available_swap_choices[0]
                else:
                    sel_input_err = True
                    new_tile = None
                    while sel_input_err:
                        try:
                            selection = _read_input(
                                f"Select a tile from {format_tiles(available_swap_choices)} (Z to cancel, Q to quit): "
                            ).strip().upper()
                        except QuitGame:
                            raise
                        except EOFError:
                            canceled = True
                            break
                        except Exception as e:
                            LOGGER.error(f"Error reading swap selection input: {e}")
                            continue
                        print()
                        if selection == "Z":
                            canceled = True
                            break
                        if selection in available_swap_choices:
                            new_tile = selection
                            sel_input_err = False
                        else:
                            sound_bell()
                            LOGGER.warning("Invalid pit swap selection")

                if canceled:
                    continue

                # Return existing pit tile to supply, place selected rolled tile into pit, deduct from supply
                old_pit = rack[player-1][5][5]
                cherry_tiles, orange_tiles, bell_tiles, money_tiles = transact(
                    old_pit, 'POSITIVE', cherry_tiles, orange_tiles, bell_tiles, money_tiles)
                rack[player-1][5][5] = new_tile
                cherry_tiles, orange_tiles, bell_tiles, money_tiles = transact(
                    new_tile, 'NEGATIVE', cherry_tiles, orange_tiles, bell_tiles, money_tiles)
                LOGGER.info(f"Player {player} swaps pit tile {old_pit} with {new_tile}")
                swap = True

                input_err = False
                valid_cols = col_choices(player)
                (h_jkpt, d_jkpt) = print_rack(h_jkpt, d_jkpt, round, player,
                                              cherry_tiles, orange_tiles, bell_tiles, money_tiles)
                print(f"Your roll: {format_tiles(roll)}\n")
                if doubles:
                    sound_bell()
                    print("Doubles!\n")
        elif use_pit_upper == "K":
            LOGGER.info(f"Player {player} keeps pit tile as is")
            input_err = False
        else:
            sound_bell()
            LOGGER.warning(f"Invalid input for pit tile action: {use_pit}")
    return valid_cols, h_jkpt, d_jkpt, swap, cherry_tiles, orange_tiles, bell_tiles, money_tiles


def select_tiles(player, round, choices, valid_cols, doubles, h_jkpt, d_jkpt, roll, swap,
                 cherry_tiles, orange_tiles, bell_tiles, money_tiles, context=None):
    """
    Select tiles from choices for placement.
    Uses tile supply from context if provided, else from passed parameters or globals.
    Returns updated valid_cols, undo flag, and updated supply counts.
    """
    undo = False
    if context is not None:
        supply_args = (context.get('cherry_tiles', 0), context.get('orange_tiles', 0),
                       context.get('bell_tiles', 0), context.get('money_tiles', 0))
    else:
        supply_args = (cherry_tiles, orange_tiles, bell_tiles, money_tiles)

    available_choices = [c for c in choices if check_supply(c, *supply_args)]

    if not available_choices:
        undo = False
        sound_bell()
        LOGGER.warning(f"No rolled tiles available in supply: {choices}")
        print("All rolled tile options are currently in play and unavailable in supply.")
        _wait_for_enter()
        print()
        valid_cols = col_choices(player)
        return valid_cols, undo, cherry_tiles, orange_tiles, bell_tiles, money_tiles

    if len(available_choices) == 1:
        print(f"Your tile selection is ['{format_tile(available_choices[0])}'].\n")
        undo, cherry_tiles, orange_tiles, bell_tiles, money_tiles = place_tile(
            player, round, h_jkpt, d_jkpt, available_choices[0], valid_cols, empty_cells(player),
            False, False, cherry_tiles, orange_tiles, bell_tiles, money_tiles,
        )
    else:
        sel_input_err = True
        while sel_input_err:
            try:
                selection = _read_input(f"Select a tile from {format_tiles(available_choices)} (or Q to quit): ").strip().upper()
            except QuitGame:
                raise
            except EOFError:
                LOGGER.warning("EOF reading tile selection input")
                break
            except Exception as e:
                LOGGER.error(f"Error reading tile selection input: {e}")
                continue
            print()
            if selection in available_choices:
                sel_input_err = False
                undo, cherry_tiles, orange_tiles, bell_tiles, money_tiles = place_tile(
                    player, round, h_jkpt, d_jkpt, selection, valid_cols, empty_cells(player), True, False,
                    cherry_tiles, orange_tiles, bell_tiles, money_tiles,
                )
            else:
                sound_bell()
                LOGGER.warning(f"Invalid tile selection: {selection}")

    valid_cols = col_choices(player)
    return valid_cols, undo, cherry_tiles, orange_tiles, bell_tiles, money_tiles


def place_tile(player, round, h_jkpt, d_jkpt, tile, valid_cols, empty_cells,
               undoable, place_pit, cherry_tiles, orange_tiles, bell_tiles, money_tiles, context=None):
    """
    Place a tile on the board.
    When place_pit is True, moves the tile from the pit to the rack without altering supply.
    Returns undo flag and updated supply counts.
    """
    undo = False
    pla_input_err = True
    show_tile_sel = False

    while pla_input_err:
        try:
            if len(valid_cols) == 1:
                if show_tile_sel:
                    print(f"Your tile choice: ['{format_tile(tile)}']\n")
                if undoable:
                    do_undo = _read_input(
                        "Your column selection is %s. Press <Enter> to continue, Z to undo, or Q to quit: " % str(valid_cols[0])
                    )
                else:
                    do_undo = ""
                    _read_input("Your column selection is %s. Press <Enter> to continue (or Q to quit): " % str(valid_cols[0]))
                print()
                if undoable and do_undo.strip().upper() == "Z":
                    pla_input_err = False
                    undo = True
                    LOGGER.info("Placement undone by user")
                else:
                    col_num = valid_cols[0]
                    ok, _, _ = drop_tile(rack[player - 1], col_num, tile)
                    if ok:
                        LOGGER.info(f"Player {player} placed {tile} in column {col_num}")
                        pla_input_err = False
                        if place_pit:
                            rack[player - 1][5][5] = '_'
                        else:
                            cherry_tiles, orange_tiles, bell_tiles, money_tiles = transact(
                                tile, 'NEGATIVE', cherry_tiles, orange_tiles, bell_tiles, money_tiles
                            )
                        print_rack(h_jkpt, d_jkpt, round, player, cherry_tiles, orange_tiles, bell_tiles, money_tiles)
            else:
                if show_tile_sel:
                    print(f"Your tile choice: ['{format_tile(tile)}']\n")
                if undoable:
                    placement = _read_input("Select a column from %s (Z to undo, Q to quit): " % valid_cols).strip()
                else:
                    placement = _read_input("Select a column from %s (or Q to quit): " % valid_cols).strip()
                print()
                if undoable and placement.upper() == "Z":
                    pla_input_err = False
                    undo = True
                    LOGGER.info("Placement undone by user")
                elif placement == "":
                    show_tile_sel = True
                    sound_bell()
                    LOGGER.warning("Empty column selection input")
                    print_rack(h_jkpt, d_jkpt, round, player, cherry_tiles, orange_tiles, bell_tiles, money_tiles)
                else:
                    col_strings = [str(i) for i in valid_cols]
                    if placement not in col_strings:
                        show_tile_sel = True
                        sound_bell()
                        LOGGER.warning(f"Invalid column selection: {placement}")
                        continue
                    col_num = int(placement)
                    ok, undo_place, placement_int = drop_tile(rack[player - 1], col_num, tile)
                    if not ok:
                        show_tile_sel = True
                        sound_bell()
                        continue
                    LOGGER.info(f"Player {player} placed {tile} in column {col_num}")
                    pla_input_err = False
                    if place_pit:
                        rack[player - 1][5][5] = '_'
                    else:
                        cherry_tiles, orange_tiles, bell_tiles, money_tiles = transact(
                            tile, 'NEGATIVE', cherry_tiles, orange_tiles, bell_tiles, money_tiles
                        )
                    print_rack(h_jkpt, d_jkpt, round, player, cherry_tiles, orange_tiles, bell_tiles, money_tiles)

                    sure = _read_input(
                        "Player %s, you have selected column %s. Press <Enter> to continue, Z to undo, or Q to quit: " %
                        (str(player), str(col_num))
                    )
                    if sure.strip().upper() == "Z":
                        pla_input_err = True
                        show_tile_sel = True
                        rack[player - 1][undo_place][placement_int] = '_'
                        if place_pit:
                            rack[player - 1][5][5] = tile
                        else:
                            cherry_tiles, orange_tiles, bell_tiles, money_tiles = transact(
                                tile, 'POSITIVE', cherry_tiles, orange_tiles, bell_tiles, money_tiles
                            )
                        print_rack(h_jkpt, d_jkpt, round, player, cherry_tiles, orange_tiles, bell_tiles, money_tiles)
                        LOGGER.info("Placement undone by user confirmation")
        except QuitGame:
            raise
        except EOFError:
            LOGGER.warning("EOF in place_tile input loop")
            undo = True
            break
        except Exception as e:
            LOGGER.error(f"Unexpected error in place_tile input loop: {e}")
            continue

    return undo, cherry_tiles, orange_tiles, bell_tiles, money_tiles


def check_supply(tile, cherry_tiles=None, orange_tiles=None, bell_tiles=None, money_tiles=None):
    c = cherry_tiles if cherry_tiles is not None else globals().get('cherry_tiles', 0)
    o = orange_tiles if orange_tiles is not None else globals().get('orange_tiles', 0)
    b = bell_tiles if bell_tiles is not None else globals().get('bell_tiles', 0)
    m = money_tiles if money_tiles is not None else globals().get('money_tiles', 0)
    if tile == "C":
        return c > 0
    elif tile == "O":
        return o > 0
    elif tile == "B":
        return b > 0
    elif tile == "M":
        return m > 0
    return False


def transact(tile, sign, cherry_tiles, orange_tiles, bell_tiles, money_tiles):
    if sign.upper() == 'POSITIVE':
        amt = 1
    elif sign.upper() == 'NEGATIVE':
        amt = -1

    if tile == "C":
        cherry_tiles += amt
    elif tile == "O":
        orange_tiles += amt
    elif tile == "B":
        bell_tiles += amt
    elif tile == "M":
        money_tiles += amt

    return cherry_tiles, orange_tiles, bell_tiles, money_tiles


def lookup_roll_probability(tile, k):
    # Exact per-roll choice probability derived from all 1,296 4-die outcomes.
    base = TILE_PROBABILITIES.get(tile, 0.25)
    return base if k <= 1 else max(0.0, base ** k)


@lru_cache(maxsize=4096)
def completion_probability(tile, needed, trials, supply_available):
    if needed <= 0:
        return 1.0
    if needed > trials or needed > supply_available:
        return 0.0
    p = lookup_roll_probability(tile, 1)
    prob = 0.0
    for i in range(needed, trials + 1):
        prob += math.comb(trials, i) * (p ** i) * ((1.0 - p) ** (trials - i))
    return prob


def _board_to_tuple(board):
    """Convert 2D board list of lists to a tuple of tuples for hashing."""
    return tuple(tuple(row) for row in board)


def _clamped_supply_tuple(supply):
    """Return clamped (C, O, B, M) supply counts capped at 9 for EV caching."""
    return (
        min(supply.get('C', 0), 9),
        min(supply.get('O', 0), 9),
        min(supply.get('B', 0), 9),
        min(supply.get('M', 0), 9),
    )


_LINE_SPECS = tuple(
    (
        tuple(cells),
        len(cells),
        tuple(
            (k, tuple(range(start_idx, start_idx + k)))
            for k in range(3, len(cells) + 1)
            for start_idx in range(len(cells) - k + 1)
        ),
    )
    for _, cells in LINES
)
_DISCOUNT_WEIGHTS = (1.0, 0.60, 0.30)


@lru_cache(maxsize=8192)
def _evaluate_potential_score_cached(board_tuple, supply_tuple):
    """
    Memoized internal evaluation function for board potential score.
    Uses tuple representations of board and clamped supply for high cache hit rate.
    """
    board = board_tuple
    supply = {
        'C': supply_tuple[0],
        'O': supply_tuple[1],
        'B': supply_tuple[2],
        'M': supply_tuple[3],
    }

    actual_score, _, _, counts = score_board_and_counts(board)
    empty_cells = empty_cells_count(board)

    trials = empty_cells if empty_cells < 14 else 14
    line_evs = []

    for cells, L, windows in _LINE_SPECS:
        t = tuple(board[r][c] for r, c in cells)
        if L == 3:
            current_line_score = _score_line_3(t[0], t[1], t[2])
        elif L == 4:
            current_line_score = _score_line_4(t[0], t[1], t[2], t[3])
        else:
            current_line_score, _ = _score_line_5(t[0], t[1], t[2], t[3], t[4])

        best_line_ev = 0.0

        for k, win_indices in windows:
            target_tile = None
            placed = 0
            mixed = False
            for idx in win_indices:
                cell_tile = t[idx]
                if cell_tile != '_':
                    if target_tile is None:
                        target_tile = cell_tile
                    elif cell_tile != target_tile:
                        mixed = True
                        break
                    placed += 1

            if not mixed and target_tile is not None:
                needed = k - placed
                sup = supply[target_tile]
                if needed > 0 and empty_cells >= needed and sup >= needed:
                    delta = LINE_SCORES[target_tile][k] - current_line_score
                    if delta > 0:
                        ev = delta * completion_probability(target_tile, needed, trials, sup)
                        if ev > best_line_ev:
                            best_line_ev = ev

        if best_line_ev > 0:
            line_evs.append(best_line_ev)

    line_evs.sort(reverse=True)
    line_potential = sum(ev * w for ev, w in zip(line_evs, _DISCOUNT_WEIGHTS))

    rack_bonus_ev = 0.0
    for tile_key, cnt in counts.items():
        sup = supply[tile_key]
        avail = empty_cells if empty_cells < sup else sup
        max_possible = cnt + avail

        if max_possible >= 9 and cnt < 9:
            needed = 9 - cnt
            base = 100 - (70 if cnt == 8 else (50 if cnt == 7 else 0))
            rack_bonus_ev += base * completion_probability(tile_key, needed, trials, avail)
        elif max_possible >= 8 and cnt < 8:
            needed = 8 - cnt
            base = 70 - (50 if cnt == 7 else 0)
            rack_bonus_ev += base * completion_probability(tile_key, needed, trials, avail)
        elif max_possible >= 7 and cnt < 7:
            needed = 7 - cnt
            rack_bonus_ev += 50 * completion_probability(tile_key, needed, trials, avail)

    pit_tile = board[5][5]
    if pit_tile != '_':
        pit_val = TILE_BASE_VALUES.get(pit_tile, 20) * 0.20
    else:
        pit_val = 25.0

    return actual_score + line_potential + rack_bonus_ev + pit_val


def evaluate_potential_score(board, supply, opponent_boards=None, alpha=BOT_DEFENSE_ALPHA):
    """
    External interface to evaluate potential score with memoization.
    Converts mutable inputs to immutable tuples for caching.
    """
    board_tuple = _board_to_tuple(board)
    supply_tuple = _clamped_supply_tuple(supply)
    return _evaluate_potential_score_cached(board_tuple, supply_tuple)


def _estimate_board_ev(board, supply):
    # Wrapper to avoid opponent feedback; uses internal pieces of evaluate_potential_score without opponent term
    return evaluate_potential_score(board, supply, opponent_boards=None, alpha=0.0)


def get_possible_pit_actions(board, choices, supply, empty):
    """Return possible pit actions given the current board, roll choices, supply, and whether pit is allowed this turn.
    Actions are tuples:
      - ('KEEP',)
      - ('REMOVE',)
      - ('USE', col) for each valid column
      - ('SWAP', tile) for each rolled tile that is available in supply
    If pit is empty or not allowed, return [None] to indicate no pit action.
    """
    pit_tile = board[5][5]
    if pit_tile == '_' or not empty:
        return [None]

    actions = [('KEEP',), ('REMOVE',)]

    try:
        valid_cols = get_valid_cols(board)
    except (ValueError, TypeError):
        valid_cols = []
    for col in valid_cols:
        actions.append(('USE', col))

    for t in set(choices):
        if supply.get(t, 0) > 0:
            actions.append(('SWAP', t))

    return actions


def find_best_play(board, choices, doubles, empty, supply, all_boards=None, alpha=BOT_DEFENSE_ALPHA):
    best_eval = -1e9
    best_play = None
    best_final_board = None
    best_final_supply = None

    opps = [rb for rb in globals().get('rack', []) if rb is not board] if all_boards is None else [
        rb for rb in all_boards if rb is not board]

    unique_choices = list(dict.fromkeys(choices))
    has_tile_choice = len(unique_choices) > 1 or (empty and board[5][5] != '_')
    sensitivity = {t: 0.0 for t in TILE_ORDER}
    if alpha > 0 and opps and has_tile_choice:
        opp_base_evs = [_estimate_board_ev(ob, supply) for ob in opps]
        for t in TILE_ORDER:
            if supply.get(t, 0) > 0:
                s_less = supply.copy()
                s_less[t] -= 1
                delta = 0.0
                for ob, base_ev in zip(opps, opp_base_evs):
                    delta += max(0.0, base_ev - _estimate_board_ev(ob, s_less))
                sensitivity[t] = delta

    pit_actions = get_possible_pit_actions(board, choices, supply, empty)

    for pit_act in pit_actions:
        b1 = copy_board(board)
        s1 = supply.copy()

        if pit_act is not None:
            act_type = pit_act[0]
            if act_type == 'KEEP':
                pass
            elif act_type == 'REMOVE':
                pt = b1[5][5]
                b1[5][5] = '_'
                s1[pt] = s1.get(pt, 0) + 1
            elif act_type == 'USE':
                col = pit_act[1]
                pt = b1[5][5]
                b1[5][5] = '_'
                ok, _, _ = drop_tile(b1, col, pt)
                if not ok:
                    continue
            elif act_type == 'SWAP':
                tile = pit_act[1]
                pt = b1[5][5]
                b1[5][5] = tile
                s1[pt] = s1.get(pt, 0) + 1
                s1[tile] -= 1

        if pit_act is not None and pit_act[0] == 'SWAP':
            num_placements = 1 if doubles else 0
        else:
            num_placements = 2 if doubles else 1

        if num_placements == 0:
            val = evaluate_potential_score(b1, s1, opponent_boards=opps, alpha=alpha)
            if val > best_eval:
                best_eval = val
                best_play = (pit_act, [])
                best_final_board = b1
                best_final_supply = s1

        elif num_placements == 1:
            if empty_cells_count(b1) == 0:
                val = evaluate_potential_score(b1, s1, opponent_boards=opps, alpha=alpha)
                if val > best_eval:
                    best_eval = val
                    best_play = (pit_act, [])
                    best_final_board = b1
                    best_final_supply = s1
            else:
                valid_cols = get_valid_cols(b1)
                valid_choices = [t for t in unique_choices if s1.get(t, 0) > 0]
                if not valid_choices or not valid_cols:
                    val = evaluate_potential_score(b1, s1, opponent_boards=opps, alpha=alpha)
                    if val > best_eval:
                        best_eval = val
                        best_play = (pit_act, [])
                        best_final_board = b1
                        best_final_supply = s1
                else:
                    for t in valid_choices:
                        for col in valid_cols:
                            b2 = copy_board(b1)
                            s2 = s1.copy()
                            ok, _, _ = drop_tile(b2, col, t)
                            if ok:
                                s2[t] -= 1
                                tb = 0.001 * TILE_BASE_VALUES.get(t, 0)
                                val = evaluate_potential_score(b2, s2, opponent_boards=opps, alpha=alpha) + alpha * sensitivity.get(t, 0.0) + tb
                                if val > best_eval:
                                    best_eval = val
                                    best_play = (pit_act, [(t, col)])
                                    best_final_board = b2
                                    best_final_supply = s2

        elif num_placements == 2:
            if empty_cells_count(b1) == 0:
                val = evaluate_potential_score(b1, s1, opponent_boards=opps, alpha=alpha)
                if val > best_eval:
                    best_eval = val
                    best_play = (pit_act, [])
                    best_final_board = b1
                    best_final_supply = s1
            else:
                valid_cols_1 = get_valid_cols(b1)
                valid_choices_1 = [t for t in unique_choices if s1.get(t, 0) > 0]
                if not valid_choices_1 or not valid_cols_1:
                    val = evaluate_potential_score(b1, s1, opponent_boards=opps, alpha=alpha)
                    if val > best_eval:
                        best_eval = val
                        best_play = (pit_act, [])
                        best_final_board = b1
                        best_final_supply = s1
                else:
                    seen_unordered = set()
                    for t1 in valid_choices_1:
                        for col1 in valid_cols_1:
                            b2 = copy_board(b1)
                            s2 = s1.copy()
                            ok1, _, _ = drop_tile(b2, col1, t1)
                            if not ok1:
                                continue
                            s2[t1] -= 1

                            if empty_cells_count(b2) == 0:
                                val = evaluate_potential_score(b2, s2, opponent_boards=opps, alpha=alpha) + alpha * sensitivity.get(t1, 0.0)
                                if val > best_eval:
                                    best_eval = val
                                    best_play = (pit_act, [(t1, col1)])
                                    best_final_board = b2
                                    best_final_supply = s2
                            else:
                                valid_cols_2 = get_valid_cols(b2)
                                valid_choices_2 = [t for t in unique_choices if s2.get(t, 0) > 0]
                                if not valid_choices_2 or not valid_cols_2:
                                    val = evaluate_potential_score(b2, s2, opponent_boards=opps, alpha=alpha) + alpha * sensitivity.get(t1, 0.0)
                                    if val > best_eval:
                                        best_eval = val
                                        best_play = (pit_act, [(t1, col1)])
                                        best_final_board = b2
                                        best_final_supply = s2
                                else:
                                    for t2 in valid_choices_2:
                                        for col2 in valid_cols_2:
                                            if col1 != col2:
                                                pair_key = ((col1, t1), (col2, t2)) if col1 < col2 else ((col2, t2), (col1, t1))
                                                if pair_key in seen_unordered:
                                                    continue
                                                seen_unordered.add(pair_key)
                                            b3 = copy_board(b2)
                                            s3 = s2.copy()
                                            ok2, _, _ = drop_tile(b3, col2, t2)
                                            if ok2:
                                                s3[t2] -= 1
                                                tb = 0.001 * (TILE_BASE_VALUES.get(t1, 0) + TILE_BASE_VALUES.get(t2, 0))
                                                val = evaluate_potential_score(b3, s3, opponent_boards=opps, alpha=alpha) + alpha * (
                                                        sensitivity.get(t1, 0.0) + sensitivity.get(t2, 0.0)) + tb
                                                if val > best_eval:
                                                    best_eval = val
                                                    best_play = (pit_act, [(t1, col1), (t2, col2)])
                                                    best_final_board = b3
                                                    best_final_supply = s3

    return best_play, best_eval, best_final_board, best_final_supply


def auto_play(player, rack, preferences, round, choices, valid_cols, doubles, h_jkpt, d_jkpt, roll, empty, cherry_tiles, orange_tiles, bell_tiles, money_tiles, interactive=True, silent=False):
    current_supply = {
        'C': cherry_tiles,
        'O': orange_tiles,
        'B': bell_tiles,
        'M': money_tiles,
    }
    board = rack[player - 1]

    best_play, best_eval, best_final_board, best_final_supply = find_best_play(
        board, choices, doubles, empty, current_supply, all_boards=rack
    )

    LOGGER.debug(f"robot player {player} selected play: {best_play} with eval score: {best_eval:.2f}")

    show_live = (not interactive) and (not silent)
    bot_actions = []

    if show_live:
        roll_line = f"🤖 Player {player} rolls {format_tiles(roll)} resulting in {format_tiles(choices)}."
        bot_actions.append(roll_line)
        print(roll_line)
        roll_note = describe_roll(roll, choices, doubles, empty, pit_tile=board[5][5])
        if roll_note:
            if doubles:
                sound_bell()
            bot_actions.append(roll_note)
            print(roll_note)
        print()
        bot_pause()

    if best_play is not None:
        pit_act, placements = best_play

        if pit_act is not None:
            act_type = pit_act[0]
            if act_type == 'REMOVE':
                pt = rack[player - 1][5][5]
                cherry_tiles, orange_tiles, bell_tiles, money_tiles = transact(
                    pt, 'POSITIVE', cherry_tiles, orange_tiles, bell_tiles, money_tiles
                )
                rack[player - 1][5][5] = '_'
                if silent:
                    pass
                elif interactive:
                    sound_bell()
                    print()
                    _wait_for_enter(f"Player {player} empties pit tile. ")
                else:
                    sound_bell()
                    msg = f"🤖 Player {player} removed Pit tile [{format_tile(pt)}]."
                    bot_actions.append(msg)
                    (h_jkpt, d_jkpt) = print_rack(
                        h_jkpt, d_jkpt, round, player,
                        cherry_tiles, orange_tiles, bell_tiles, money_tiles,
                        last_action=bot_actions,
                    )
                    bot_pause()
            elif act_type == 'USE':
                col = pit_act[1]
                pt = rack[player - 1][5][5]
                rack[player - 1][5][5] = '_'
                ok, r, c = drop_tile(rack[player - 1], col, pt)
                if silent:
                    pass
                elif interactive:
                    sound_bell()
                    print()
                    _wait_for_enter(f"Player {player} plays pit tile. ")
                elif ok:
                    sound_bell()
                    msg = f"🤖 Player {player} used Pit tile [{format_tile(pt)}] in Column {col} (Row {r})."
                    bot_actions.append(msg)
                    (h_jkpt, d_jkpt) = print_rack(
                        h_jkpt, d_jkpt, round, player,
                        cherry_tiles, orange_tiles, bell_tiles, money_tiles,
                        last_action=bot_actions,
                    )
                    bot_pause()
            elif act_type == 'SWAP':
                tile = pit_act[1]
                pt = rack[player - 1][5][5]
                cherry_tiles, orange_tiles, bell_tiles, money_tiles = transact(
                    pt, 'POSITIVE', cherry_tiles, orange_tiles, bell_tiles, money_tiles
                )
                rack[player - 1][5][5] = tile
                cherry_tiles, orange_tiles, bell_tiles, money_tiles = transact(
                    tile, 'NEGATIVE', cherry_tiles, orange_tiles, bell_tiles, money_tiles
                )
                if silent:
                    pass
                elif interactive:
                    sound_bell()
                    print()
                    _wait_for_enter(f"Player {player} swaps pit tile. ")
                else:
                    sound_bell()
                    msg = f"🤖 Player {player} swapped Pit tile [{format_tile(pt)}] with rolled [{format_tile(tile)}]."
                    bot_actions.append(msg)
                    (h_jkpt, d_jkpt) = print_rack(
                        h_jkpt, d_jkpt, round, player,
                        cherry_tiles, orange_tiles, bell_tiles, money_tiles,
                        last_action=bot_actions,
                    )
                    bot_pause()
        for tile, col in placements:
            ok, r, c = drop_tile(rack[player - 1], col, tile)
            if ok:
                cherry_tiles, orange_tiles, bell_tiles, money_tiles = transact(
                    tile, 'NEGATIVE', cherry_tiles, orange_tiles, bell_tiles, money_tiles
                )
                LOGGER.debug(f"Player {player} placed {tile} in column {col} at ({r}, {c})")
                if show_live:
                    loc = "Pit" if col == 6 else f"Column {col} (Row {r})"
                    msg = f"🤖 Player {player} placed [{format_tile(tile)}] in {loc}."
                    bot_actions.append(msg)
                    (h_jkpt, d_jkpt) = print_rack(
                        h_jkpt, d_jkpt, round, player,
                        cherry_tiles, orange_tiles, bell_tiles, money_tiles,
                        last_action=bot_actions,
                    )
                    bot_pause()

    if show_live and not placements and (best_play is None or best_play[0] is None or best_play[0][0] == 'KEEP'):
        (h_jkpt, d_jkpt) = print_rack(
            h_jkpt, d_jkpt, round, player,
            cherry_tiles, orange_tiles, bell_tiles, money_tiles,
            last_action=bot_actions,
        )

    valid_cols = get_valid_cols(rack[player - 1])
    return valid_cols, rack, preferences, h_jkpt, d_jkpt, cherry_tiles, orange_tiles, bell_tiles, money_tiles


def high_scores(scope, player, score, num_players, round):
    if player == 1:
        user_name = getpass.getuser()
    else:
        user_name = "Player " + str(player)

    scores_path = ensure_high_scores_file()
    qualified, rank, message = record_high_score(
        scope, user_name, score, num_players, scores_path=scores_path
    )
    if qualified:
        sound_bell()
        print()
        print(message)
        LOGGER.info(f"{user_name} set rank #{rank} {scope} score: {score}")
    elif message:
        print()
        print(message)
        print(f"Your score must beat this score to be recognized as a new high {scope.lower()} score.")


def simulate_game(num_players=4, starting_player=None):
    """Simulate a single 3-round game of Jackpot with robot players head-to-head."""
    game, player_bonus, first_player = initialize_game(num_players)
    if starting_player is not None:
        first_player = starting_player
    current_player = first_player

    total_h_jackpots = 0
    total_d_jackpots = 0
    depleted = {'C': 0, 'O': 0, 'B': 0, 'M': 0}
    total_turns = 0

    for rnd in range(1, 4):
        rack = initialize_rack(num_players)
        h_jkpt, d_jkpt, cont_round, preferences, c, o, b, m = initialize_round(num_players)
        round_h = {p: False for p in range(num_players)}
        round_d = {p: False for p in range(num_players)}

        continue_round = any(cont_round.values())

        while continue_round:
            if empty_cells_count(rack[current_player - 1]) > 0:
                total_turns += 1
                roll, choices, doubles, empty = roll_dice()
                valid_cols = get_valid_cols(rack[current_player - 1])

                valid_cols, rack, preferences, h_jkpt, d_jkpt, c, o, b, m = auto_play(
                    current_player, rack, preferences, rnd, choices, valid_cols,
                    doubles, h_jkpt, d_jkpt, roll, empty, c, o, b, m,
                    interactive=False, silent=True
                )

                score, has_h, has_d = score_board(rack[current_player - 1])
                game[current_player - 1][rnd - 1] = score
                if has_h and not round_h[current_player - 1]:
                    round_h[current_player - 1] = True
                    total_h_jackpots += 1
                if has_d and not round_d[current_player - 1]:
                    round_d[current_player - 1] = True
                    total_d_jackpots += 1

                if c == 0:
                    depleted['C'] += 1
                if o == 0:
                    depleted['O'] += 1
                if b == 0:
                    depleted['B'] += 1
                if m == 0:
                    depleted['M'] += 1
            else:
                cont_round[current_player - 1] = False

            current_player = 1 if current_player == num_players else current_player + 1
            continue_round = any(cont_round.values())

        round_scores = [game[p][rnd - 1] for p in range(num_players)]
        high_score = max(round_scores)
        bonus_val = BONUS_SCORE[rnd - 1]
        for p in range(num_players):
            if game[p][rnd - 1] == high_score:
                player_bonus[p][rnd - 1] = bonus_val

    totals = {}
    for p in range(num_players):
        totals[p + 1] = sum(game[p]) + sum(player_bonus[p])

    max_tot = max(totals.values())
    winners = [p for p, tot in totals.items() if tot == max_tot]

    return {
        'starting_player': first_player,
        'winners': winners,
        'totals': totals,
        'game_scores': game,
        'bonuses': player_bonus,
        'jackpots': {'H': total_h_jackpots, 'D': total_d_jackpots},
        'depleted': depleted,
        'turns': total_turns
    }


def simulate_tournament(num_games=100, num_players=4, seed=None):
    """Run a tournament of N simulated games and aggregate statistical metrics."""
    if seed is not None:
        random.seed(seed)

    start_time = datetime.now()
    wins = {p: 0.0 for p in range(1, num_players + 1)}
    start_wins = {p: 0.0 for p in range(1, num_players + 1)}
    start_counts = {p: 0 for p in range(1, num_players + 1)}
    player_scores = {p: [] for p in range(1, num_players + 1)}
    all_game_scores = []
    all_round_scores = []
    total_h_jackpots = 0
    total_d_jackpots = 0
    depletion_counts = {'C': 0, 'O': 0, 'B': 0, 'M': 0}
    total_turns = 0
    ties = 0

    for i in range(num_games):
        start_p = (i % num_players) + 1
        res = simulate_game(num_players, starting_player=start_p)

        start_counts[start_p] += 1
        winners = res['winners']
        if len(winners) > 1:
            ties += 1
        for w in winners:
            wins[w] += 1.0 / len(winners)
            if w == start_p:
                start_wins[start_p] += 1.0 / len(winners)

        for p, score in res['totals'].items():
            player_scores[p].append(score)
            all_game_scores.append(score)

        for p in range(num_players):
            for rnd_idx in range(3):
                all_round_scores.append(res['game_scores'][p][rnd_idx])

        total_h_jackpots += res['jackpots']['H']
        total_d_jackpots += res['jackpots']['D']
        for k in depletion_counts:
            depletion_counts[k] += res['depleted'][k]
        total_turns += res['turns']

    duration = (datetime.now() - start_time).total_seconds()

    return {
        'num_games': num_games,
        'num_players': num_players,
        'duration_seconds': duration,
        'wins': wins,
        'start_counts': start_counts,
        'start_wins': start_wins,
        'player_scores': player_scores,
        'all_game_scores': all_game_scores,
        'all_round_scores': all_round_scores,
        'total_h_jackpots': total_h_jackpots,
        'total_d_jackpots': total_d_jackpots,
        'depletion_counts': depletion_counts,
        'total_turns': total_turns,
        'ties': ties,
    }


def print_simulation_report(stats):
    """Print an analytical report from tournament simulation statistics."""
    N = stats['num_games']
    P = stats['num_players']
    dur = stats['duration_seconds']
    speed = N / dur if dur > 0 else 0

    print("=" * 68)
    print("                    JACKPOT TOURNAMENT SIMULATION REPORT            ")
    print("=" * 68)
    print(f"Games Simulated: {N} | Players per Game: {P} | Duration: {dur:.2f}s ({speed:.1f} games/sec)")
    print("-" * 68)

    print("\n[PLAYER PERFORMANCE BY SEAT]")
    print(f"{'Seat':<10} {'Wins':>6}  {'Win Rate':>9}  {'Avg Score':>10}  {'Min':>6}  {'Max':>6}")
    print("-" * 55)
    for p in range(1, P + 1):
        scores = stats['player_scores'][p]
        w = stats['wins'][p]
        w_rate = (w / N) * 100
        avg_s = sum(scores) / len(scores) if scores else 0
        min_s = min(scores) if scores else 0
        max_s = max(scores) if scores else 0
        print(f"Player {p:<3} {w:>6.1f}  {w_rate:>8.1f}%  {avg_s:>10.1f}  {min_s:>6}  {max_s:>6}")

    print("\n[FIRST-PLAYER ADVANTAGE]")
    print(f"{'Started As':<12} {'Times Started':>14} {'Wins When Starting':>19} {'Win %':>8}")
    print("-" * 57)
    for p in range(1, P + 1):
        sc = stats['start_counts'][p]
        sw = stats['start_wins'][p]
        sw_rate = (sw / sc * 100) if sc > 0 else 0
        print(f"Player {p:<5} {sc:>14} {sw:>19.1f} {sw_rate:>7.1f}%")

    print("\n[SCORE & GAMEPLAY METRICS]")
    all_scores = stats['all_game_scores']
    all_rounds = stats['all_round_scores']
    avg_game = sum(all_scores) / len(all_scores) if all_scores else 0
    avg_round = sum(all_rounds) / len(all_rounds) if all_rounds else 0
    max_round = max(all_rounds) if all_rounds else 0
    avg_turns = stats['total_turns'] / N if N > 0 else 0

    print(f"Overall Average Game Score : {avg_game:.1f}")
    print(f"Overall Average Round Score: {avg_round:.1f} (Max Round: {max_round})")
    print(f"Average Turns per Game     : {avg_turns:.1f}")
    print(f"Tied Games                 : {stats['ties']} ({(stats['ties'] / N * 100):.1f}%)")
    print(f"Horizontal Jackpots Hit    : {stats['total_h_jackpots']} ({stats['total_h_jackpots'] / N:.2f}/game)")
    print(f"Diagonal Jackpots Hit      : {stats['total_d_jackpots']} ({stats['total_d_jackpots'] / N:.2f}/game)")

    print("\n[TILE SUPPLY DEPLETION FREQUENCY]")
    for tile_name, key in [('Cherry', 'C'), ('Orange', 'O'), ('Bell', 'B'), ('Money', 'M')]:
        dep_cnt = stats['depletion_counts'][key]
        print(f"  {tile_name:<8} depleted in {dep_cnt} turns across {N} games")
    print("=" * 68)


def colorize(tiles):
    sys.stdout.write(format_tiles(tiles))
    sys.stdout.flush()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Jackpot - Milton Bradley dice & rack board game")
    parser.add_argument(
        "-s", "--simulate", type=int, default=None, metavar="N",
        help="Run N simulated AI games head-to-head and display summary report"
    )
    parser.add_argument(
        "-p", "--players", type=int, choices=[2, 3, 4], default=4,
        help="Number of players for simulation (2-4, default: 4)"
    )
    parser.add_argument(
        "--seed", type=int, default=None,
        help="Optional random seed for simulation"
    )
    parser.add_argument(
        "-l", "--leaderboard", action="store_true",
        help="Display top high score leaderboards and exit"
    )
    parser.add_argument(
        "--bot-turn-pause", type=float, default=None,
        help="Override end-of-turn pause for bot players in seconds (0 to disable)"
    )

    args = parser.parse_args()

    if args.bot_turn_pause is not None:
        try:
            BOT_TURN_PAUSE_SECONDS = float(args.bot_turn_pause)
            LOGGER.info(f"Overriding bot turn pause to {BOT_TURN_PAUSE_SECONDS} seconds via CLI")
        except (ValueError, TypeError):
            LOGGER.warning("Invalid --bot-turn-pause value; keeping configured botTurnPause")

    if args.leaderboard:
        clear_screen()
        print_leaderboard()
        sys.exit(0)

    if args.simulate is not None:
        if args.simulate <= 0:
            print("Error: --simulate must be a positive integer.")
            sys.exit(1)
        stats = simulate_tournament(num_games=args.simulate, num_players=args.players, seed=args.seed)
        print_simulation_report(stats)
        sys.exit(0)

    # MAIN PROGRAM
    play_again = True

    try:
        # game loop
        while play_again:
            clear_screen()
            LOGGER.info(f"Starting game with log level {active_level.name}")
            num_players = None
            while num_players is None:
                try:
                    raw_players = _read_input("Enter number of players (2 - 4, or Q to quit): ", allow_quit=True).strip()
                    print()
                    if raw_players not in ("2", "3", "4"):
                        sound_bell()
                        LOGGER.warning(f"Invalid players input: {raw_players}")
                    else:
                        num_players = int(raw_players)
                        LOGGER.info(f"Players selected: {num_players}")
                except QuitGame:
                    play_again = False
                    print("\nThank you for playing!\n")
                    break
                except EOFError:
                    play_again = False
                    break
                except Exception as e:
                    LOGGER.error(f"Error reading number of players input: {e}")
                    sound_bell()
            if not play_again:
                break

            game, player_bonus, player = initialize_game(num_players)
            forfeit = False
            last_round = 1
            last_supply = INITIAL_SUPPLY.copy()

            try:
                if not _wait_for_enter(f"Player {player} goes first! Press <Enter> to continue (or Q to quit): "):
                    break
                LOGGER.info(f"Player {player} will go first")

                # round loop
                for round in range(1, 4):
                    if forfeit:
                        break
                    last_round = round
                    rack = initialize_rack(num_players)
                    (h_jkpt, d_jkpt, cont_round, preferences, cherry_tiles, orange_tiles, bell_tiles, money_tiles) = initialize_round(num_players)
                    LOGGER.info(f"Round {round} start. Supply C={cherry_tiles}, O={orange_tiles}, B={bell_tiles}, M={money_tiles}. Starting player: {player}")
                    continue_round = any(cont_round.values())

                    # player loop
                    while continue_round and not forfeit:
                        if empty_cells(player) > 0:
                            (h_jkpt, d_jkpt) = print_rack(h_jkpt, d_jkpt, round, player, cherry_tiles, orange_tiles, bell_tiles, money_tiles)
                            if player == 1:
                                if not _wait_for_enter(f"Player {player}, press <Enter> to roll dice (or Q to quit): "):
                                    forfeit = True
                                    break
                                print()

                            (roll, choices, doubles, empty) = roll_dice()
                            LOGGER.info(f"Player {player} rolled {roll}; choices={choices}; doubles={doubles}; pitEmpty={empty}")
                            valid_cols = col_choices(player)
                            if player == 1:
                                print(f"Your roll: {format_tiles(roll)}\n")
                                roll_note = describe_roll(roll, choices, doubles, empty, pit_tile=rack[player - 1][5][5])
                                if roll_note:
                                    if doubles:
                                        sound_bell()
                                    print(f"{roll_note}\n")
                                num_plays = 2 if doubles else 1

                                swap = False
                                if rack[player-1][5][5] != '_' and empty:
                                    sound_bell()
                                    print("You have the option to play or remove the pit tile!\n")
                                    valid_cols, h_jkpt, d_jkpt, swap, cherry_tiles, orange_tiles, bell_tiles, money_tiles = handle_pit_action(
                                        player, round, choices, valid_cols, h_jkpt, d_jkpt, roll, swap,
                                        cherry_tiles, orange_tiles, bell_tiles, money_tiles, doubles=doubles)
                                    if swap:
                                        num_plays -= 1
                                        swap = False

                                play_cnt = 1
                                while play_cnt <= num_plays:
                                    if empty_cells(player) == 0:
                                        play_cnt += 1
                                    elif empty_cells(player) > 0:
                                        if num_plays > 1:
                                            print(f"Doubles — placement {play_cnt} of {num_plays} (Roll: {format_tiles(roll)})\n")
                                        undo = True
                                        while undo:
                                            valid_cols, undo, cherry_tiles, orange_tiles, bell_tiles, money_tiles = select_tiles(
                                                player, round, choices, valid_cols, doubles, h_jkpt, d_jkpt,
                                                roll, swap, cherry_tiles, orange_tiles, bell_tiles, money_tiles)
                                        play_cnt += 1
                            else:
                                valid_cols, rack, preferences, h_jkpt, d_jkpt, cherry_tiles, orange_tiles, bell_tiles, money_tiles = auto_play(
                                    player, rack, preferences, round, choices, valid_cols, doubles,
                                    h_jkpt, d_jkpt, roll, empty, cherry_tiles, orange_tiles, bell_tiles, money_tiles,
                                    interactive=False, silent=False)

                            if player == 1:
                                if not _wait_for_enter(f"End of turn, player {player}. Press <Enter> to continue (or Q to quit): "):
                                    forfeit = True
                                    break
                            else:
                                bot_turn_pause()
                                print()
                            print()
                        else:
                            LOGGER.info(f"Player {player} has no empty cells; ending participation in this round")
                            cont_round[player - 1] = False
                        player = 1 if player == num_players else player + 1
                        continue_round = any(cont_round.values())

                    last_supply = {
                        'C': cherry_tiles,
                        'O': orange_tiles,
                        'B': bell_tiles,
                        'M': money_tiles,
                    }
                    if forfeit:
                        break

                    sound_bell()
                    print(f"End of round {round}.\n")
                    round_scores = {plr: game[plr - 1][round - 1] for plr in range(1, len(game) + 1)}
                    high_score = max(round_scores.values())
                    high_player = [k for k, v in round_scores.items() if v == high_score]
                    bonus_val = BONUS_SCORE[round - 1]
                    for x in high_player:
                        player_bonus[x - 1][round - 1] = bonus_val
                    if len(high_player) == 1:
                        print(f"The round {round} high round bonus of {bonus_val} goes to player {high_player[0]}.")
                        LOGGER.info(f"Round {round} high round bonus {bonus_val} awarded to player {high_player[0]}")
                    else:
                        winners_str = ", ".join(str(p) for p in high_player)
                        print(f"The round {round} high round bonus of {bonus_val} goes to players [{winners_str}].")
                        LOGGER.info(f"Round {round} high round bonus {bonus_val} awarded to players {high_player}")
                    for x in high_player:
                        high_scores("ROUND", int(x), high_score, num_players, round - 1)
                    print()
                    if not _wait_for_enter("Press <Enter> to update the score and continue (or Q to quit): "):
                        forfeit = True
                        break
                    forfeit = score_rack(round, rack, game, player_bonus, forfeit, supply=last_supply)
            except (QuitGame, EOFError):
                forfeit = True

            sound_bell()
            if not forfeit:
                score_rack(last_round, rack, game, player_bonus, True, supply=last_supply)
            print()
            print("Game Over.\n")
            if not forfeit:
                total = [sum(game[plr]) + sum(player_bonus[plr]) for plr in range(len(game))]
                high_score = max(total)
                high_player = [k for k, t in enumerate(total) if t == high_score]
                if len(high_player) == 1:
                    print(f"The winner is player {high_player[0] + 1} with {high_score} points!")
                    LOGGER.info(f"Game winner: player {high_player[0] + 1} with {high_score} points")
                else:
                    winner_nums = [str(p + 1) for p in high_player]
                    if len(winner_nums) == 2:
                        joined = f"{winner_nums[0]} and {winner_nums[1]}"
                    else:
                        joined = ", ".join(winner_nums[:-1]) + f", and {winner_nums[-1]}"
                    print(f"The winners are players {joined} with {high_score} points!")
                    LOGGER.info(f"Game winners: players {joined} with {high_score} points")
                for p_idx in high_player:
                    high_scores("GAME", int(p_idx) + 1, high_score, num_players, last_round - 1)
                print()

                # --- Removed added full racks heading and duplicate racks display ---
                # The racks are displayed already sufficiently in print_rack and score_rack

            else:
                print("Game forfeited.\n")
            again_input_err = True
            while again_input_err:
                try:
                    again_yn = input("Would you like to play again? (Y/N) ").strip().upper()
                except EOFError:
                    play_again = False
                    break
                except Exception as e:
                    LOGGER.error(f"Error reading play again input: {e}")
                    sound_bell()
                    continue
                if again_yn == "Y":
                    again_input_err = False
                    print()
                elif again_yn in ("N", "Q"):
                    again_input_err = False
                    play_again = False
                    print("\nThank you for playing!\n")
                else:
                    sound_bell()
                    print()
    except KeyboardInterrupt:
        print("\n\nThank you for playing!\n")

