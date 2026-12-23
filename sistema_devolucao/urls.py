from django.contrib import admin
from django.contrib.auth.views import LogoutView
from django.urls import path, include

from devolucoes.login import EntrarView, login_da_administracao

urlpatterns = [
    # O login do admin usa a mesma tela de login do portal (e quem já entrou
    # sem ser da equipe volta ao início, sem loop).
    path(
        'admin/login/',
        login_da_administracao
    ),

    path('admin/', admin.site.urls),

    path(
        'entrar/',
        EntrarView.as_view(),
        name='login'
    ),

    path(
        'sair/',
        LogoutView.as_view(),
        name='logout'
    ),

    path(
        '',
        include('devolucoes.urls')
    ),
]
