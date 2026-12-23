"""Gerador de carga da busca (ADR 0010, 0016). Só biblioteca padrão, taxa fixa (carga aberta).

Uso: `python carga.py URL_BASE consultas.txt [rps=10] [duracao=60] [aquecimento=10] [semente=1]`.
Dispara `rps` buscas por segundo mesmo que as respostas demorem (como usuários reais; numa carga
fechada o sistema "se protege" e o p95 sai bonito demais). Cada consulta é de uma de 5 classes,
para separar o caminho dos tokens do da reserva por trigramas:
  exata (nome ou nome e sobrenome, caixa alta), minuscula (sem caixa alta), erro (uma letra a
  menos no meio: cai na reserva), prefixo (3 primeiras letras de cada palavra), filtro (como a
  exata, mais `uf` e, na metade das vezes, `partido`).
Imprime um JSON com p50/p95/p99 por classe e no total, erros e o atraso máximo do gerador.

Variáveis de ambiente (ADR 0046):
  CARGA_ALVO=pagina: pede a página `/busca/` do front, não a API. O tempo conta a partir do
    instante AGENDADO (a espera por uma thread livre entra na medida), há 512 threads em vez de 64,
    cada pedido abre uma conexão (uma reusada que o front já fechou viraria falha falsa), e a saída
    separa as falhas por tipo, conta as páginas 200 "degradadas" (parlamentares ou atalho não
    responderam, fora de `erros`) e traz em `so_ok` os percentis só das respostas boas (`total`
    mistura as falhas, rápidas ou presas no prazo).
  CARGA_CLASSES=exata,prefixo: sorteia só essas classes.
"""

import http.client
import json
import os
import random
import statistics
import sys
import threading
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import quote, urlparse

CLASSES = ("exata", "minuscula", "erro", "prefixo", "filtro")
PESOS = (0.3, 0.15, 0.2, 0.15, 0.2)
# O semeador dá a UF `UFS[id % 27]` e o partido `P00` a `P19`: filtrar por uma UF aleatória e, na
# metade das vezes, por um partido, mantém uma fração pequena dos achados do texto.
UFS = "AC AL AP AM BA CE DF ES GO MA MT MS MG PA PB PR PE PI RJ RN RS RO RR SC SP SE TO".split()
# As frases de `web/app/busca/page.js`; o workflow confere que ainda estão lá.
AVISOS_DE_FALHA = (
    "A busca de parlamentares não respondeu agora",
    "O atalho por identificação não respondeu agora",
)
# Só a página renderizada tem o formulário em HTML (a tela de erro do Next não).
MARCA_DA_PAGINA = 'role="search"'

_local = threading.local()


def montar_consulta(rnd, nome, classe):
    palavras = nome.split()
    base = " ".join(palavras[: rnd.choice((2, 3))])
    if classe == "minuscula":
        return base.lower()
    if classe == "erro" and len(base) > 6:
        i = rnd.randrange(2, len(base) - 2)
        return base[:i] + base[i + 1 :]
    if classe == "prefixo":
        return " ".join(p[:3] for p in palavras[:2])
    return base


def classificar_pagina(status, corpo):
    if status != 200:
        return f"status_{status}"
    texto = corpo.decode("utf-8", errors="replace")
    if MARCA_DA_PAGINA not in texto:
        return "sem_pagina"
    if any(aviso in texto for aviso in AVISOS_DE_FALHA):
        return "degradada"
    return "ok"


def buscar(base, caminho, pagina=False, agendado=None):
    destino = urlparse(base)
    conexao = None if pagina else getattr(_local, "c", None)
    if conexao is None:
        conexao = _local.c = http.client.HTTPConnection(destino.hostname, destino.port, timeout=30)
    inicio = time.perf_counter() if agendado is None else agendado
    try:
        conexao.request("GET", caminho)
        resposta = conexao.getresponse()
        corpo = resposta.read()
        if pagina:
            resultado = classificar_pagina(resposta.status, corpo)
        else:
            resultado = "ok" if resposta.status == 200 else f"status_{resposta.status}"
    except Exception as erro:  # noqa: BLE001 - qualquer falha de rede conta como erro da medição
        conexao.close()
        _local.c = None
        resultado = "tempo_esgotado" if isinstance(erro, TimeoutError) else "rede"
    return time.perf_counter() - inicio, resultado


def percentil(valores, p):
    if not valores:
        return None
    ordenado = sorted(valores)
    return round(ordenado[min(len(ordenado) - 1, int(len(ordenado) * p))] * 1000, 1)


def resumo(valores, erros):
    return {
        "n": len(valores),
        "erros": erros,
        "p50_ms": percentil(valores, 0.5),
        "p95_ms": percentil(valores, 0.95),
        "p99_ms": percentil(valores, 0.99),
        "media_ms": round(statistics.mean(valores) * 1000, 1) if valores else None,
    }


def main():
    base = sys.argv[1]
    with open(sys.argv[2], encoding="utf-8") as arquivo:
        nomes = [linha.strip() for linha in arquivo if linha.strip()]
    rps = float(sys.argv[3]) if len(sys.argv) > 3 else 10
    duracao = float(sys.argv[4]) if len(sys.argv) > 4 else 60
    aquecimento = float(sys.argv[5]) if len(sys.argv) > 5 else 10
    rnd = random.Random(int(sys.argv[6]) if len(sys.argv) > 6 else 1)  # noqa: S311
    pagina = os.environ.get("CARGA_ALVO") == "pagina"
    escolhidas = os.environ.get("CARGA_CLASSES")
    classes = tuple(escolhidas.split(",")) if escolhidas else CLASSES
    pesos = [PESOS[CLASSES.index(c)] for c in classes]
    rota = "/busca/" if pagina else "/internal/v1/busca/"

    tempos = {c: [] for c in classes}
    erros = dict.fromkeys(classes, 0)
    resultados = Counter()
    tempos_ok = []
    atrasos = []
    trava = threading.Lock()
    medindo = threading.Event()

    def uma(classe, caminho, agendado, contar):
        dt, resultado = buscar(base, caminho, pagina, agendado if pagina else None)
        # Na API, como sempre foi: conta o que TERMINA depois do aquecimento.
        if contar if pagina else medindo.is_set():
            with trava:
                tempos[classe].append(dt)
                resultados[resultado] += 1
                if resultado == "ok":
                    tempos_ok.append(dt)
                if resultado not in ("ok", "degradada"):
                    erros[classe] += 1

    with ThreadPoolExecutor(max_workers=512 if pagina else 64) as pool:
        inicio = time.perf_counter()
        total = int((aquecimento + duracao) * rps)
        for n in range(total):
            alvo = inicio + n / rps
            agora = time.perf_counter()
            if agora < alvo:
                time.sleep(alvo - agora)
            elif medindo.is_set():
                atrasos.append(agora - alvo)
            if not medindo.is_set() and time.perf_counter() - inicio >= aquecimento:
                medindo.set()
            classe = rnd.choices(classes, pesos)[0]
            consulta = montar_consulta(rnd, rnd.choice(nomes), classe)
            caminho = f"{rota}?q={quote(consulta)}"
            if classe == "filtro":
                caminho += f"&uf={rnd.choice(UFS)}"
                if rnd.random() < 0.5:
                    caminho += f"&partido=P{rnd.randrange(20):02d}"
            pool.submit(uma, classe, caminho, alvo, medindo.is_set())

    todos = [t for c in classes for t in tempos[c]]
    saida = {
        "url": base,
        "rps_alvo": rps,
        "duracao_s": duracao,
        "atraso_max_do_gerador_ms": round(max(atrasos) * 1000, 1) if atrasos else 0,
        "total": resumo(todos, sum(erros.values())),
        "por_classe": {c: resumo(tempos[c], erros[c]) for c in classes},
    }
    if pagina:
        so_ok = resumo(tempos_ok, 0)
        del so_ok["erros"]  # seria sempre 0, e lido ao lado do p95 pareceria "sem falhas"
        saida["so_ok"] = so_ok
        saida["degradadas"] = resultados["degradada"]
        saida["resultados"] = dict(sorted(resultados.items()))
        # ADR 0010, só o que este runner permite: p95 de até 1,5 s sem falha nem degradada.
        saida["dentro_do_criterio"] = (
            bool(todos) and len(tempos_ok) == len(todos) and so_ok["p95_ms"] <= 1500
        )
    print(json.dumps(saida, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
