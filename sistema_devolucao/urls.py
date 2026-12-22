from django.contrib import admin
from django.contrib.auth.views import LogoutView
from django.urls import path, include
from django.views.generic import RedirectView

from devolucoes.login import EntrarView

urlpatterns = [
    # O login do admin usa a mesma tela de login do portal.
    path(
        'admin/login/',
        RedirectView.as_view(pattern_name='login', query_string=True)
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