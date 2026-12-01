#!/usr/bin/env python3
import csv
import itertools
import os

from shared_logger import get_logger
from scoring import create_empty_board, score_board

LOGGER = get_logger("racks")

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
OUTPUT_FILE = os.path.join(SCRIPT_DIR, 'racks_results.csv')


def create_board(result_string):
    board = [create_empty_board()]
    i = 0
    for row in range(1, 6):
        for col in range(0, 5):
            if col < row:
                board[0][row][col] = result_string[i]
                i += 1
    return board


def board_score(board):
    score, _, _ = score_board(board[0])
    return score


if __name__ == '__main__':
    with open(OUTPUT_FILE, 'w', newline='') as csvfile:
        filewriter = csv.writer(csvfile)
        filewriter.writerow(['score', 'board'])

        results = itertools.product('MBOC', repeat=15)
        counter = 0

        for result in results:
            result_string = ''.join(result)
            board = create_board(result_string)
            score = board_score(board)
            if score > 490:
                LOGGER.debug(f"High-scoring board found: score={score}")
                counter += 1
                filewriter.writerow([score, board])
