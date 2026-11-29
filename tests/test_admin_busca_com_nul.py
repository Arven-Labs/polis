"""A busca de todo admin com `search_fields` aguenta um NUL (`\\x00`) no termo (P-24).

O PostgreSQL não guarda NUL em texto, e o driver recusa o parâmetro com `ValueError`: sem
tratamento, o `?q=a%00b` do admin viraria 500. O teste percorre o registro do admin (não uma lista
escrita à mão), então um admin novo com `search_fields` entra sozinho. O cliente de teste relança a
exceção da view, então um 500 aparece aqui como erro do teste, com o nome do modelo no id.
"""

import pytest
from django.contrib import admin
from django.urls import reverse

COM_BUSCA = sorted(
    (
        modelo._meta.label
        for modelo, modelo_admin in admin.site._registry.items()
        if modelo_admin.search_fields
    )
)


def test_o_registro_do_admin_tem_admins_com_busca():
    assert COM_BUSCA, "nenhum admin com search_fields: o teste abaixo não provaria nada"


@pytest.mark.django_db
@pytest.mark.parametrize("rotulo", COM_BUSCA)
def test_busca_com_nul_nao_quebra_o_admin(admin_client, rotulo):
    modelo = next(m for m in admin.site._registry if m._meta.label == rotulo)
    url = reverse(f"admin:{modelo._meta.app_label}_{modelo._meta.model_name}_changelist")
    resposta = admin_client.get(url, {"q": "a\x00b"})
    assert resposta.status_code == 200


@pytest.mark.django_db
def test_controle_orm_com_nul():
    from apps.sources.models import Source

    try:
        n = Source.objects.filter(name__icontains="a\x00b").count()
        resultado = f"SEM ERRO, count={n}"
    except Exception as erro:
        resultado = f"ERRO {type(erro).__module__}.{type(erro).__name__}: {erro}"
    pytest.fail(f"CONTROLE-NUL {resultado}")
