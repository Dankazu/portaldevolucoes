from django.contrib.auth.views import LoginView
from django.shortcuts import redirect
from django.urls import reverse


class EntrarView(LoginView):
    """Login que, ao errar a senha, volta para a tela por redirecionamento.

    Assim, ao atualizar a página, o navegador não pergunta
    "Confirmar reenvio do formulário" e a senha não é reenviada.
    """

    redirect_authenticated_user = True

    def form_invalid(self, form):
        self.request.session['login_erro'] = True
        self.request.session['login_usuario'] = (
            form.data.get('username', '')[:150]
        )
        return redirect(self.request.get_full_path())

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        sessao = self.request.session
        contexto['login_erro'] = sessao.pop('login_erro', False)
        contexto['login_usuario'] = sessao.pop('login_usuario', '')
        contexto['login_aviso'] = sessao.pop('login_aviso', '')
        return contexto


def falha_csrf(request, reason=""):
    """Formulário vencido (aba antiga aberta, ou login feito em outra aba).

    Em vez da tela "Proibido (403)", volta para a mesma tela com um aviso.
    O redirecionamento evita o "Confirmar reenvio do formulário".
    """
    from django.contrib import messages
    from django.utils.http import url_has_allowed_host_and_scheme

    destino = request.get_full_path()

    if not url_has_allowed_host_and_scheme(
        destino, allowed_hosts={request.get_host()},
        require_https=request.is_secure()
    ):
        destino = "/"

    if request.user.is_authenticated and request.path == reverse("login"):
        destino = "/"

    aviso = "A página estava desatualizada. Tente de novo."

    if request.path == reverse("login"):
        request.session["login_aviso"] = aviso
    else:
        messages.warning(request, aviso)

    return redirect(destino)
