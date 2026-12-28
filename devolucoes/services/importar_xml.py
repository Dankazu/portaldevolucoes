import hashlib
from decimal import Decimal, InvalidOperation

from xml.etree.ElementTree import ParseError

from defusedxml.ElementTree import fromstring as ler_xml
from django.db import transaction

from django.db.models import Sum

from devolucoes.models import (
    Devolucao,
    Divergencia,
    ImportacaoXML,
    ItemXMLOrigem,
    NotaXML,
)

from .comparador import gerar_divergencias, normalizar_sku


NS = {"nfe": "http://www.portalfiscal.inf.br/nfe"}


# Acima disso é erro de digitação ou arquivo adulterado.
QUANTIDADE_MAXIMA = 1_000_000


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
        or quantidade > QUANTIDADE_MAXIMA
        or quantidade != quantidade.to_integral_value()
    ):
        raise XMLInvalido(f"{nome}: quantidade inválida ({texto or 'vazia'}).")

    return int(quantidade)


def _como_texto(conteudo):
    """O XML como chegou, para guardar no histórico."""

    try:
        texto = conteudo.decode("utf-8")
    except UnicodeDecodeError:
        texto = conteudo.decode("latin-1")

    return texto.replace("\x00", "")


def _ler_nota(arquivo):
    """Devolve (identificação da nota, itens, conteúdo) sem gravar nada."""

    nome = arquivo.name
    conteudo = arquivo.read()

    try:
        # NF-e não tem DTD: arquivo com DTD ou entidades é recusado.
        raiz = ler_xml(conteudo, forbid_dtd=True)
    except (ParseError, LookupError, ValueError):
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

        ean = _texto(produto, "nfe:cEAN")
        cfop = _texto(produto, "nfe:CFOP")

        if len(numero_nf) > 50 or len(sku) > 50 or len(ean) > 50 or len(cfop) > 10:
            raise XMLInvalido(f"{nome}: há um campo grande demais para uma NF-e.")

        itens.append({
            "numero_nf": numero_nf,
            "sku": sku,
            "ean": ean,
            "cfop": cfop,
            "quantidade": _ler_quantidade(
                _texto(produto, "nfe:qCom"), nome
            ),
            "arquivo_xml": nome[:255],
        })

    # A chave de acesso identifica a nota mesmo com outro nome de arquivo.
    nota = raiz.find(".//nfe:infNFe", NS)
    chave = nota.get("Id") if nota is not None else None

    if chave and len(chave) > 64:
        raise XMLInvalido(f"{nome}: chave de acesso inválida.")

    return chave or hashlib.sha256(conteudo).hexdigest(), itens, _como_texto(conteudo)


MODOS_DEPOIS_DA_PRIMEIRA = (ImportacaoXML.COMPLEMENTAR, ImportacaoXML.SUBSTITUICAO)


def _pecas_no_fiscal(devolucao):
    return (
        ItemXMLOrigem.objects.filter(devolucao=devolucao)
        .aggregate(total=Sum("quantidade"))["total"] or 0
    )


def _guardar_notas_sem_historico(devolucao):
    """Notas carregadas antes do histórico existir: guarda os itens lidos
    (o arquivo original não foi guardado na época) antes de substituí-las."""

    guardadas = set(
        NotaXML.objects.filter(devolucao=devolucao, substituida_por__isnull=True)
        .values_list("chave_nota", flat=True)
    )

    por_nota = {}

    for item in ItemXMLOrigem.objects.filter(devolucao=devolucao).order_by("id"):

        if item.chave_nota in guardadas:
            continue

        nota = por_nota.setdefault(item.chave_nota, {
            "numero_nf": item.numero_nf or "",
            "arquivo": item.arquivo_xml or "",
            "itens": [],
        })
        nota["itens"].append({
            "numero_nf": item.numero_nf or "",
            "sku": item.sku,
            "ean": item.ean or "",
            "cfop": item.cfop or "",
            "quantidade": item.quantidade,
            "arquivo_xml": item.arquivo_xml or "",
        })

    NotaXML.objects.bulk_create([
        NotaXML(
            devolucao=devolucao,
            chave_nota=chave,
            numero_nf=nota["numero_nf"],
            arquivo=nota["arquivo"],
            itens=nota["itens"],
            pecas=sum(item["quantidade"] for item in nota["itens"]),
        )
        for chave, nota in por_nota.items()
    ])


def importar_xmls(devolucao, arquivos, usuario, modo=None, justificativa=""):
    """
    Carrega os XMLs de uma devolução e registra no histórico quem, quando,
    como e por quê.

    - Sem nota ainda: primeira carga (justificativa opcional).
    - Já com nota: o Operador escolhe COMPLEMENTAR (soma ao fiscal) ou
      SUBSTITUICAO (troca as notas atuais; as antigas ficam guardadas),
      com justificativa obrigatória. A validação e o resultado de uma
      conferência concluída são recalculados na hora, sem refazer a
      bipagem.

    Todos os arquivos são lidos antes de gravar: se um deles for
    inválido, nada muda.
    """

    notas = {}
    repetidas = 0

    for arquivo in arquivos:

        chave, itens, conteudo = _ler_nota(arquivo)

        if chave in notas:
            repetidas += 1
        else:
            notas[chave] = {"itens": itens, "arquivo": arquivo.name, "conteudo": conteudo}

    if not notas:
        raise XMLInvalido("Selecione ao menos um XML.")

    justificativa = (justificativa or "").strip()

    with transaction.atomic():

        devolucao = Devolucao.objects.select_for_update().get(id=devolucao.id)

        if devolucao.encerrada:
            raise XMLInvalido(
                "Esta devolução já foi enviada ao financeiro: o XML não muda mais."
            )

        atuais = ItemXMLOrigem.objects.filter(devolucao=devolucao)

        if not atuais.exists():
            modo = ImportacaoXML.INICIAL

        elif modo not in MODOS_DEPOIS_DA_PRIMEIRA:
            raise XMLInvalido(
                "Esta devolução já tem nota. Escolha se o XML é uma nota "
                "complementar ou se substitui a nota atual."
            )

        elif not justificativa:
            raise XMLInvalido("Escreva a justificativa da nova carga de XML.")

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

        if modo == ImportacaoXML.COMPLEMENTAR:

            repetida = atuais.filter(chave_nota__in=list(notas)).first()

            if repetida is not None:
                raise XMLInvalido(
                    f"A NF {repetida.numero_nf} ({repetida.arquivo_xml}) já está "
                    f"nesta devolução. Para trocá-la, use Substituir nota."
                )

        pecas_antes = _pecas_no_fiscal(devolucao)

        importacao = ImportacaoXML.objects.create(
            devolucao=devolucao,
            modo=modo,
            justificativa=justificativa[:2000],
            importado_por=usuario,
            pecas_antes=pecas_antes,
        )

        if modo == ImportacaoXML.SUBSTITUICAO:
            # As notas atuais saem do fiscal, mas ficam guardadas.
            _guardar_notas_sem_historico(devolucao)
            NotaXML.objects.filter(
                devolucao=devolucao, substituida_por__isnull=True
            ).update(substituida_por=importacao)
            atuais.delete()

        NotaXML.objects.bulk_create([
            NotaXML(
                devolucao=devolucao,
                importacao=importacao,
                chave_nota=chave,
                numero_nf=nota["itens"][0]["numero_nf"],
                arquivo=nota["arquivo"][:255],
                conteudo=nota["conteudo"],
                itens=nota["itens"],
                pecas=sum(item["quantidade"] for item in nota["itens"]),
            )
            for chave, nota in notas.items()
        ])

        registros = [
            ItemXMLOrigem(devolucao=devolucao, chave_nota=chave, **item)
            for chave, nota in notas.items()
            for item in nota["itens"]
        ]
        ItemXMLOrigem.objects.bulk_create(registros)

        importacao.pecas_depois = _pecas_no_fiscal(devolucao)
        importacao.save(update_fields=["pecas_depois"])

        validacao = conferencia = None

        if modo == ImportacaoXML.INICIAL:
            # A validação anterior não vale para os novos XMLs.
            Divergencia.objects.filter(devolucao=devolucao).delete()
            devolucao.itemdevolucao_set.update(
                status_validacao="PENDENTE",
                divergencia=False
            )
        else:
            # Recalcula na hora: solicitado × fiscal e fiscal × físico.
            from .conferencia import recalcular_apos_xml
            validacao = gerar_divergencias(devolucao)
            conferencia = recalcular_apos_xml(devolucao)

        if devolucao.status == "REGISTRADA":
            devolucao.status = "VALIDACAO_XML"
            devolucao.save(update_fields=["status"])

    return {
        "notas": len(notas),
        "itens": len(registros),
        "repetidas": repetidas,
        "modo": modo,
        "pecas_antes": pecas_antes,
        "pecas_depois": importacao.pecas_depois,
        "validacao": validacao,
        "conferencia": conferencia,
    }
