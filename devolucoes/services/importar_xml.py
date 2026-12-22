import hashlib
import xml.etree.ElementTree as ET
from decimal import Decimal, InvalidOperation

from django.db import transaction

from devolucoes.models import Divergencia, ItemXMLOrigem

from .comparador import normalizar_sku


NS = {"nfe": "http://www.portalfiscal.inf.br/nfe"}


class XMLInvalido(Exception):
    """Arquivo recusado. A mensagem pode ser mostrada ao usuário."""


def _texto(elemento, caminho):

    return (elemento.findtext(caminho, "", NS) or "").strip()


def _ler_quantidade(texto, nome):

    try:
        quantidade = Decimal(texto)
    except InvalidOperation:
        quantidade = None

    if (
        quantidade is None
        or not quantidade.is_finite()
        or quantidade <= 0
        or quantidade != quantidade.to_integral_value()
    ):
        raise XMLInvalido(f"{nome}: quantidade inválida ({texto or 'vazia'}).")

    return int(quantidade)


def _ler_nota(arquivo):
    """Devolve (identificação da nota, itens) sem gravar nada."""

    nome = arquivo.name
    conteudo = arquivo.read()

    try:
        raiz = ET.fromstring(conteudo)
    except (ET.ParseError, LookupError, ValueError):
        raise XMLInvalido(f"{nome}: o arquivo não é um XML válido.")

    numero_nf = _texto(raiz, ".//nfe:ide/nfe:nNF")
    produtos = raiz.findall(".//nfe:det/nfe:prod", NS)

    if not numero_nf or not produtos:
        raise XMLInvalido(f"{nome}: o arquivo não é uma NF-e com itens.")

    itens = []

    for produto in produtos:

        sku = normalizar_sku(_texto(produto, "nfe:cProd"))

        if not sku:
            raise XMLInvalido(f"{nome}: há um item sem código de produto.")

        itens.append({
            "numero_nf": numero_nf,
            "sku": sku,
            "ean": _texto(produto, "nfe:cEAN"),
            "cfop": _texto(produto, "nfe:CFOP"),
            "quantidade": _ler_quantidade(
                _texto(produto, "nfe:qCom"), nome
            ),
            "arquivo_xml": nome,
        })

    # A chave de acesso identifica a nota mesmo com outro nome de arquivo.
    nota = raiz.find(".//nfe:infNFe", NS)
    chave = nota.get("Id") if nota is not None else None

    return chave or hashlib.sha256(conteudo).hexdigest(), itens


def importar_xmls(devolucao, arquivos):
    """
    Substitui os itens de XML da devolução.

    Todos os arquivos são lidos antes de gravar: se um deles for
    inválido, os itens importados anteriormente são mantidos.
    """

    notas = {}
    repetidas = 0

    for arquivo in arquivos:

        chave, itens = _ler_nota(arquivo)

        if chave in notas:
            repetidas += 1
        else:
            notas[chave] = itens

    if not notas:
        raise XMLInvalido("Selecione ao menos um XML.")

    registros = [
        ItemXMLOrigem(devolucao=devolucao, chave_nota=chave, **item)
        for chave, itens in notas.items()
        for item in itens
    ]

    with transaction.atomic():

        # A mesma nota não pode servir a duas devoluções diferentes.
        em_uso = (
            ItemXMLOrigem.objects
            .filter(chave_nota__in=list(notas))
            .exclude(devolucao=devolucao)
            .select_related("devolucao")
            .order_by("numero_nf")
            .first()
        )

        if em_uso is not None:
            raise XMLInvalido(
                f"A NF {em_uso.numero_nf} ({em_uso.arquivo_xml}) já está "
                f"na devolução {em_uso.devolucao.codigo_processo}."
            )

        ItemXMLOrigem.objects.filter(devolucao=devolucao).delete()
        ItemXMLOrigem.objects.bulk_create(registros)

        # A validação anterior não vale para os novos XMLs.
        Divergencia.objects.filter(devolucao=devolucao).delete()
        devolucao.itemdevolucao_set.update(
            status_validacao="PENDENTE",
            divergencia=False
        )

        if devolucao.status == "REGISTRADA":
            devolucao.status = "VALIDACAO_XML"
            devolucao.save(update_fields=["status"])

    return {
        "notas": len(notas),
        "itens": len(registros),
        "repetidas": repetidas,
    }
