"""Leitura do PDF "Espelho de Pontos" do EzPoint Web (RW Tech).

Layout: uma página por colaborador. Cabeçalho com Nome/Cargo/jornada, uma
tabela com uma linha por dia (Data | Pontos | CH HN HT EX EN AT FA AE AN EX1)
e o rodapé com os totais. As batidas e os totais saem da mesma linha do dia,
então a separação é feita pela posição horizontal das palavras.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

import pdfplumber

HORA = re.compile(r"^\d{2}:\d{2}$")
DATA_DIA = re.compile(r"^\d{2}/\d{2}$")
COLUNAS = ("CH", "HN", "HT", "EX", "EN", "AT", "FA", "AE", "AN", "EX1")


def minutos(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


@dataclass
class Dia:
    data: date
    dia_semana: str              # "Seg", "Ter", ... como vem no PDF
    batidas: list[str]           # horários na ordem, como impressos
    totais: dict[str, int] = field(default_factory=dict)  # coluna -> minutos

    def total(self, coluna: str) -> int:
        return self.totais.get(coluna, 0)


@dataclass
class Colaborador:
    nome: str
    cargo: str
    jornada: list[str]           # ex.: ["08:00", "12:00", "13:00", "17:00"]
    dias: list[Dia]


def _campo(texto: str, rotulo: str, ate: str | None = None) -> str:
    padrao = rf"{rotulo}:\s*(.*?)\s*(?:{ate}|$)" if ate else rf"{rotulo}:\s*(.*)"
    m = re.search(padrao, texto, re.MULTILINE)
    return m.group(1).strip() if m else ""


def _ano_do_periodo(texto: str) -> int:
    m = re.search(r"Período:\s*\d{2}/\d{2}/(\d{4})", texto)
    if not m:
        raise ValueError("Período não encontrado no espelho de ponto")
    return int(m.group(1))


def _ler_pagina(pagina) -> Colaborador | None:
    texto = pagina.extract_text() or ""
    if "Nome:" not in texto:
        return None

    nome = _campo(texto, "Nome")
    cargo = _campo(texto, "Cargo", "Depart")
    m = re.search(r"\(CH\)\s*:\s*([\d:\s-]+)", texto)
    jornada = re.findall(r"\d{2}:\d{2}", m.group(1)) if m else []
    ano = _ano_do_periodo(texto)

    palavras = pagina.extract_words()
    cab = next((w for w in palavras if w["text"] == "Pontos"), None)
    if cab is None:
        raise ValueError(f"Tabela de pontos não encontrada para {nome}")
    linha_cab = cab["top"]
    pos_col = {w["text"]: w["x0"] for w in palavras
               if abs(w["top"] - linha_cab) < 2 and w["text"] in COLUNAS}
    limite_pontos = pos_col["CH"] - 10   # tudo à esquerda de CH é batida

    # agrupa as palavras abaixo do cabeçalho em linhas (mesmo "top")
    linhas: dict[int, list[dict]] = {}
    for w in palavras:
        if w["top"] > linha_cab + 5:
            linhas.setdefault(round(w["top"]), []).append(w)

    dias: list[Dia] = []
    for _, ws in sorted(linhas.items()):
        ws.sort(key=lambda w: w["x0"])
        if not ws or not DATA_DIA.match(ws[0]["text"]):
            continue
        d, mth = map(int, ws[0]["text"].split("/"))
        dia_semana = ws[1]["text"] if len(ws) > 1 else ""
        batidas, totais = [], {}
        for w in ws[2:]:
            if not HORA.match(w["text"]):
                continue
            if w["x0"] < limite_pontos:
                batidas.append(w["text"])
            else:
                col = min(pos_col, key=lambda c: abs(pos_col[c] - w["x0"]))
                totais[col] = minutos(w["text"])
        dias.append(Dia(date(ano, mth, d), dia_semana, batidas, totais))

    return Colaborador(nome, cargo, jornada, dias)


def ler_espelho(caminho_pdf: str) -> list[Colaborador]:
    with pdfplumber.open(caminho_pdf) as pdf:
        colaboradores = [c for p in pdf.pages if (c := _ler_pagina(p))]
    if not colaboradores:
        raise ValueError("Nenhum colaborador encontrado no PDF")
    return colaboradores
