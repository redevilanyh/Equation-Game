"""Equation validation, exact rational evaluation, and Traffic Light feedback."""

from collections import Counter
from fractions import Fraction
from typing import Optional

ALLOWED_CHARS = set("0123456789+-×÷=^")
OPERATORS = set("+-×÷=^")
MATH_OPS = set("+-×÷^")
EQUATION_LENGTH = 9
MAX_EXPONENT = 20


def normalize_input(text: str) -> str:
  """Normalize ASCII * and / to × and ÷ and strip whitespace."""
  return text.strip().replace("*", "×").replace("/", "÷")


class _Parser:
  """Recursive-descent parser for arithmetic expressions with exact Fractions."""

  def __init__(self, expr: str) -> None:
    self.expr = expr
    self.pos = 0

  def parse(self) -> Fraction:
    val = self._parse_add_sub()
    if self.pos != len(self.expr):
      raise ValueError(f"Unexpected character '{self.expr[self.pos]}'")
    return val

  def _parse_add_sub(self) -> Fraction:
    left = self._parse_mul_div()
    while self.pos < len(self.expr) and self.expr[self.pos] in ("+", "-"):
      op = self.expr[self.pos]
      self.pos += 1
      right = self._parse_mul_div()
      left = left + right if op == "+" else left - right
    return left

  def _parse_mul_div(self) -> Fraction:
    left = self._parse_power()
    while self.pos < len(self.expr) and self.expr[self.pos] in ("×", "÷"):
      op = self.expr[self.pos]
      self.pos += 1
      right = self._parse_power()
      if op == "×":
        left = left * right
      else:
        if right == 0:
          raise ZeroDivisionError("Division by zero is not allowed.")
        left = left / right
    return left

  def _parse_power(self) -> Fraction:
    base = self._parse_number()
    if self.pos < len(self.expr) and self.expr[self.pos] == "^":
      self.pos += 1
      exp = self._parse_power()  # Right-associative
      if exp.denominator != 1:
        raise ValueError("Fractional exponents are not supported.")
      exp_int = exp.numerator
      if abs(exp_int) > MAX_EXPONENT:
        raise ValueError(f"Exponent magnitude cannot exceed {MAX_EXPONENT}.")
      if base == 0 and exp_int <= 0:
        raise ValueError("0^0 and negative powers of 0 are undefined.")
      if exp_int >= 0:
        return base**exp_int
      return Fraction(1, 1) / (base ** (-exp_int))
    return base

  def _parse_number(self) -> Fraction:
    start = self.pos
    while self.pos < len(self.expr) and self.expr[self.pos].isdigit():
      self.pos += 1
    if start == self.pos:
      raise ValueError("Expected a digit.")
    token = self.expr[start : self.pos]
    if len(token) > 1 and token[0] == "0":
      raise ValueError(f"Leading zeros are not allowed ('{token}').")
    return Fraction(int(token), 1)


def validate_secret_equation(raw: str) -> tuple[bool, Optional[str]]:
  """Validate a 9-cell secret equation according to The Devil's Plan rules."""
  eq = normalize_input(raw)
  if len(eq) != EQUATION_LENGTH:
    return False, f"Equation must be exactly {EQUATION_LENGTH} cells long (got {len(eq)})."

  for ch in eq:
    if ch not in ALLOWED_CHARS:
      return False, f"Invalid character '{ch}'. Allowed: 0–9, +, -, ×, ÷, =, ^."

  if not eq[0].isdigit() or not eq[-1].isdigit():
    return False, "Equation must start and end with a digit (0–9)."

  if "=" not in eq:
    return False, "Equation must contain at least one '=' sign."

  for i in range(len(eq) - 1):
    if eq[i] in OPERATORS and eq[i + 1] in OPERATORS:
      return False, f"Consecutive operators are not allowed ('{eq[i]}{eq[i + 1]}')."

  segments = eq.split("=")
  values: list[Fraction] = []
  for seg in segments:
    if not seg:
      return False, "Empty side around '='."
    try:
      val = _Parser(seg).parse()
    except (ValueError, ZeroDivisionError) as exc:
      return False, str(exc)
    values.append(val)

  first_val = values[0]
  for v in values[1:]:
    if v != first_val:
      formatted = " = ".join(_format_fraction(x) for x in values)
      return False, f"Equation is not true ({formatted})."

  return True, None


def _format_fraction(f: Fraction) -> str:
  if f.denominator == 1:
    return str(f.numerator)
  return f"{f.numerator}/{f.denominator}"


def validate_guess(raw: str) -> tuple[bool, Optional[str]]:
  """Validate a 9-cell guess (does NOT need to be a mathematically true equation)."""
  guess = normalize_input(raw)
  if len(guess) != EQUATION_LENGTH:
    return False, f"Guess must be exactly {EQUATION_LENGTH} cells long."
  for ch in guess:
    if ch not in ALLOWED_CHARS:
      return False, f"Invalid character '{ch}'."
  return True, None


def compute_traffic_light(guess: str, secret: str) -> list[str]:
  """Compute 9-cell Traffic Light feedback ('green', 'yellow', 'red')."""
  guess = normalize_input(guess)
  secret = normalize_input(secret)
  result = ["red"] * EQUATION_LENGTH
  remaining = Counter(secret)

  # Pass 1: exact positional matches (Green)
  for i in range(EQUATION_LENGTH):
    if guess[i] == secret[i]:
      result[i] = "green"
      remaining[guess[i]] -= 1

  # Pass 2: wrong-position matches within remaining multiplicity (Yellow)
  for i in range(EQUATION_LENGTH):
    if result[i] == "green":
      continue
    ch = guess[i]
    if remaining[ch] > 0:
      result[i] = "yellow"
      remaining[ch] -= 1

  return result
