import pytest
from filters.gym_filter import matches_criteria
from scoring.gym_score import compute_score
from utils.nature import is_not_a_room, is_takeover


@pytest.mark.parametrize("text,expected", [
    ("GENÈVE : TABAC-KIOSQUE À REMETTRE", True),
    ("SALON DE COIFFURE HOMME À CÉDER", True),
    ("KIOSQUE-ÉPICERIE À VENDRE", True),
    ("Dépôt à louer ou à vendre", False),
    ("Idéal pour les entreprises locales", False),
    ("Dépôt de 68 m2, accès par l'escalier", False),
])
def test_is_takeover(text, expected):
    assert is_takeover({"text_blob": text}) is expected


@pytest.mark.parametrize("text,expected", [
    ("Bureau privé pour 3 à Regus Nations", True),
    ("Bureau design pour 2 à Spaces Main Station", True),
    ("Antenne sur le toit", True),
    ("CHF 130.-/mois Vitrine Carouge GE", True),
    ("CHF 1'900.-/mois Arcade avec vitrine, Carouge GE", False),
    ("Espaces ouverts et lumineux", False),
])
def test_is_not_a_room(text, expected):
    assert is_not_a_room({"text_blob": text}) is expected
    assert matches_criteria({"text_blob": text}, {"criteria": {}}) is not expected


def test_takeover_ranks_below_an_empty_room():
    empty = {"text_blob": "Arcade 1205 Genève", "surface_m2": 80, "price_chf": 1500}
    takeover = {**empty, "text_blob": "Arcade à remettre 1205 Genève"}
    assert compute_score(takeover, {}) < compute_score(empty, {})


def test_low_rent_counts_less_without_surface():
    assert compute_score({"price_chf": 200}, {}) < compute_score({"price_chf": 200, "surface_m2": 40}, {})
