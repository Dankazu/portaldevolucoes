"""A loja envia o XML da devolução dela pelo portal (antes ia por e-mail).

Validar, ver divergências e trocar nota continuam com o Operador e o
administrador; a conferência continua com o CD.
"""

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render

from .acesso import devolucoes_visiveis, xml_que_a_loja_pode_enviar
from .forms import EnviarXMLLojaForm
from .models import ImportacaoXML
from .services.importar_xml import XMLInvalido, importar_xmls


def enviar_xml_loja(request, devolucao_id):

    devolucao = get_object_or_404(devolucoes_visiveis(request.user), id=devolucao_id)
    modo = xml_que_a_loja_pode_enviar(request.user, devolucao)

    if modo is None:
        messages.error(
            request,
            "Esta devolução não está esperando XML da loja. "
            "Se precisar trocar a nota, fale com o escritório."
        )
        return redirect("visualizar_devolucao", devolucao_id=devolucao.id)

    form = EnviarXMLLojaForm(request.POST or None, request.FILES or None)

    if request.method == "POST" and form.is_valid():

        observacao = form.cleaned_data["observacao"].strip()
        justificativa = ""

        if modo == ImportacaoXML.COMPLEMENTAR:
            justificativa = "Nota complementar enviada pela loja."
            if observacao:
                justificativa += f" {observacao}"
        else:
            justificativa = observacao

        try:
            importar_xmls(
                devolucao,
                request.FILES.getlist("arquivos_xml"),
                request.user,
                modo=modo if modo == ImportacaoXML.COMPLEMENTAR else None,
                justificativa=justificativa,
            )
        except XMLInvalido as erro:
            messages.error(request, str(erro))
        else:
            messages.success(
                request,
                "XML recebido. O escritório vai validar a nota com os produtos da devolução."
                if modo == "INICIAL" else
                "Nota complementar recebida. O escritório segue com a devolução."
            )
            return redirect("visualizar_devolucao", devolucao_id=devolucao.id)

    return render(request, "devolucoes/enviar_xml_loja.html", {
        "devolucao": devolucao,
        "form": form,
        "complementar": modo == ImportacaoXML.COMPLEMENTAR,
    })
