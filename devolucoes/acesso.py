"""Visão de loja: quem não é administrador só vê a própria loja.

- Administrador (superusuário): vê e aprova tudo.
- Usuário de loja: vê e abre só as solicitações e devoluções da loja
  ligada ao seu perfil (Administração > Usuários > Loja).
- Usuário sem loja: não vê nenhuma solicitação nem devolução.
"""

from .models import Devolucao, Loja, SolicitacaoDevolucao


def eh_administrador(user):
    return bool(user and user.is_authenticated and user.is_superuser)


def loja_do_usuario(user):
    """A loja ligada ao usuário, ou None."""

    if not (user and user.is_authenticated):
        return None

    perfil = getattr(user, "perfil", None)  # sem perfil -> None

    return perfil.loja if perfil else None


def lojas_visiveis(user):
    if eh_administrador(user):
        return Loja.objects.all()

    loja = loja_do_usuario(user)

    if loja is None:
        return Loja.objects.none()

    return Loja.objects.filter(id=loja.id)


def _filtrar_por_loja(queryset, user):
    if eh_administrador(user):
        return queryset

    loja = loja_do_usuario(user)

    if loja is None:
        return queryset.none()

    return queryset.filter(loja=loja)


def solicitacoes_visiveis(user):
    return _filtrar_por_loja(SolicitacaoDevolucao.objects.all(), user)


def devolucoes_visiveis(user):
    return _filtrar_por_loja(Devolucao.objects.all(), user)
