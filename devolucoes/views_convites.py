"""Convidar usuário (só administradores) e criar a senha pelo link do convite."""

from django.contrib import messages
from django.contrib.auth import login as auth_login
from django.contrib.auth.models import User
from django.contrib.auth.views import PasswordResetConfirmView
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .forms import ConvidarUsuarioForm
from .services.convites import (
    convite_token,
    criar_convidado,
    enviar_convite,
    validade_em_dias,
)
from .views import somente_administrador


def _pendentes():
    """Convidados que ainda não criaram a senha (senha inutilizável)."""
    return [
        u for u in (
            User.objects
            .filter(last_login__isnull=True)
            .select_related("perfil__loja")
            .order_by("-date_joined")
        )
        if not u.has_usable_password()
    ]


@somente_administrador
def convidar_usuario(request):

    form = ConvidarUsuarioForm(request.POST or None)

    if request.method == "POST" and form.is_valid():

        dados = form.cleaned_data
        novo = criar_convidado(
            dados["nome"], dados["email"], dados["usuario"],
            dados["papel"], dados["loja"],
        )

        if enviar_convite(novo, request.user):
            messages.success(
                request,
                f"Convite enviado para {novo.email}. "
                f"{novo.first_name or novo.username} cria a senha pelo link do e-mail."
            )
        else:
            messages.error(
                request,
                f"Usuário {novo.username} criado, mas o e-mail não saiu. "
                "Tente de novo em Reenviar convite."
            )

        return redirect("convidar_usuario")

    return render(request, "devolucoes/convidar_usuario.html", {
        "form": form,
        "pendentes": _pendentes(),
        "validade": validade_em_dias(),
    })


@require_POST
@somente_administrador
def reenviar_convite(request, usuario_id):

    usuario = get_object_or_404(User, id=usuario_id)

    if usuario.has_usable_password():
        messages.error(request, f"{usuario.username} já criou a senha.")
    elif enviar_convite(usuario, request.user):
        messages.success(request, f"Convite reenviado para {usuario.email}.")
    else:
        messages.error(request, "O e-mail não saiu. Tente de novo mais tarde.")

    return redirect("convidar_usuario")


class AceitarConviteView(PasswordResetConfirmView):
    """Tela aberta pelo link do e-mail. O Django tira o código do endereço
    (guarda na sessão) antes de mostrar a tela, e o link deixa de valer
    assim que a senha é criada."""

    token_generator = convite_token
    template_name = "registration/convite_senha.html"

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        contexto["convidado"] = self.user if self.validlink else None
        return contexto

    def form_valid(self, form):
        # A pessoa escolheu a própria senha: já entra, sem troca obrigatória.
        usuario = form.save()
        self.request.session.pop("_password_reset_token", None)
        auth_login(self.request, usuario, "django.contrib.auth.backends.ModelBackend")
        messages.success(self.request, "Senha criada. Bem-vindo ao Portal de Devoluções.")
        return redirect("home")
