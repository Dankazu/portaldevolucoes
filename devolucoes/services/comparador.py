from collections import defaultdict

from django.db import transaction

from devolucoes.models import (
    ItemDevolucao,
    ItemXMLOrigem,
    Divergencia
)


def normalizar_sku(sku):
    """
    Padroniza o SKU para comparação.

    Remove espaços e zeros à esquerda
    somente quando o SKU for numérico.
    """

    sku = str(sku or "").strip()

    if sku.isdigit():
        return sku.lstrip("0") or "0"

    return sku


@transaction.atomic
@transaction.atomic
def gerar_divergencias(devolucao):
    """
    Compara os itens da devolução aprovada
    com os itens da nota fiscal em XML.

    Retorna um resumo da validação.
    """

    # -----------------------------------
    # 1. CONSULTAR ITENS
    # -----------------------------------

    itens_devolucao = ItemDevolucao.objects.filter(
        devolucao=devolucao
    )

    itens_xml = ItemXMLOrigem.objects.filter(
        devolucao=devolucao
    )

    # -----------------------------------
    # 2. AGRUPAR ITENS DA DEVOLUÇÃO
    # -----------------------------------

    mapa_devolucao = defaultdict(
        lambda: {
            "quantidade": 0,
            "ean": "",
            "cfop": ""
        }
    )

    for item in itens_devolucao:

        sku = normalizar_sku(item.sku)

        if not sku:
            continue

        mapa_devolucao[sku]["quantidade"] += (
            item.quantidade_solicitada
        )

        if item.ean:
            mapa_devolucao[sku]["ean"] = item.ean

        if item.cfop:
            mapa_devolucao[sku]["cfop"] = item.cfop

    # -----------------------------------
    # 3. AGRUPAR ITENS DO XML
    # -----------------------------------

    mapa_xml = defaultdict(
        lambda: {
            "quantidade": 0,
            "ean": "",
            "cfop": ""
        }
    )

    for item in itens_xml:

        sku = normalizar_sku(item.sku)

        if not sku:
            continue

        mapa_xml[sku]["quantidade"] += (
            item.quantidade
        )

        if item.ean:
            mapa_xml[sku]["ean"] = item.ean

        if item.cfop:
            mapa_xml[sku]["cfop"] = item.cfop

    # -----------------------------------
    # 4. PREPARAR COMPARAÇÃO
    # -----------------------------------

    skus_devolucao = set(
        mapa_devolucao.keys()
    )

    skus_xml = set(
        mapa_xml.keys()
    )

    todos_skus = (
        skus_devolucao | skus_xml
    )

    total_ok = 0
    total_divergente = 0
    total_nao_encontrado = 0
    total_apenas_xml = 0

    resultados = []

    # -----------------------------------
    # 5. COMPARAR SKU POR SKU
    # -----------------------------------

    for sku in sorted(todos_skus):

        dados_devolucao = mapa_devolucao.get(
            sku
        )

        dados_xml = mapa_xml.get(
            sku
        )

        quantidade_devolucao = (
            dados_devolucao["quantidade"]
            if dados_devolucao
            else 0
        )

        quantidade_xml = (
            dados_xml["quantidade"]
            if dados_xml
            else 0
        )

        # SKU somente no XML

        if sku not in skus_devolucao:

            status = "EXISTE_APENAS_NO_XML"

            total_apenas_xml += 1

        # SKU somente na devolução

        elif sku not in skus_xml:

            status = "NAO_ENCONTRADO_NO_XML"

            total_nao_encontrado += 1

        # Quantidades iguais

        elif quantidade_devolucao == quantidade_xml:

            status = "OK"

            total_ok += 1

        # Quantidades diferentes

        else:

            status = "DIVERGENTE"

            total_divergente += 1

        # Priorizar dados do XML quando disponíveis

        ean = (
            dados_xml["ean"]
            if dados_xml and dados_xml["ean"]
            else (
                dados_devolucao["ean"]
                if dados_devolucao
                else ""
            )
        )

        cfop = (
            dados_xml["cfop"]
            if dados_xml and dados_xml["cfop"]
            else (
                dados_devolucao["cfop"]
                if dados_devolucao
                else ""
            )
        )

        resultados.append(
            Divergencia(
                devolucao=devolucao,
                sku=sku,
                quantidade_planilha=quantidade_devolucao,
                quantidade_xml=quantidade_xml,
                ean=ean,
                cfop=cfop,
                status=status
            )
        )

    # -----------------------------------
    # 6. SALVAR RESULTADOS
    # -----------------------------------

    # Só substitui os resultados anteriores
    # depois de concluir a comparação.

    Divergencia.objects.filter(
        devolucao=devolucao
    ).delete()

    Divergencia.objects.bulk_create(
        resultados
    )

    # Refletir o resultado nos itens da devolução.
    skus_ok = {
        resultado.sku
        for resultado in resultados
        if resultado.status == "OK"
    }

    itens = list(itens_devolucao)

    for item in itens:

        correto = normalizar_sku(item.sku) in skus_ok

        item.status_validacao = (
            "APROVADO" if correto else "DIVERGENTE"
        )
        item.divergencia = not correto

    ItemDevolucao.objects.bulk_update(
        itens,
        ["status_validacao", "divergencia"]
    )

    # -----------------------------------
    # 7. RETORNAR RESUMO
    # -----------------------------------

    total_divergencias = (
        total_divergente
        + total_nao_encontrado
        + total_apenas_xml
    )

    return {
        "ok": total_ok,

        "divergente": total_divergente,

        "nao_encontrado": total_nao_encontrado,

        "apenas_xml": total_apenas_xml,

        "total_divergencias": total_divergencias
    }