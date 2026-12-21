from pathlib import Path

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError

from devolucoes.services.regras import RegraInvalida, ler_docx, publicar


class Command(BaseCommand):

    help = "Publica uma versão das regras de negócio (.docx ou .txt)"

    def add_arguments(self, parser):

        parser.add_argument("arquivo", type=Path)
        parser.add_argument("--titulo", required=True)
        parser.add_argument("--usuario", required=True)
        parser.add_argument(
            "--testes",
            type=Path,
            help="Arquivo .txt com as alterações, separadas por linha em branco"
        )

    def handle(self, *args, **options):

        arquivo = options["arquivo"]

        try:

            usuario = User.objects.get(username=options["usuario"])

            if arquivo.suffix.lower() == ".docx":
                with arquivo.open("rb") as conteudo:
                    texto = ler_docx(conteudo)
            else:
                texto = arquivo.read_text(encoding="utf-8")

            testes = (
                options["testes"].read_text(encoding="utf-8")
                if options["testes"]
                else ""
            )

            versao = publicar(texto, options["titulo"], testes, usuario)

        except (RegraInvalida, OSError, User.DoesNotExist) as erro:

            raise CommandError(str(erro))

        self.stdout.write(
            self.style.SUCCESS(f"Versão {versao.numero} publicada.")
        )
