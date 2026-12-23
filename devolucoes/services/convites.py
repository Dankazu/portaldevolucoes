"""Convite de usuário: o administrador cadastra nome, e-mail, perfil e loja,
e a própria pessoa cria a senha por um link enviado por e-mail.

O link é de uso único e tem prazo (PASSWORD_RESET_TIMEOUT, 3 dias):
o código do link depende da senha atual do usuário, então deixa de valer
assim que a senha é criada. Ninguém cria nem repassa senha.
"""

import logging

from django.conf import settings
from django.contrib.auth.models import User
from django.contrib.auth.tokens import PasswordResetTokenGenerator
from django.core.mail import send_mail
from django.db import transaction
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from devolucoes.models import PerfilUsuario


logger = logging.getLogger(__name__)


class ConviteTokenGenerator(PasswordResetTokenGenerator):
    """Mesmo mecanismo da troca de senha do Django, com outro sal:
    um link de convite não serve para outra coisa."""

    key_salt = "devolucoes.services.convites.ConviteTokenGenerator"


convite_token = ConviteTokenGenerator()


def validade_em_dias():
    return max(1, settings.PASSWORD_RESET_TIMEOUT // 86400)


def convite_pendente(usuario):
    """Ainda não criou a senha."""
    return not usuario.has_usable_password()


def link_do_convite(usuario):
    endereco = getattr(settings, "PORTAL_URL", "").rstrip("/")
    caminho = reverse("aceitar_convite", kwargs={
        "uidb64": urlsafe_base64_encode(force_bytes(usuario.pk)),
        "token": convite_token.make_token(usuario),
    })
    return f"{endereco}{caminho}"


def criar_convidado(nome, email, usuario, papel, loja):
    """Cria o usuário sem senha (não consegue entrar até criar a sua)."""

    partes = nome.split(None, 1)

    with transaction.atomic():
        novo = User(
            username=usuario,
            email=email,
            first_name=partes[0][:150] if partes else "",
            last_name=partes[1][:150] if len(partes) > 1 else "",
            is_active=True,
        )
        novo.set_unusable_password()
        novo.save()
        PerfilUsuario.objects.create(
            usuario=novo,
            papel=papel,
            loja=loja if papel == PerfilUsuario.LOJA else None,
        )

    return novo


def enviar_convite(usuario, convidado_por):
    """Manda o e-mail com o link. Devolve True se o servidor aceitou."""

    if not getattr(settings, "AVISOS_EMAIL_SENHA", ""):
        logger.info("Convite não enviado: EMAIL_HOST_PASSWORD não configurada.")
        return False

    quem = convidado_por.get_full_name() or convidado_por.get_username()
    dias = validade_em_dias()

    linhas = [
        f"Olá, {usuario.first_name or usuario.get_username()}.",
        "",
        f"{quem} criou o seu acesso ao Portal de Devoluções TODOMODA.",
        "",
        f"Seu usuário: {usuario.get_username()}",
        "",
        "Para criar a sua senha, abra o link abaixo:",
        link_do_convite(usuario),
        "",
        f"O link vale por {dias} dia{'s' if dias != 1 else ''} e só pode ser usado uma vez.",
        "Se você não esperava este e-mail, ignore esta mensagem.",
    ]

    try:
        send_mail(
            "Seu acesso ao Portal de Devoluções",
            "\n".join(linhas),
            settings.DEFAULT_FROM_EMAIL,
            [usuario.email],
        )
    except Exception:
        logger.exception("Falha ao enviar o convite do usuário %s", usuario.pk)
        return False

    return True
