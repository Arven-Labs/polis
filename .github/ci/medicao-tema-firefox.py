#!/usr/bin/env python3
"""Medição descartável (PR de medição, NÃO MESCLAR): tema claro no Firefox (P-28).

O `--screenshot` do Firefox não aceita cookie e o tema claro depende do cookie HttpOnly
`tema=claro` lido no servidor. Este script sobe um pequeno servidor local que responde 302 com
`Set-Cookie: tema=claro` e redireciona para a tela no front; o Firefox segue o redirecionamento
na mesma sessão e recebe o cookie (o cookie ignora a porta; host 127.0.0.1 confere). Depois de
cada foto, decodifica o PNG e confere a largura real e um pixel do canto inferior direito (o
fundo da página): claro = branco perto de 255; uma foto escura falha a premissa.

Só dado sintético; as 3 telas e as 2 larguras são as mesmas das fotos do Firefox do workflow.
"""
import os
import struct
import subprocess
import threading
import zlib
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

FRONT = os.environ.get("FRONT_BASE", "http://127.0.0.1:3000")
PASTA = Path(os.environ.get("FOTOS_DIR", "telas"))
PORTA = 3100
TELAS = [
    ("camara/proposicoes/14666/", 2000),
    ("camara/votacoes/9000001-1/", 2000),
    ("camara/proposicoes/", 1500),
]
LARGURAS = [375, 1440]


class RedirecionaComTemaClaro(BaseHTTPRequestHandler):
    def do_GET(self):
        destino = parse_qs(urlparse(self.path).query).get("para", ["/"])[0]
        self.send_response(302)
        self.send_header(
            "Set-Cookie", "tema=claro; Path=/; Max-Age=31536000; SameSite=Lax; HttpOnly"
        )
        self.send_header("Location", FRONT + destino)
        self.end_headers()

    def log_message(self, *_):
        pass


def largura_altura_e_pixel(png, x, y):
    if png[:8] != b"\x89PNG\r\n\x1a\n":
        raise AssertionError("não é PNG")
    pos = 8
    idat = bytearray()
    w = h = tipo = None
    while pos < len(png):
        tam = struct.unpack(">I", png[pos : pos + 4])[0]
        nome = png[pos + 4 : pos + 8]
        dados = png[pos + 8 : pos + 8 + tam]
        pos += 12 + tam
        if nome == b"IHDR":
            w, h, profundidade, tipo, _comp, _filtro, entrelace = struct.unpack(">IIBBBBB", dados)
            if profundidade != 8 or entrelace != 0 or tipo not in (2, 6):
                raise AssertionError(
                    f"IHDR não suportado: profundidade={profundidade} tipo={tipo} "
                    f"entrelace={entrelace}"
                )
        elif nome == b"IDAT":
            idat.extend(dados)
        elif nome == b"IEND":
            break
    canais = 3 if tipo == 2 else 4
    passo = w * canais
    cru = zlib.decompress(bytes(idat))
    anterior = bytes(passo)
    p = 0
    linha = None
    for linha_idx in range(h):
        filtro = cru[p]
        linha = bytearray(cru[p + 1 : p + 1 + passo])
        p += 1 + passo
        if filtro == 1:
            for i in range(canais, passo):
                linha[i] = (linha[i] + linha[i - canais]) & 0xFF
        elif filtro == 2:
            for i in range(passo):
                linha[i] = (linha[i] + anterior[i]) & 0xFF
        elif filtro == 3:
            for i in range(passo):
                esq = linha[i - canais] if i >= canais else 0
                linha[i] = (linha[i] + ((esq + anterior[i]) >> 1)) & 0xFF
        elif filtro == 4:
            for i in range(passo):
                a = linha[i - canais] if i >= canais else 0
                b = anterior[i]
                c = anterior[i - canais] if i >= canais else 0
                pr = a + b - c
                pa, pb, pc = abs(pr - a), abs(pr - b), abs(pr - c)
                pred = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
                linha[i] = (linha[i] + pred) & 0xFF
        elif filtro != 0:
            raise AssertionError(f"filtro PNG desconhecido: {filtro}")
        anterior = bytes(linha)
        if linha_idx == y:
            return w, h, tuple(anterior[x * canais : x * canais + 3])
    raise AssertionError(f"linha {y} fora do PNG de altura {h}")


def main():
    PASTA.mkdir(parents=True, exist_ok=True)
    servidor = HTTPServer(("127.0.0.1", PORTA), RedirecionaComTemaClaro)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    falhou = False
    feitas = 0
    try:
        for largura in LARGURAS:
            for caminho, altura in TELAS:
                nome = (
                    caminho.replace("/", "-")
                    .replace("?", "-")
                    .replace("=", "-")
                    .replace("&", "-")
                    .rstrip("-")
                )
                arquivo = PASTA / f"firefox-claro-{nome}-{largura}.png"
                url = f"http://127.0.0.1:{PORTA}/?para={quote('/' + caminho, safe='')}"
                try:
                    subprocess.run(
                        [
                            "timeout", "-k", "10", "90", "firefox", "--headless",
                            f"--window-size={largura},{altura}", "--screenshot", str(arquivo), url,
                        ],
                        check=True,
                    )
                    png = arquivo.read_bytes()
                    if not png:
                        raise AssertionError("PNG vazio")
                    w, h, rgb = largura_altura_e_pixel(png, largura - 5, altura - 5)
                    if w != largura:
                        raise AssertionError(f"largura real {w} != {largura}")
                    if min(rgb) < 250:
                        raise AssertionError(f"fundo não é claro: pixel={rgb}")
                    feitas += 1
                    print(
                        f"MEDICAO_TEMA_CLARO_FIREFOX {arquivo.name}: {w}x{h} fundo={rgb}",
                        flush=True,
                    )
                except Exception as erro:  # noqa: BLE001 - medição descartável
                    falhou = True
                    print(f"FALHOU {caminho} a {largura} px: {erro}", flush=True)
    finally:
        servidor.shutdown()
    esperado = 6  # literal de propósito: 3 telas x 2 larguras
    print(f"{feitas} de {esperado} fotos do tema claro no Firefox", flush=True)
    if falhou or feitas != esperado:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
