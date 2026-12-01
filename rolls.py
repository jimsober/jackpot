#!/usr/bin/env python3
import ast
from collections import Counter
import csv
import os

from scoring import TILE_ORDER, evaluate_dice_roll

# This script enumerates all 1,296 possible outcomes of rolling four dice
# and can be used to derive exact per-roll probabilities of tile choices.

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
OUTPUT_FILE = os.path.join(SCRIPT_DIR, 'rolls_results.csv')


def generate_rolls_csv(output_file=OUTPUT_FILE):
    with open(output_file, 'w', newline='') as csvfile:
        filewriter = csv.writer(csvfile)
        filewriter.writerow(['dice', 'tile_choices', 'double_tiles', 'empty_pit'])

        for white_die1 in range(1, 7):
            for white_die2 in range(1, 7):
                for yellow_die1 in range(1, 7):
                    for yellow_die2 in range(1, 7):
                        dice, tile_choices, double_tiles, empty_pit = evaluate_dice_roll(
                            [white_die1, white_die2],
                            [yellow_die1, yellow_die2],
                        )
                        filewriter.writerow([dice, tile_choices, double_tiles, empty_pit])


# Also compute summary probabilities for at-least-one availability per roll
if __name__ == '__main__':
    generate_rolls_csv(OUTPUT_FILE)
    with open(OUTPUT_FILE, 'r', newline='') as f:
        r = csv.DictReader(f)
        counts = Counter()
        total = 0
        for row in r:
            total += 1
            choices = ast.literal_eval(row['tile_choices']) if row['tile_choices'].startswith('[') else []
            for t in set(choices):
                counts[t] += 1
        for t in TILE_ORDER:
            p = counts[t] / total if total else 0
            print(f"P(at least one {t} in roll choices) = {p:.6f}")
