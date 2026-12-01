"""Medição descartável (nunca mesclar): os ids do bruto de votos ligam às candidaturas do TSE?

Compara `(CD_ELEICAO, NR_TURNO, SQ_CANDIDATO)` do `consulta_cand_2026.zip` (todos os CSVs, como o
`ZipCsvReader`) com o do `votacao_candidato_munzona_2026.zip` (só o `_BRASIL.csv`, como o
`ZipCsvSumReader`, ADR 0039). Só contagens e categorias do TSE: nenhum nome ou id é impresso.
Pergunta: a ligação por SQ + código da eleição + turno funciona com dado real, e há sobreposição
parcial (mesmo SQ com outro código ou turno)?
"""

import csv
import sys
import zipfile
from collections import Counter, defaultdict

csv.field_size_limit(10_000_000)

CHAVE = ("CD_ELEICAO", "NR_TURNO", "SQ_CANDIDATO")
EXTRAS_CONSULTA = ("DS_SITUACAO_CANDIDATURA", "DS_SIT_TOT_TURNO")


def formato(texto):
    """Troca dígitos por 9: `01/12/2026` vira `99/99/9999`."""
    return "".join("9" if c.isdigit() else c for c in texto)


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


def ler(caminho, so_brasil, extras):
    chaves = {}
    por_sq = defaultdict(set)
    datas = Counter()
    total = Counter()
    with zipfile.ZipFile(caminho) as zf:
        itens = [i for i in zf.infolist() if i.filename.lower().endswith(".csv")]
        if so_brasil:
            itens = [i for i in itens if i.filename.upper().endswith("_BRASIL.CSV")]
        print(f"{caminho}: {len(itens)} item(ns) CSV lido(s)", flush=True)
        for item in itens:
            for dados in linhas(zf, item, (*CHAVE, "DT_GERACAO", *extras)):
                if dados is None:
                    total["linha_com_tamanho_errado"] += 1
                    continue
                total["linhas"] += 1
                datas[formato(dados.get("DT_GERACAO", "?"))] += 1
                chave = tuple(dados.get(c, "?") for c in CHAVE)
                chaves.setdefault(chave, tuple(dados.get(c, "?") for c in extras))
                por_sq[chave[2]].add((chave[0], chave[1]))
    return chaves, por_sq, datas, total


def main(consulta, votos):
    cand, cand_sq, cand_datas, cand_total = ler(consulta, False, EXTRAS_CONSULTA)
    print("consulta: linhas", dict(cand_total), "chaves distintas", len(cand), flush=True)
    print("consulta: formato de DT_GERACAO", dict(cand_datas), flush=True)
    vot, vot_sq, vot_datas, vot_total = ler(votos, True, ())
    print("votos (_BRASIL): linhas", dict(vot_total), "chaves distintas", len(vot), flush=True)
    print("votos: formato de DT_GERACAO", dict(vot_datas), flush=True)

    ambas = cand.keys() & vot.keys()
    so_cand = cand.keys() - vot.keys()
    so_vot = vot.keys() - cand.keys()
    print("\n=== Chave (CD_ELEICAO, NR_TURNO, SQ_CANDIDATO)")
    print(
        "nas duas:", len(ambas), "| só na consulta:", len(so_cand), "| só nos votos:", len(so_vot)
    )

    sq_ambos = cand_sq.keys() & vot_sq.keys()
    print("\n=== Só por SQ_CANDIDATO")
    print("SQ nos dois arquivos:", len(sq_ambos))
    print("SQ só na consulta:", len(cand_sq.keys() - vot_sq.keys()))
    print("SQ só nos votos:", len(vot_sq.keys() - cand_sq.keys()))
    diferentes = [sq for sq in sq_ambos if cand_sq[sq] != vot_sq[sq]]
    print("SQ nos dois com conjunto (código, turno) DIFERENTE:", len(diferentes))
    sem_nada = [sq for sq in diferentes if not (cand_sq[sq] & vot_sq[sq])]
    print(
        "  desses, sem nenhum par (código, turno) em comum (ligaria o voto errado):", len(sem_nada)
    )
    print(
        "  desses, com algum par em comum (sobreposição parcial):", len(diferentes) - len(sem_nada)
    )

    print("\n=== Só na consulta (candidaturas sem linha de votos), por categoria do TSE")
    for n, nome in enumerate(EXTRAS_CONSULTA):
        contagem = Counter(cand[k][n] for k in so_cand)
        print(nome, dict(contagem.most_common(15)))
    print("\n=== Todas as candidaturas da consulta, mesma categoria (para comparar)")
    for n, nome in enumerate(EXTRAS_CONSULTA):
        print(nome, dict(Counter(v[n] for v in cand.values()).most_common(15)))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
