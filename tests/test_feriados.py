from datetime import date

import pytest

from feriados import feriado, pascoa, sem_expediente


@pytest.mark.parametrize("ano, esperado", [
    (2024, date(2024, 3, 31)),
    (2025, date(2025, 4, 20)),
    (2026, date(2026, 4, 5)),
    (2027, date(2027, 3, 28)),
])
def test_pascoa(ano, esperado):
    assert pascoa(ano) == esperado


def test_sexta_santa_e_movel():
    assert feriado(date(2025, 4, 18)) == "Sexta-feira Santa"


def test_dois_feriados_no_mesmo_dia_aparecem_juntos():
    # em 2026 a Sexta-feira Santa cai no aniversário de Jacareí (3/4)
    assert feriado(date(2026, 4, 3)) == "Aniversário de Jacareí / Sexta-feira Santa"


@pytest.mark.parametrize("dia, motivo", [
    (date(2026, 12, 1), None),
    (date(2026, 12, 5), "sábado"),
    (date(2026, 12, 6), "domingo"),
    (date(2026, 11, 20), "feriado: Consciência Negra"),
    (date(2026, 7, 9), "feriado: Revolução Constitucionalista (SP)"),
    (date(2026, 12, 8), "feriado: Imaculada Conceição, padroeira de Jacareí"),
])
def test_sem_expediente(dia, motivo):
    assert sem_expediente(dia) == motivo
