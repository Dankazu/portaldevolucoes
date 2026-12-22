"""Análise de divergências em três vias, por SKU:

- solicitado: o que a loja pediu e foi aprovado (itens da devolução);
- fiscal: o que está na nota (XML de origem);
- físico: o que o CD bipou na conferência (todas as caixas).

Onde está a falha:
- NOTA: o fiscal difere do solicitado;
- FISICO: o físico difere do fiscal (ou do solicitado, se ainda não há XML).

Tudo é calculado em três consultas para qualquer quantidade de devoluções
(a lista mostra muitas de uma vez).
"""

from collections import defaultdict

from django.db.models import Sum

from devolucoes.models import (
    ConferenciaFisica,
    ItemConferencia,
    ItemDevolucao,
    ItemXMLOrigem,
    Produto,
)

from .comparador import normalizar_sku


SITUACOES = {
    "AGUARDANDO_XML": "Aguardando XML",
    "AGUARDANDO_CONFERENCIA": "Aguardando conferência",
    "EM_CONFERENCIA": "Em conferência",
    "DIVERGENTE": "Divergente",
    "OK": "OK",
}


def _por_devolucao(devolucoes):
    ids = [devolucao.id for devolucao in devolucoes]

    solicitado = defaultdict(lambda: defaultdict(int))
    ean = defaultdict(dict)
    for item in (
        ItemDevolucao.objects.filter(devolucao_id__in=ids)
        .values("devolucao_id", "sku", "ean")
        .annotate(total=Sum("quantidade_solicitada"))
    ):
        sku = normalizar_sku(item["sku"])
        solicitado[item["devolucao_id"]][sku] += item["total"] or 0
        ean[item["devolucao_id"]].setdefault(sku, item["ean"] or "")

    fiscal = defaultdict(lambda: defaultdict(int))
    for item in (
        ItemXMLOrigem.objects.filter(devolucao_id__in=ids)
        .values("devolucao_id", "sku", "ean")
        .annotate(total=Sum("quantidade"))
    ):
        sku = normalizar_sku(item["sku"])
        fiscal[item["devolucao_id"]][sku] += item["total"] or 0
        ean[item["devolucao_id"]].setdefault(sku, item["ean"] or "")

    fisico = defaultdict(lambda: defaultdict(int))
    caixas = defaultdict(lambda: defaultdict(set))
    for item in (
        ItemConferencia.objects.filter(conferencia__devolucao_id__in=ids)
        .values("conferencia__devolucao_id", "sku", "ean", "volume__etiqueta")
        .annotate(total=Sum("quantidade_recebida"))
    ):
        devolucao_id = item["conferencia__devolucao_id"]
        chave = normalizar_sku(item["sku"]) if item["sku"] else f"EAN:{item['ean']}"
        fisico[devolucao_id][chave] += item["total"] or 0
        if item["volume__etiqueta"] and item["total"]:
            caixas[devolucao_id][chave].add(item["volume__etiqueta"])
        ean[devolucao_id].setdefault(chave, item["ean"] or "")

    return solicitado, fiscal, fisico, caixas, ean


def _status_conferencia(devolucao):
    try:
        return devolucao.conferencia.status
    except ConferenciaFisica.DoesNotExist:
        return None


def _situacao(tem_xml, status_conferencia, falha_nota, falha_fisico):
    if not tem_xml:
        return "AGUARDANDO_XML"
    if falha_nota:
        return "DIVERGENTE"
    if status_conferencia is None:
        return "AGUARDANDO_CONFERENCIA"
    if status_conferencia != "CONCLUIDA":
        return "EM_CONFERENCIA"
    return "DIVERGENTE" if falha_fisico else "OK"


def analisar(devolucoes, com_linhas=False):
    """Para cada devolução: totais em peças, contagem de falhas e a situação.
    Com com_linhas, também as linhas por SKU (tela de detalhe).

    Devolve {devolucao_id: resumo}. As devoluções devem vir com
    select_related("conferencia") para não consultar uma a uma."""

    devolucoes = list(devolucoes)
    solicitado, fiscal, fisico, caixas, eans = _por_devolucao(devolucoes)

    familias = {}
    if com_linhas:
        skus = {
            sku
            for mapa in (solicitado, fiscal, fisico)
            for por_sku in mapa.values()
            for sku in por_sku
            if not sku.startswith("EAN:")
        }
        familias = dict(
            Produto.objects.filter(sku__in=skus).values_list("sku", "familia")
        )

    resultado = {}

    for devolucao in devolucoes:

        sol = solicitado.get(devolucao.id, {})
        fis = fiscal.get(devolucao.id, {})
        phy = fisico.get(devolucao.id, {})
        status_conferencia = _status_conferencia(devolucao)
        tem_xml = bool(fis)
        tem_fisico = status_conferencia is not None

        linhas = []
        falhas_nota = falhas_fisico = 0

        for chave in sorted(set(sol) | set(fis) | set(phy)):

            q_sol = sol.get(chave, 0)
            q_fis = fis.get(chave, 0) if tem_xml else None
            q_phy = phy.get(chave, 0) if tem_fisico else None

            falha_nota = tem_xml and q_fis != q_sol
            referencia = q_fis if tem_xml else q_sol
            falha_fisico = tem_fisico and q_phy != referencia

            falhas_nota += falha_nota
            falhas_fisico += falha_fisico

            if com_linhas:
                nao_cadastrado = chave.startswith("EAN:")
                linhas.append({
                    "sku": "" if nao_cadastrado else chave,
                    "ean": eans.get(devolucao.id, {}).get(chave, ""),
                    "familia": familias.get(chave, ""),
                    "solicitado": q_sol,
                    "fiscal": q_fis,
                    "fisico": q_phy,
                    "caixas": sorted(caixas.get(devolucao.id, {}).get(chave, [])),
                    "falha_nota": falha_nota,
                    "falha_fisico": falha_fisico,
                    "nao_cadastrado": nao_cadastrado,
                })

        situacao = _situacao(
            tem_xml, status_conferencia, falhas_nota, falhas_fisico
        )

        if com_linhas:
            # Falhas primeiro.
            linhas.sort(key=lambda l: (not (l["falha_nota"] or l["falha_fisico"]), l["sku"], l["ean"]))

        resultado[devolucao.id] = {
            "pecas_solicitadas": sum(sol.values()),
            "pecas_fiscal": sum(fis.values()) if tem_xml else None,
            "pecas_fisico": sum(phy.values()) if tem_fisico else None,
            "skus": len(set(sol) | set(fis) | set(phy)),
            "falhas_nota": falhas_nota,
            "falhas_fisico": falhas_fisico,
            "tem_xml": tem_xml,
            "status_conferencia": status_conferencia,
            "situacao": situacao,
            "situacao_texto": SITUACOES[situacao],
            "linhas": linhas,
        }

    return resultado
