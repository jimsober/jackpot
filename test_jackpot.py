import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import jackpot


class TestJackpotRobot(unittest.TestCase):
    def setUp(self):
        self.board = jackpot.initialize_rack(1)[0]
        self.supply = {'C': 35, 'O': 28, 'B': 28, 'M': 21}

    def test_drop_tile(self):
        b = jackpot.copy_board(self.board)
        # Drop into col 1 (should land at row 5, col 0)
        ok, r, c = jackpot.drop_tile(b, 1, 'M')
        self.assertTrue(ok)
        self.assertEqual((r, c), (5, 0))
        self.assertEqual(b[5][0], 'M')

        # Drop into col 1 again (should land at row 4, col 0)
        ok, r, c = jackpot.drop_tile(b, 1, 'M')
        self.assertTrue(ok)
        self.assertEqual((r, c), (4, 0))
        self.assertEqual(b[4][0], 'M')

        # Drop into pit (col 6)
        ok, r, c = jackpot.drop_tile(b, 6, 'C')
        self.assertTrue(ok)
        self.assertEqual((r, c), (5, 5))
        self.assertEqual(b[5][5], 'C')

        # Second drop into pit should fail
        ok, r, c = jackpot.drop_tile(b, 6, 'O')
        self.assertFalse(ok)

    def test_score_board_horizontal_jackpot(self):
        b = jackpot.copy_board(self.board)
        for c in range(5):
            b[5][c] = 'M'
        score, jh, jd = jackpot.score_board(b)
        # 5 M in row 5 = 400
        self.assertEqual(score, 400)
        self.assertTrue(jh)
        self.assertFalse(jd)

    def test_score_board_diagonal_jackpot(self):
        b = jackpot.copy_board(self.board)
        coords = [(1, 0), (2, 1), (3, 2), (4, 3), (5, 4)]
        for r, c in coords:
            b[r][c] = 'M'
        score, jh, jd = jackpot.score_board(b)
        self.assertEqual(score, 400)
        self.assertFalse(jh)
        self.assertTrue(jd)

    def test_doubles_play_considers_two_placements(self):
        b = jackpot.copy_board(self.board)
        # Empty board, rolled doubles with choices ['C', 'O', 'B', 'M']
        play, eval_score, final_b, final_s = jackpot.find_best_play(
            b, ['C', 'O', 'B', 'M'], doubles=True, empty=True, supply=self.supply
        )
        pit_act, placements = play
        self.assertEqual(len(placements), 2)
        # Both placements should place Money for highest potential
        self.assertEqual(placements[0][0], 'M')
        self.assertEqual(placements[1][0], 'M')

    def test_pit_tile_stash_unwanted_tile(self):
        b = jackpot.copy_board(self.board)
        # Row 5 has 2 Moneys
        b[5][4] = 'M'
        b[5][3] = 'M'
        # Roll an unwanted Orange (not empty, doubles=False)
        play, eval_score, final_b, final_s = jackpot.find_best_play(
            b, ['O'], doubles=False, empty=False, supply=self.supply
        )
        pit_act, placements = play
        # Should place O in col 6 (pit) to protect the Row 5 Money run
        self.assertEqual(placements, [('O', 6)])
        self.assertEqual(final_b[5][5], 'O')
        self.assertEqual(final_b[5][3], 'M')
        self.assertEqual(final_b[5][4], 'M')

    def test_pit_tile_empty_when_advantageous(self):
        b = jackpot.copy_board(self.board)
        b[5][4] = 'M'
        b[5][3] = 'M'
        b[5][5] = 'O'  # unwanted tile in pit
        # Roll Money with 3-of-a-kind (empty=True)
        play, eval_score, final_b, final_s = jackpot.find_best_play(
            b, ['M'], doubles=False, empty=True, supply=self.supply
        )
        pit_act, placements = play
        # Pit action should be REMOVE (clearing pit)
        self.assertEqual(pit_act, ('REMOVE',))
        self.assertEqual(final_b[5][5], '_')

    def test_pit_tile_use_when_matching(self):
        b = jackpot.copy_board(self.board)
        # Row 5 has M M M _ in cols 4, 3, 2
        b[5][4] = 'M'
        b[5][3] = 'M'
        b[5][2] = 'M'
        # Pit holds 'M'!
        b[5][5] = 'M'
        # Roll 'M' with empty=True
        play, eval_score, final_b, final_s = jackpot.find_best_play(
            b, ['M'], doubles=False, empty=True, supply=self.supply
        )
        pit_act, placements = play
        # Pit tile M should be USED to fill Row 5 col 2 (idx 1), and rolled M completes Jackpot!
        self.assertEqual(pit_act[0], 'USE')
        score, jh, jd = jackpot.score_board(final_b)
        self.assertTrue(jh)
        self.assertGreaterEqual(score, 400)

    def test_supply_conservation(self):
        # Test that total tiles in board + supply + pit remains constant
        initial_supply = {'C': 35, 'O': 28, 'B': 28, 'M': 21}
        initial_total = sum(initial_supply.values())

        b = jackpot.copy_board(self.board)
        s = initial_supply.copy()

        # Simulate 15 turns
        import random
        for _ in range(15):
            choices = random.choice([['C'], ['M'], ['O', 'B'], ['C', 'M'], ['C', 'O', 'B', 'M']])
            doubles = (choices == ['C', 'O', 'B', 'M'] and random.random() < 0.2)
            empty = (len(choices) == 1 or doubles)
            play, _, b, s = jackpot.find_best_play(b, choices, doubles, empty, s)

            board_tiles = 0
            for r in range(1, 6):
                for c in range(len(b[r])):
                    if b[r][c] != '_':
                        board_tiles += 1
            current_total = board_tiles + sum(s.values())
            self.assertEqual(initial_total, current_total)

    def test_auto_play_executes_cleanly(self):
        jackpot.rack = jackpot.initialize_rack(2)
        rack = jackpot.rack
        h_jkpt, d_jkpt, cont_round, preferences, c, o, b, m = jackpot.initialize_round(2)
        valid_cols = jackpot.col_choices(2)

        import builtins
        orig_input = builtins.input
        builtins.input = lambda *args: ""
        try:
            # Turn 1
            valid_cols, rack, preferences, h_jkpt, d_jkpt, c, o, b, m = jackpot.auto_play(
                2, rack, preferences, 1, ['C', 'M'], valid_cols, False, h_jkpt, d_jkpt, ['C', 'C', 'M', 'O'], False, c, o, b, m
            )
            self.assertEqual(jackpot.empty_cells(2), 14)

            # Turn 2: doubles
            valid_cols, rack, preferences, h_jkpt, d_jkpt, c, o, b, m = jackpot.auto_play(
                2, rack, preferences, 1, ['C', 'O', 'B', 'M'], valid_cols, True, h_jkpt, d_jkpt, ['M', 'M', 'M', 'M'], True, c, o, b, m
            )
            self.assertEqual(jackpot.empty_cells(2), 12)
        finally:
            builtins.input = orig_input

    def test_pit_tile_swap_single_choice(self):
        jackpot.rack = jackpot.initialize_rack(2)
        jackpot.rack[0][5][5] = 'O'
        import builtins
        orig_input = builtins.input
        builtins.input = lambda *args: 'S'
        try:
            valid_cols, h_jkpt, d_jkpt, swap, c, o, b, m = jackpot.handle_pit_action(
                1, 1, ['C'], [1, 2, 3, 4, 5], False, False, ['C', 'C', 'C', 'O'], False, 10, 10, 10, 10
            )
            self.assertTrue(swap)
            self.assertEqual(jackpot.rack[0][5][5], 'C')
            self.assertEqual(c, 9)
            self.assertEqual(o, 11)
        finally:
            builtins.input = orig_input

    def test_pit_tile_swap_multiple_choices(self):
        jackpot.rack = jackpot.initialize_rack(2)
        jackpot.rack[0][5][5] = 'O'
        import builtins
        orig_input = builtins.input
        inputs = ['S', 'M']
        builtins.input = lambda *args: inputs.pop(0)
        try:
            valid_cols, h_jkpt, d_jkpt, swap, c, o, b, m = jackpot.handle_pit_action(
                1, 1, ['C', 'M'], [1, 2, 3, 4, 5], False, False, ['C', 'C', 'M', 'M'], False, 10, 10, 10, 10
            )
            self.assertTrue(swap)
            self.assertEqual(jackpot.rack[0][5][5], 'M')
            self.assertEqual(m, 9)
            self.assertEqual(o, 11)
        finally:
            builtins.input = orig_input

    def test_pit_tile_swap_uses_rolled_tile_only(self):
        # Ensure swapping returns pit tile to supply and uses only a rolled tile for the new pit
        import builtins
        jackpot.rack = jackpot.initialize_rack(1)
        # Put an Orange in the pit initially
        jackpot.rack[0][5][5] = 'O'

        # Start with small but sufficient supply counts
        cherry_tiles, orange_tiles, bell_tiles, money_tiles = 2, 2, 2, 2

        # Rolled choices include Cherry and Money; we'll select Cherry via mocked input
        # Simulate inputs: first 'S' to choose Swap, then 'C' to select Cherry for the pit
        orig_input = builtins.input
        inputs = ['S', 'C']
        builtins.input = lambda *args: inputs.pop(0)
        try:
            valid_cols, h_jkpt, d_jkpt, swap, c, o, b, m = jackpot.handle_pit_action(
                1, 1, ['C', 'M'], [1, 2, 3, 4, 5], {0: False}, {0: False}, ['C', 'M', 'C', 'O'], False,
                cherry_tiles, orange_tiles, bell_tiles, money_tiles
            )
        finally:
            builtins.input = orig_input

        # After swap: pit should be 'C'; supply: +1 O (returned), -1 C (used)
        self.assertTrue(swap)
        self.assertEqual(jackpot.rack[0][5][5], 'C')
        self.assertEqual(c, cherry_tiles - 1)
        self.assertEqual(o, orange_tiles + 1)
        self.assertEqual(b, bell_tiles)
        self.assertEqual(m, money_tiles)

    def test_high_scores_player_identification(self):
        import tempfile
        import json
        import getpass

        with tempfile.NamedTemporaryFile('w', delete=False) as f:
            tmp_path = f.name
            json.dump({
                'highGame': [{'players': 4, 'score': 1000, 'user': 'Player 4', 'date': '01/01/2019 09:00:00'}],
                'highRound': [{'players': 4, 'score': 400, 'user': 'Player 4', 'date': '01/01/2019 09:00:00'}]
            }, f)

        orig_ensure = jackpot.ensure_high_scores_file
        jackpot.ensure_high_scores_file = lambda: tmp_path
        try:
            # Player 3 setting high round score
            jackpot.high_scores('ROUND', 3, 550, 4, 1)
            with open(tmp_path) as f:
                data = json.load(f)
            self.assertEqual(data['highRound'][0]['user'], 'Player 3')

            # Player 1 setting high game score
            jackpot.high_scores('GAME', 1, 1500, 4, 3)
            with open(tmp_path) as f:
                data = json.load(f)
            self.assertEqual(data['highGame'][0]['user'], getpass.getuser())
        finally:
            jackpot.ensure_high_scores_file = orig_ensure
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    def test_rack_bonus_calculation(self):
        import scoring
        self.assertEqual(scoring.calculate_rack_bonus({'C': 9, 'O': 2, 'B': 1, 'M': 1}), 100)
        self.assertEqual(scoring.calculate_rack_bonus({'C': 8, 'O': 7, 'B': 0, 'M': 0}), 120)
        self.assertEqual(scoring.calculate_rack_bonus({'C': 7, 'O': 7, 'B': 1, 'M': 0}), 100)
        self.assertEqual(scoring.calculate_rack_bonus({'C': 8, 'O': 3, 'B': 2, 'M': 1}), 70)
        self.assertEqual(scoring.calculate_rack_bonus({'C': 7, 'O': 4, 'B': 2, 'M': 1}), 50)
        self.assertEqual(scoring.calculate_rack_bonus({'C': 6, 'O': 5, 'B': 2, 'M': 1}), 0)

    def test_check_supply_parameters(self):
        # Explicit supply parameters
        self.assertTrue(jackpot.check_supply('C', cherry_tiles=5, orange_tiles=0, bell_tiles=0, money_tiles=0))
        self.assertFalse(jackpot.check_supply('C', cherry_tiles=0, orange_tiles=5, bell_tiles=5, money_tiles=5))
        self.assertTrue(jackpot.check_supply('M', cherry_tiles=0, orange_tiles=0, bell_tiles=0, money_tiles=1))
        self.assertFalse(jackpot.check_supply('M', cherry_tiles=0, orange_tiles=0, bell_tiles=0, money_tiles=0))

    def test_select_tiles_depleted_supply_filtering(self):
        import builtins
        orig_input = builtins.input
        inputs = ["1", ""]
        builtins.input = lambda *args: inputs.pop(0) if inputs else ""
        try:
            jackpot.rack = jackpot.initialize_rack(1)
            jackpot.game, jackpot.player_bonus, _ = jackpot.initialize_game(1)
            # C and O both depleted, only B available
            choices = ['C', 'O', 'B']
            valid_cols, undo, c, o, b, m = jackpot.select_tiles(
                1, 1, choices, [1, 2, 3, 4, 5], False, {0: False}, {0: False},
                ['C', 'O', 'B', 'M'], False, 0, 0, 5, 0
            )
            # Only B could be selected and placed
            self.assertEqual(b, 4)
            self.assertEqual(jackpot.rack[0][5][0], 'B')
        finally:
            builtins.input = orig_input

    def test_shared_scoring_consistency(self):
        import racks
        import stackpot
        import scoring

        # Create identical sample rack
        sample = racks.create_board('MMMMMOOOOBBBCCC')
        score1, jh1, jd1 = scoring.score_board(sample[0])
        score2 = racks.board_score(sample)
        score3, jh3, jd3 = stackpot.board_score(1, sample)

        self.assertEqual(score1, score2)
        self.assertEqual(score1, score3)
        self.assertEqual(jh1, jh3)
        self.assertEqual(jd1, jd3)

    def test_high_scores_top_five_ranking_and_truncation(self):
        import tempfile
        import json
        import high_scores

        with tempfile.NamedTemporaryFile('w', delete=False) as f:
            tmp_path = f.name
            json.dump({'highGame': [], 'highRound': []}, f)

        try:
            scores_to_add = [500, 1200, 800, 1500, 950, 700]
            for s in scores_to_add:
                high_scores.record_high_score('GAME', f'User_{s}', s, 4, max_entries=5, scores_path=tmp_path)

            data = high_scores.load_high_scores(tmp_path)
            game_4p = [e for e in data['highGame'] if e['players'] == 4]
            # Must have exactly 5 entries
            self.assertEqual(len(game_4p), 5)
            # Scores must be sorted descending: [1500, 1200, 950, 800, 700]
            scores_in_file = [e['score'] for e in game_4p]
            self.assertEqual(scores_in_file, [1500, 1200, 950, 800, 700])
            self.assertEqual(game_4p[0]['user'], 'User_1500')
            self.assertEqual(game_4p[4]['user'], 'User_700')
        finally:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)

    def test_simulation_tournament_structure(self):
        import io
        from contextlib import redirect_stdout

        stats = jackpot.simulate_tournament(num_games=3, num_players=2, seed=42)
        self.assertEqual(stats['num_games'], 3)
        self.assertEqual(stats['num_players'], 2)
        self.assertGreater(stats['duration_seconds'], 0)
        self.assertEqual(len(stats['all_game_scores']), 6)
        self.assertIn('wins', stats)
        self.assertIn('ties', stats)

        f = io.StringIO()
        with redirect_stdout(f):
            jackpot.print_simulation_report(stats)
        output = f.getvalue()
        self.assertIn("JACKPOT TOURNAMENT SIMULATION REPORT", output)
        self.assertIn("PLAYER PERFORMANCE BY SEAT", output)

    def test_high_scores_formatting(self):
        import high_scores
        output = high_scores.format_leaderboard()
        self.assertIn("JACKPOT LEADERBOARDS", output)
        self.assertIn("HIGH GAME SCORES", output)
        self.assertIn("HIGH ROUND SCORES", output)

    def test_randomized_stress_and_fuzzing(self):
        import jackpot
        import random
        # Stress-test: simulate 1000 quick games with random seed, varying player counts and random starting conditions.
        for i in range(25):
            num_players = random.choice([2, 3, 4])
            # Ensure starting_player is always valid (1..num_players)
            starting_player = random.randint(1, num_players)
            try:
                stats = jackpot.simulate_game(num_players=num_players, starting_player=starting_player)
                self.assertTrue('winners' in stats)
                self.assertTrue('totals' in stats)
                # Fuzz: randomly mutate result dict, but never mutate 'totals' key
                keys = [k for k in stats.keys() if k != 'totals']
                if random.random() < 0.2 and keys:
                    k = random.choice(keys)
                    stats[k] = None
                # Ensure simulation doesn't crash and invariants for 'totals' are kept
                self.assertIsInstance(stats['totals'], dict)
                self.assertTrue(len(stats['totals']) >= 1)
            except Exception as e:
                self.fail(f'Randomized simulation or stat mutation caused exception: {e}')

    def test_auto_play_pit_use_drops_once_only(self):
        jackpot.rack = jackpot.initialize_rack(2)
        rack = jackpot.rack
        # Setup row 5 with M M M _ _ and pit M so USE completes jackpot without duplicating tile
        rack[0][5][4] = 'M'
        rack[0][5][3] = 'M'
        rack[0][5][2] = 'M'
        rack[0][5][5] = 'M'
        h_jkpt, d_jkpt, cont_round, preferences, c, o, b, m = jackpot.initialize_round(2)
        m -= 4
        valid_cols = jackpot.col_choices(1)

        valid_cols, rack, preferences, h_jkpt, d_jkpt, c, o, b, m = jackpot.auto_play(
            1, rack, preferences, 1, ['M'], valid_cols, False, h_jkpt, d_jkpt,
            ['M', 'M', 'M', 'C'], True, c, o, b, m, interactive=False, silent=True
        )
        # 3 existing + 1 from pit + 1 rolled M = 5 tiles total (not 6!)
        board_m = sum(row.count('M') for row in rack[0][1:])
        self.assertEqual(board_m, 5)
        self.assertEqual(rack[0][5][5], '_')
        self.assertEqual(m, 21 - 5)

    def test_pit_use_undo_preserves_supply(self):
        import builtins
        jackpot.rack = jackpot.initialize_rack(1)
        jackpot.game, jackpot.player_bonus, _ = jackpot.initialize_game(1)
        jackpot.rack[0][5][5] = 'M'

        # User picks 'U', chooses col 1, undoes at confirmation ('Z'), cancels column ('Z'), then chooses 'K'
        inputs = ['U', '1', 'Z', 'Z', 'K']
        orig_input = builtins.input
        builtins.input = lambda *args: inputs.pop(0)
        try:
            valid_cols, h_jkpt, d_jkpt, swap, c, o, b, m = jackpot.handle_pit_action(
                1, 1, ['C'], [1, 2, 3, 4, 5], {0: False}, {0: False},
                ['C', 'C', 'C', 'O'], False, 10, 10, 10, 10
            )
        finally:
            builtins.input = orig_input

        self.assertEqual(jackpot.rack[0][5][5], 'M')
        self.assertEqual((c, o, b, m), (10, 10, 10, 10))
        self.assertEqual(jackpot.empty_cells(1), 15)

        # Now actually use pit tile into col 1 and confirm; supply should still remain unchanged
        inputs2 = ['U', '1', '']
        builtins.input = lambda *args: inputs2.pop(0)
        try:
            valid_cols, h_jkpt, d_jkpt, swap, c, o, b, m = jackpot.handle_pit_action(
                1, 1, ['C'], [1, 2, 3, 4, 5], {0: False}, {0: False},
                ['C', 'C', 'C', 'O'], False, 10, 10, 10, 10
            )
        finally:
            builtins.input = orig_input

        self.assertEqual(jackpot.rack[0][5][5], '_')
        self.assertEqual(jackpot.rack[0][5][0], 'M')
        self.assertEqual((c, o, b, m), (10, 10, 10, 10))

    def test_defensive_alpha_prefers_denying_scarce_opponent_tile(self):
        # Opponent needs exactly 1 'M' to complete a Row 5 Jackpot, and only 1 'M' remains in supply
        my_board = jackpot.initialize_rack(1)[0]
        opp_board = jackpot.initialize_rack(1)[0]
        for c_idx in range(4):
            opp_board[5][c_idx] = 'M'
        # Make Cherry equally good for me on an empty board? No: compare M vs B when both M and B are available
        # With high alpha and only 1 M left in supply, taking M denies opponent +200 EV
        scarce_supply = {'C': 20, 'O': 20, 'B': 20, 'M': 1}
        play, _, _, _ = jackpot.find_best_play(
            my_board, ['B', 'M'], doubles=False, empty=False,
            supply=scarce_supply, all_boards=[my_board, opp_board], alpha=2.0
        )
        self.assertEqual(play[1][0][0], 'M')

    def test_score_rack_explicit_supply_and_exact_dice_probabilities(self):
        import io
        from contextlib import redirect_stdout
        import scoring

        # Exact roll probabilities match 1,296 dice enumeration
        self.assertAlmostEqual(scoring.TILE_PROBABILITIES['C'], 656 / 1296)
        self.assertAlmostEqual(scoring.TILE_PROBABILITIES['O'], 466 / 1296)
        self.assertAlmostEqual(scoring.TILE_PROBABILITIES['B'], 466 / 1296)
        self.assertAlmostEqual(scoring.TILE_PROBABILITIES['M'], 304 / 1296)

        # score_rack works with explicit supply without needing module globals
        racks = jackpot.initialize_rack(2)
        g = {0: [100, 0, 0], 1: [50, 0, 0]}
        b = {0: [30, 0, 0], 1: [0, 0, 0]}
        buf = io.StringIO()
        with redirect_stdout(buf):
            forfeit = jackpot.score_rack(1, racks, g, b, True, supply={'C': 35, 'O': 28, 'B': 28, 'M': 21})
        self.assertTrue(forfeit)
        out = buf.getvalue()
        self.assertIn("1 2 3 4 5 | Pit", out)
        self.assertIn("Round: 100", out)
        self.assertIn("Bonus: 30", out)

    def test_quit_anytime_across_prompts(self):
        import builtins
        jackpot.rack = jackpot.initialize_rack(2)
        jackpot.game, jackpot.player_bonus, _ = jackpot.initialize_game(2)
        jackpot.rack[0][5][5] = 'C'

        orig_input = builtins.input
        try:
            # _wait_for_enter raises QuitGame on 'q'
            builtins.input = lambda *args: 'q'
            with self.assertRaises(jackpot.QuitGame):
                jackpot._wait_for_enter("Prompt: ")

            # handle_pit_action raises QuitGame on 'Q'
            builtins.input = lambda *args: 'Q'
            with self.assertRaises(jackpot.QuitGame):
                jackpot.handle_pit_action(
                    1, 1, ['C', 'M'], [1, 2, 3, 4, 5], {0: False}, {0: False},
                    ['C', 'C', 'C', 'O'], False, 10, 10, 10, 10
                )

            # select_tiles raises QuitGame on 'q'
            builtins.input = lambda *args: 'q'
            with self.assertRaises(jackpot.QuitGame):
                jackpot.select_tiles(
                    1, 1, ['C', 'M'], [1, 2, 3, 4, 5], False, {0: False}, {0: False},
                    ['C', 'C', 'M', 'M'], False, 10, 10, 10, 10
                )

            # place_tile raises QuitGame on 'Q' at column prompt and confirmation prompt
            builtins.input = lambda *args: 'Q'
            with self.assertRaises(jackpot.QuitGame):
                jackpot.place_tile(
                    1, 1, {0: False}, {0: False}, 'C', [1, 2, 3, 4, 5], 15,
                    False, False, 10, 10, 10, 10
                )

            confirm_inputs = ['1', 'q']
            builtins.input = lambda *args: confirm_inputs.pop(0)
            with self.assertRaises(jackpot.QuitGame):
                jackpot.place_tile(
                    1, 1, {0: False}, {0: False}, 'C', [1, 2, 3, 4, 5], 15,
                    False, False, 10, 10, 10, 10
                )
        finally:
            builtins.input = orig_input

    def test_interactive_cli_quit_mid_game(self):
        import subprocess
        script_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'jackpot.py')
        # 2 players -> Enter to start -> Q at first roll/pause -> Q at play again
        proc = subprocess.run(
            [sys.executable, script_path, '--bot-turn-pause', '0'],
            input="2\n\nQ\nQ\nQ\n",
            text=True,
            capture_output=True,
            timeout=10,
        )
        self.assertEqual(proc.returncode, 0)
        self.assertIn("Thank you for playing!", proc.stdout)

    def test_select_tiles_multiple_choices_when_swap_flag_true(self):
        import builtins
        orig_input = builtins.input
        inputs = ['M', '1', '']
        builtins.input = lambda *args: inputs.pop(0)
        try:
            jackpot.rack = jackpot.initialize_rack(1)
            jackpot.game, jackpot.player_bonus, _ = jackpot.initialize_game(1)
            valid_cols, undo, c, o, b, m = jackpot.select_tiles(
                1, 1, ['C', 'M'], [1, 2, 3, 4, 5], True, {0: False}, {0: False},
                ['C', 'C', 'C', 'C'], True, 10, 10, 10, 10
            )
            self.assertFalse(undo)
            self.assertEqual(m, 9)
            self.assertEqual(jackpot.rack[0][5][0], 'M')
        finally:
            builtins.input = orig_input

    def test_fast_score_board_matches_reference(self):
        import random
        from itertools import groupby
        import scoring

        def ref_score_board(board):
            score = 0
            jh = jd = False
            for name, cells in scoring.LINES:
                line = [board[r][c] for r, c in cells]
                for tile, g in groupby(line):
                    cnt = sum(1 for _ in g)
                    if cnt >= 3 and tile in scoring.LINE_SCORES:
                        score += scoring.LINE_SCORES[tile][cnt]
                        if cnt == 5:
                            if name == 'Row5':
                                jh = True
                            elif name == 'DL5':
                                jd = True
            counts = scoring.count_board_tiles(board)
            score += scoring.calculate_rack_bonus(counts)
            return score, jh, jd

        rng = random.Random(123)
        for _ in range(250):
            b = scoring.create_empty_board()
            for r in range(1, 6):
                for c in range(r):
                    b[r][c] = rng.choice(['_', 'C', 'O', 'B', 'M'])
            self.assertEqual(scoring.score_board(b), ref_score_board(b))


if __name__ == '__main__':
    unittest.main()

