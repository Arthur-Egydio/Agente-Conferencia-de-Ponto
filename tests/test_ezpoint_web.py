from datetime import date

import pytest

from conftest import COLABORADORES, EMPRESA_CERTA, PDF_FALSO, SENHA_CERTA, USUARIO_SEM_MOTIVO
from ezpoint_web import LOTE, ErroEzPoint, EzPointWeb, LoginRecusado


def test_login_passa_pelo_servidor_da_empresa(ezpoint_falso):
    ez = EzPointWeb("empresa-teste", "robo", SENHA_CERTA)
    ez.entrar()
    assert ez.base.startswith("http://localhost:")
    hosts = [h.split(":")[0] for m, h, p, _ in ezpoint_falso.pedidos if p == "/LoginAction.do"]
    assert hosts == ["127.0.0.1", "localhost"]


def logins(estado):
    return [h for m, h, p, _ in estado.pedidos if p == "/LoginAction.do" and h.startswith("127.0.0.1")]


def test_site_sobrecarregado_tenta_de_novo_e_entra(ezpoint_falso):
    ezpoint_falso.logins_com_falha = 2
    ez = EzPointWeb(EMPRESA_CERTA, "robo", SENHA_CERTA)
    ez.entrar()
    assert ez.base.startswith("http://localhost:")
    assert len(logins(ezpoint_falso)) == 3


def test_site_fora_do_ar_a_rodada_toda_desiste_com_o_status(ezpoint_falso):
    ezpoint_falso.logins_com_falha = 99
    with pytest.raises(ErroEzPoint, match=r"HTTP 503.*título: 503 Service Unavailable"):
        EzPointWeb(EMPRESA_CERTA, "robo", SENHA_CERTA).entrar()
    assert len(logins(ezpoint_falso)) == 3


def test_recusa_com_motivo_nao_e_repetida(ezpoint_falso):
    with pytest.raises(LoginRecusado):
        EzPointWeb(EMPRESA_CERTA, "robo", "errada").entrar()
    assert len(logins(ezpoint_falso)) == 1


def test_empresa_errada_repete_o_aviso_do_ezpoint(ezpoint_falso):
    with pytest.raises(ErroEzPoint, match=r"recusou o login em 127\.0\.0\.1:\d+: Empresa não encontrada!$"):
        EzPointWeb("empresa-errada", "robo", SENHA_CERTA).entrar()


def test_senha_errada_repete_o_aviso_do_servidor_da_empresa(ezpoint_falso):
    with pytest.raises(ErroEzPoint, match=r"recusou o login em localhost:\d+: Usuário ou senha inválidos!$") as e:
        EzPointWeb(EMPRESA_CERTA, "robo", "errada").entrar()
    assert "errada" not in str(e.value).replace("senha inválidos", "")


def test_recusa_sem_aviso_descreve_a_pagina_sem_dados_pessoais(ezpoint_falso):
    with pytest.raises(ErroEzPoint, match="não aceitou o login em localhost") as e:
        EzPointWeb(EMPRESA_CERTA, USUARIO_SEM_MOTIVO, SENHA_CERTA).entrar()
    msg = str(e.value)
    assert "HTTP 200" in msg and "título: EzPoint Web" in msg
    assert "isAutenticacao=true" in msg                  # a marca que denuncia o MFA
    assert USUARIO_SEM_MOTIVO + "," not in msg and "login=" not in msg   # o eco do usuário fica fora
    assert "[Ljava" not in msg


def test_baixa_o_pdf_do_dia_com_todos_os_colaboradores(ezpoint_falso):
    ez = EzPointWeb("empresa-teste", "robo", SENHA_CERTA)
    ez.entrar()
    pdf = ez.baixar_espelho(date(2026, 12, 1))

    assert pdf == PDF_FALSO
    assert ezpoint_falso.consultas_pdf == 2          # esperou o PDF ficar pronto
    ids = [i for i, _ in COLABORADORES]
    lotes = ezpoint_falso.posts("processaDadosRelatorio.do")
    assert len(lotes) == 2                           # 12 colaboradores em lotes de 7
    primeiro, segundo = (dict(c) for c in lotes)
    assert primeiro["idFunc"] == ",idFunc=".join(ids[:LOTE])
    assert (primeiro["indice"], segundo["indice"]) == ("6", "11")
    assert primeiro["inicio"] == primeiro["fim"] == "01/12/2026"
    assert [v for k, v in lotes[0] if k == "funcTodos"] == ids


def test_ignorados_ficam_fora_do_relatorio(ezpoint_falso):
    ez = EzPointWeb("empresa-teste", "robo", SENHA_CERTA)
    ez.entrar()
    demitidos = {COLABORADORES[0][0], COLABORADORES[5][0]}
    ez.baixar_espelho(date(2026, 12, 1), ignorar=frozenset(demitidos))

    pedidos = [v for c in ezpoint_falso.posts("processaDadosRelatorio.do") for k, v in c if k == "funcTodos"]
    assert pedidos and not demitidos & set(pedidos)
    assert len(set(pedidos)) == len(COLABORADORES) - 2


def test_lista_de_colaboradores_ignora_outros_selects(ezpoint_falso):
    ez = EzPointWeb("empresa-teste", "robo", SENHA_CERTA)
    ez.entrar()
    assert ez.colaboradores() == COLABORADORES


def test_diagnostico_nunca_grava_a_senha(ezpoint_falso, tmp_path):
    ez = EzPointWeb("empresa-teste", "robo", SENHA_CERTA, diagnostico=str(tmp_path))
    ez.entrar()
    ez.baixar_espelho(date(2026, 12, 1))

    arquivos = list(tmp_path.iterdir())
    assert any(a.suffix == ".pdf" for a in arquivos)
    for a in arquivos:
        assert SENHA_CERTA.encode() not in a.read_bytes(), a.name
