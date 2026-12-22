"""Perfis de acesso do portal.

- Administrador (superusuário): vê e faz tudo.
- Operador: vê todas as lojas; trata, aprova e reprova solicitações.
- Conferente: vê todas as lojas; confere mercadoria, XML e divergências;
  não aprova nem reprova.
- Loja: vê e abre só as solicitações e devoluções da loja ligada ao
  seu perfil. Sem loja ligada, não vê nada.

O alcance de Operador e Conferente (todas as lojas) é uma suposição,
até a confirmação do Dan.
"""

from .models import Devolucao, Loja, PerfilUsuario, SolicitacaoDevolucao


ADMINISTRADOR = "ADMINISTRADOR"


def eh_administrador(user):
    return bool(user and user.is_authenticated and user.is_superuser)


def _perfil(user):
    if not (user and user.is_authenticated):
        return None
    return getattr(user, "perfil", None)  # sem perfil -> None


def papel_do_usuario(user):
    """ADMINISTRADOR, OPERADOR, CONFERENTE ou LOJA (padrão)."""

    if eh_administrador(user):
        return ADMINISTRADOR

    perfil = _perfil(user)

    return perfil.papel if perfil else PerfilUsuario.LOJA


def loja_do_usuario(user):
    """A loja ligada ao usuário de loja, ou None."""

    perfil = _perfil(user)

    return perfil.loja if perfil else None


def ve_todas_as_lojas(user):
    return papel_do_usuario(user) in (
        ADMINISTRADOR, PerfilUsuario.OPERADOR, PerfilUsuario.CONFERENTE
    )


def pode_decidir(user):
    """Aprovar e reprovar solicitações."""

    return papel_do_usuario(user) in (ADMINISTRADOR, PerfilUsuario.OPERADOR)


def sem_loja(user):
    """Usuário de loja que ainda não foi ligado a uma loja."""

    return not ve_todas_as_lojas(user) and loja_do_usuario(user) is None


def lojas_visiveis(user):
    if ve_todas_as_lojas(user):
        return Loja.objects.all()

    loja = loja_do_usuario(user)

    if loja is None:
        return Loja.objects.none()

    return Loja.objects.filter(id=loja.id)


def _filtrar_por_loja(queryset, user):
    if ve_todas_as_lojas(user):
        return queryset

    loja = loja_do_usuario(user)

    if loja is None:
        return queryset.none()

    return queryset.filter(loja=loja)


def solicitacoes_visiveis(user):
    return _filtrar_por_loja(SolicitacaoDevolucao.objects.all(), user)


def devolucoes_visiveis(user):
    return _filtrar_por_loja(Devolucao.objects.all(), user)


def contexto_acesso(request):
    """Context processor: o que o usuário pode ver e fazer, para os templates."""

    user = getattr(request, "user", None)

    return {
        "papel_usuario": papel_do_usuario(user),
        "pode_decidir": pode_decidir(user),
        "ve_todas_as_lojas": ve_todas_as_lojas(user),
    }
