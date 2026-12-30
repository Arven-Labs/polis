"""Leitor de ZIP de CSV que soma os votos por candidato e turno (ADR 0039).

O `votacao_candidato_munzona` do TSE tem uma linha por candidato × município × zona (6,74 milhões
em 2026, `project/fontes/tse-votacao.md`), e o item `_BRASIL.csv` repete exatamente as UFs e o
`_BR`. Este leitor lê só o `_BRASIL` (ler os outros itens duplicaria cada voto), em fluxo, e devolve
uma linha por `SQ_CANDIDATO` + `NR_TURNO` com os totais. Reaproveita o `ZipCsvReader` (allowlist,
leitura pelo nome da coluna, limites de linha, linhas rejeitadas, teto do nome do item, erros
sem valores).

Falha fechada (ADR 0039, decisão 4): sem item `_BRASIL`, nome do item `_BRASIL.csv` acima do teto
do `ZipCsvReader` (255 caracteres por padrão) ou comprimido com método fora de `STORED` e
`DEFLATED` (P-52) — o `_BRASIL.csv` é o único item lido —, item sem linhas de dados, voto que não é
inteiro sem sinal de até 12 dígitos, votos válidos acima dos nominais, `CD_ELEICAO` diferente para o
mesmo candidato e turno, `NM_TIPO_DESTINACAO_VOTOS` diferente para o mesmo candidato e turno
(fatia 1.5: a destinação é guardada por candidatura, então uma mistura derruba a carga inteira;
compara sem espaço nas pontas, e o valor sai assim),
mais de `max_keys` pares (candidato, turno) ou um id, destinação, data ou hora de geração com
mais de `MAX_KEY_CHARS` caracteres (P-37),
ou `DT_GERACAO` e `HH_GERACAO` diferentes entre linhas. As mensagens citam
só nomes de coluna e contagens, nunca valores. Os dois conflitos por candidato (`CD_ELEICAO` e
destinação) não param no primeiro: o leitor segue até o fim, conta os pares (candidato, turno) em
conflito e levanta ao terminar (P-26); os outros erros continuam parando na hora. Linha rejeitada
(as do leitor de ZIP: largura, registro em várias linhas, NUL) fica fora da soma e é contada em
`rejected_rows`; quem consome deve recusar a carga se ela for maior que zero.
"""

import re

from apps.sources.zip_csv import InvalidFormatError, ZipCsvReader

ITEM_SUFFIX = "_BRASIL.csv"

# Teto do DOWNLOAD do ZIP (o `zip_csv` comum tem 256 MiB). Aprovado pelo dono em 2026-12-01:
# 1,35x o ZIP medido (456.861.015 bytes, `project/fontes/tse-votacao.md`).
MAX_DOWNLOAD_BYTES = 600 * 1024**2

# Teto do tamanho DESCOMPRIMIDO declarado do item `_BRASIL` (só ele conta). Aprovado pelo dono em
# 2026-12-01: 1,5x os ~3,2 GB estimados (o tamanho exato do item não foi impresso na medição).
MAX_UNCOMPRESSED_BYTES = 5 * 1024**3

REQUIRED_COLUMNS = (
    "DT_GERACAO",
    "HH_GERACAO",
    "NR_TURNO",
    "CD_ELEICAO",
    "SQ_CANDIDATO",
    "QT_VOTOS_NOMINAIS",
    "QT_VOTOS_NOMINAIS_VALIDOS",
    "NM_TIPO_DESTINACAO_VOTOS",
)
# Coluna sintética acrescentada a cada linha somada (fora da allowlist; a ingestão precisa dela
# para reconhecer o mesmo arquivo, Sessão 291).
COUNT_COLUMN = "LINHAS_SOMADAS"

# Um voto por linha chega a 6 dígitos (maior medido: 122.538); 12 dígitos cabem em qualquer soma e
# mantêm longe o limite de conversão de inteiros do Python.
_VOTES = re.compile(r"[0-9]{1,12}")

# Teto de pares (candidato, turno) somados numa carga (P-37). Aprovado pelo dono em 2026-12-27:
# ~11x o medido (17.986 a 18.587). Medido só em eleição geral (2026): um conjunto municipal tem
# mais candidaturas e provavelmente pede outro teto (não medido).
MAX_KEYS = 200_000

# Teto de cada coluna de texto que o leitor guarda ou repete nas linhas de saída (P-37): o da coluna
# `CandidacyVotes.destination`. Fora espaços nas pontas, o normalizador aceita ids de até 18
# dígitos, data de 10 caracteres e hora de 8. A data e a hora são uma cópia só aqui, mas cada
# linha gravada na ingestão as serializa de novo.
MAX_KEY_CHARS = 40


class ZipCsvSumReader(ZipCsvReader):
    def __init__(
        self,
        path,
        allowed_columns,
        *,
        max_uncompressed_bytes=MAX_UNCOMPRESSED_BYTES,
        max_keys=MAX_KEYS,
        **options,
    ):
        super().__init__(
            path, allowed_columns, max_uncompressed_bytes=max_uncompressed_bytes, **options
        )
        if not (isinstance(max_keys, int) and max_keys > 0):
            raise ValueError("Os limites devem ser inteiros positivos.")
        self.max_keys = max_keys
        missing = [column for column in REQUIRED_COLUMNS if column not in self.allowed_columns]
        if missing:
            raise ValueError(f"A allowlist precisa ter as colunas {missing}.")

    def _csv_items(self, zf):
        items = [
            info for info in zf.infolist() if info.filename.lower().endswith(ITEM_SUFFIX.lower())
        ]
        if len(items) != 1:
            raise InvalidFormatError(f"o ZIP deve ter exatamente um item {ITEM_SUFFIX}.")
        self._check_item_compression(items[0])
        self._check_item_name(items[0])
        if items[0].file_size > self.max_uncompressed_bytes:
            raise InvalidFormatError("tamanho descomprimido declarado acima do limite.")
        return items

    def _rows(self):
        totals = {}
        election_conflicts = set()
        destination_conflicts = set()
        generated = None
        item_name = None
        for name, values in super()._rows():
            item_name = name
            moment = (values["DT_GERACAO"], values["HH_GERACAO"])
            if generated is None:
                generated = moment
            elif moment != generated:
                raise InvalidFormatError("DT_GERACAO ou HH_GERACAO diferente entre linhas.")
            nominal = _votes(values["QT_VOTOS_NOMINAIS"], "QT_VOTOS_NOMINAIS")
            valid = _votes(values["QT_VOTOS_NOMINAIS_VALIDOS"], "QT_VOTOS_NOMINAIS_VALIDOS")
            if valid > nominal:
                raise InvalidFormatError("QT_VOTOS_NOMINAIS_VALIDOS acima de QT_VOTOS_NOMINAIS.")
            key = (values["SQ_CANDIDATO"], values["NR_TURNO"])
            # Sem espaço nas pontas, como o normalizador (`tse._text`): só diferença de verdade
            # (texto ou caixa) é mistura. Valor vazio e valor preenchido continuam diferentes.
            destination = values["NM_TIPO_DESTINACAO_VOTOS"].strip()
            # Antes de guardar: o que passa daqui fica na memória até o fim do arquivo (P-37).
            for column, text in (
                ("SQ_CANDIDATO", values["SQ_CANDIDATO"]),
                ("NR_TURNO", values["NR_TURNO"]),
                ("CD_ELEICAO", values["CD_ELEICAO"]),
                ("NM_TIPO_DESTINACAO_VOTOS", destination),
                ("DT_GERACAO", values["DT_GERACAO"]),
                ("HH_GERACAO", values["HH_GERACAO"]),
            ):
                if len(text) > MAX_KEY_CHARS:
                    raise InvalidFormatError(f"{column} com mais de {MAX_KEY_CHARS} caracteres.")
            if key not in totals and len(totals) >= self.max_keys:
                raise InvalidFormatError(
                    f"ZIP ou CSV inválido: mais de {self.max_keys} pares (candidato, turno)."
                )
            total = totals.setdefault(key, [values["CD_ELEICAO"], 0, 0, 0, destination])
            # Os dois `if` são independentes: uma linha que difere nas duas colunas conta nas duas.
            # A soma segue mesmo em conflito, porque a carga falha de qualquer forma, no fim.
            if total[0] != values["CD_ELEICAO"]:
                election_conflicts.add(key)
            if total[4] != destination:
                destination_conflicts.add(key)
            total[1] += nominal
            total[2] += valid
            total[3] += 1
        conflicts = [
            f"{column} diferente em {len(keys)} (candidato, turno)"
            for column, keys in (
                ("CD_ELEICAO", election_conflicts),
                ("NM_TIPO_DESTINACAO_VOTOS", destination_conflicts),
            )
            if keys
        ]
        if conflicts:
            raise InvalidFormatError("; ".join(conflicts) + ".")
        if not totals:
            raise InvalidFormatError(f"o item {ITEM_SUFFIX} não tem linhas de dados.")
        for (candidate, round_), (election, nominal, valid, lines, destination) in totals.items():
            yield (
                item_name,
                {
                    "DT_GERACAO": generated[0],
                    "HH_GERACAO": generated[1],
                    "NR_TURNO": round_,
                    "CD_ELEICAO": election,
                    "SQ_CANDIDATO": candidate,
                    "QT_VOTOS_NOMINAIS": str(nominal),
                    "QT_VOTOS_NOMINAIS_VALIDOS": str(valid),
                    "NM_TIPO_DESTINACAO_VOTOS": destination,
                    COUNT_COLUMN: str(lines),
                },
            )


def _votes(text, column):
    if not _VOTES.fullmatch(text):
        raise InvalidFormatError(f"{column} não é um inteiro sem sinal de até 12 dígitos.")
    return int(text)
