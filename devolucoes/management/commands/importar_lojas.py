import glob
import os

from django.core.management.base import BaseCommand

from devolucoes.services.importar_lojas import PlanilhaInvalida, importar_lojas


class Command(BaseCommand):

    help = (
        "Importa lojas da planilha Listado_Tiendas*.xlsx da pasta do projeto "
        "(a mesma carga do botão \"Carregar planilha\" em Administração > Lojas)."
    )

    def handle(self, *args, **options):

        arquivos = glob.glob("Listado_Tiendas*.xlsx")

        if not arquivos:
            self.stdout.write(self.style.ERROR(
                "Nenhum arquivo iniciando com 'Listado_Tiendas' foi encontrado."
            ))
            return

        arquivo = max(arquivos, key=os.path.getmtime)

        self.stdout.write(self.style.SUCCESS(f"Utilizando arquivo: {arquivo}"))

        try:
            with open(arquivo, "rb") as conteudo:
                resumo = importar_lojas(conteudo)
        except PlanilhaInvalida as erro:
            self.stdout.write(self.style.ERROR(str(erro)))
            return

        self.stdout.write(self.style.SUCCESS(
            f"Novas: {resumo['novas']} | Atualizadas: {resumo['atualizadas']} | "
            f"Ignoradas: {resumo['ignoradas']}"
        ))
