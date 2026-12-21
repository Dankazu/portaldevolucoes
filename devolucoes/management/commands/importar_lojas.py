from django.core.management.base import BaseCommand
from devolucoes.models import Loja

import pandas as pd
import glob
import os


class Command(BaseCommand):

    help = "Importa lojas automaticamente"

    def handle(self, *args, **options):

        arquivos = glob.glob("Listado_Tiendas*.xlsx")

        if not arquivos:
            self.stdout.write(
                self.style.ERROR(
                    "Nenhum arquivo iniciando com 'Listado_Tiendas' foi encontrado."
                )
            )
            return

        arquivo = max(arquivos, key=os.path.getmtime)

        self.stdout.write(
            self.style.SUCCESS(
                f"Utilizando arquivo: {arquivo}"
            )
        )

        df = pd.read_excel(arquivo)

        contador = 0

        for _, row in df.iterrows():

            numero = str(row["Nª Tienda"]).strip()
            nome = str(row["Tienda"]).strip()

            Loja.objects.update_or_create(
                numero_loja=numero,
                defaults={
                    "nome_loja": nome
                }
            )

            contador += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"{contador} lojas processadas."
            )
        )