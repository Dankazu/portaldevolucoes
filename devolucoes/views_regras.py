from django.contrib import messages
from django.db import IntegrityError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .forms import ResultadoTesteForm, VersaoRegraForm
from .models import ResultadoTeste, TesteRegra, VersaoRegra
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

    testes = list(
        versao.testes.prefetch_related("resultados__usuario")
    )

    em_vigor = versao.numero == versoes[0].numero

    if em_vigor:

        # A versão em vigor junta o que ainda falta testar das versões
        # anteriores: testes sem resultado ou cujo último resultado foi
        # "não funcionou". Assim tudo é testado num lugar só.
        for teste in (
            TesteRegra.objects
            .filter(versao__numero__lt=versao.numero)
            .select_related("versao")
            .prefetch_related("resultados__usuario")
            .order_by("-versao__numero", "id")
        ):

            ultimo = next(iter(teste.resultados.all()), None)

            if ultimo is None or not ultimo.funcionou:
                teste.de_versao = teste.versao.numero
                testes.append(teste)

    for teste in testes:

        historico = list(teste.resultados.all())
        teste.atual = historico[0] if historico else None
        teste.anteriores = historico[1:]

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
            "testes": testes,
            "aprovados": sum(
                1 for t in testes if t.atual and t.atual.funcionou
            ),
            "com_problema": sum(
                1 for t in testes if t.atual and not t.atual.funcionou
            ),
            "pendentes": sum(1 for t in testes if not t.atual),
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
                dados["testes"],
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


@require_POST
@somente_administrador
def registrar_teste_regra(request, teste_id):

    teste = get_object_or_404(
        TesteRegra.objects.select_related("versao"),
        id=teste_id
    )

    form = ResultadoTesteForm(request.POST)

    if form.is_valid():

        ResultadoTeste.objects.create(
            teste=teste,
            funcionou=form.cleaned_data["resultado"] == "sim",
            observacao=form.cleaned_data["observacao"],
            usuario=request.user
        )

        messages.success(request, "Resultado registrado.")

    else:

        for erros in form.errors.values():
            for erro in erros:
                messages.error(request, erro)

    # Volta para a tela de onde o teste foi marcado (a versão em vigor
    # mostra também os testes pendentes das anteriores).
    try:
        voltar = int(request.POST.get("voltar", ""))
    except ValueError:
        voltar = teste.versao.numero

    if not VersaoRegra.objects.filter(numero=voltar).exists():
        voltar = teste.versao.numero

    return redirect(
        f"{reverse('regras_versao', args=[voltar])}#teste-{teste.id}"
    )
