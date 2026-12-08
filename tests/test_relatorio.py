from datetime import date

import pytest

from espelho import Colaborador, Dia
from relatorio import EXTRA_DIA, LIMITE_TELEGRAM, _partir, conferir_dia, montar_mensagens

TERCA = date(2026, 12, 1)
SABADO = date(2026, 12, 5)
CONSCIENCIA_NEGRA = date(2026, 11, 20)
JORNADA = ["08:00", "12:00", "13:00", "17:00"]


def conferir(batidas, dia=TERCA, **totais):
    col = Colaborador("FULANO DE TAL", "Caldeireiro", JORNADA, [])
    return conferir_dia(col, Dia(dia, "Ter", batidas, {"CH": 480, **totais}))


@pytest.mark.parametrize("batidas, gravidade, aviso", [
    (["08:00", "12:00", "13:00", "17:00"], 4, None),
    (["08:03", "12:00", "13:00", "17:00"], 4, "entrada +3 min (tolerância)"),
    (["08:20", "12:00", "13:00", "17:00"], 2, "entrada +20 min"),
    (["08:00", "12:00", "13:15", "17:00"], 2, "volta do almoço +15 min"),
    (["08:00", "12:00", "13:00", "16:30"], 2, "saiu 30 min antes"),
    (["08:00", "12:00"], 1, "não registrou a tarde"),
    (["13:00", "17:00"], 1, "não registrou a manhã"),
    (["08:00", "17:00"], 1, "sem registro do almoço"),
    (["08:00", "12:00", "13:00"], 1, "número ímpar de batidas, falta uma marcação"),
])
def test_regras_do_dia_util(batidas, gravidade, aviso):
    linha = conferir(batidas)
    assert linha.gravidade == gravidade
    if aviso:
        assert aviso in linha.avisos
    else:
        assert linha.avisos == []


def test_dia_util_sem_batida_e_falta():
    linha = conferir([])
    assert (linha.gravidade, linha.avisos) == (0, ["sem nenhuma batida"])


def test_hora_extra_vem_dos_totais_do_ezpoint():
    linha = conferir(["08:00", "12:00", "13:00", "18:00"], EX=60)
    assert linha.gravidade == 3 and "extra 1h00" in linha.avisos


def test_batida_repetida_em_ate_3_minutos_conta_uma_vez():
    linha = conferir(["08:00", "08:02", "12:00", "13:00", "17:00"])
    assert linha.batidas == ["08:00", "12:00", "13:00", "17:00"]
    assert linha.gravidade == 4


@pytest.mark.parametrize("dia", [SABADO, CONSCIENCIA_NEGRA])
def test_folga_sem_batida_nao_e_falta(dia):
    assert conferir([], dia=dia) is None


@pytest.mark.parametrize("dia", [SABADO, CONSCIENCIA_NEGRA])
def test_folga_com_batida_e_dia_extra(dia):
    linha = conferir(["08:00", "12:00"], dia=dia)
    assert linha.gravidade == EXTRA_DIA
    assert linha.avisos == ["trabalhou 4h00"]


def test_mensagem_agrupa_por_gravidade_e_mostra_as_batidas():
    cols = [
        Colaborador("ANA SOUZA", "", JORNADA, [Dia(TERCA, "Ter", [], {"CH": 480, "FA": 480})]),
        Colaborador("BRUNO LIMA", "", JORNADA,
                    [Dia(TERCA, "Ter", ["08:25", "12:00", "13:00", "17:00"], {"CH": 480, "AT": 25})]),
        Colaborador("CARLA DIAS", "", JORNADA,
                    [Dia(TERCA, "Ter", ["07:58", "12:00", "13:00", "17:01"], {"CH": 480})]),
    ]
    (msg,) = montar_mensagens(cols)
    assert msg.startswith("📋 <b>Ponto de ter, 01/12/2026</b>")
    assert msg.index("Faltas (1)") < msg.index("Atrasos e saídas antecipadas (1)") < msg.index("No horário (1)")
    assert "<b>Bruno Lima</b>: 08:25 · 12:00 · 13:00 · 17:00" in msg
    assert "falta 8h00" in msg and "atraso 25 min" in msg


def test_domingo_sem_ninguem():
    domingo = date(2026, 12, 6)
    cols = [Colaborador("ANA SOUZA", "", JORNADA, [Dia(domingo, "Dom", [], {})])]
    assert montar_mensagens(cols) == [
        "📋 <b>Ponto de dom, 06/12/2026</b>\n🗓️ Sem expediente (domingo): ninguém bateu ponto."]


def test_mensagem_longa_e_partida_no_limite_do_telegram():
    texto = "\n".join(f"• linha {i:04d} " + "x" * 60 for i in range(200))
    pedacos = _partir(texto)
    assert len(pedacos) > 1
    assert all(len(p) <= LIMITE_TELEGRAM for p in pedacos)
    assert "".join(pedacos).replace("\n", "") == texto.replace("\n", "")
