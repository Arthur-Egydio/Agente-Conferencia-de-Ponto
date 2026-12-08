"""Decisões do agente.py: que dias mandar, quando avisar, quando calar e o que anotar como enviado."""
import json
import sys
from datetime import date, datetime

import pytest

import agente
from ezpoint_web import ErroEzPoint


class Mundo:
    """Telegram, EzPoint e relógio de mentira para uma rodada do agente."""

    def __init__(self, monkeypatch, tmp_path):
        self.mp = monkeypatch
        self.enviadas: list[str] = []
        self.logins = 0
        self.falhar_em: set[date] = set()
        self.estado = tmp_path / "estado" / "enviados.json"
        monkeypatch.setenv("PONTO_ESTADO", str(self.estado))
        monkeypatch.setattr(agente, "enviar_telegram", self.enviadas.append)
        monkeypatch.setattr(agente, "conectar", self._conectar)
        monkeypatch.setattr(agente, "relatorio_do_dia", self._relatorio)
        self.relogio(2026, 12, 2, 8, 10)          # quarta, rodada das 08:10

    def _conectar(self, diagnostico):
        self.logins += 1
        return "sessão"

    def _relatorio(self, ez, dia, diagnostico):
        if dia in self.falhar_em:
            raise ErroEzPoint("site fora do ar")
        return [f"ponto de {dia:%d/%m}"]

    def relogio(self, *quando):
        class Relogio(datetime):
            @classmethod
            def now(cls, tz=None):
                return cls(*quando)
        self.mp.setattr(agente, "datetime", Relogio)

    def rodar(self, *argumentos) -> int:
        self.mp.setattr(sys, "argv", ["agente.py", *argumentos])
        return agente.main()

    def anotados(self) -> list[str]:
        return json.loads(self.estado.read_text(encoding="utf-8"))["enviados"]

    def anotar(self, desde: str, *enviados: str):
        self.estado.parent.mkdir(parents=True, exist_ok=True)
        self.estado.write_text(json.dumps({"desde": desde, "enviados": list(enviados)}))


@pytest.fixture
def mundo(monkeypatch, tmp_path):
    return Mundo(monkeypatch, tmp_path)


def test_primeira_rodada_manda_so_ontem(mundo):
    assert mundo.rodar() == 0
    assert mundo.enviadas == ["ponto de 01/12"]
    assert mundo.anotados() == ["2026-12-01"]


def test_segunda_rodada_da_manha_nao_repete(mundo):
    mundo.rodar()
    mundo.relogio(2026, 12, 2, 9, 10)
    assert mundo.rodar() == 0
    assert mundo.enviadas == ["ponto de 01/12"] and mundo.logins == 1


def test_pc_desligado_no_fim_de_semana_manda_os_dias_atrasados(mundo):
    mundo.anotar("2026-11-26", "2026-11-26")          # quinta foi; sexta, sábado e domingo não
    mundo.relogio(2026, 11, 30, 8, 25)                # segunda, PC ligado às 08:25
    assert mundo.rodar() == 0
    assert [m.split("\n")[-1] for m in mundo.enviadas] == ["ponto de 27/11", "ponto de 28/11", "ponto de 29/11"]
    assert all(m.startswith("⏳") for m in mundo.enviadas[:2])     # sexta e sábado chegam marcados
    assert not mundo.enviadas[2].startswith("⏳")                  # domingo é o "ontem" normal
    assert mundo.logins == 1                                      # um login só para os três dias
    assert mundo.anotados()[-3:] == ["2026-11-27", "2026-11-28", "2026-11-29"]


def test_no_maximo_uma_semana_de_atraso(mundo):
    mundo.anotar("2026-10-01", "2026-10-31")
    mundo.rodar()
    assert len(mundo.enviadas) == agente.JANELA
    assert mundo.enviadas[0].endswith("ponto de 25/11")


def test_falha_no_meio_guarda_o_que_ja_foi_e_tenta_o_resto_depois(mundo):
    mundo.anotar("2026-11-28", "2026-11-28")
    mundo.relogio(2026, 12, 1, 8, 10)
    mundo.falhar_em = {date(2026, 11, 30)}
    assert mundo.rodar() == 0                          # antes das 10:30 a falha fica quieta
    assert len(mundo.enviadas) == 1 and mundo.anotados()[-1] == "2026-11-29"

    mundo.falhar_em = set()
    mundo.relogio(2026, 12, 1, 9, 10)
    mundo.rodar()
    assert mundo.enviadas[-1] == "ponto de 30/11" and mundo.anotados()[-1] == "2026-11-30"


def test_falha_nas_primeiras_rodadas_fica_quieta(mundo):
    mundo.falhar_em = {date(2026, 12, 1)}
    assert mundo.rodar() == 0
    assert mundo.enviadas == [] and not mundo.estado.exists()


def test_falha_na_ultima_tentativa_avisa(mundo):
    mundo.falhar_em = {date(2026, 12, 1)}
    assert mundo.rodar("--ultima-tentativa") == 1
    assert len(mundo.enviadas) == 1
    assert "01/12/2026" in mundo.enviadas[0] and "site fora do ar" in mundo.enviadas[0]


def test_aviso_de_falha_conta_os_dias_que_ficaram_para_tras(mundo):
    mundo.anotar("2026-11-28", "2026-11-28")
    mundo.relogio(2026, 12, 1, 10, 40)
    mundo.falhar_em = {date(2026, 11, 29), date(2026, 11, 30)}
    assert mundo.rodar() == 1
    assert "29/11/2026" in mundo.enviadas[0] and "mais 1 dia(s)" in mundo.enviadas[0]


def test_depois_das_10h30_qualquer_rodada_e_a_ultima(mundo):
    mundo.falhar_em = {date(2026, 12, 1)}
    mundo.relogio(2026, 12, 2, 10, 50)
    assert mundo.rodar() == 1
    assert len(mundo.enviadas) == 1


def test_dia_pedido_na_mao_nao_repete_sem_reenviar(mundo):
    mundo.rodar()
    assert mundo.rodar("--dia", "2026-12-01") == 0
    assert len(mundo.enviadas) == 1
    assert mundo.rodar("--dia", "2026-12-01", "--reenviar") == 0
    assert len(mundo.enviadas) == 2


def test_mostrar_nao_manda_nem_anota(mundo, capsys):
    assert mundo.rodar("--mostrar") == 0
    assert mundo.enviadas == [] and not mundo.estado.exists()
    assert "ponto de 01/12" in capsys.readouterr().out


def test_lembra_de_renovar_o_token_um_mes_antes(mundo, monkeypatch):
    monkeypatch.setenv("CRON_TOKEN_VENCE", "2026-12-20")      # rodada de 02/12: faltam 18 dias
    mundo.rodar()
    assert mundo.enviadas[0] == "ponto de 01/12"
    assert "vence em 20/12/2026" in mundo.enviadas[1] and "18 dias" in mundo.enviadas[1]

    mundo.relogio(2026, 12, 2, 9, 10)                         # 2ª rodada da manhã: nada novo
    mundo.rodar()
    assert len(mundo.enviadas) == 2                           # o lembrete não se repete no dia


@pytest.mark.parametrize("vence, esperado", [
    ("2027-12-04", None),                     # longe: nada
    ("2026-11-30", "venceu em 30/11/2026"),   # já venceu: o despertador principal parou
    ("04/12/2027", None),                     # data mal escrita: ignora, sem quebrar o relatório
])
def test_aviso_do_token(monkeypatch, vence, esperado):
    monkeypatch.setenv("CRON_TOKEN_VENCE", vence)
    aviso = agente.aviso_do_token(date(2026, 12, 2))
    assert (aviso is None) if esperado is None else (esperado in aviso)


def test_secret_faltando_diz_qual_e_nao_tenta_o_login(monkeypatch):
    monkeypatch.setenv("EZPOINT_EMPRESA", "empresa-teste")
    monkeypatch.setenv("EZPOINT_USUARIO", "  ")          # secret criado em branco
    monkeypatch.delenv("EZPOINT_SENHA", raising=False)   # secret que não existe
    monkeypatch.setattr(agente, "EzPointWeb", lambda *a: pytest.fail("não devia tentar o login"))
    with pytest.raises(ErroEzPoint, match="EZPOINT_USUARIO, EZPOINT_SENHA") as e:
        agente.conectar(None)
    assert "EZPOINT_EMPRESA" not in str(e.value)
