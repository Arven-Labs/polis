"""Medição descartável do `votacao_candidato_munzona_2026` do TSE (nunca mesclar).

Só agregados: nomes de arquivos e de colunas, contagens, somas e a contagem de valores de colunas
de baixa cardinalidade que não são nome nem documento. Nenhum nome de pessoa é impresso.
"""

import csv
import hashlib
import sys
import zipfile
from collections import Counter

PROIBIDAS = ("NM_", "NR_CPF", "DS_EMAIL", "NR_TITULO", "NR_CANDIDATO", "SQ_")
CHAVES_CANDIDATAS = [
    ("SQ_CANDIDATO", "NR_TURNO", "CD_MUNICIPIO", "NR_ZONA"),
    ("SQ_CANDIDATO", "NR_TURNO", "CD_MUNICIPIO", "NR_ZONA", "SG_UF"),
    ("SQ_CANDIDATO", "NR_TURNO", "SG_UF", "CD_MUNICIPIO", "NR_ZONA", "CD_CARGO"),
]

csv.field_size_limit(10_000_000)


def numero(texto):
    try:
        return int(texto)
    except ValueError:
        return None


def medir(zf, nome):
    print(f"\n=== {nome}", flush=True)
    with zf.open(nome) as bruto:
        linhas = (b.decode("latin-1") for b in bruto)
        leitor = csv.reader(linhas, delimiter=";", quotechar='"')
        cabecalho = next(leitor)
        print("colunas:", len(cabecalho), cabecalho)
        indice = {c: i for i, c in enumerate(cabecalho)}
        total = 0
        somas = Counter()
        valores = {c: Counter() for c in cabecalho if not c.startswith(PROIBIDAS)}
        estouro = set()
        chaves = {k: set() for k in CHAVES_CANDIDATAS if all(c in indice for c in k)}
        repetidas = Counter()
        candidatos = set()
        maior = {}
        for linha in leitor:
            total += 1
            if len(linha) != len(cabecalho):
                repetidas["linha_com_tamanho_errado"] += 1
                continue
            for c, cont in valores.items():
                if c in estouro:
                    continue
                cont[linha[indice[c]]] += 1
                if len(cont) > 60:
                    estouro.add(c)
                    cont.clear()
            for c in cabecalho:
                if c.startswith("QT_"):
                    n = numero(linha[indice[c]])
                    if n is not None:
                        somas[c] += n
                        maior[c] = max(maior.get(c, n), n)
            if "SQ_CANDIDATO" in indice:
                candidatos.add(linha[indice["SQ_CANDIDATO"]])
            for k, visto in chaves.items():
                h = hashlib.blake2b(
                    "\x1f".join(linha[indice[c]] for c in k).encode(), digest_size=8
                ).digest()
                if h in visto:
                    repetidas["|".join(k)] += 1
                else:
                    visto.add(h)
        print("linhas de dados:", total)
        print("SQ_CANDIDATO distintos:", len(candidatos))
        print("somas das colunas QT_*:", dict(somas))
        print("maior valor por coluna QT_*:", maior)
        print("chaves repetidas (linhas além da 1ª):", dict(repetidas))
        for c, cont in valores.items():
            if c in estouro:
                print(f"valores de {c}: mais de 60 distintos")
            elif cont:
                print(f"valores de {c}:", dict(cont.most_common(40)))


def main(caminho):
    with zipfile.ZipFile(caminho) as zf:
        itens = zf.infolist()
        print("itens no ZIP:", len(itens))
        for i in itens:
            print(f"  {i.filename}: {i.file_size} bytes, comprimido {i.compress_size}")
        for i in itens:
            if i.filename.lower().endswith(".csv"):
                medir(zf, i.filename)


if __name__ == "__main__":
    main(sys.argv[1])
