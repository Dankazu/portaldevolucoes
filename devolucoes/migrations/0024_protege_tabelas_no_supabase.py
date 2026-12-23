from django.db import migrations


def proteger(apps, schema_editor):
    from devolucoes.seguranca_banco import proteger_tabelas
    proteger_tabelas(schema_editor.connection)


class Migration(migrations.Migration):
    """Liga o RLS em todas as tabelas e tira o acesso da API do Supabase
    (papéis anon e authenticated). Não muda dados nem colunas."""

    dependencies = [
        ("devolucoes", "0023_decisao_ajuste_fiscal"),
    ]

    operations = [
        migrations.RunPython(proteger, migrations.RunPython.noop),
    ]
