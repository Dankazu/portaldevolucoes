from django.shortcuts import render, redirect
from django.contrib import messages
from datetime import date

import pandas as pd
import xml.etree.ElementTree as ET

from .forms import (
    DevolucaoForm,
    ImportarXMLForm,
    AnaliseDivergenciaForm,
    ImportarProdutosForm,
    SolicitacaoDevolucaoForm,
    ImportarXMLDevolucaoForm,
    ItemSolicitacaoForm
)

from .models import (
    Devolucao,
    Loja,
    ItemDevolucao,
    ItemXMLOrigem,
    Divergencia,
    SolicitacaoDevolucao,
    Produto,
    ItemSolicitacao,
    FotoItemSolicitacao
)

from .services.importar_produtos import (
    importar_produtos
)

from .services.comparador import (
    gerar_divergencias
)

def gerar_codigo(tipo):

    ultimo_codigo = Devolucao.objects.order_by(
        "-criado_em"
    ).first()

    if ultimo_codigo:

        numero = int(
            ultimo_codigo.codigo_processo.split("-")[1]
        ) + 1

    else:

        numero = 1

    return f"{tipo}-{numero:04d}"


def home(request):

    return render(
        request,
        "devolucoes/home.html"
    )


def nova_devolucao(request):

    if request.method == "POST":

        form = DevolucaoForm(request.POST)

        if form.is_valid():

            devolucao = form.save(commit=False)

            devolucao.codigo_processo = gerar_codigo(
                devolucao.tipo
            )

            devolucao.criado_por = request.user

            devolucao.save()

            solicitacao.status = "EM_ANALISE"

            solicitacao.save()

            messages.success(
                request,
                f"Solicitação {solicitacao.codigo} enviada para análise."
            )

            return redirect("/")

    else:

        form = DevolucaoForm()

    return render(
        request,
        "devolucoes/nova_devolucao.html",
        {
            "form": form
        }
    )



def importar_xml(request):

    if request.method == "POST":

        form = ImportarXMLForm(
            request.POST,
            request.FILES
        )

        if form.is_valid():

            devolucao = form.cleaned_data[
                "devolucao"
            ]

            arquivos_xml = request.FILES.getlist(
                "arquivos_xml"
            )

            try:

                ItemXMLOrigem.objects.filter(
                    devolucao=devolucao
                ).delete()

                namespace = {
                    "nfe": "http://www.portalfiscal.inf.br/nfe"
                }

                total_xmls = 0
                total_itens = 0

                for arquivo in arquivos_xml:

                    nome_arquivo = arquivo.name

                    tree = ET.parse(
                        arquivo
                    )

                    root = tree.getroot()

                    numero_nf = None

                    nf = root.find(
                        ".//nfe:nNF",
                        namespace
                    )

                    if nf is not None:

                        numero_nf = nf.text

                    itens_xml = root.findall(
                        ".//nfe:det",
                        namespace
                    )

                    total_xmls += 1

                    for item in itens_xml:

                        sku = item.find(
                            ".//nfe:cProd",
                            namespace
                        )

                        ean = item.find(
                            ".//nfe:cEAN",
                            namespace
                        )

                        cfop = item.find(
                            ".//nfe:CFOP",
                            namespace
                        )

                        quantidade = item.find(
                            ".//nfe:qCom",
                            namespace
                        )

                        ItemXMLOrigem.objects.create(

                            devolucao=devolucao,

                            numero_nf=numero_nf,

                            sku=sku.text if sku is not None else "",

                            ean=ean.text if ean is not None else "",

                            cfop=cfop.text if cfop is not None else "",

                            quantidade=int(
                                float(
                                    quantidade.text
                                )
                            ) if quantidade is not None else 0,

                            arquivo_xml=nome_arquivo
                        )

                        total_itens += 1

                messages.success(
                    request,
                    f"""
                    XMLs processados com sucesso.
                    XMLs lidos: {total_xmls}
                    Itens encontrados: {total_itens}
                    """
                )

            except Exception as erro:

                messages.error(
                    request,
                    f"Erro ao processar XML: {erro}"
                )

    else:

        form = ImportarXMLForm()

    return render(
        request,
        "devolucoes/importar_xml.html",
        {
            "form": form
        }
    )


def analisar_divergencias(request):

    resultado = None

    divergencias = []

    if request.method == "POST":

        form = AnaliseDivergenciaForm(
            request.POST
        )

        if form.is_valid():

            devolucao = form.cleaned_data[
                "devolucao"
            ]

            resultado = gerar_divergencias(
                devolucao
            )

            divergencias = (
                Divergencia.objects
                .filter(
                    devolucao=devolucao
                )
                .order_by(
                    "status",
                    "sku"
                )
            )

    else:

        form = AnaliseDivergenciaForm()

    return render(
        request,
        "devolucoes/divergencias.html",
        {
            "form": form,
            "resultado": resultado,
            "divergencias": divergencias
        }
    )

def importar_produtos_view(request):

    resultado = None

    if request.method == "POST":

        form = ImportarProdutosForm(
            request.POST,
            request.FILES
        )

        if form.is_valid():

            resultado = importar_produtos(
                request.FILES["arquivo"]
            )

            messages.success(

                request,

                (
                    f"Inseridos: "
                    f"{resultado['inseridos']} | "
                    f"Atualizados: "
                    f"{resultado['atualizados']} | "
                    f"Erros: "
                    f"{resultado['erros']}"
                )

            )

    else:

        form = ImportarProdutosForm()

    return render(

        request,

        "devolucoes/importar_produtos.html",

        {
            "form": form,
            "resultado": resultado
        }

    )

def nova_solicitacao(request):

    if request.method == "POST":

        form = SolicitacaoDevolucaoForm(
            request.POST
        )

        if form.is_valid():

            solicitacao = form.save(
                commit=False
            )

            ultimo = (
                SolicitacaoDevolucao.objects
                .order_by("-id")
                .first()
            )

            numero = 1

            if ultimo:

                numero = (
                    int(
                        ultimo.codigo.split("-")[1]
                    ) + 1
                )

            solicitacao.codigo = (
                f"SOL-{numero:05d}"
            )

            solicitacao.criado_por = (
                request.user
            )

            solicitacao.save()

            messages.success(

                request,

                f"Solicitação "
                f"{solicitacao.codigo} criada."
            )

            return redirect(
                "adicionar_item_solicitacao",
                solicitacao_id=solicitacao.id
            )

    else:

        form = SolicitacaoDevolucaoForm()

    return render(

        request,

        "devolucoes/nova_solicitacao.html",

        {
            "form": form
        }

    )

def adicionar_item_solicitacao(
    request,
    solicitacao_id
):

    solicitacao = (
        SolicitacaoDevolucao.objects.get(
            id=solicitacao_id
        )
    )

    if request.method == "POST":

        form = ItemSolicitacaoForm(
            request.POST
        )

        if form.is_valid():

            ean = form.cleaned_data["ean"]

            try:

                produto = Produto.objects.get(
                    ean=ean
                )

                item, criado = (
                    ItemSolicitacao.objects.get_or_create(
                        solicitacao=solicitacao,
                        produto=produto,
                        defaults={
                            "quantidade": 1
                        }
                    )
                )

                if not criado:

                    item.quantidade += 1

                    item.save()

                messages.success(
                    request,
                    (
                        f"Produto "
                        f"{produto.sku} "
                        f"adicionado."
                    )
                )

                return redirect(
                    "adicionar_item_solicitacao",
                    solicitacao_id=solicitacao.id
                )

            except Produto.DoesNotExist:

                messages.error(
                    request,
                    "EAN não encontrado."
                )

    else:

        form = ItemSolicitacaoForm()

    itens = (
        ItemSolicitacao.objects
        .filter(
            solicitacao=solicitacao
        )
        .select_related(
            "produto"
        )
        .order_by("-id")
    )

    total_itens = itens.count()

    total_quantidade = sum(
        item.quantidade
        for item in itens
    )

    return render(

        request,

        "devolucoes/adicionar_item_solicitacao.html",

        {
            "solicitacao": solicitacao,
            "form": form,
            "itens": itens,
            "total_itens": total_itens,
            "total_quantidade": total_quantidade
        }

    )

def remover_item_solicitacao(
    request,
    item_id
):

    item = ItemSolicitacao.objects.get(
        id=item_id
    )

    solicitacao_id = (
        item.solicitacao.id
    )

    item.delete()

    messages.success(
        request,
        "Item removido."
    )

    return redirect(
        "adicionar_item_solicitacao",
        solicitacao_id=solicitacao_id
    )


def finalizar_solicitacao(
    request,
    solicitacao_id
):

    solicitacao = (
        SolicitacaoDevolucao.objects.get(
            id=solicitacao_id
        )
    )

    itens = (
        ItemSolicitacao.objects.filter(
            solicitacao=solicitacao
        )
    )

    if not itens.exists():

        messages.error(
            request,
            "Adicione ao menos um item."
        )

        return redirect(
            "adicionar_item_solicitacao",
            solicitacao_id=solicitacao.id
        )

    if solicitacao.motivo in (
        "LOGISTICA",
        "LOTE"
    ):

        for item in itens:

            if not item.fotos.exists():

                messages.error(
                    request,
                    (
                        f"O produto "
                        f"{item.produto.sku} "
                        f"não possui foto."
                    )
                )

                return redirect(
                    "adicionar_item_solicitacao",
                    solicitacao_id=solicitacao.id
                )

    solicitacao.status = "EM_ANALISE"

    solicitacao.save()

    messages.success(
        request,
        (
            f"Solicitação "
            f"{solicitacao.codigo} "
            f"enviada para análise."
        )
    )

    return redirect("/")

    solicitacao = (
        SolicitacaoDevolucao.objects.get(
            id=solicitacao_id
        )
    )

    solicitacao.status = "EM_ANALISE"

    solicitacao.save()

    messages.success(
        request,
        f"Solicitação {solicitacao.codigo} enviada para análise."
    )

    return redirect("/")

def solicitacoes_em_analise(request):

    solicitacoes = (
        SolicitacaoDevolucao.objects
        .filter(
            status="EM_ANALISE"
        )
        .order_by("-criado_em")
    )

    return render(
        request,
        "devolucoes/solicitacoes_em_analise.html",
        {
            "solicitacoes": solicitacoes
        }
    )


def aprovar_solicitacao(
    request,
    solicitacao_id
):

    solicitacao = (
        SolicitacaoDevolucao.objects.get(
            id=solicitacao_id
        )
    )

    if solicitacao.motivo == "LOGISTICA":

        tipo_devolucao = "DEVLOG"

    elif solicitacao.motivo == "ENXOVAL":

        tipo_devolucao = "DEVENX"

    else:

        tipo_devolucao = "DEVLOT"

    devolucao = Devolucao.objects.create(

        codigo_processo=gerar_codigo(
            tipo_devolucao
        ),

        tipo=tipo_devolucao,

        loja=solicitacao.loja,

        data_solicitacao=date.today(),

        motivo=solicitacao.observacao,

        criado_por=solicitacao.criado_por,

        solicitacao_origem=solicitacao,

        status="REGISTRADA"

    )

    itens_solicitacao = (
        ItemSolicitacao.objects.filter(
            solicitacao=solicitacao
        )
    )

    for item in itens_solicitacao:

        ItemDevolucao.objects.create(

            devolucao=devolucao,

            produto=item.produto,

            sku=item.produto.sku,

            ean=item.produto.ean,

            quantidade_solicitada=item.quantidade

        )

    solicitacao.status = (
        "APROVADA"
    )

    solicitacao.save()

    messages.success(

        request,

        (
            f"{solicitacao.codigo} aprovada. "
            f"Gerada devolução "
            f"{devolucao.codigo_processo}"
        )

    )

    return redirect(
        "visualizar_devolucao",
        devolucao_id=devolucao.id
    )


def reprovar_solicitacao(request, solicitacao_id):

    solicitacao = SolicitacaoDevolucao.objects.get(
        id=solicitacao_id
    )

    solicitacao.status = "REPROVADA"
    solicitacao.save()

    return redirect(
        "visualizar_devolucao",
        devolucao_id=devolucao.id
    )

def visualizar_solicitacao(
    request,
    solicitacao_id
):

    solicitacao = (
        SolicitacaoDevolucao.objects.get(
            id=solicitacao_id
        )
    )

    itens = (
        ItemSolicitacao.objects
        .filter(
            solicitacao=solicitacao
        )
        .select_related(
            "produto"
        )
        .order_by("-id")
    )

    return render(
        request,
        "devolucoes/visualizar_solicitacao.html",
        {
            "solicitacao": solicitacao,
            "itens": itens
        }
    )

def upload_foto_item(
    request,
    item_id
):

    item = ItemSolicitacao.objects.get(
        id=item_id
    )

    if request.method == "POST":

        foto = request.FILES.get(
            "foto"
        )

        if foto:

            FotoItemSolicitacao.objects.create(

                item_solicitacao=item,

                foto=foto

            )

            messages.success(

                request,

                "Foto enviada com sucesso."

            )

        else:

            messages.error(

                request,

                "Selecione uma foto."

            )

    return redirect(

        "adicionar_item_solicitacao",

        solicitacao_id=item.solicitacao.id

    )

def upload_foto_item(
    request,
    item_id
):

    item = ItemSolicitacao.objects.get(
        id=item_id
    )

    if request.method == "POST":

        foto = request.FILES.get(
            "foto"
        )

        if foto:

            FotoItemSolicitacao.objects.create(

                item_solicitacao=item,

                foto=foto

            )

            messages.success(

                request,

                "Foto enviada com sucesso."

            )

            return redirect(

                "adicionar_item_solicitacao",

                solicitacao_id=item.solicitacao.id

            )

        messages.error(

            request,

            "Selecione uma foto."

        )

    return render(

        request,

        "devolucoes/upload_foto_item.html",

        {
            "item": item
        }

    )

def visualizar_devolucao(
    request,
    devolucao_id
):

    devolucao = Devolucao.objects.get(
        id=devolucao_id
    )

    itens = (
        ItemDevolucao.objects
        .filter(
            devolucao=devolucao
        )
        .order_by("sku")
    )

    xmls = (
        ItemXMLOrigem.objects
        .filter(
            devolucao=devolucao
        )
        .order_by("-data_importacao")
    )

    return render(
        request,
        "devolucoes/visualizar_devolucao.html",
        {
            "devolucao": devolucao,
            "itens": itens,
            "xmls": xmls
        }
    )

def importar_xml_devolucao(
    request,
    devolucao_id
):

    devolucao = Devolucao.objects.get(
        id=devolucao_id
    )

    if request.method == "POST":

        form = ImportarXMLDevolucaoForm(
            request.POST,
            request.FILES
        )

        if form.is_valid():

            arquivos_xml = request.FILES.getlist(
                "arquivos_xml"
            )

            try:

                ItemXMLOrigem.objects.filter(
                    devolucao=devolucao
                ).delete()

                namespace = {
                    "nfe": "http://www.portalfiscal.inf.br/nfe"
                }

                total_xmls = 0
                total_itens = 0

                for arquivo in arquivos_xml:

                    nome_arquivo = arquivo.name

                    tree = ET.parse(
                        arquivo
                    )

                    root = tree.getroot()

                    numero_nf = None

                    nf = root.find(
                        ".//nfe:nNF",
                        namespace
                    )

                    if nf is not None:

                        numero_nf = nf.text

                    itens_xml = root.findall(
                        ".//nfe:det",
                        namespace
                    )

                    total_xmls += 1

                    for item in itens_xml:

                        sku = item.find(
                            ".//nfe:cProd",
                            namespace
                        )

                        ean = item.find(
                            ".//nfe:cEAN",
                            namespace
                        )

                        cfop = item.find(
                            ".//nfe:CFOP",
                            namespace
                        )

                        quantidade = item.find(
                            ".//nfe:qCom",
                            namespace
                        )

                        sku_xml = (
                            sku.text.strip().lstrip("0")
                            if sku is not None
                            else ""
                        )

                        ItemXMLOrigem.objects.create(

                            devolucao=devolucao,

                            numero_nf=numero_nf,

                            sku=sku_xml,

                            ean=ean.text if ean is not None else "",

                            cfop=cfop.text if cfop is not None else "",

                            quantidade=int(
                                float(
                                    quantidade.text
                                )
                            ) if quantidade is not None else 0,

                            arquivo_xml=nome_arquivo
                        )
                           
                        total_itens += 1

                devolucao.status = "VALIDACAO_XML"

                devolucao.save()

                messages.success(
                    request,
                    f"""
                    XML processado com sucesso.
                    XMLs lidos: {total_xmls}
                    Itens encontrados: {total_itens}
                    """
                )

                return redirect(
                    "visualizar_devolucao",
                    devolucao_id=devolucao.id
                )

            except Exception as erro:

                messages.error(
                    request,
                    f"Erro ao processar XML: {erro}"
                )

    else:

        form = ImportarXMLDevolucaoForm()

    return render(
        request,
        "devolucoes/importar_xml_devolucao.html",
        {
            "devolucao": devolucao,
            "form": form
        }
    )

from django.views.decorators.http import require_POST
from django.shortcuts import get_object_or_404


@require_POST
def validar_xml_devolucao(request, devolucao_id):

    devolucao = get_object_or_404(
        Devolucao,
        id=devolucao_id
    )

    possui_xml = ItemXMLOrigem.objects.filter(
        devolucao=devolucao
    ).exists()

    if not possui_xml:

        messages.error(
            request,
            "Não existem itens XML para validar."
        )

        return redirect(
            "visualizar_devolucao",
            devolucao_id=devolucao.id
        )

    try:

        resultado = gerar_divergencias(
            devolucao
        )

        messages.success(
            request,
            (
                f"Validação concluída. "
                f"Corretos: {resultado['ok']} | "
                f"Divergentes: {resultado['divergente']} | "
                f"Ausentes no XML: "
                f"{resultado['nao_encontrado']} | "
                f"Somente no XML: "
                f"{resultado['apenas_xml']}"
            )
        )

    except Exception:

        messages.error(
            request,
            "Não foi possível concluir a validação do XML."
        )

    return redirect(
        "visualizar_devolucao",
        devolucao_id=devolucao.id
    )
