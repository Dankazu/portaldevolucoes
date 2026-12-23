from django.contrib import messages
from django.db import IntegrityError
from django.shortcuts import get_object_or_404, redirect, render

from .forms import VersaoRegraForm
from .models import VersaoRegra
from .services.regras import RegraInvalida, comparar, ler_docx, publicar
from .views import somente_administrador


@somente_administrador
def regras(request, numero=None):

    versoes = list(
        VersaoRegra.objects.defer("texto").select_related("criado_por")
    )

    if numero is None and not versoes:

        return render(request, "devolucoes/regras.html")

    versao = get_object_or_404(
        VersaoRegra.objects.select_related("criado_por"),
        numero=versoes[0].numero if numero is None else numero
    )

    anterior = VersaoRegra.objects.filter(
        numero__lt=versao.numero
    ).first()

    em_vigor = versao.numero == versoes[0].numero

    completo = anterior is None or "completo" in request.GET

    secoes = comparar(
        anterior.texto if anterior else None,
        versao.texto
    )

    return render(
        request,
        "devolucoes/regras.html",
        {
            "versoes": versoes,
            "versao": versao,
            "em_vigor": em_vigor,
            "anterior": anterior,
            "completo": completo,
            "secoes": [
                secao for secao in secoes
                if completo or secao["mudancas"]
            ],
        }
    )


@somente_administrador
def nova_versao_regras(request):

    atual = VersaoRegra.objects.first()
    base = atual.numero if atual else 0

    form = VersaoRegraForm(
        request.POST or None,
        request.FILES or None,
        initial={
            "texto": atual.texto if atual else "",
            "base": base,
        }
    )

    if request.method == "POST" and form.is_valid():

        dados = form.cleaned_data

        try:

            if dados["base"] != base:
                raise RegraInvalida(
                    "Outra versão foi publicada enquanto você editava. "
                    "Copie seu texto e abra a página de novo."
                )

            versao = publicar(
                (
                    ler_docx(dados["arquivo"])
                    if dados["arquivo"]
                    else dados["texto"]
                ),
                dados["titulo"],
                request.user
            )

        except RegraInvalida as erro:

            messages.error(request, str(erro))

        except IntegrityError:

            messages.error(
                request,
                "Outra versão foi publicada ao mesmo tempo. Tente de novo."
            )

        else:

            messages.success(
                request,
                f"Versão {versao.numero} publicada."
            )

            return redirect("regras_versao", numero=versao.numero)

    return render(
        request,
        "devolucoes/nova_versao_regras.html",
        {
            "form": form
        }
    )

