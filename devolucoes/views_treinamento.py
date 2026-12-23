"""Aba Treinamento: passo a passo de cada tela, só as do perfil do usuário."""

from django.shortcuts import render

from .treinamento import CAMINHO, capitulos_do_usuario


def treinamento(request):

    capitulos = capitulos_do_usuario(request.user)
    escolhido = request.GET.get("tela", "")
    ativo = next((c for c in capitulos if c["id"] == escolhido), capitulos[0] if capitulos else None)
    posicao = capitulos.index(ativo) if ativo else 0

    return render(request, "devolucoes/treinamento.html", {
        "capitulos": capitulos,
        "ativo": ativo,
        "anterior": capitulos[posicao - 1] if ativo and posicao > 0 else None,
        "proximo": capitulos[posicao + 1] if ativo and posicao + 1 < len(capitulos) else None,
        "caminho": CAMINHO,
        "posicao": posicao + 1,
    })
