import pandas as pd

from devolucoes.models import Produto


def importar_produtos(arquivo):

    df = pd.read_excel(arquivo)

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

    erros = 0

    for _, linha in df.iterrows():

        try:

            sku = str(
                linha["SKU"]
            ).strip()

            ean = str(
                linha["EAN"]
            ).strip()

            familia = str(
                linha["FAMILIA"]
            ).strip()

            produto_existente = (
                produtos_existentes.get(sku)
            )

            if produto_existente:

                alterou = False

                if produto_existente.ean != ean:

                    produto_existente.ean = ean

                    alterou = True

                if produto_existente.familia != familia:

                    produto_existente.familia = familia

                    alterou = True

                if alterou:

                    produtos_atualizar.append(
                        produto_existente
                    )

            else:

                produtos_novos.append(

                    Produto(
                        sku=sku,
                        ean=ean,
                        familia=familia
                    )

                )

        except Exception:

            erros += 1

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

        "erros": erros
    }