from django.contrib.auth.views import LoginView
from django.shortcuts import redirect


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
        return contexto
