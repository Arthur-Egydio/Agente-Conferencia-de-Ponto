"""Regras de conferência e montagem da mensagem do Telegram (HTML)."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from html import escape

from espelho import Colaborador, Dia, minutos
from feriados import sem_expediente

JORNADA_PADRAO = ["08:00", "12:00", "13:00", "17:00"]
TOLERANCIA_MIN = 5          # CLT art. 58 §1º: até 5 min por marcação não conta
BATIDA_REPETIDA_MIN = 3     # batidas com até 3 min de diferença = mesma marcação
DIAS = {"Seg": "seg", "Ter": "ter", "Qua": "qua", "Qui": "qui",
        "Sex": "sex", "Sab": "sáb", "Sáb": "sáb", "Dom": "dom"}
LIMITE_TELEGRAM = 4000

# gravidade -> (ícone, título da seção), na ordem em que aparecem
EXTRA_DIA = 5
FOLGA = 6
SECOES = {
    0: ("🔴", "Faltas"),
    1: ("⚠️", "Batidas incompletas"),
    2: ("🟠", "Atrasos e saídas antecipadas"),
    EXTRA_DIA: ("🔵", "Dia extra trabalhado"),
    3: ("🟢", "Horas extras"),
    4: ("✅", "No horário"),
    FOLGA: ("💤", "Sem escala no dia (férias ou folga)"),
}
TITULO_FOLGA_SEM_EXPEDIENTE = "De folga"
FOLGA_NO_EZPOINT = "folga cadastrada no EzPoint"
DIVISOR = "━━━━━━━━━━━━"


def hm(m: int) -> str:
    """Duração legível: 7 min, 1h05."""
    return f"{m} min" if m < 60 else f"{m // 60}h{m % 60:02d}"


def nome_bonito(nome: str) -> str:
    minusculas = {"de", "da", "do", "das", "dos", "e"}
    partes = [p.lower() if p.lower() in minusculas else p.capitalize()
              for p in nome.split()]
    return " ".join(partes)


def sem_repetidas(batidas: list[str]) -> list[str]:
    limpas: list[str] = []
    for b in batidas:
        if limpas and minutos(b) - minutos(limpas[-1]) <= BATIDA_REPETIDA_MIN:
            continue
        limpas.append(b)
    return limpas


def _atraso(diff: int, texto: str) -> str:
    return f"{texto} +{hm(diff)}" + (" (tolerância)" if diff <= TOLERANCIA_MIN else "")


@dataclass
class Linha:
    nome: str
    batidas: list[str]
    gravidade: int
    avisos: list[str] = field(default_factory=list)


def conferir_dia(col: Colaborador, dia: Dia, motivo: str | None = None) -> Linha:
    """Classifica o dia de um colaborador. motivo: por que o dia não tem expediente
    (feriado, fim de semana, folga no EzPoint); se faltar, vem do calendário."""
    j = [minutos(h) for h in (col.jornada if len(col.jornada) == 4 else JORNADA_PADRAO)]
    ent, sai_alm, vol_alm, sai = j
    b = sem_repetidas(dia.batidas)
    bm = [minutos(x) for x in b]
    nome = nome_bonito(col.nome)
    extra = dia.total("EX") + dia.total("EN")

    if motivo or sem_expediente(dia.data):
        if not b:
            return Linha(nome, b, FOLGA)     # folga: não é falta, mas aparece na lista
        trabalhado = sum(bm[i + 1] - bm[i] for i in range(0, len(bm) - 1, 2))
        avisos = [f"trabalhou {hm(trabalhado)}"] if trabalhado else []
        if len(b) % 2:
            avisos.append("número ímpar de batidas, falta uma marcação")
        return Linha(nome, b, EXTRA_DIA, avisos)

    if dia.total("CH") == 0 and not b:
        return Linha(nome, b, FOLGA)         # sem escala no EzPoint (férias, folga)

    if not b:
        return Linha(nome, b, 0, ["sem nenhuma batida"])

    avisos: list[str] = []
    gravidade = 4

    if len(b) % 2:
        avisos.append("número ímpar de batidas, falta uma marcação")
        gravidade = 1
    elif len(b) == 2:
        if bm[0] >= sai_alm:
            avisos.append("não registrou a manhã")
        elif bm[1] <= vol_alm + 30:
            avisos.append("não registrou a tarde")
        else:
            avisos.append("sem registro do almoço")
        gravidade = 1

    tem_manha = bm[0] < sai_alm
    tem_tarde = bm[-1] > vol_alm

    if tem_manha and bm[0] > ent:
        avisos.append(_atraso(bm[0] - ent, "entrada"))
        gravidade = min(gravidade, 2)
    if len(bm) >= 4 and bm[2] > vol_alm:
        avisos.append(_atraso(bm[2] - vol_alm, "volta do almoço"))
        gravidade = min(gravidade, 2)
    if tem_tarde and bm[-1] < sai:
        diff = sai - bm[-1]
        avisos.append(f"saiu {hm(diff)} antes" + (" (tolerância)" if diff <= TOLERANCIA_MIN else ""))
        gravidade = min(gravidade, 2)
    if extra:
        avisos.append(f"extra {hm(extra)}")
        gravidade = min(gravidade, 3)

    # atraso só dentro da tolerância não tira ninguém de "No horário"
    if gravidade == 2 and all("(tolerância)" in a or a.startswith("extra")
                              for a in avisos):
        gravidade = 3 if extra else 4
    return Linha(nome, b, gravidade, avisos)


def _item(l: Linha) -> str:
    """Bloco de um colaborador: nome, batidas e um aviso por linha."""
    partes = [f"<b>{escape(l.nome)}</b>"]
    if l.batidas:
        partes.append("🕒 " + " · ".join(l.batidas))
    for aviso in l.avisos:
        # em "No horário" só sobra nota de tolerância: vai discreta
        texto = f"<i>{escape(aviso)}</i>" if l.gravidade == 4 else escape(aviso)
        partes.append(f"   ↳ {texto}")
    return "\n".join(partes)


def _bloco_dia(data: date, dia_semana: str, colaboradores: list[Colaborador],
               linhas: list[Linha], totais: dict[str, int], motivo: str | None) -> str:
    jornada = colaboradores[0].jornada if len(colaboradores[0].jornada) == 4 else JORNADA_PADRAO
    titulo = f"{DIAS.get(dia_semana, dia_semana.lower())}, {data:%d/%m/%Y}"
    blocos = ["\n".join([
        f"📋 <b>Ponto de {titulo}</b>",
        f"🗓️ Sem expediente ({escape(motivo)})" if motivo else
        f"🕗 Jornada {jornada[0]}–{jornada[1]} / {jornada[2]}–{jornada[3]}",
        f"👥 {len(colaboradores)} colaboradores",
    ])]
    for g, (icone, nome_secao) in SECOES.items():
        grupo = [l for l in linhas if l.gravidade == g]
        if not grupo:
            continue
        if g == FOLGA and motivo:
            nome_secao = TITULO_FOLGA_SEM_EXPEDIENTE
        blocos.append(f"{DIVISOR}\n{icone} <b>{nome_secao} ({len(grupo)})</b>")
        if g == FOLGA:   # só o nome: não há batida nem aviso
            blocos.append("\n".join(f"• {escape(l.nome)}" for l in grupo))
        else:
            blocos.extend(_item(l) for l in grupo)

    # em feriado que o EzPoint não conhece, ele conta falta indevida: aí os totais saem
    if not motivo or totais["FA"] == 0:
        blocos.append(
            f"{DIVISOR}\n📊 <i>Totais do EzPoint: atraso {hm(totais['AT'])} · falta {hm(totais['FA'])}"
            f" · extra {hm(totais['EX'] + totais['EN'])}</i>"
        )
    return "\n\n".join(blocos)


def _motivo_sem_expediente(data: date, dias: list[Dia]) -> str | None:
    """Feriado ou fim de semana pelo calendário; se não, folga que o EzPoint conhece:
    ninguém com carga horária nem falta no dia (recesso, ponte, feriado não listado)."""
    if motivo := sem_expediente(data):
        return motivo
    if all(d.total("CH") == 0 and d.total("FA") == 0 for d in dias):
        return FOLGA_NO_EZPOINT
    return None


def montar_mensagens(colaboradores: list[Colaborador]) -> list[str]:
    """Uma mensagem por dia do período, partida se passar do limite do Telegram.

    Todo colaborador do espelho aparece em alguma seção, inclusive quem estava de folga.
    """
    por_data: dict[date, list[tuple[Colaborador, Dia]]] = defaultdict(list)
    for c in colaboradores:
        for d in c.dias:
            por_data[d.data].append((c, d))

    mensagens: list[str] = []
    for data in sorted(por_data):
        pares = por_data[data]
        motivo = _motivo_sem_expediente(data, [d for _, d in pares])
        linhas = [conferir_dia(c, d, motivo) for c, d in pares]
        totais = {k: sum(d.total(k) for _, d in pares) for k in ("AT", "FA", "EX", "EN")}
        if all(l.gravidade == FOLGA for l in linhas):
            dia_sem = DIAS.get(pares[0][1].dia_semana, pares[0][1].dia_semana.lower())
            texto = (f"🗓️ Sem expediente ({escape(motivo)}): ninguém bateu ponto." if motivo
                     else "Ninguém trabalhou nem estava escalado.")
            mensagens.append(f"📋 <b>Ponto de {dia_sem}, {data:%d/%m/%Y}</b>\n{texto}")
            continue
        texto = _bloco_dia(data, pares[0][1].dia_semana, [c for c, _ in pares],
                           linhas, totais, motivo)
        mensagens.extend(_partir(texto))
    return mensagens


def _paragrafos(texto: str) -> list[str]:
    """Blocos separados por linha em branco; bloco maior que o limite vira vários."""
    saida: list[str] = []
    for bloco in texto.split("\n\n"):
        atual = ""
        for linha in bloco.split("\n"):
            if atual and len(atual) + len(linha) + 1 > LIMITE_TELEGRAM:
                saida.append(atual)
                atual = ""
            atual = f"{atual}\n{linha}" if atual else linha
        saida.append(atual)
    return saida


def _partir(texto: str) -> list[str]:
    """Parte a mensagem entre colaboradores, nunca no meio de um; o título de
    seção vai junto com o primeiro colaborador dela."""
    if len(texto) <= LIMITE_TELEGRAM:
        return [texto]
    pedacos: list[str] = []
    atual: list[str] = []
    for par in _paragrafos(texto):
        if atual and len("\n\n".join(atual + [par])) > LIMITE_TELEGRAM:
            leva = [atual.pop()] if len(atual) > 1 and atual[-1].startswith(DIVISOR) else []
            pedacos.append("\n\n".join(atual))
            atual = leva
        atual.append(par)
    return pedacos + ["\n\n".join(atual)]
