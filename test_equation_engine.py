"""Unit tests for equation_engine."""

import unittest

from equation_engine import (
    compute_traffic_light,
    validate_guess,
    validate_secret_equation,
)


class EquationEngineTest(unittest.TestCase):

  def test_valid_equations(self):
    valid_cases = [
        "1+2×3=7+0",  # 9 chars: 1+6=7
        "2^3^2=512",  # right-associative power: 2^9 = 512
        "1÷3×3=1+0",  # exact rational arithmetic
        "1+1=2=4÷2",  # chained equals
        "0×999=0+0",  # standalone zero
        "99-88=11+",  # Wait: ends with + -> invalid, tested below
    ]
    for eq in valid_cases[:-1]:
      ok, err = validate_secret_equation(eq)
      self.assertTrue(ok, f"Expected valid for {eq}, got error: {err}")

  def test_invalid_equations(self):
    invalid_cases = [
        "1+2=3",          # too short
        "1234567890",     # too long & no '='
        "+1+2=3+0",       # starts with operator
        "1+2=3+0+",       # ends with operator
        "1++2=3+0",       # consecutive operators
        "05+1=6+0",       # leading zero
        "1+2×3=9+0",      # false math (7 != 9)
        "1÷0+1=1+1",      # division by zero
        "0^0+1=2+0",      # 0^0 undefined
        "123456789",      # no '='
    ]
    for eq in invalid_cases:
      ok, _ = validate_secret_equation(eq)
      self.assertFalse(ok, f"Expected invalid for {eq}")

  def test_guess_allows_non_equations(self):
    ok, err = validate_guess("+++++++++")
    self.assertTrue(ok, err)
    ok, err = validate_guess("=^÷×-+012")
    self.assertTrue(ok, err)
    ok, _ = validate_guess("1234")
    self.assertFalse(ok)

  def test_traffic_light_multiplicity(self):
    secret = "1+2×3=7+0"
    # Guess has nine '1's: only index 0 is green, rest must be red.
    fb = compute_traffic_light("111111111", secret)
    self.assertEqual(fb, ["green"] + ["red"] * 8)

    # Secret has two '+' (index 1 and 7) and one '0' (index 8).
    # Guess puts '+' at index 1 (green), index 0 (yellow), index 2 (red - over-guessed).
    # Guess puts '0' at index 8 (green), so earlier '0's at index 3..7 are red.
    fb2 = compute_traffic_light("+++000000", secret)
    self.assertEqual(fb2[0], "yellow")
    self.assertEqual(fb2[1], "green")
    self.assertEqual(fb2[2], "red")
    self.assertEqual(fb2[3], "red")
    self.assertEqual(fb2[8], "green")

    # Wrong-position '0' turns yellow when index 8 is not '0'.
    fb3 = compute_traffic_light("009999999", secret)
    self.assertEqual(fb3[0], "yellow")
    self.assertEqual(fb3[1], "red")


if __name__ == "__main__":
  unittest.main()
