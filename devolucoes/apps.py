from django.apps import AppConfig
from django.db.models.signals import post_migrate


class DevolucoesConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'devolucoes'
    verbose_name = 'Devoluções'

    def ready(self):
        # Toda tabela nova fica protegida da API do Supabase (ver seguranca_banco.py).
        from .seguranca_banco import depois_do_migrate
        post_migrate.connect(depois_do_migrate, sender=self, dispatch_uid="devolucoes_proteger_tabelas")
