"""Medição descartável (nunca mesclar): o que explica nominais > válidos nos votos do TSE.

Lê as 27 UFs e o `_BR` do `votacao_candidato_munzona_2026` (não lê o `_BRASIL.csv`, que repete os
outros: ADR 0039). Só agregados por valor de `NM_TIPO_DESTINACAO_VOTOS`; nenhum nome, SQ ou
documento é impresso. Pergunta: a diferença `QT_VOTOS_NOMINAIS` - `QT_VOTOS_NOMINAIS_VALIDOS`
aparece só em `Anulado sub judice`, em todas as UFs, e nenhum candidato mistura destinações?
"""

import csv
import sys
import zipfile
from collections import Counter, defaultdict

COLUNAS = (
    "NM_TIPO_DESTINACAO_VOTOS",
    "QT_VOTOS_NOMINAIS",
    "QT_VOTOS_NOMINAIS_VALIDOS",
    "SQ_CANDIDATO",
    "NR_TURNO",
)
VALIDO = "Válido"

csv.field_size_limit(10_000_000)


def inteiro(texto):
    try:
        return int(texto)
    except ValueError:
        return None


def itens_a_ler(zf):
    return [
        i
        for i in zf.infolist()
        if i.filename.lower().endswith(".csv") and not i.filename.upper().endswith("_BRASIL.CSV")
    ]


def main(caminho):
    linhas = Counter()
    nominais = Counter()
    validos = Counter()
    violacoes = Counter()
    ruins = Counter()
    destinacoes_do_candidato = defaultdict(set)
    diferenca_por_item = {}

    with zipfile.ZipFile(caminho) as zf:
        itens = itens_a_ler(zf)
        print("itens lidos (sem o _BRASIL):", len(itens), [i.filename for i in itens], flush=True)
        for item in itens:
            do_item = Counter()
            with zf.open(item.filename) as bruto:
                texto = (b.decode("latin-1") for b in bruto)
                leitor = csv.reader(texto, delimiter=";", quotechar='"')
                cabecalho = next(leitor)
                indice = {c: n for n, c in enumerate(cabecalho)}
                faltam = [c for c in COLUNAS if c not in indice]
                if faltam:
                    print(f"{item.filename}: colunas ausentes {faltam}", flush=True)
                    ruins["item_sem_coluna"] += 1
                    continue
                i_dest = indice["NM_TIPO_DESTINACAO_VOTOS"]
                i_nom = indice["QT_VOTOS_NOMINAIS"]
                i_val = indice["QT_VOTOS_NOMINAIS_VALIDOS"]
                i_sq = indice["SQ_CANDIDATO"]
                i_turno = indice["NR_TURNO"]
                for linha in leitor:
                    if len(linha) != len(cabecalho):
                        ruins["linha_com_tamanho_errado"] += 1
                        continue
                    destinacao = linha[i_dest]
                    nom = inteiro(linha[i_nom])
                    val = inteiro(linha[i_val])
                    if nom is None or val is None:
                        ruins["voto_nao_inteiro"] += 1
                        continue
                    linhas[destinacao] += 1
                    nominais[destinacao] += nom
                    validos[destinacao] += val
                    do_item[destinacao] += nom - val
                    destinacoes_do_candidato[(linha[i_sq], linha[i_turno])].add(destinacao)
                    if val > nom:
                        violacoes["validos_acima_dos_nominais"] += 1
                    if destinacao == VALIDO and val != nom:
                        violacoes["valido_com_diferenca"] += 1
                    if destinacao != VALIDO and val != 0:
                        violacoes["nao_valido_com_validos_diferente_de_zero"] += 1
            diferenca_por_item[item.filename] = dict(do_item)
            print(f"{item.filename}: nominais - válidos por destinação = {dict(do_item)}")

    print("\n=== Total (UFs + _BR, sem o _BRASIL)")
    print("linhas por destinação:", dict(linhas))
    print("votos nominais por destinação:", dict(nominais))
    print("votos válidos por destinação:", dict(validos))
    diferenca = sum(nominais.values()) - sum(validos.values())
    print("nominais - válidos (total):", diferenca, "(Sessão 148: 1.376.172 com o _BRASIL junto)")
    print("violações das regras:", dict(violacoes))
    print("linhas descartadas:", dict(ruins))
    com_anulado = sorted(
        nome
        for nome, dif in diferenca_por_item.items()
        if any(k != VALIDO and v for k, v in dif.items())
    )
    print("itens com nominais - válidos > 0 fora de 'Válido':", len(com_anulado), com_anulado)
    mistura = Counter(
        tuple(sorted(destinos))
        for destinos in destinacoes_do_candidato.values()
        if len(destinos) > 1
    )
    print("candidato+turno distintos:", len(destinacoes_do_candidato))
    print("candidato+turno que misturam destinações:", dict(mistura))


if __name__ == "__main__":
    main(sys.argv[1])
