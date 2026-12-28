"""Perfis de acesso do portal.

- Administrador (superusuário): vê e faz tudo.
- Operador: vê todas as lojas; aprova e reprova solicitações; importa e
  valida o XML e as divergências.
- Conferente: vê todas as lojas; confere a mercadoria física no CD
  (bipagem por caixa, às cegas: não vê quantidades esperadas); não aprova
  nem mexe no XML.
- Loja: vê e abre só as solicitações e devoluções da loja ligada ao
  seu perfil (sem XML). Sem loja ligada, não vê nada.
"""

from functools import wraps

from django.contrib import messages
from django.shortcuts import redirect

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


def pode_abrir_solicitacao(user):
    """Abrir e preencher solicitação (itens, fotos, enviar): a loja e o
    administrador. Operador e Conferente não abrem solicitação."""

    return papel_do_usuario(user) in (ADMINISTRADOR, PerfilUsuario.LOJA)


def pode_tratar_xml(user):
    """Importar e validar XML e analisar divergências."""

    return papel_do_usuario(user) in (ADMINISTRADOR, PerfilUsuario.OPERADOR)


def pode_conferir_fisico(user):
    """Conferência física no CD (bipagem): Conferente e administrador."""

    return papel_do_usuario(user) in (ADMINISTRADOR, PerfilUsuario.CONFERENTE)


def pode_ajustar_conferencia(user):
    """Ajuste forçado de quantidade na conferência: Operador e administrador."""

    return papel_do_usuario(user) in (ADMINISTRADOR, PerfilUsuario.OPERADOR)


def pode_ver_conferencia(user):
    """Abrir as telas da conferência física (o Operador para analisar e ajustar)."""

    return papel_do_usuario(user) in (
        ADMINISTRADOR, PerfilUsuario.OPERADOR, PerfilUsuario.CONFERENTE
    )


def pode_enviar_financeiro(user):
    """Nota da BSG e "Enviar ao financeiro": Operador e administrador."""

    return papel_do_usuario(user) in (ADMINISTRADOR, PerfilUsuario.OPERADOR)


def pode_ver_financeiro(user):
    """Fila do financeiro: administrador (contas a receber) e Operador."""

    return papel_do_usuario(user) in (ADMINISTRADOR, PerfilUsuario.OPERADOR)


def pode_fazer_encontro_de_contas(user):
    """Marcar o encontro de contas como feito: administrador (contas a receber)."""

    return eh_administrador(user)


def recebimento_cego(user):
    """Conferente confere às cegas: não vê faturado, solicitado nem resultado."""

    return papel_do_usuario(user) == PerfilUsuario.CONFERENTE


def exige(regra, mensagem):
    """Decorador de tela: quem não passa na regra volta ao início com o motivo."""

    def decorador(view):

        @wraps(view)
        def verificar(request, *args, **kwargs):

            if not regra(request.user):
                messages.error(request, mensagem)
                return redirect("home")

            return view(request, *args, **kwargs)

        return verificar

    return decorador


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
        "pode_abrir_solicitacao": pode_abrir_solicitacao(user),
        "pode_tratar_xml": pode_tratar_xml(user),
        "pode_conferir_fisico": pode_conferir_fisico(user),
        "pode_ajustar_conferencia": pode_ajustar_conferencia(user),
        "pode_ver_conferencia": pode_ver_conferencia(user),
        "pode_enviar_financeiro": pode_enviar_financeiro(user),
        "pode_ver_financeiro": pode_ver_financeiro(user),
        "pode_fazer_encontro_de_contas": pode_fazer_encontro_de_contas(user),
        "recebimento_cego": recebimento_cego(user),
        "ve_todas_as_lojas": ve_todas_as_lojas(user),
    }


def xml_que_a_loja_pode_enviar(user, devolucao):
    """O que o usuário de loja pode enviar de XML nesta devolução (da loja dele).

    - "INICIAL": a devolução ainda não tem nota (a primeira nota da devolução);
    - "COMPLEMENTAR": a devolução espera a nota complementar da loja;
    - None: nada (trocar nota, validar e divergências ficam com o escritório).
    """

    from .models import ItemXMLOrigem

    if papel_do_usuario(user) != PerfilUsuario.LOJA:
        return None

    loja = loja_do_usuario(user)

    if loja is None or devolucao.loja_id != loja.id:
        return None

    if devolucao.status == "AG_NOTA_COMPLEMENTAR":
        return "COMPLEMENTAR"

    if devolucao.status in ("RECUSADA", "NO_FINANCEIRO", "CONCLUIDA"):
        return None

    if ItemXMLOrigem.objects.filter(devolucao=devolucao).exists():
        return None

    return "INICIAL"
