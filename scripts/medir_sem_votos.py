"""Medição descartável (nunca mesclar): por que candidaturas do TSE não têm linha de votos?

Compara `(CD_ELEICAO, NR_TURNO, SQ_CANDIDATO)` do `consulta_cand_2026.zip` (todos os CSVs, como o
`ZipCsvReader`) com o do `votacao_candidato_munzona_2026.zip` (só o `_BRASIL.csv`, como o
`ZipCsvSumReader`, ADR 0039). Só contagens e categorias do TSE (`DS_CARGO`, `DS_SIT_TOT_TURNO`,
`SG_UF`): nenhum nome, documento ou id é impresso.
Hipótese a testar: as candidaturas sem votos são cargos que o arquivo de votos não tem (vice,
suplente); as outras seguem sem causa.
"""

import csv
import sys
import zipfile
from collections import Counter

csv.field_size_limit(10_000_000)

CHAVE = ("CD_ELEICAO", "NR_TURNO", "SQ_CANDIDATO")
EXTRAS = ("DS_CARGO", "SG_UF", "DS_SIT_TOT_TURNO")


def linhas(zf, item, colunas):
    """Gera um dicionário por linha, só com as colunas pedidas que existem no cabeçalho."""
    with zf.open(item.filename) as bruto:
        leitor = csv.reader((b.decode("latin-1") for b in bruto), delimiter=";", quotechar='"')
        cabecalho = next(leitor)
        indice = {c: n for n, c in enumerate(cabecalho)}
        faltam = [c for c in colunas if c not in indice]
        if faltam:
            print(f"{item.filename}: colunas ausentes {faltam}", flush=True)
        presentes = [c for c in colunas if c in indice]
        for linha in leitor:
            if len(linha) != len(cabecalho):
                yield None
                continue
            yield {c: linha[indice[c]] for c in presentes}


def ler(caminho, so_brasil):
    """Devolve `{chave: (DS_CARGO, SG_UF, DS_SIT_TOT_TURNO)}` e a contagem de linhas."""
    chaves = {}
    total = Counter()
    with zipfile.ZipFile(caminho) as zf:
        itens = [i for i in zf.infolist() if i.filename.lower().endswith(".csv")]
        if so_brasil:
            itens = [i for i in itens if i.filename.upper().endswith("_BRASIL.CSV")]
        print(f"{caminho}: {len(itens)} item(ns) CSV lido(s)", flush=True)
        for item in itens:
            for dados in linhas(zf, item, (*CHAVE, *EXTRAS)):
                if dados is None:
                    total["linha_com_tamanho_errado"] += 1
                    continue
                total["linhas"] += 1
                chave = tuple(dados.get(c, "?") for c in CHAVE)
                chaves.setdefault(chave, tuple(dados.get(c, "?") for c in EXTRAS))
    return chaves, total


def main(consulta, votos):
    cand, cand_total = ler(consulta, False)
    print("consulta: linhas", dict(cand_total), "chaves distintas", len(cand), flush=True)
    vot, vot_total = ler(votos, True)
    print("votos (_BRASIL): linhas", dict(vot_total), "chaves distintas", len(vot), flush=True)

    sem_votos = cand.keys() - vot.keys()
    cargos_com_votos = {v[0] for v in vot.values()}
    print("\nsem linha de votos:", len(sem_votos), "| só nos votos:", len(vot.keys() - cand.keys()))
    print("cargos que têm linha de votos:", sorted(cargos_com_votos))

    print("\n=== Todas as candidaturas da consulta, por DS_CARGO")
    for cargo, n in Counter(v[0] for v in cand.values()).most_common():
        print(f"  {cargo}: {n}")
    print("\n=== Candidaturas COM linha de votos, por DS_CARGO (cargo da consulta)")
    com_votos = cand.keys() & vot.keys()
    for cargo, n in Counter(cand[k][0] for k in com_votos).most_common():
        print(f"  {cargo}: {n}")

    print("\n=== Candidaturas SEM linha de votos, por DS_CARGO e DS_SIT_TOT_TURNO")
    for (cargo, situacao), n in Counter((cand[k][0], cand[k][2]) for k in sem_votos).most_common():
        print(f"  {cargo} | {situacao}: {n}")

    de_cargo_sem_votos = [k for k in sem_votos if cand[k][0] not in cargos_com_votos]
    de_cargo_com_votos = [k for k in sem_votos if cand[k][0] in cargos_com_votos]
    print("\n=== Explicação pelo cargo")
    print("sem votos e de cargo que o arquivo de votos NÃO tem:", len(de_cargo_sem_votos))
    print("sem votos e de cargo que o arquivo de votos TEM:", len(de_cargo_com_votos))

    print("\n=== As que sobram (cargo com votos no arquivo), por cargo | situação | turno")
    resto = Counter((cand[k][0], cand[k][2], k[1]) for k in de_cargo_com_votos)
    for (cargo, situacao, turno), n in resto.most_common(30):
        print(f"  {cargo} | {situacao} | turno {turno}: {n}")
    print("\n=== As que sobram, por UF (15 maiores) e candidaturas do mesmo cargo por UF")
    por_uf = Counter(cand[k][1] for k in de_cargo_com_votos)
    todas_uf = Counter(v[1] for v in cand.values())
    for uf, n in por_uf.most_common(15):
        print(f"  {uf}: {n} sem votos de {todas_uf[uf]} candidaturas")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
