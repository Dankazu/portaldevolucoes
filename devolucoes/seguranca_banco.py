"""Proteção das tabelas no Supabase.

O Supabase expõe o schema public pela API dele (Data API) para os papéis
anon e authenticated. O portal não usa essa API: conecta direto no
Postgres como dono das tabelas, e o dono não é barrado pelo RLS.

Por isso, a cada migrate:
- todas as tabelas do schema public ficam com RLS ligado (sem políticas,
  ninguém lê nem grava pela API);
- os papéis anon e authenticated perdem o acesso às tabelas e sequências,
  inclusive às que forem criadas depois (privilégios padrão).

Em bancos sem esses papéis (Postgres local, testes) só liga o RLS. Fora
do Postgres (SQLite) não faz nada.
"""

PROTEGER_SQL = """
DO $$
DECLARE
    t record;
    papel text;
BEGIN
    FOR t IN
        SELECT c.relname
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE n.nspname = 'public'
          AND c.relkind IN ('r', 'p')
          AND NOT c.relrowsecurity
          AND pg_get_userbyid(c.relowner) = current_user
    LOOP
        EXECUTE format('ALTER TABLE public.%I ENABLE ROW LEVEL SECURITY', t.relname);
    END LOOP;

    FOREACH papel IN ARRAY ARRAY['anon', 'authenticated'] LOOP
        IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = papel) THEN
            EXECUTE format('REVOKE ALL ON ALL TABLES IN SCHEMA public FROM %I', papel);
            EXECUTE format('REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM %I', papel);
            EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON TABLES FROM %I', papel);
            EXECUTE format('ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE ALL ON SEQUENCES FROM %I', papel);
        END IF;
    END LOOP;
END
$$;
"""


def proteger_tabelas(connection):
    if connection.vendor != "postgresql":
        return
    with connection.cursor() as cursor:
        cursor.execute(PROTEGER_SQL)


def depois_do_migrate(sender, using="default", **kwargs):
    from django.db import connections
    proteger_tabelas(connections[using])
