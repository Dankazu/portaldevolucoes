"""Depois da conferência: nota da BSG, envio ao financeiro e encontro de
contas (regras em services/financeiro.py)."""

from datetime import date

from django.contrib import messages
from django.core.paginator import Paginator
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import content_disposition_header
from django.views.decorators.http import require_POST

from .acesso import (
    devolucoes_visiveis,
    pode_enviar_financeiro,
    pode_fazer_encontro_de_contas,
    pode_ver_financeiro,
)
from .models import NotaBSG
from .services.financeiro import (
    ErroFinanceiro,
    aceitar_nota_com_diferenca,
    anexar_nota_bsg,
    concluir_encontro_de_contas,
    decidir_ajuste,
    enviar_ao_financeiro,
)
from .views_conferencia import _exige


somente_quem_envia = _exige(
    pode_enviar_financeiro,
    "Somente o Operador ou o administrador cuidam da nota da BSG e do envio ao financeiro."
)

somente_quem_ve_financeiro = _exige(
    pode_ver_financeiro,
    "Somente o financeiro (administrador) ou o Operador abrem a fila do financeiro."
)

somente_contas_a_receber = _exige(
    pode_fazer_encontro_de_contas,
    "Somente o contas a receber (administrador) marca o encontro de contas."
)


def _devolucao(request, devolucao_id):
    return get_object_or_404(devolucoes_visiveis(request.user), id=devolucao_id)


@require_POST
@somente_quem_envia
def anexar_nota_bsg_view(request, devolucao_id):

    devolucao = _devolucao(request, devolucao_id)
    arquivo = request.FILES.get("arquivo_xml")

    if arquivo is None:
        messages.error(request, "Escolha o XML da nota fiscal da BSG.")
    else:
        try:
            nota = anexar_nota_bsg(devolucao, arquivo, request.user)
        except ErroFinanceiro as erro:
            messages.error(request, str(erro))
        else:
            devolucao.refresh_from_db()
            messages.success(
                request,
                f"Nota da BSG {nota.numero_nf} anexada ({nota.pecas} peça{'s' if nota.pecas != 1 else ''}). "
                f"Status: {devolucao.get_status_display()}."
            )
            if devolucao.status == "AG_NOTA_BSG":
                messages.warning(
                    request,
                    "A nota da BSG não bate com o que faltou na conferência. Confira as "
                    "diferenças no quadro Financeiro: se estiver certo, aceite mesmo assim, "
                    "com justificativa."
                )

    return redirect("visualizar_devolucao", devolucao_id=devolucao.id)


@somente_quem_envia
def baixar_nota_bsg(request, nota_id):

    nota = get_object_or_404(
        NotaBSG.objects.filter(devolucao__in=devolucoes_visiveis(request.user)),
        id=nota_id,
    )

    nome = (nota.arquivo or f"NF-BSG-{nota.numero_nf or nota.id}.xml")
    resposta = HttpResponse(nota.conteudo, content_type="application/xml; charset=utf-8")
    resposta["Content-Disposition"] = content_disposition_header(True, " ".join(nome.split()))
    return resposta


@require_POST
@somente_quem_envia
def aceitar_nota_com_diferenca_view(request, devolucao_id):
    """A nota não bateu: o Operador aceita mesmo assim, com justificativa."""

    devolucao = _devolucao(request, devolucao_id)

    try:
        aceitar_nota_com_diferenca(devolucao, request.user, request.POST.get("justificativa", ""))
    except ErroFinanceiro as erro:
        messages.error(request, str(erro))
    else:
        devolucao.refresh_from_db()
        messages.success(
            request,
            f"Nota aceita com diferença. Status: {devolucao.get_status_display()}."
        )

    return redirect("visualizar_devolucao", devolucao_id=devolucao.id)


@require_POST
@somente_quem_envia
def decidir_ajuste_view(request, devolucao_id):
    """Divergência na conferência: seguir com os ajustes fiscais ou ir
    direto ao financeiro sem as notas."""

    devolucao = _devolucao(request, devolucao_id)
    escolha = request.POST.get("seguir")

    if escolha not in ("sim", "nao"):
        messages.error(request, "Escolha se segue ou não com os ajustes fiscais.")
        return redirect("visualizar_devolucao", devolucao_id=devolucao.id)

    try:
        decidir_ajuste(
            devolucao,
            request.user,
            seguir=(escolha == "sim"),
            observacao=request.POST.get("observacao", ""),
        )
    except ErroFinanceiro as erro:
        messages.error(request, str(erro))
    else:
        devolucao.refresh_from_db()
        if escolha == "sim":
            texto = "Decisão registrada: seguir com os ajustes fiscais."
        else:
            texto = "Decisão registrada: sem ajustes fiscais, a devolução vai direto ao financeiro."
        messages.success(request, f"{texto} Status: {devolucao.get_status_display()}.")

    return redirect("visualizar_devolucao", devolucao_id=devolucao.id)


@require_POST
@somente_quem_envia
def enviar_ao_financeiro_view(request, devolucao_id):

    devolucao = _devolucao(request, devolucao_id)

    try:
        enviar_ao_financeiro(devolucao, request.user)
    except ErroFinanceiro as erro:
        messages.error(request, str(erro))
    else:
        messages.success(request, f"Devolução {devolucao.codigo_processo} enviada ao financeiro.")

    return redirect("visualizar_devolucao", devolucao_id=devolucao.id)


@require_POST
@somente_contas_a_receber
def encontro_de_contas(request, devolucao_id):

    devolucao = _devolucao(request, devolucao_id)

    def voltar():
        if request.POST.get("voltar") == "devolucao":
            return redirect("visualizar_devolucao", devolucao_id=devolucao.id)
        return redirect("fila_financeiro")

    texto_data = (request.POST.get("data_encontro") or "").strip()

    try:
        data = date.fromisoformat(texto_data) if texto_data else None
    except ValueError:
        messages.error(request, "Data inválida.")
        return voltar()

    try:
        concluir_encontro_de_contas(
            devolucao,
            request.user,
            valor=request.POST.get("valor", ""),
            data=data,
            observacao=request.POST.get("observacao", ""),
        )
    except ErroFinanceiro as erro:
        messages.error(request, str(erro))
    else:
        messages.success(
            request,
            f"Encontro de contas da devolução {devolucao.codigo_processo} feito. Devolução concluída."
        )

    return voltar()


@somente_quem_ve_financeiro
def fila_financeiro(request):
    """No financeiro (aguardando o encontro de contas), prontas para enviar
    e as já concluídas."""

    abas = {
        "aguardando": ("No financeiro", ["NO_FINANCEIRO"]),
        "prontas": ("Prontas para enviar", ["PRONTA_FINANCEIRO"]),
        "concluidas": ("Concluídas", ["CONCLUIDA"]),
    }

    aba = request.GET.get("aba")
    if aba not in abas:
        aba = "aguardando"

    devolucoes = (
        devolucoes_visiveis(request.user)
        .filter(status__in=abas[aba][1])
        .select_related("loja", "financeiro__enviada_por", "financeiro__concluida_por")
        .order_by("-financeiro__enviada_em", "-criado_em")
    )

    contagem = {
        chave: devolucoes_visiveis(request.user).filter(status__in=status).count()
        for chave, (_, status) in abas.items()
    }

    pagina = Paginator(devolucoes, 50).get_page(request.GET.get("pagina"))

    return render(request, "devolucoes/financeiro.html", {
        "pagina": pagina,
        "aba": aba,
        "abas": [(chave, rotulo, contagem[chave]) for chave, (rotulo, _) in abas.items()],
    })
