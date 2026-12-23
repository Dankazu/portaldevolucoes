from django.conf import settings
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
