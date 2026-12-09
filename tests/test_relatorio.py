from datetime import date

import pytest

from espelho import Colaborador, Dia
from relatorio import (DIVISOR, EXTRA_DIA, FOLGA, LIMITE_TELEGRAM, _partir, conferir_dia,
                       montar_mensagens)

TERCA = date(2026, 12, 1)
SABADO = date(2026, 12, 5)
CONSCIENCIA_NEGRA = date(2026, 11, 20)
IMACULADA = date(2026, 12, 8)      # feriado municipal de Jacareí (terça)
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


@pytest.mark.parametrize("dia", [SABADO, CONSCIENCIA_NEGRA, IMACULADA])
def test_folga_sem_batida_nao_e_falta_mas_aparece(dia):
    linha = conferir([], dia=dia)
    assert (linha.gravidade, linha.avisos) == (FOLGA, [])


def test_dia_util_sem_escala_no_ezpoint_aparece_como_folga():
    col = Colaborador("FULANO DE TAL", "", JORNADA, [])
    linha = conferir_dia(col, Dia(TERCA, "Ter", [], {}))
    assert linha.gravidade == FOLGA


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
    # um bloco por colaborador, separado por linha em branco, um aviso por linha
    assert "\n\n<b>Bruno Lima</b>\n🕒 08:25 · 12:00 · 13:00 · 17:00\n   ↳ entrada +25 min\n\n" in msg
    assert "falta 8h00" in msg and "atraso 25 min" in msg


def test_cada_aviso_em_uma_linha():
    cols = [Colaborador("BRUNO LIMA", "", JORNADA,
                        [Dia(TERCA, "Ter", ["08:03", "16:59"], {"CH": 480, "EX": 30})])]
    (msg,) = montar_mensagens(cols)
    assert ("<b>Bruno Lima</b>\n🕒 08:03 · 16:59\n"
            "   ↳ sem registro do almoço\n"
            "   ↳ entrada +3 min (tolerância)\n"
            "   ↳ saiu 1 min antes (tolerância)\n"
            "   ↳ extra 30 min") in msg


def _espelho_de_08_12():
    """O dia 08/12/2026 como veio do EzPoint (nomes fictícios): feriado municipal,
    carga horária zerada, o trabalho todo contado como extra e 5 pessoas de folga."""
    def col(nome, batidas, **totais):
        return Colaborador(nome, "", JORNADA, [Dia(IMACULADA, "Ter", batidas, totais)])
    return [
        col("ANA SOUZA", ["07:52", "16:54"], EX=542),
        col("BRUNO LIMA", ["07:45", "16:57"], EX=552),
        col("CARLA DIAS", ["07:30", "17:05"], EX=575),
        col("DIEGO ROCHA", ["07:37"]),
        col("ELISA PRADO", ["08:03", "16:59"], EX=536),
        col("FABIO NUNES", ["17:00"]),
        *(col(n, []) for n in ("GABRIEL REIS", "HELENA CRUZ", "IGOR MATOS",
                               "JULIA PIRES", "KLEBER SILVA")),
    ]


def test_feriado_municipal_lista_todo_mundo():
    (msg,) = montar_mensagens(_espelho_de_08_12())
    assert "🗓️ Sem expediente (feriado: Imaculada Conceição, padroeira de Jacareí)" in msg
    assert "👥 11 colaboradores" in msg
    assert "Batidas incompletas" not in msg and "Faltas" not in msg
    assert "🔵 <b>Dia extra trabalhado (6)</b>" in msg
    assert "💤 <b>De folga (5)</b>\n\n• Gabriel Reis\n• Helena Cruz\n• Igor Matos" in msg
    assert "<b>Ana Souza</b>\n🕒 07:52 · 16:54\n   ↳ trabalhou 9h02" in msg
    # uma batida só: nada de "trabalhou 0 min"
    assert "<b>Diego Rocha</b>\n🕒 07:37\n   ↳ número ímpar de batidas, falta uma marcação" in msg
    assert "extra 36h45" in msg   # o EzPoint conhecia o feriado: os totais valem


def test_todos_os_colaboradores_aparecem():
    cols = _espelho_de_08_12()
    (msg,) = montar_mensagens(cols)
    for c in cols:
        assert c.nome.title() in msg


def test_folga_que_so_o_ezpoint_conhece():
    """Recesso ou ponte cadastrado no EzPoint: ninguém com carga horária nem falta."""
    cols = [
        Colaborador("ANA SOUZA", "", JORNADA, [Dia(TERCA, "Ter", [], {})]),
        Colaborador("BRUNO LIMA", "", JORNADA, [Dia(TERCA, "Ter", ["08:00", "12:00"], {"EX": 240})]),
    ]
    (msg,) = montar_mensagens(cols)
    assert "🗓️ Sem expediente (folga cadastrada no EzPoint)" in msg
    assert "🔵 <b>Dia extra trabalhado (1)</b>" in msg and "💤 <b>De folga (1)</b>" in msg
    assert "Faltas" not in msg


def test_dia_util_com_um_de_ferias():
    cols = [
        Colaborador("ANA SOUZA", "", JORNADA, [Dia(TERCA, "Ter", [], {})]),
        Colaborador("BRUNO LIMA", "", JORNADA,
                    [Dia(TERCA, "Ter", ["08:00", "12:00", "13:00", "17:00"], {"CH": 480})]),
    ]
    (msg,) = montar_mensagens(cols)
    assert "🕗 Jornada 08:00–12:00 / 13:00–17:00" in msg
    assert "💤 <b>Sem escala no dia (férias ou folga) (1)</b>\n\n• Ana Souza" in msg
    assert "✅ <b>No horário (1)</b>" in msg


def test_feriado_que_o_ezpoint_nao_conhece_esconde_os_totais():
    # o EzPoint lançou falta em quem folgou no feriado: os totais dele não valem
    cols = [Colaborador("ANA SOUZA", "", JORNADA,
                        [Dia(CONSCIENCIA_NEGRA, "Sex", [], {"CH": 480, "FA": 480})]),
            Colaborador("BRUNO LIMA", "", JORNADA,
                        [Dia(CONSCIENCIA_NEGRA, "Sex", ["08:00", "12:00"], {"CH": 480, "FA": 240})])]
    (msg,) = montar_mensagens(cols)
    assert "Totais do EzPoint" not in msg and "De folga (1)" in msg


def test_domingo_sem_ninguem():
    domingo = date(2026, 12, 6)
    cols = [Colaborador("ANA SOUZA", "", JORNADA, [Dia(domingo, "Dom", [], {})])]
    assert montar_mensagens(cols) == [
        "📋 <b>Ponto de dom, 06/12/2026</b>\n🗓️ Sem expediente (domingo): ninguém bateu ponto."]


def test_mensagem_longa_e_partida_entre_colaboradores():
    cols = [Colaborador(f"COLABORADOR NUMERO {i:03d} DA SILVA SAURO", "", JORNADA,
                        [Dia(TERCA, "Ter", ["08:20", "12:00", "13:30", "16:00"], {"CH": 480})])
            for i in range(60)]
    msgs = montar_mensagens(cols)
    assert len(msgs) > 1
    for m in msgs:
        assert len(m) <= LIMITE_TELEGRAM
        assert not m.rstrip().endswith("</b>")            # título de seção não fica sozinho
        assert not m.startswith("   ↳") and not m.startswith("🕒")   # nem colaborador partido
    assert sum(m.count("🕒") for m in msgs) == 60


def test_mensagem_longa_e_partida_no_limite_do_telegram():
    texto = "\n".join(f"• linha {i:04d} " + "x" * 60 for i in range(200))
    pedacos = _partir(texto)
    assert len(pedacos) > 1
    assert all(len(p) <= LIMITE_TELEGRAM for p in pedacos)
    assert "".join(pedacos).replace("\n", "") == texto.replace("\n", "")
