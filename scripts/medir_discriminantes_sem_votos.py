"""Medição descartável (nunca mesclar): algo distingue os titulares sem linha de votos dos demais?

P-25: das candidaturas de titular do `consulta_cand_2026.zip` (os 6 cargos que o arquivo de votos
tem), algumas não têm linha em `votacao_candidato_munzona_2026.zip`. A causa nunca foi medida.
Este script cruza cada coluna de baixa cardinalidade do `consulta_cand` com "tem linha de votos".

Ligação: `(CD_ELEICAO, NR_TURNO, SQ_CANDIDATO)`. O `consulta_cand` é lido inteiro (todos os CSVs,
como o `ZipCsvReader`, e deduplicado pela chave). "Tem linha de votos" = a chave aparece no
`_BRASIL.csv` (como o `ZipCsvSumReader`, ADR 0039); os outros 28 CSVs de votos são lidos para os
controles. Texto das duas fontes é normalizado (espaços colapsados, caixa alta) antes de comparar.

Só agregados são impressos: nada de `NM_*`, `NR_CPF*`, `DS_EMAIL`, `NR_TITULO*`, `SQ_*` ou
`NR_CANDIDATO` (nem lidos), nem datas e horas. Colunas com mais de 60 valores distintos entre os
titulares só têm o nome e a contagem impressos, nunca os valores.
"""

import csv
import sys
import zipfile
from collections import Counter, defaultdict

csv.field_size_limit(10_000_000)

CHAVE = ("CD_ELEICAO", "NR_TURNO", "SQ_CANDIDATO")
MAX_DISTINTOS = 60
MIN_N = 30
ESPERADO_TITULARES = 20_079
ESPERADO_SEM_VOTOS = 1_492
ESPERADO_VICE_SUPLENTE = 938
PREFIXOS_FORA = ("NM_", "SQ_", "DT_", "HH_", "NR_CPF", "NR_TITULO")
NOMES_FORA = ("DS_EMAIL", "NR_CANDIDATO")


def norm(texto):
    """Colapsa espaços (inclusive `\\xa0`) e põe em caixa alta (`Deputado  Estadual`)."""
    return " ".join(texto.split()).upper()


def fora_da_medicao(coluna):
    """Colunas sensíveis, datas e horas: nem são lidas."""
    return coluna in NOMES_FORA or coluna.startswith(PREFIXOS_FORA)


def linhas(zf, item, colunas):
    """Gera uma tupla por linha, com as colunas pedidas (na ordem); `None` se o tamanho não bate."""
    with zf.open(item.filename) as bruto:
        leitor = csv.reader((b.decode("latin-1") for b in bruto), delimiter=";", quotechar='"')
        cabecalho = next(leitor)
        indice = {c: n for n, c in enumerate(cabecalho)}
        faltam = [c for c in colunas if c not in indice]
        if faltam:
            raise SystemExit(f"{item.filename}: colunas ausentes {faltam}")
        posicoes = [indice[c] for c in colunas]
        for linha in leitor:
            if len(linha) != len(cabecalho):
                yield None
                continue
            yield tuple(linha[p] for p in posicoes)


def csvs(zf):
    return [i for i in zf.infolist() if i.filename.lower().endswith(".csv")]


def ler_consulta(caminho):
    """Devolve `({chave: {coluna: valor normalizado}}, colunas medidas, contagens)`."""
    cand = {}
    contagem = Counter()
    with zipfile.ZipFile(caminho) as zf:
        itens = csvs(zf)
        print(f"{caminho}: {len(itens)} CSV(s)", flush=True)
        with zf.open(itens[0].filename) as bruto:
            cabecalho = next(
                csv.reader((b.decode("latin-1") for b in bruto), delimiter=";", quotechar='"')
            )
        medidas = [c for c in cabecalho if c not in CHAVE and not fora_da_medicao(c)]
        fora = [c for c in cabecalho if c not in CHAVE and fora_da_medicao(c)]
        print(f"consulta: {len(cabecalho)} colunas; fora da medição por regra: {fora}", flush=True)
        colunas = (*CHAVE, *medidas)
        for item in itens:
            for dados in linhas(zf, item, colunas):
                if dados is None:
                    contagem["linha_com_tamanho_errado"] += 1
                    continue
                contagem["linhas"] += 1
                chave = tuple(norm(v) for v in dados[:3])
                valores = {c: norm(v) for c, v in zip(medidas, dados[3:], strict=True)}
                anterior = cand.setdefault(chave, valores)
                if anterior != valores:
                    contagem["chave_repetida_com_valores_diferentes"] += 1
    return cand, medidas, contagem


def ler_votos(caminho):
    """Lê os 29 CSVs de votos. `brasil`: `{chave: (cargo, soma de QT_VOTOS_NOMINAIS)}`."""
    brasil = {}
    todas_chaves = set()
    todos_sq = set()
    por_arquivo = {}
    contagem = Counter()
    with zipfile.ZipFile(caminho) as zf:
        itens = csvs(zf)
        print(f"{caminho}: {len(itens)} CSV(s)", flush=True)
        for item in itens:
            e_brasil = item.filename.upper().endswith("_BRASIL.CSV")
            n = 0
            for dados in linhas(zf, item, (*CHAVE, "DS_CARGO", "QT_VOTOS_NOMINAIS")):
                if dados is None:
                    contagem["linha_com_tamanho_errado"] += 1
                    continue
                n += 1
                chave = tuple(norm(v) for v in dados[:3])
                todas_chaves.add(chave)
                todos_sq.add(chave[2])
                if e_brasil:
                    cargo, nominais = norm(dados[3]), dados[4].strip()
                    try:
                        valor = int(nominais)
                    except ValueError:
                        contagem["QT_VOTOS_NOMINAIS_nao_numerico"] += 1
                        valor = 0
                    antigo = brasil.get(chave, (cargo, 0))
                    brasil[chave] = (antigo[0], antigo[1] + valor)
            por_arquivo[item.filename] = n
            print(f"  {item.filename}: {n} linhas", flush=True)
    return brasil, todas_chaves, todos_sq, por_arquivo, contagem


def taxa(sem, n):
    return f"{100 * sem / n:5.1f}%" if n else "  n/a"


def tabela_coluna(coluna, linhas_tit, base):
    """Imprime a tabela de uma coluna e devolve os valores sinalizados; falha se a soma não bate."""
    n_por_valor = Counter(r["valores"][coluna] for r in linhas_tit)
    sem_por_valor = Counter(r["valores"][coluna] for r in linhas_tit if r["sem"])
    total = len(linhas_tit)
    sem_total = sum(1 for r in linhas_tit if r["sem"])
    grandes = [v for v, n in n_por_valor.most_common() if n >= MIN_N]
    pequenos = [v for v in n_por_valor if n_por_valor[v] < MIN_N]
    soma_n = sum(n_por_valor[v] for v in grandes) + sum(n_por_valor[v] for v in pequenos)
    soma_sem = sum(sem_por_valor[v] for v in grandes) + sum(sem_por_valor[v] for v in pequenos)
    if soma_n != total or soma_sem != sem_total:
        raise SystemExit(f"SOMA NÃO BATE em {coluna}: {soma_n}/{total} e {soma_sem}/{sem_total}")
    print(f"\n--- {coluna}: {len(n_por_valor)} valores; soma n = {soma_n}, sem = {soma_sem}")
    sinalizados = []
    for v in grandes:
        n, sem = n_por_valor[v], sem_por_valor[v]
        r = sem / n
        marca = ""
        if r >= 2 * base:
            marca = "  <<< ALTA (>= 2x a base)"
        elif r <= 0.5 * base:
            marca = "  <<< BAIXA (<= 0,5x a base)"
        if marca:
            sinalizados.append((v, n, sem, r >= 2 * base))
        if sem in (0, n):
            marca += "  [SUSPEITO: 0% ou 100%]"
        print(f"  {v!r}: n={n} sem_votos={sem} taxa={taxa(sem, n)}{marca}")
    if pequenos:
        n = sum(n_por_valor[v] for v in pequenos)
        sem = sum(sem_por_valor[v] for v in pequenos)
        print(f"  (outros {len(pequenos)} valores com < {MIN_N} titulares): n={n} sem_votos={sem}")
    return sinalizados


def particao(coluna, linhas_tit):
    """Assinatura da partição das linhas por valor, para achar colunas equivalentes."""
    rotulos = {}
    return tuple(rotulos.setdefault(r["valores"][coluna], len(rotulos)) for r in linhas_tit)


def cruzada(coluna, linhas_tit):
    """Valor da coluna x cargo: só contagens."""
    n = Counter((r["valores"][coluna], r["cargo"]) for r in linhas_tit)
    sem = Counter((r["valores"][coluna], r["cargo"]) for r in linhas_tit if r["sem"])
    print(f"\n=== Cruzada {coluna} x DS_CARGO (até 120 células por n; soma n = {sum(n.values())})")
    for (valor, cargo), qtd in n.most_common(120):
        s = sem[(valor, cargo)]
        print(f"  {valor!r} | {cargo}: n={qtd} sem_votos={s} taxa={taxa(s, qtd)}")


def cruzada_ap(linhas_tit):
    """AP x demais UFs, por situação e cargo; todas as células, e a soma é conferida."""
    n, sem = Counter(), Counter()
    for r in linhas_tit:
        grupo = "AP" if r["valores"]["SG_UF"] == "AP" else "demais UFs"
        chave = (grupo, r["valores"]["DS_SIT_TOT_TURNO"], r["cargo"])
        n[chave] += 1
        sem[chave] += r["sem"]
    total, sem_total = len(linhas_tit), sum(1 for r in linhas_tit if r["sem"])
    if sum(n.values()) != total or sum(sem.values()) != sem_total:
        raise SystemExit("SOMA NÃO BATE na cruzada AP")
    print(f"\n=== Fina: AP x demais UFs x DS_SIT_TOT_TURNO x cargo (n={total}, sem={sem_total})")
    for chave in sorted(n):
        grupo, situacao, cargo = chave
        t = taxa(sem[chave], n[chave])
        print(f"  {grupo} | {situacao!r} | {cargo}: n={n[chave]} sem_votos={sem[chave]} taxa={t}")
    for grupo in ("AP", "demais UFs"):
        n_g = sum(v for k, v in n.items() if k[0] == grupo)
        sem_g = sum(v for k, v in sem.items() if k[0] == grupo)
        print(f"  TOTAL {grupo}: n={n_g} sem_votos={sem_g} taxa={taxa(sem_g, n_g)}")


def so_nao_eleitos(titulares, medidas):
    """Mesmas tabelas, só para `NÃO ELEITO` (o `#NULO` é 100% sem votos e não tem o que variar)."""
    populacao = [r for r in titulares if r["valores"]["DS_SIT_TOT_TURNO"] == "NÃO ELEITO"]
    sem = sum(1 for r in populacao if r["sem"])
    base = sem / len(populacao)
    print(f"\n=== Só NÃO ELEITO: n={len(populacao)} sem_votos={sem} base={100 * base:.2f}%")
    vistas = set()
    for coluna in medidas:
        distintos = len({r["valores"][coluna] for r in populacao})
        if distintos > MAX_DISTINTOS or distintos == 1:
            continue
        assinatura = particao(coluna, populacao)
        if assinatura in vistas:
            continue
        vistas.add(assinatura)
        tabela_coluna(coluna, populacao, base)


def main(consulta, votos):
    cand, medidas, cand_contagem = ler_consulta(consulta)
    print("consulta: ", dict(cand_contagem), "| chaves distintas", len(cand), flush=True)
    brasil, todas_chaves, todos_sq, por_arquivo, vot_contagem = ler_votos(votos)
    print("votos:", dict(vot_contagem), "| chaves distintas no _BRASIL", len(brasil), flush=True)

    cargos_votos = sorted({cargo for cargo, _ in brasil.values()})
    print("\n=== Cargos com linha de votos no _BRASIL (normalizados):", cargos_votos)
    titulares, outros = [], []
    for chave, valores in cand.items():
        registro = {
            "chave": chave,
            "valores": valores,
            "cargo": valores["DS_CARGO"],
            "sem": chave not in brasil,
        }
        (titulares if valores["DS_CARGO"] in cargos_votos else outros).append(registro)
    sem_tit = sum(1 for r in titulares if r["sem"])
    sem_outros = sum(1 for r in outros if r["sem"])
    base = sem_tit / len(titulares)

    print("\n=== Controles (esperado = valor do registro; se hoje difere, vale o de hoje)")
    controles = [
        ("titulares (6 cargos com votos)", len(titulares), ESPERADO_TITULARES),
        ("titulares sem linha de votos", sem_tit, ESPERADO_SEM_VOTOS),
        ("vice e suplente (cargos sem linha de votos)", len(outros), ESPERADO_VICE_SUPLENTE),
        ("vice e suplente sem linha de votos", sem_outros, ESPERADO_VICE_SUPLENTE),
        ("sem linha de votos no total", sem_tit + sem_outros, 2_430),
    ]
    for nome, hoje, esperado in controles:
        veredito = "IGUAL" if hoje == esperado else "DIFERE"
        print(f"  {nome}: hoje={hoje} esperado={esperado} {veredito}")
    print(f"  base (sem votos / titulares): {sem_tit}/{len(titulares)} = {100 * base:.2f}%")
    nas_duas = sum(1 for c in cand if c in brasil)
    so_votos = sum(1 for c in brasil if c not in cand)
    print(f"  chaves da consulta: {len(cand)}; nas duas: {nas_duas}; só nos votos: {so_votos}")
    sem_chaves = [r["chave"] for r in titulares + outros if r["sem"]]
    com_chave = sum(1 for c in sem_chaves if c in todas_chaves)
    com_sq = sum(1 for c in sem_chaves if c[2] in todos_sq)
    fora_do_brasil = len(todas_chaves - brasil.keys())
    print(f"  sem votos (todos) com a CHAVE em qualquer CSV de votos: {com_chave} (esperado 0)")
    print(f"  sem votos (todos) com o SQ em qualquer CSV de votos: {com_sq} (esperado 0)")
    print(f"  chaves em algum CSV de votos que não estão no _BRASIL: {fora_do_brasil} (esperado 0)")
    divergem = sum(1 for r in titulares if not r["sem"] and brasil[r["chave"]][0] != r["cargo"])
    print(f"  titulares com votos cujo DS_CARGO difere entre as fontes: {divergem} (esperado 0)")
    zerados = sum(1 for r in titulares if not r["sem"] and brasil[r["chave"]][1] == 0)
    print(f"  titulares COM linha de votos e soma de QT_VOTOS_NOMINAIS = 0: {zerados}")
    print(f"  linhas por CSV de votos: {por_arquivo}")

    print(f"\n=== Colunas medidas ({len(medidas)}): {medidas}")
    constantes = []
    altas = []
    por_coluna = {}
    assinaturas = {}
    equivalentes = defaultdict(list)
    for coluna in medidas:
        distintos = len({r["valores"][coluna] for r in titulares})
        if distintos > MAX_DISTINTOS:
            print(f"\n--- {coluna}: {distintos} valores distintos (> {MAX_DISTINTOS}), fora")
            altas.append(coluna)
            continue
        if distintos == 1:
            constantes.append(coluna)
            continue
        assinatura = particao(coluna, titulares)
        if assinatura in assinaturas:
            equivalentes[assinaturas[assinatura]].append(coluna)
            continue
        assinaturas[assinatura] = coluna
        por_coluna[coluna] = tabela_coluna(coluna, titulares, base)
    print(f"\n=== Colunas constantes entre os titulares (1 valor, não discriminam): {constantes}")
    print(f"=== Colunas com mais de {MAX_DISTINTOS} valores distintos (fora): {altas}")
    print(f"=== Colunas com a mesma partição de outra (tabela só da 1ª): {dict(equivalentes)}")

    print("\n=== Resumo: valores com n >= 30 e taxa >= 2x a base (ALTA), por coluna")
    resumo = []
    for coluna, sinalizados in por_coluna.items():
        altos = [(n, sem) for _, n, sem, alta in sinalizados if alta]
        resumo.append((sum(sem for _, sem in altos), coluna, len(altos)))
    for sem_cobertos, coluna, qtd in sorted(resumo, reverse=True):
        print(f"  {coluna}: {qtd} valor(es) ALTA(s), {sem_cobertos} sem votos nesses valores")

    escolhidas = [c for _, c, q in sorted(resumo, reverse=True) if q and c != "DS_CARGO"][:3]
    print(f"\n=== Colunas para a tabela cruzada com o cargo: {escolhidas}")
    for coluna in escolhidas:
        cruzada(coluna, titulares)
    cruzada_ap(titulares)
    so_nao_eleitos(titulares, medidas)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
