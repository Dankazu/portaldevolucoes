"""Acerta o status das devoluções com conferência já concluída antes da
etapa do financeiro existir (nota BSG, complementar ou pronta).

Uso, uma vez depois do migrate:  python manage.py atualizar_etapa_financeiro
Com --simular, só mostra o que mudaria."""

from django.core.management.base import BaseCommand

from devolucoes.models import Devolucao
from devolucoes.services.financeiro import (
    ETAPA_POS_CONFERENCIA,
    atualizar_status,
    status_esperado,
)


class Command(BaseCommand):

    help = "Recalcula o status depois da conferência concluída (etapa do financeiro)."

    def add_arguments(self, parser):
        parser.add_argument("--simular", action="store_true", help="Só mostra, não grava.")

    def handle(self, *args, simular=False, **options):

        devolucoes = Devolucao.objects.filter(
            status__in=ETAPA_POS_CONFERENCIA, conferencia__status="CONCLUIDA"
        ).order_by("id")

        mudaram = 0

        for devolucao in devolucoes:
            novo = status_esperado(devolucao)
            if novo and novo != devolucao.status:
                mudaram += 1
                self.stdout.write(f"{devolucao.codigo_processo}: {devolucao.status} -> {novo}")
                if not simular:
                    atualizar_status(devolucao)

        self.stdout.write(
            f"{mudaram} devoluç{'ão' if mudaram == 1 else 'ões'} "
            f"{'mudariam' if simular else 'atualizada(s)'}."
        )
