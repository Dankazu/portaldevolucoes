"""Telas da conferência física no CD.

- Conferente (e administrador): bipa por caixa, uma peça por leitura, às
  cegas (não vê faturado, solicitado nem resultado).
- Operador (e administrador): vê físico × XML com as caixas de cada SKU e
  faz o ajuste forçado de quantidade (registrado com quem e quando).
"""

from functools import wraps

from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .acesso import (
    devolucoes_visiveis,
    pode_ajustar_conferencia,
    pode_conferir_fisico,
    pode_ver_conferencia,
    recebimento_cego,
)
from .models import ConferenciaFisica, ItemConferencia, ItemXMLOrigem
from .services.conferencia import (
    QUANTIDADE_MAXIMA_AJUSTE,
    ErroConferencia,
    abrir_volume,
    ajustar,
    bipar,
    caixas_com_totais,
    concluir,
    eh_etiqueta,
    encerrar_volume,
    itens_da_caixa,
    linhas_da_conferencia,
    normalizar_codigo,
    reabrir_volume,
    remover_peca,
    resumo,
    totais,
    volume_aberto,
)
from .views import bipagem_por_tras

ROTULOS = dict(ItemConferencia.RESULTADO_CHOICES)


def _exige(regra, mensagem):

    def decorador(view):

        @wraps(view)
        def verificar(request, *args, **kwargs):

            if not regra(request.user):
                messages.error(request, mensagem)
                return redirect("home")

            return view(request, *args, **kwargs)

        return verificar

    return decorador


somente_conferente = _exige(
    pode_conferir_fisico,
    "Somente o Conferente ou o administrador faz a conferência física."
)

somente_quem_ve_conferencia = _exige(
    pode_ver_conferencia,
    "Somente Conferente, Operador ou administrador abrem a conferência física."
)

somente_quem_ajusta = _exige(
    pode_ajustar_conferencia,
    "Somente o Operador ou o administrador faz ajuste forçado de quantidade."
)


def _devolucao(request, devolucao_id):
    # Devolução, loja e conferência (com quem iniciou e concluiu) numa consulta.
    return get_object_or_404(
        devolucoes_visiveis(request.user).select_related(
            "loja", "conferencia__conferente", "conferencia__concluida_por"
        ),
        id=devolucao_id
    )


def _conferencia_da(devolucao):
    try:
        conferencia = devolucao.conferencia
    except ConferenciaFisica.DoesNotExist:
        return None
    conferencia.devolucao = devolucao  # já carregada: sem nova consulta
    return conferencia


def _conferencia_ou_404(devolucao):
    conferencia = _conferencia_da(devolucao)
    if conferencia is None:
        raise Http404
    return conferencia


@somente_quem_ve_conferencia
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


@somente_quem_ve_conferencia
def conferencia(request, devolucao_id):

    devolucao = _devolucao(request, devolucao_id)

    return _tela_conferencia(request, devolucao, _conferencia_da(devolucao))


def _tela_conferencia(request, devolucao, conferencia, so_a_caixa=False):
    """so_a_caixa: resposta da bipada por trás. Só a caixa aberta e os
    totais (número fixo de consultas, com 100 caixas ou com milhares de
    peças); o resto da tela não muda numa leitura."""

    cego = recebimento_cego(request.user)
    em_andamento = conferencia is not None and conferencia.status == "EM_ANDAMENTO"

    contexto = {
        "devolucao": devolucao,
        "conferencia": conferencia,
        "cego": cego,
        "so_a_caixa": so_a_caixa,
        "pode_bipar": em_andamento and pode_conferir_fisico(request.user),
        "pode_ajustar": (
            conferencia is not None
            and not devolucao.encerrada
            and pode_ajustar_conferencia(request.user)
        ),
        "quantidade_maxima_ajuste": QUANTIDADE_MAXIMA_AJUSTE,
    }

    if conferencia is None:
        contexto["possui_xml"] = ItemXMLOrigem.objects.filter(devolucao=devolucao).exists()
        return render(request, "devolucoes/conferencia.html", contexto)

    caixa = volume_aberto(conferencia) if em_andamento else None
    itens_caixa = itens_da_caixa(caixa)

    contexto.update({
        "caixa_aberta": caixa,
        "itens_caixa": itens_caixa,
        "pecas_caixa": sum(item.quantidade_recebida for item in itens_caixa),
        "totais": totais(conferencia),
    })

    if not so_a_caixa:

        caixas = caixas_com_totais(conferencia)
        contexto["caixas"] = caixas

        detalhe = request.GET.get("caixa")
        if detalhe and detalhe.isdigit():
            escolhida = next((c for c in caixas if c.id == int(detalhe)), None)
            if escolhida and escolhida != caixa:
                contexto["caixa_detalhe"] = escolhida
                contexto["itens_detalhe"] = itens_da_caixa(escolhida)

        if not cego:
            linhas = linhas_da_conferencia(conferencia)
            for linha in linhas:
                linha["rotulo"] = ROTULOS.get(linha["resultado"], linha["resultado"])
            contexto["linhas"] = linhas
            contexto["resumo"] = resumo(linhas)

        if contexto["pode_ajustar"]:
            contexto["ajustes"] = list(
                conferencia.ajustes.select_related("volume", "ajustado_por")[:100]
            )

    return render(request, "devolucoes/conferencia.html", contexto)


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

            messages.success(
                request,
                "Conferência iniciada. Bipe a etiqueta da primeira caixa (ex.: CCG0000001)."
            )

    return redirect("conferencia", devolucao_id=devolucao.id)


@require_POST
@somente_conferente
def bipar_peca(request, devolucao_id):
    """Tudo o que o leitor manda, no mesmo campo: etiqueta de caixa (com
    letras) abre a caixa; EAN (só números) soma uma peça na caixa aberta;
    o botão Encerrar caixa fecha a caixa. Quantidade digitada é ignorada:
    cada leitura é uma peça (ajuste só pelo Operador)."""

    devolucao = _devolucao(request, devolucao_id)
    conferencia = _conferencia_ou_404(devolucao)

    codigo = normalizar_codigo(request.POST.get("codigo") or request.POST.get("ean"))
    so_a_caixa = False

    try:

        if request.POST.get("acao") == "encerrar":

            etiqueta, encerrada = encerrar_volume(conferencia, request.user)

            if encerrada:
                messages.success(
                    request,
                    f"Caixa {etiqueta} encerrada. Bipe a etiqueta da próxima caixa."
                )
            else:
                messages.warning(
                    request,
                    f"Caixa {etiqueta} estava vazia e foi descartada."
                )

        elif eh_etiqueta(codigo):

            caixa = abrir_volume(conferencia, codigo, request.user)
            messages.success(request, f"Caixa {caixa.etiqueta} aberta. Bipe as peças.")

        else:

            _, sku = bipar(conferencia, codigo)
            so_a_caixa = True

            if sku:
                messages.success(request, f"SKU {sku}: +1 peça.")
            else:
                messages.warning(
                    request,
                    f"EAN {codigo} não está no cadastro de produtos. "
                    f"Registrado como não identificado."
                )

    except ErroConferencia as erro:
        messages.error(request, str(erro))
        so_a_caixa = True

    if bipagem_por_tras(request):
        return _tela_conferencia(request, devolucao, conferencia, so_a_caixa=so_a_caixa)

    return redirect("conferencia", devolucao_id=devolucao.id)


@require_POST
@somente_conferente
def remover_peca_conferencia(request, devolucao_id, item_id):

    devolucao = _devolucao(request, devolucao_id)
    conferencia = _conferencia_ou_404(devolucao)

    try:
        remover_peca(conferencia, item_id)
    except ErroConferencia as erro:
        messages.error(request, str(erro))
    else:
        messages.success(request, "Uma peça retirada da caixa.")

    return redirect("conferencia", devolucao_id=devolucao.id)


@require_POST
@somente_conferente
def reabrir_caixa(request, devolucao_id, volume_id):

    devolucao = _devolucao(request, devolucao_id)
    conferencia = _conferencia_ou_404(devolucao)

    try:
        caixa = reabrir_volume(conferencia, volume_id)
    except ErroConferencia as erro:
        messages.error(request, str(erro))
    else:
        messages.success(request, f"Caixa {caixa.etiqueta} reaberta. Bipe as peças.")

    return redirect("conferencia", devolucao_id=devolucao.id)


@require_POST
@somente_conferente
def concluir_conferencia(request, devolucao_id):

    devolucao = _devolucao(request, devolucao_id)
    conferencia = _conferencia_ou_404(devolucao)

    try:
        conferencia = concluir(conferencia, request.user)
    except ErroConferencia as erro:
        messages.error(request, str(erro))
    else:
        if recebimento_cego(request.user):
            # Às cegas também no fim: o resultado fica com o Operador.
            messages.success(
                request,
                "Conferência concluída. O Operador analisa o resultado."
            )
        elif conferencia.resultado == "OK":
            messages.success(request, "Conferência concluída sem divergência.")
        else:
            messages.warning(request, "Conferência concluída com divergências.")

    return redirect("conferencia", devolucao_id=devolucao.id)


@require_POST
@somente_quem_ajusta
def ajustar_conferencia(request, devolucao_id):

    devolucao = _devolucao(request, devolucao_id)
    conferencia = _conferencia_ou_404(devolucao)

    try:
        quantidade = int(request.POST.get("quantidade", ""))
        volume_id = int(request.POST.get("caixa", ""))
    except ValueError:
        messages.error(request, "Escolha a caixa e informe a quantidade final.")
    else:
        try:
            ajuste = ajustar(
                conferencia,
                volume_id,
                request.POST.get("ean"),
                quantidade,
                request.user,
                request.POST.get("motivo", ""),
            )
        except ErroConferencia as erro:
            messages.error(request, str(erro))
        else:
            messages.success(
                request,
                f"Ajuste registrado: caixa {ajuste.volume.etiqueta}, "
                f"{ajuste.sku or 'EAN ' + ajuste.ean}: "
                f"{ajuste.quantidade_anterior} → {ajuste.quantidade_nova}."
            )

    return redirect("conferencia", devolucao_id=devolucao.id)
