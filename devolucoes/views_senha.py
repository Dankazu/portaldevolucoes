"""Troca da própria senha (todos os perfis, inclusive Loja)."""

from django import forms
from django.contrib import messages
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.shortcuts import redirect, render
from django.views.decorators.debug import sensitive_post_parameters

from .services.troca_senha import CHAVE_SESSAO, liberar


class TrocarSenhaForm(PasswordChangeForm):

    def clean(self):
        dados = super().clean()
        nova = dados.get("new_password1")
        if nova and self.user.check_password(nova):
            raise forms.ValidationError("A nova senha precisa ser diferente da atual.")
        return dados


@sensitive_post_parameters()
def trocar_senha(request):

    obrigatoria = bool(request.session.get(CHAVE_SESSAO))
    form = TrocarSenhaForm(request.user, request.POST or None)

    if request.method == "POST" and form.is_valid():

        usuario = form.save()
        update_session_auth_hash(request, usuario)
        liberar(usuario)
        request.session.pop(CHAVE_SESSAO, None)
        messages.success(request, "Senha trocada.")

        return redirect("home")

    return render(request, "devolucoes/trocar_senha.html", {
        "form": form,
        "obrigatoria": obrigatoria,
    })
