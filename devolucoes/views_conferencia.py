"""Telas da conferência física no CD (bipagem do Conferente)."""

from functools import wraps

from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .acesso import devolucoes_visiveis, pode_conferir_fisico
from .views import bipagem_por_tras
from .models import ConferenciaFisica, ItemConferencia, ItemXMLOrigem

ROTULOS = dict(ItemConferencia.RESULTADO_CHOICES)
from .services.conferencia import (
    QUANTIDADE_MAXIMA_POR_LEITURA,
    ErroConferencia,
    bipar,
    concluir,
    linhas_da_conferencia,
    remover_peca,
    resumo,
)


def somente_conferente(view):

    @wraps(view)
    def verificar(request, *args, **kwargs):

        if not pode_conferir_fisico(request.user):

            messages.error(
                request,
                "Somente o Conferente ou o administrador faz a conferência física."
            )

            return redirect("home")

        return view(request, *args, **kwargs)

    return verificar


def _devolucao(request, devolucao_id):
    return get_object_or_404(
        devolucoes_visiveis(request.user).select_related("loja"),
        id=devolucao_id
    )


@somente_conferente
def lista_conferencia(request):
    """Devoluções com XML importado, prontas para conferir, e as conferidas."""

    devolucoes = (
        devolucoes_visiveis(request.user)
        .filter(
            id__in=ItemXMLOrigem.objects.values("devolucao_id")
        )
        .select_related("loja", "conferencia")
        .order_by("-criado_em")[:200]
    )

    return render(
        request,
        "devolucoes/conferencia_lista.html",
        {"devolucoes": devolucoes}
    )


def _conferencia_da(devolucao):
    conferencia = (
        ConferenciaFisica.objects
        .select_related("conferente", "concluida_por")
        .filter(devolucao=devolucao)
        .first()
    )
    if conferencia:
        conferencia.devolucao = devolucao  # já carregada: sem nova consulta
    return conferencia


@somente_conferente
def conferencia(request, devolucao_id):

    devolucao = _devolucao(request, devolucao_id)

    return _tela_conferencia(request, devolucao, _conferencia_da(devolucao))


def _tela_conferencia(request, devolucao, conferencia):

    # Só importa antes de iniciar: a conferência só começa com XML.
    possui_xml = (
        conferencia is not None
        or ItemXMLOrigem.objects.filter(devolucao=devolucao).exists()
    )

    linhas = linhas_da_conferencia(conferencia) if conferencia else []

    for linha in linhas:
        linha["rotulo"] = ROTULOS.get(linha["resultado"], linha["resultado"])

    return render(
        request,
        "devolucoes/conferencia.html",
        {
            "devolucao": devolucao,
            "conferencia": conferencia,
            "possui_xml": possui_xml,
            "linhas": linhas,
            "resumo": resumo(linhas) if conferencia else None,
            "itens_lidos": (
                conferencia.itens.filter(quantidade_recebida__gt=0).order_by("sku", "ean")
                if conferencia else []
            ),
            "quantidade_maxima": QUANTIDADE_MAXIMA_POR_LEITURA,
        }
    )


@require_POST
@somente_conferente
def iniciar_conferencia(request, devolucao_id):

    devolucao = _devolucao(request, devolucao_id)

    if not ItemXMLOrigem.objects.filter(devolucao=devolucao).exists():

        messages.error(
            request,
            "Esta devolução ainda não tem XML. O Operador precisa importar a nota antes."
        )

    else:

        _, criada = ConferenciaFisica.objects.get_or_create(
            devolucao=devolucao,
            defaults={"conferente": request.user}
        )

        if criada:

            devolucao.status = "CONFERENCIA"
            devolucao.save(update_fields=["status"])

            messages.success(request, "Conferência iniciada. Bipe as peças.")

    return redirect("conferencia", devolucao_id=devolucao.id)


@require_POST
@somente_conferente
def bipar_peca(request, devolucao_id):

    devolucao = _devolucao(request, devolucao_id)
    conferencia = _conferencia_da(devolucao)

    if conferencia is None:
        raise Http404

    try:
        quantidade = int(request.POST.get("quantidade") or 1)
    except ValueError:
        quantidade = 0

    try:
        item = bipar(conferencia, request.POST.get("ean"), quantidade)
    except ErroConferencia as erro:
        messages.error(request, str(erro))
    else:
        if item.sku:
            messages.success(
                request,
                f"SKU {item.sku}: {item.quantidade_recebida} peça(s) lida(s)."
            )
        else:
            messages.warning(
                request,
                f"EAN {item.ean} não está no cadastro de produtos. "
                f"Registrado como não identificado."
            )

    if bipagem_por_tras(request):
        return _tela_conferencia(request, devolucao, conferencia)

    return redirect("conferencia", devolucao_id=devolucao.id)


@require_POST
@somente_conferente
def remover_peca_conferencia(request, devolucao_id, item_id):

    devolucao = _devolucao(request, devolucao_id)
    conferencia = get_object_or_404(ConferenciaFisica, devolucao=devolucao)

    try:
        remover_peca(conferencia, item_id)
    except ErroConferencia as erro:
        messages.error(request, str(erro))
    else:
        messages.success(request, "Uma peça removida.")

    return redirect("conferencia", devolucao_id=devolucao.id)


@require_POST
@somente_conferente
def concluir_conferencia(request, devolucao_id):

    devolucao = _devolucao(request, devolucao_id)
    conferencia = get_object_or_404(ConferenciaFisica, devolucao=devolucao)

    try:
        conferencia = concluir(conferencia, request.user)
    except ErroConferencia as erro:
        messages.error(request, str(erro))
    else:
        if conferencia.resultado == "OK":
            messages.success(request, "Conferência concluída sem divergência.")
        else:
            messages.warning(request, "Conferência concluída com divergências.")

    return redirect("conferencia", devolucao_id=devolucao.id)
