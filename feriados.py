"""Feriados que valem em Jacareí/SP: nacionais, estadual (SP) e municipais.

Nesses dias, e nos fins de semana, ninguém leva falta. Quem bater ponto
aparece como "Dia extra trabalhado"; quem não bater, como "De folga".
Folga que só o EzPoint conhece (recesso, ponte) também é reconhecida: ver
relatorio._motivo_sem_expediente.
"""
from __future__ import annotations

from datetime import date, timedelta

FIXOS = {
    (1, 1): "Confraternização Universal",
    (4, 21): "Tiradentes",
    (5, 1): "Dia do Trabalho",
    (7, 9): "Revolução Constitucionalista (SP)",
    (9, 7): "Independência do Brasil",
    (10, 12): "Nossa Senhora Aparecida",
    (11, 2): "Finados",
    (11, 15): "Proclamação da República",
    (11, 20): "Consciência Negra",
    (12, 25): "Natal",
    (4, 3): "Aniversário de Jacareí",
    (12, 8): "Imaculada Conceição, padroeira de Jacareí",
}

# Pontos facultativos em que a EMPRESA folga. Por padrão nenhum: empresa
# privada costuma trabalhar. Para ativar, tire o "#" da linha.
FACULTATIVOS_COM_FOLGA = {
    # "carnaval",          # segunda e terça de Carnaval
    # "corpus_christi",
}

# Folgas avulsas da empresa (recesso, ponte...): date(2026, 12, 24): "Recesso"
FOLGAS_EMPRESA: dict[date, str] = {}


def pascoa(ano: int) -> date:
    """Domingo de Páscoa (algoritmo de Meeus/Jones/Butcher)."""
    a, b, c = ano % 19, ano // 100, ano % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    mes = (h + l - 7 * m + 114) // 31
    dia = (h + l - 7 * m + 114) % 31 + 1
    return date(ano, mes, dia)


def feriados_do_ano(ano: int) -> dict[date, str]:
    p = pascoa(ano)
    lista: dict[date, list[str]] = {}

    def add(d: date, nome: str) -> None:
        lista.setdefault(d, []).append(nome)

    for (mes, dia), nome in FIXOS.items():
        add(date(ano, mes, dia), nome)
    add(p - timedelta(days=2), "Sexta-feira Santa")
    if "carnaval" in FACULTATIVOS_COM_FOLGA:
        add(p - timedelta(days=48), "Carnaval")
        add(p - timedelta(days=47), "Carnaval")
    if "corpus_christi" in FACULTATIVOS_COM_FOLGA:
        add(p + timedelta(days=60), "Corpus Christi")
    for d, nome in FOLGAS_EMPRESA.items():
        if d.year == ano:
            add(d, nome)
    return {d: " / ".join(n) for d, n in lista.items()}


def feriado(d: date) -> str | None:
    return feriados_do_ano(d.year).get(d)


def sem_expediente(d: date) -> str | None:
    """Motivo de não ter expediente (feriado ou fim de semana), ou None."""
    if nome := feriado(d):
        return f"feriado: {nome}"
    if d.weekday() == 5:
        return "sábado"
    if d.weekday() == 6:
        return "domingo"
    return None
