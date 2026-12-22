"""Conferência física no CD: bipagem das peças recebidas e comparação
com o XML da devolução (seção 11 do descritivo).

Resultado por SKU:
- OK: recebido igual ao faturado no XML;
- FALTA: recebido menor que o faturado (inclui SKU do XML não bipado);
- SOBRA: recebido maior que o faturado;
- NAO_FATURADO: bipado, mas não está no XML;
- NAO_IDENTIFICADO: EAN bipado que não está no cadastro de produtos.
"""

from collections import defaultdict

from django.db import transaction
from django.utils import timezone

from devolucoes.models import (
    ConferenciaFisica,
    ItemConferencia,
    ItemDevolucao,
    ItemXMLOrigem,
    Produto,
)

from .comparador import normalizar_sku


QUANTIDADE_MAXIMA_POR_LEITURA = 999


class ErroConferencia(Exception):
    """Leitura ou ação que não pode ser feita (mensagem para a tela)."""


def _travar(conferencia):
    """Trava a conferência para leituras simultâneas e confere se está aberta."""

    conferencia = (
        ConferenciaFisica.objects
        .select_for_update()
        .get(id=conferencia.id)
    )

    if conferencia.status != "EM_ANDAMENTO":
        raise ErroConferencia("Esta conferência já foi concluída.")

    return conferencia


def bipar(conferencia, ean, quantidade=1):
    """Soma peças lidas. Devolve o ItemConferencia atualizado."""

    ean = str(ean or "").strip()

    if not ean:
        raise ErroConferencia("Leia ou digite o EAN.")

    if len(ean) > ItemConferencia._meta.get_field("ean").max_length:
        raise ErroConferencia(f"EAN {ean} grande demais.")

    if not 1 <= quantidade <= QUANTIDADE_MAXIMA_POR_LEITURA:
        raise ErroConferencia(
            f"Quantidade deve ser de 1 a {QUANTIDADE_MAXIMA_POR_LEITURA}."
        )

    produtos = list(Produto.objects.filter(ean=ean)[:5])

    if len(produtos) > 1:
        skus = ", ".join(produto.sku for produto in produtos)
        raise ErroConferencia(
            f"EAN {ean} cadastrado em mais de um SKU ({skus}). "
            f"Peça a correção do cadastro."
        )

    # EAN fora do cadastro também é registrado: é uma sobra a explicar.
    sku = normalizar_sku(produtos[0].sku) if produtos else ""

    with transaction.atomic():

        conferencia = _travar(conferencia)

        item, _ = ItemConferencia.objects.get_or_create(
            conferencia=conferencia,
            sku=sku,
            ean=ean,
        )

        item.quantidade_recebida += quantidade
        item.save(update_fields=["quantidade_recebida"])

    return item


def remover_peca(conferencia, item_id):
    """Desfaz uma leitura (tira uma peça); some com a linha ao zerar."""

    with transaction.atomic():

        conferencia = _travar(conferencia)

        item = conferencia.itens.select_for_update().filter(id=item_id).first()

        if item is None:
            raise ErroConferencia("Item não encontrado nesta conferência.")

        if item.quantidade_recebida <= 1:
            item.delete()
        else:
            item.quantidade_recebida -= 1
            item.save(update_fields=["quantidade_recebida"])


def comparar(conferencia):
    """Linhas da comparação físico × XML, da pior para a melhor."""

    devolucao = conferencia.devolucao

    faturado = defaultdict(int)
    ean_xml = {}

    for item in ItemXMLOrigem.objects.filter(devolucao=devolucao):
        sku = normalizar_sku(item.sku)
        faturado[sku] += item.quantidade
        ean_xml.setdefault(sku, item.ean or "")

    aprovado = defaultdict(int)

    for item in ItemDevolucao.objects.filter(devolucao=devolucao):
        aprovado[normalizar_sku(item.sku)] += item.quantidade_solicitada

    recebido = defaultdict(int)
    ean_lido = {}
    nao_identificados = []

    for item in conferencia.itens.all():
        if item.sku:
            recebido[item.sku] += item.quantidade_recebida
            ean_lido.setdefault(item.sku, item.ean)
        else:
            nao_identificados.append(item)

    familias = dict(
        Produto.objects
        .filter(sku__in=list(set(faturado) | set(recebido) | set(aprovado)))
        .values_list("sku", "familia")
    )

    linhas = []

    for sku in sorted(set(faturado) | set(recebido)):

        qtd_faturada = faturado.get(sku, 0)
        qtd_recebida = recebido.get(sku, 0)

        if sku not in faturado:
            resultado = "NAO_FATURADO"
        elif qtd_recebida == qtd_faturada:
            resultado = "OK"
        elif qtd_recebida < qtd_faturada:
            resultado = "FALTA"
        else:
            resultado = "SOBRA"

        linhas.append({
            "sku": sku,
            "ean": ean_lido.get(sku) or ean_xml.get(sku, ""),
            "familia": familias.get(sku, ""),
            "aprovada": aprovado.get(sku, 0),
            "faturada": qtd_faturada if sku in faturado else None,
            "recebida": qtd_recebida,
            "diferenca": qtd_recebida - qtd_faturada,
            "resultado": resultado,
        })

    for item in nao_identificados:
        linhas.append({
            "sku": "",
            "ean": item.ean,
            "familia": "",
            "aprovada": 0,
            "faturada": None,
            "recebida": item.quantidade_recebida,
            "diferenca": item.quantidade_recebida,
            "resultado": "NAO_IDENTIFICADO",
        })

    ordem = {"FALTA": 0, "SOBRA": 1, "NAO_FATURADO": 2, "NAO_IDENTIFICADO": 3, "OK": 4}
    linhas.sort(key=lambda linha: (ordem[linha["resultado"]], linha["sku"], linha["ean"]))

    return linhas


def resumo(linhas):
    contagem = defaultdict(int)
    for linha in linhas:
        contagem[linha["resultado"]] += 1
    return {
        "ok": contagem["OK"],
        "falta": contagem["FALTA"],
        "sobra": contagem["SOBRA"],
        "nao_faturado": contagem["NAO_FATURADO"],
        "nao_identificado": contagem["NAO_IDENTIFICADO"],
        "pecas_recebidas": sum(linha["recebida"] for linha in linhas),
        "pecas_faturadas": sum(linha["faturada"] or 0 for linha in linhas),
        "divergente": any(linha["resultado"] != "OK" for linha in linhas),
    }


def concluir(conferencia, usuario):
    """Grava o resultado de cada SKU (faltas incluídas) e encerra."""

    with transaction.atomic():

        conferencia = _travar(conferencia)

        linhas = comparar(conferencia)

        if not linhas:
            raise ErroConferencia("Nada a conferir: a devolução não tem itens no XML.")

        if not conferencia.itens.exists():
            raise ErroConferencia("Bipe ao menos uma peça antes de concluir.")

        for linha in linhas:

            if linha["resultado"] == "NAO_IDENTIFICADO":
                conferencia.itens.filter(sku="", ean=linha["ean"]).update(
                    resultado="NAO_IDENTIFICADO"
                )
                continue

            itens = list(conferencia.itens.filter(sku=linha["sku"]).order_by("id"))

            if not itens:
                # SKU do XML que não chegou: falta registrada com zero.
                itens = [ItemConferencia.objects.create(
                    conferencia=conferencia,
                    sku=linha["sku"],
                    ean=linha["ean"],
                    quantidade_recebida=0,
                )]

            # O SKU pode ter sido lido por mais de um EAN: o total
            # faturado fica na primeira linha e o resultado em todas.
            for indice, item in enumerate(itens):
                item.quantidade_faturada = (
                    (linha["faturada"] or 0) if indice == 0 else 0
                )
                item.resultado = linha["resultado"]
                item.save(update_fields=["quantidade_faturada", "resultado"])

        conferencia.status = "CONCLUIDA"
        conferencia.resultado = "DIVERGENTE" if resumo(linhas)["divergente"] else "OK"
        conferencia.concluida_em = timezone.now()
        conferencia.concluida_por = usuario
        conferencia.save()

    return conferencia


def linhas_da_conferencia(conferencia):
    """Em andamento: comparação ao vivo. Concluída: o que foi gravado ao
    concluir (não muda se o XML for trocado depois)."""

    if conferencia.status != "CONCLUIDA":
        return comparar(conferencia)

    por_chave = {}

    for item in conferencia.itens.all():
        chave = item.sku or f"EAN:{item.ean}"
        linha = por_chave.setdefault(chave, {
            "sku": item.sku,
            "ean": item.ean,
            "familia": "",
            "aprovada": None,
            "faturada": None,
            "recebida": 0,
            "resultado": item.resultado,
        })
        linha["recebida"] += item.quantidade_recebida
        if item.quantidade_faturada is not None:
            linha["faturada"] = (linha["faturada"] or 0) + item.quantidade_faturada

    familias = dict(
        Produto.objects
        .filter(sku__in=[linha["sku"] for linha in por_chave.values() if linha["sku"]])
        .values_list("sku", "familia")
    )

    linhas = []

    for linha in por_chave.values():
        linha["familia"] = familias.get(linha["sku"], "")
        linha["diferenca"] = linha["recebida"] - (linha["faturada"] or 0)
        if linha["resultado"] == "NAO_FATURADO":
            linha["faturada"] = None
        linhas.append(linha)

    ordem = {"FALTA": 0, "SOBRA": 1, "NAO_FATURADO": 2, "NAO_IDENTIFICADO": 3, "OK": 4}
    linhas.sort(key=lambda linha: (ordem.get(linha["resultado"], 5), linha["sku"], linha["ean"]))

    return linhas
