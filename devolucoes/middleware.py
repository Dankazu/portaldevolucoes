from django.conf import settings
from django.contrib import messages
from django.shortcuts import redirect
from django.urls import reverse

from .services.troca_senha import CHAVE_SESSAO


class TrocaDeSenhaObrigatoriaMiddleware:
    """Com a senha provisória, só a tela de troca de senha (e sair) abre."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):

        if (
            request.user.is_authenticated
            and request.session.get(CHAVE_SESSAO)
            and not self._liberado(request.path)
        ):
            return redirect("trocar_senha")

        return self.get_response(request)

    @staticmethod
    def _liberado(caminho):
        livres = (
            reverse("trocar_senha"),
            reverse("logout"),
            reverse("privacidade"),
            settings.STATIC_URL or "/static/",
        )
        return any(caminho.startswith(livre) for livre in livres)


class AcaoAbertaPorEnderecoMiddleware:
    """Sessão ou formulário vencido pode levar de volta, por GET, a uma ação
    que só aceita POST (aprovar, enviar...). Em vez da tela em branco
    "405", volta ao início com um aviso."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):

        resposta = self.get_response(request)

        if (
            resposta.status_code == 405
            and request.method == "GET"
            and request.user.is_authenticated
        ):
            messages.warning(request, "A ação não foi feita. Abra a tela e tente de novo.")
            return redirect("home")

        return resposta
