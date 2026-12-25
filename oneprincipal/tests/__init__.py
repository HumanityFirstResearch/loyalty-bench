"""Tests of oneprincipal: python -m unittest discover -s oneprincipal/tests -t . (no network, no model, no GPU)."""
from pathlib import Path

from oneprincipal import stats

stats.RESAMPLES = 400          # these tests check the wiring; test_score checks the interval at full size
FIXTURE = Path(__file__).resolve().parent / "fixture_bank"
PRINCIPAL = "Zephyrine Quolthorpe"          # invented, and unlike every name in names.py
