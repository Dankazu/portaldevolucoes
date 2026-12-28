import re

import pandas as pd
from django.db import transaction

from devolucoes.models import Produto


COLUNAS = ("SKU", "EAN", "FAMILIA")


class PlanilhaInvalida(Exception):
    """O arquivo não é uma planilha Excel ou não tem as colunas esperadas."""


def _texto(valor):
    """Lê a célula como texto, sem perder zero à esquerda nem ganhar ".0".

    A planilha é lida toda como texto, então "0789..." continua "0789...".
    Uma célula numérica inteira que chegue como "7891234567890.0" volta a
    ser "7891234567890". Célula vazia vira "".
    """

    if valor is None:
        return ""

    texto = str(valor).strip()

    if texto.lower() in ("nan", "none"):
        return ""

    if re.fullmatch(r"\d+\.0+", texto):
        texto = texto.split(".")[0]

    return texto


def ler_planilha(arquivo):

    try:
        df = pd.read_excel(
            arquivo,
            dtype=str,
            keep_default_na=False,
        )
    except Exception as erro:
        raise PlanilhaInvalida(
            "O arquivo não é uma planilha Excel (.xlsx) válida."
        ) from erro

    df.columns = [str(coluna).strip().upper() for coluna in df.columns]

    faltando = [coluna for coluna in COLUNAS if coluna not in df.columns]

    if faltando:
        raise PlanilhaInvalida(
            "A planilha precisa ter as colunas SKU, EAN e FAMILIA. "
            f"Faltando: {', '.join(faltando)}."
        )

    return df


@transaction.atomic
def importar_produtos(arquivo):

    df = ler_planilha(arquivo)

    produtos_existentes = {
        produto.sku: produto
        for produto in Produto.objects.only(
            "id",
            "sku",
            "ean",
            "familia"
        )
    }

    produtos_novos = []
    produtos_atualizar = []
    vistos = set()

    erros = 0
    sem_ean = 0

    for linha in df.itertuples(index=False):

        registro = dict(zip(df.columns, linha))

        sku = _texto(registro["SKU"])
        ean = _texto(registro["EAN"])
        familia = _texto(registro["FAMILIA"])

        if not sku and not ean and not familia:
            continue

        # Linha sem SKU, ou SKU repetido na mesma planilha, conta como erro.
        if not sku or sku in vistos or any(
            len(valor) > Produto._meta.get_field(campo).max_length
            for campo, valor in (("sku", sku), ("ean", ean), ("familia", familia))
        ):
            erros += 1
            continue

        vistos.add(sku)

        if not ean:
            sem_ean += 1

        produto_existente = produtos_existentes.get(sku)

        if produto_existente:

            alterou = False

            if produto_existente.ean != ean:
                produto_existente.ean = ean
                alterou = True

            if produto_existente.familia != familia:
                produto_existente.familia = familia
                alterou = True

            if alterou:
                produtos_atualizar.append(produto_existente)

        else:

            produtos_novos.append(
                Produto(
                    sku=sku,
                    ean=ean,
                    familia=familia
                )
            )

    if produtos_novos:

        Produto.objects.bulk_create(
            produtos_novos,
            batch_size=5000
        )

    if produtos_atualizar:

        Produto.objects.bulk_update(
            produtos_atualizar,
            [
                "ean",
                "familia"
            ],
            batch_size=5000
        )

    return {

        "inseridos": len(produtos_novos),

        "atualizados": len(produtos_atualizar),

        "erros": erros,

        "sem_ean": sem_ean,
    }
