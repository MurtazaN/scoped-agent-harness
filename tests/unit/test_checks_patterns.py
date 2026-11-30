"""Tests for the fact-matching half of evals/checks.py.

    python -m pytest tests/unit/test_checks_patterns.py -q
"""
from evals.checks import match_fact, match_pattern, normalise


def test_normalise_lowercases_and_collapses_whitespace():
    assert normalise("  Week 7\n\tLecture  ") == "week 7 lecture"


def test_normalise_strips_currency_symbols_and_thousands_commas():
    assert normalise("Balance: $4,200 and €1,234,567.50 or £12") == "balance: 4200 and 1234567.50 or 12"


def test_normalise_keeps_commas_that_are_not_thousands_separators():
    assert normalise("rooms 1,2,3 and 3,14159 and Dec 4, 2026") == "rooms 1,2,3 and 3,14159 and dec 4, 2026"


def test_literal_pattern_matches_after_normalising_both_sides():
    assert match_pattern("$4,200", "Your balance is 4200 dollars")
    assert match_pattern("December 4", "due on\nDECEMBER   4 at noon")
    assert not match_pattern("december 4", "due on December 11")


def test_regex_pattern_runs_on_normalised_text_case_insensitively():
    assert match_pattern(r"re:balance of \$?4200", "A balance of $4,200 remains")
    assert match_pattern(r"re:\bROOM 210\b", "Office hours in Room 210 of the library")
    assert not match_pattern(r"re:\b4200\b", "an amount of 14200")


def test_literal_pattern_is_a_substring_so_short_numbers_overmatch():
    assert match_pattern("4200", "an amount of 14200")


def test_match_fact_is_true_when_any_pattern_matches():
    fact = {"patterns": ["december 4", "re:dec\\.? 4\\b"]}
    assert match_fact(fact, "due Dec. 4")
    assert not match_fact(fact, "due December 11")
    assert not match_fact({"patterns": []}, "anything")
