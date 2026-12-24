from django.urls import re_path

from . import views

# O padrão só casa legislatura e id da Câmara de 1 a 9 dígitos (cabem no int32 do parser);
# qualquer outra coisa cai no 404 padrão, sem chegar ao banco.
# Sem zero à esquerda ([1-9][0-9]{0,8}): o int() o ignoraria e haveria duas URLs para um recurso.
# Nas rotas deste arquivo, [0-9] e não \d: o \d do Python casa dígitos de outras escritas
# (o int() os lê), que chegariam ao banco.
urlpatterns = [
    re_path(r"^deputados/$", views.deputy_list, name="deputy-list"),
    re_path(
        r"^deputados/(?P<legislature>[1-9][0-9]{0,8})-(?P<camara_id>[1-9][0-9]{0,8})/$",
        views.deputy_profile,
        name="deputy-profile",
    ),
    re_path(
        r"^deputados/(?P<legislature>[1-9][0-9]{0,8})-(?P<camara_id>[1-9][0-9]{0,8})/votos/$",
        views.deputy_votes,
        name="deputy-votes",
    ),
    re_path(r"^senadores/$", views.senator_list, name="senator-list"),
    # Código do Senado de 1 a 9 dígitos (cabe no int32 do parser); o resto é 404 sem banco.
    re_path(
        r"^senadores/(?P<senate_id>[1-9][0-9]{0,8})/$",
        views.senator_profile,
        name="senator-profile",
    ),
    re_path(
        r"^senadores/(?P<senate_id>[1-9][0-9]{0,8})/votos/$",
        views.senator_votes,
        name="senator-votes",
    ),
    re_path(r"^senado/votacoes/$", views.senate_voting_list, name="senate-voting-list"),
    # Código da votação de 1 a 9 dígitos, como o do senador; o resto é 404 sem banco.
    re_path(
        r"^senado/votacoes/(?P<code>[1-9][0-9]{0,8})/$",
        views.senate_voting_detail,
        name="senate-voting-detail",
    ),
    re_path(r"^senado/processos/$", views.senate_process_list, name="senate-process-list"),
    # Código do processo de 1 a 9 dígitos (o `process_id` é inteiro); o resto é 404 sem banco
    # (ADR 0038). `[0-9]` e não `\d`, pelo mesmo motivo das rotas acima.
    re_path(
        r"^senado/processos/(?P<process_id>[1-9][0-9]{0,8})/$",
        views.senate_process_detail,
        name="senate-process-detail",
    ),
    re_path(r"^camara/votacoes/$", views.camara_voting_list, name="camara-voting-list"),
    # O id da votação da Câmara é TEXTO (`2641546-7`) e a rota o casa como o parser da normalização
    # o grava (`[0-9]{1,10}-[0-9]{1,10}`, ASCII `[0-9]` e não `\d`): `01-2` e `1-2` são registros
    # distintos, então não há forma canônica a impor; recusar o zero à esquerda deixaria o dado na
    # lista sem URL de detalhe. Até 20 caracteres no total (o varchar(20) do banco), pelo
    # lookahead, sem `$` dentro dele: o `$` do `re` casa antes de um `\n` final. O resto é 404 sem
    # banco (ADR 0032).
    re_path(
        r"^camara/votacoes/(?=[0-9-]{3,20}/)(?P<voting_id>[0-9]{1,10}-[0-9]{1,10})/$",
        views.camara_voting_detail,
        name="camara-voting-detail",
    ),
    re_path(
        r"^camara/proposicoes/$", views.camara_proposition_list, name="camara-proposition-list"
    ),
    re_path(r"^busca/proposicoes/$", views.proposition_lookup, name="proposition-lookup"),
    re_path(r"^busca/parlamentares/$", views.parliamentarian_search, name="parliamentarian-search"),
    # O id da proposição é o da Câmara: forma canônica, sem zero à esquerda e só dígitos ASCII, até
    # 10 dígitos; acima de int32 a view responde 404 sem consultar o banco (ADR 0035).
    re_path(
        r"^camara/proposicoes/(?P<proposition_id>[1-9][0-9]{0,9})/$",
        views.camara_proposition_detail,
        name="camara-proposition-detail",
    ),
    # Parlamentares ligados à pessoa do TSE (ADR 0047): rota aqui, e não em `elections.urls`,
    # porque quem lê a ligação é `apps/legislature` (dependência de mão única). O padrão repete o
    # de `apps.elections.urls` para `pessoas/<ciclo>-<sq>/`; o `$` de lá não casa o sufixo.
    re_path(
        r"^pessoas/(?P<cycle>[0-9]{4})-(?P<candidate_id>[1-9][0-9]{0,11})/parlamentares/$",
        views.person_parliamentarians,
        name="person-parliamentarians",
    ),
]
