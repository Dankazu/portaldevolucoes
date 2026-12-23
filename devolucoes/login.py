from django.contrib.auth.decorators import login_not_required
from django.contrib.auth.views import LoginView
from django.shortcuts import redirect
from django.urls import reverse


class EntrarView(LoginView):
    """Login que, ao errar a senha, volta para a tela por redirecionamento.

    Assim, ao atualizar a página, o navegador não pergunta
    "Confirmar reenvio do formulário" e a senha não é reenviada.
    """

    redirect_authenticated_user = True

    def _bloquear(self, usuario, minutos):
        self.request.session['login_bloqueado'] = minutos
        self.request.session['login_usuario'] = usuario
        return redirect(self.request.get_full_path())

    def post(self, request, *args, **kwargs):
        # Bloqueado por erros em série: nem confere a senha.
        from .services.limite_login import ip_do_pedido, minutos_bloqueado

        usuario = request.POST.get('username', '')[:150]
        minutos = minutos_bloqueado(usuario, ip_do_pedido(request))
        if minutos:
            return self._bloquear(usuario, minutos)
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        from .services.limite_login import limpar_usuario
        from .services.troca_senha import CHAVE_SESSAO, exigir_troca, precisa_trocar

        usuario = form.get_user()
        limpar_usuario(usuario.get_username())

        # Primeiro login: a senha veio de outra pessoa, então tem de trocar.
        if usuario.last_login is None:
            exigir_troca(usuario)

        resposta = super().form_valid(form)

        if precisa_trocar(usuario):
            self.request.session[CHAVE_SESSAO] = True
            return redirect('trocar_senha')

        return resposta

    def form_invalid(self, form):
        from .services.limite_login import ip_do_pedido, minutos_bloqueado, registrar_falha

        usuario = form.data.get('username', '')[:150]
        ip = ip_do_pedido(self.request)
        registrar_falha(usuario, ip)
        minutos = minutos_bloqueado(usuario, ip)
        if minutos:
            return self._bloquear(usuario, minutos)
        self.request.session['login_erro'] = True
        self.request.session['login_usuario'] = usuario
        return redirect(self.request.get_full_path())

    def get_context_data(self, **kwargs):
        contexto = super().get_context_data(**kwargs)
        sessao = self.request.session
        contexto['login_erro'] = sessao.pop('login_erro', False)
        contexto['login_usuario'] = sessao.pop('login_usuario', '')
        contexto['login_aviso'] = sessao.pop('login_aviso', '')
        contexto['login_bloqueado'] = sessao.pop('login_bloqueado', 0)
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


@login_not_required
def login_da_administracao(request):
    """/admin/login/: o admin manda para cá quem não pode entrar nele.

    Quem não entrou vai para a tela de login do portal. Quem já entrou e não
    é da equipe (Loja, Operador, Conferente) voltava ao /admin/ e o admin o
    mandava de novo para cá, em loop: agora vai para o início, com um aviso.
    """
    from django.contrib import messages

    if request.user.is_authenticated:
        messages.info(request, "A Administração é só para o administrador do portal.")
        return redirect('home')

    destino = reverse('login')
    if request.META.get('QUERY_STRING'):
        destino += '?' + request.META['QUERY_STRING']
    return redirect(destino)
