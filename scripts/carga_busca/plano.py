"""Imprime o `EXPLAIN (ANALYZE, BUFFERS)` das duas consultas da busca (ADR 0016) para 3 consultas
de amostra tiradas do arquivo de nomes (exata, com erro de digitação e prefixo), para as
consultas curtas de 2 letras do P-30 (ADR 0046), para prefixos de 3 e 4 letras e para duas
variantes da curta que mudam o resultado (sem `ORDER BY` e com corte de candidatos antes de
ordenar; só medem o custo).

Uso (no CI, depois do semeador): `python scripts/carga_busca/plano.py consultas.txt`.
Cada `EXPLAIN` roda 2 vezes e só o plano da segunda é impresso (a primeira esquenta o cache).
`buscar()` das consultas curtas e dos prefixos é cronometrado em 2 chamadas (o tempo impresso é
o da segunda) e mais uma chamada a `_POR_TOKENS` conta os exatos que decidem se a reserva por
trigramas roda, como em `search.buscar`. A reserva só é explicada quando essa condição a chama,
nas consultas curtas, nos prefixos e nas três amostras.
"""

import os
import sys
import time

import django

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
django.setup()

from django.db import connection, transaction  # noqa: E402

from apps.elections import search  # noqa: E402

# As mesmas consultas de 2 letras do job `pagina` (.github/workflows/carga-busca.yml:173).
CURTAS = ("ma", "an", "si", "ro")

# Prefixos de 3 e 4 letras das mesmas raízes (nomes do vocabulário do semeador).
TAMANHOS = {
    "3": ("mar", "sil", "ant", "rod"),
    "4": ("mari", "silv", "anto", "rodr"),
}
CORTE_CANDIDATOS = 5000

# Variante sem o `ORDER BY` caro: o `LIMIT 20` para assim que a varredura achar 20 linhas (nos
# planos medidos, `Seq Scan`); muda o resultado (20 arbitrários).
_SEM_ORDEM = (
    search._SELECT
    + "WHERE p.public_name_tsv @@ to_tsquery('simple', %s)"
    + search._FILTROS
    + "LIMIT %s"
)

# Variante com corte de candidatos antes de ordenar: corta 5.000 linhas arbitrárias que casam,
# ordena só essas e junta a candidatura só para as 20 finais; muda o resultado (pode perder o
# nome procurado). O LATERAL e a expressão do ORDER BY são cópia literal de `search._SELECT` e
# `search._POR_TOKENS` (sem filtros): se eles mudarem, atualizar aqui.
_COM_CORTE = """
WITH candidatos AS MATERIALIZED (
    SELECT p.id, p.cycle_year, p.tse_candidate_id, p.public_name
    FROM elections_person p
    WHERE p.public_name_tsv @@ to_tsquery('simple', %s)
    LIMIT %s
),
melhores AS (
    SELECT * FROM candidatos
    ORDER BY (btrim(regexp_replace(f_busca_normaliza(public_name), ' +', ' ', 'g')) = %s) DESC,
             length(public_name), id
    LIMIT %s
)
SELECT p.cycle_year, p.tse_candidate_id, p.public_name, c.state, c.party_acronym
FROM melhores p
LEFT JOIN LATERAL (
    SELECT ca.state, ca.party_acronym
    FROM elections_candidacy ca
    JOIN elections_election e ON e.id = ca.election_id
    WHERE ca.person_id = p.id
    ORDER BY e.date DESC, e.round DESC
    LIMIT 1
) c ON true
"""


def _tsquery_e_frase(consulta):
    tokens = search.normalizar_consulta(consulta)
    frase = " ".join(tokens)
    return " & ".join(f"{token}:*" for token in tokens), frase


def _parametros(consulta):
    """Os mesmos parâmetros que `search.buscar` monta para as duas consultas (sem filtros)."""
    tsquery, frase = _tsquery_e_frase(consulta)
    filtros = [None, None, None, None]
    return (
        search._POR_TOKENS,
        [tsquery, *filtros, frase, search.MAX_RESULTADOS],
        search._POR_SIMILARIDADE,
        [
            frase,
            frase,
            search.LIMIAR_DE_SIMILARIDADE,
            *filtros,
            frase,
            search.MAX_RESULTADOS,
        ],
    )


def explicar(titulo, sql, params, limiar=None):
    # `limiar`: o mesmo ajuste que `search._executar_reserva` faz (set_config local à transação).
    with transaction.atomic(), connection.cursor() as cursor:
        if limiar is not None:
            cursor.execute("SELECT set_config('pg_trgm.similarity_threshold', %s, true)", [limiar])
        for _ in range(2):
            cursor.execute("EXPLAIN (ANALYZE, BUFFERS) " + sql, params)
            linhas = [linha[0] for linha in cursor.fetchall()]
    print(f"\n=== {titulo} ===")
    print("\n".join(linhas))


def _explicar_busca(rotulo, consulta):
    """Explica o caminho por tokens e a reserva só quando `buscar` a chamaria."""
    sql_tokens, params_tokens, sql_reserva, params_reserva = _parametros(consulta)
    explicar(f"{rotulo}: caminho por tokens", sql_tokens, params_tokens)
    exatos = search._executar(sql_tokens, params_tokens)
    if len(exatos) < search.MINIMO_DE_RESULTADOS:
        explicar(
            f"{rotulo}: reserva por trigramas",
            sql_reserva,
            params_reserva,
            limiar=str(search.LIMIAR_DE_SIMILARIDADE),
        )
    else:
        print(
            f"{rotulo}: reserva não chamada: {len(exatos)} exatos >= {search.MINIMO_DE_RESULTADOS}"
        )


def _medir_buscar(rotulo, consulta):
    print(f"\n##### {rotulo}: {consulta!r}")
    # `buscar` é o caminho real (Python + Django + SQL); a primeira chamada esquenta o cache.
    for _ in range(2):
        inicio = time.perf_counter()
        resultados = search.buscar(consulta)
        duracao = (time.perf_counter() - inicio) * 1000
    aproximados = sum(1 for r in resultados if r["aproximado"])
    print(
        f"buscar({consulta!r}): {len(resultados)} resultados, {aproximados} da reserva, "
        f"{duracao:.1f} ms na segunda chamada"
    )
    _explicar_busca(f"{rotulo} {consulta!r}", consulta)


def medir_curtas():
    for consulta in CURTAS:
        _medir_buscar("curta", consulta)


def medir_tamanhos():
    for tamanho, consultas in TAMANHOS.items():
        for consulta in consultas:
            _medir_buscar(f"tamanho {tamanho}", consulta)


def medir_variantes():
    for consulta in CURTAS:
        tsquery, frase = _tsquery_e_frase(consulta)
        print(f"\n##### variantes para a curta {consulta!r}")
        explicar(
            f"curta {consulta!r}: sem ORDER BY (20 arbitrários)",
            _SEM_ORDEM,
            [tsquery, None, None, None, None, search.MAX_RESULTADOS],
        )
        explicar(
            f"curta {consulta!r}: corte de {CORTE_CANDIDATOS} candidatos antes de ordenar",
            _COM_CORTE,
            [tsquery, CORTE_CANDIDATOS, frase, search.MAX_RESULTADOS],
        )


def main(caminho):
    # Depois da carga o autovacuum pode cair em cima da medição; o job `pagina` já faz o mesmo
    # antes de medir. Só as duas tabelas da busca. Autocommit: `VACUUM` não roda dentro de
    # transação.
    with connection.cursor() as cursor:
        cursor.execute("VACUUM (ANALYZE) elections_person, elections_candidacy")
    with open(caminho, encoding="utf-8") as arquivo:
        nome = next(linha.strip() for linha in arquivo if len(linha.split()) >= 2)
    palavras = nome.split()
    amostras = {
        "exata": " ".join(palavras[:2]),
        "erro": " ".join(palavras[:2])[:3] + " ".join(palavras[:2])[4:],
        "prefixo": " ".join(p[:3] for p in palavras[:2]),
    }
    for classe, consulta in amostras.items():
        print(f"\n##### {classe}: {consulta!r}")
        _explicar_busca(classe, consulta)
    medir_curtas()
    medir_tamanhos()
    medir_variantes()


if __name__ == "__main__":
    main(sys.argv[1])
