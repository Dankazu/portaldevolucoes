"""Aviso de privacidade (LGPD): aberto a todos, inclusive sem login."""

from django.conf import settings
from django.contrib.auth.decorators import login_not_required
from django.shortcuts import render


@login_not_required
def aviso_de_privacidade(request):
    return render(request, "devolucoes/privacidade.html", {
        "controlador": settings.PRIVACIDADE_CONTROLADOR,
        "controlador_cnpj": settings.PRIVACIDADE_CONTROLADOR_CNPJ,
        "controlador_cidade": settings.PRIVACIDADE_CONTROLADOR_CIDADE,
        "encarregado_email": settings.PRIVACIDADE_ENCARREGADO_EMAIL,
        "atualizado_em": settings.PRIVACIDADE_ATUALIZADO_EM,
    })
