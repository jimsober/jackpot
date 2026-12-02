#!/usr/bin/env python3

from shared_logger import get_logger
from scoring import (
    clear_screen,
    create_empty_board,
    format_tile,
    score_board,
    sound_bell,
)

LOGGER = get_logger("stackpot")


def initialize_game(num_players):
    return {i: [0, 0, 0] for i in range(num_players)}


def initialize_board(num_players):
    return [create_empty_board() for _ in range(num_players)]


def board_score(player, board):
    return score_board(board[player - 1])


def print_board(round_num, player, board, game):
    clear_screen()
    player_board = board[player - 1]
    lines = ["1 2 3 4 5 | Pit"]
    for row in range(1, 6):
        cells = player_board[row]
        if row == 5:
            main_cells = " ".join(format_tile(c) for c in cells[:5])
            pit_cell = format_tile(cells[5])
            lines.append(f"{main_cells} | {pit_cell}")
        else:
            lines.append(" ".join(format_tile(c) for c in cells))
    print("\n".join(lines))
    print()
    score, jackpot_H, jackpot_D = board_score(player, board)
    game[player - 1][round_num - 1] = score
    print(f"Score: {score}")
    if jackpot_H:
        print("Horizontal Jackpot!")
    if jackpot_D:
        print("Diagonal Jackpot!")
    print()


if __name__ == '__main__':
    play_again = True
    try:
        while play_again:
            clear_screen()
            game = initialize_game(1)
            board = initialize_board(1)
            print_board(1, 1, board, game)
            quit_requested = False
            for row in range(5, 0, -1):
                for col in range(4, -1, -1):
                    if col < row:
                        while True:
                            try:
                                selection = input(f'Select a tile for Row {row}, Col {col + 1} [C, O, B, M] (or Q to quit): ').strip().upper()
                            except EOFError:
                                play_again = False
                                quit_requested = True
                                break
                            print()
                            if selection == 'Q':
                                play_again = False
                                quit_requested = True
                                print("Thank you for playing!\n")
                                break
                            if selection in ('C', 'O', 'B', 'M'):
                                board[0][row][col] = selection
                                break
                            sound_bell()
                        if quit_requested:
                            break
                        print_board(1, 1, board, game)
                if quit_requested:
                    break
            if quit_requested or not play_again:
                break
            sound_bell()
            print("Game Over.\n")
            print_board(1, 1, board, game)
            while True:
                try:
                    again_yn = input("Would you like to play again? (Y/N) ").strip().upper()
                except EOFError:
                    play_again = False
                    break
                if again_yn == "Y":
                    print()
                    break
                elif again_yn in ("N", "Q"):
                    play_again = False
                    print("\nThank you for playing!\n")
                    break
                else:
                    sound_bell()
                    print()
    except KeyboardInterrupt:
        print("\nThank you for playing!\n")
