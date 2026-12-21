"""
Migra todos os dados do db.sqlite3 local (incluindo os 117k+ produtos) para o
Postgres do Supabase e envia as fotos existentes em solicitacoes/ para o
Cloudflare R2 (via protocolo S3).

Uso:
    python scripts/migrar_para_supabase.py
    python scripts/migrar_para_supabase.py --reset         # limpa tabelas no Supabase antes de importar
    python scripts/migrar_para_supabase.py --apenas-banco  # migra somente as tabelas para o Supabase
    python scripts/migrar_para_supabase.py --apenas-fotos  # envia somente as fotos para o Cloudflare R2
"""

from __future__ import annotations

import argparse
import mimetypes
import os
import sqlite3
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

try:
    from dotenv import load_dotenv
except ImportError:
    load_dotenv = None

if load_dotenv is not None:
    load_dotenv(BASE_DIR / '.env')


# Ordem respeitando chaves estrangeiras
TABELAS_CONFIG = [
    (
        'django_migrations',
        ['id', 'app', 'name', 'applied'],
        set(),
        {'applied'},
        'id',
    ),
    (
        'django_content_type',
        ['id', 'app_label', 'model'],
        set(),
        set(),
        'id',
    ),
    (
        'auth_permission',
        ['id', 'name', 'content_type_id', 'codename'],
        set(),
        set(),
        'id',
    ),
    (
        'auth_group',
        ['id', 'name'],
        set(),
        set(),
        'id',
    ),
    (
        'auth_group_permissions',
        ['id', 'group_id', 'permission_id'],
        set(),
        set(),
        'id',
    ),
    (
        'auth_user',
        [
            'id',
            'password',
            'last_login',
            'is_superuser',
            'username',
            'first_name',
            'last_name',
            'email',
            'is_staff',
            'is_active',
            'date_joined',
        ],
        {'is_superuser', 'is_staff', 'is_active'},
        {'last_login', 'date_joined'},
        'id',
    ),
    (
        'auth_user_groups',
        ['id', 'user_id', 'group_id'],
        set(),
        set(),
        'id',
    ),
    (
        'auth_user_user_permissions',
        ['id', 'user_id', 'permission_id'],
        set(),
        set(),
        'id',
    ),
    (
        'django_admin_log',
        [
            'id',
            'action_time',
            'object_id',
            'object_repr',
            'action_flag',
            'change_message',
            'content_type_id',
            'user_id',
        ],
        set(),
        {'action_time'},
        'id',
    ),
    (
        'django_session',
        ['session_key', 'session_data', 'expire_date'],
        set(),
        {'expire_date'},
        None,
    ),
    (
        'devolucoes_loja',
        ['id', 'numero_loja', 'nome_loja', 'ativo'],
        {'ativo'},
        set(),
        'id',
    ),
    (
        'devolucoes_produto',
        ['id', 'sku', 'ean', 'familia', 'ativo', 'data_cadastro', 'data_atualizacao'],
        {'ativo'},
        {'data_cadastro', 'data_atualizacao'},
        'id',
    ),
    (
        'devolucoes_solicitacaodevolucao',
        ['id', 'codigo', 'motivo', 'status', 'observacao', 'criado_em', 'criado_por_id', 'loja_id'],
        set(),
        {'criado_em'},
        'id',
    ),
    (
        'devolucoes_devolucao',
        [
            'id',
            'codigo_processo',
            'tipo',
            'nota_fiscal_origem',
            'data_solicitacao',
            'data_prevista_cd',
            'status',
            'motivo',
            'criado_em',
            'criado_por_id',
            'loja_id',
            'solicitacao_origem_id',
        ],
        set(),
        {'criado_em'},
        'id',
    ),
    (
        'devolucoes_itemdevolucao',
        [
            'id',
            'nota_fiscal_origem',
            'sku',
            'ean',
            'cfop',
            'quantidade_solicitada',
            'quantidade_xml_origem',
            'quantidade_xml_devolucao',
            'aprovado',
            'divergencia',
            'status_validacao',
            'valor_unitario',
            'devolucao_id',
            'produto_id',
        ],
        {'aprovado', 'divergencia'},
        set(),
        'id',
    ),
    (
        'devolucoes_itemxmlorigem',
        [
            'id',
            'numero_nf',
            'sku',
            'ean',
            'cfop',
            'quantidade',
            'arquivo_xml',
            'data_importacao',
            'devolucao_id',
        ],
        set(),
        {'data_importacao'},
        'id',
    ),
    (
        'devolucoes_divergencia',
        [
            'id',
            'sku',
            'quantidade_planilha',
            'quantidade_xml',
            'ean',
            'cfop',
            'status',
            'criado_em',
            'devolucao_id',
        ],
        set(),
        {'criado_em'},
        'id',
    ),
    (
        'devolucoes_demandaaprovacao',
        ['id', 'motivo', 'status', 'observacao_admin', 'data_criacao', 'devolucao_id'],
        set(),
        {'data_criacao'},
        'id',
    ),
    (
        'devolucoes_itemsolicitacao',
        ['id', 'quantidade', 'produto_id', 'solicitacao_id'],
        set(),
        set(),
        'id',
    ),
    (
        'devolucoes_fotoitemsolicitacao',
        ['id', 'foto', 'criado_em', 'item_solicitacao_id'],
        set(),
        {'criado_em'},
        'id',
    ),
]


def normalizar_valor(valor, col: str, bool_cols: set[str], ts_cols: set[str]):
    if valor is None:
        return None
    if col in bool_cols:
        return bool(valor)
    if col in ts_cols:
        s = str(valor).strip()
        if s and '+' not in s and not s.endswith('Z'):
            return f'{s}+00:00'
        return s
    return valor


def migrar_banco(sqlite_path: Path, database_url: str, reset: bool) -> None:
    import psycopg

    if not sqlite_path.exists():
        raise FileNotFoundError(f'SQLite não encontrado: {sqlite_path}')

    sq_con = sqlite3.connect(str(sqlite_path))
    sq_cur = sq_con.cursor()

    # Garante SSL no Supabase
    conn_kwargs = {}
    if 'sslmode=' not in database_url:
        conn_kwargs['sslmode'] = 'require'
    if ':6543' in database_url:
        conn_kwargs['prepare_threshold'] = None

    print('Conectando ao Postgres do Supabase...')
    with psycopg.connect(database_url, **conn_kwargs) as pg_con:
        with pg_con.cursor() as pg_cur:
            if reset:
                nomes = ', '.join(f'public.{cfg[0]}' for cfg in reversed(TABELAS_CONFIG))
                print('Limpando tabelas (--reset)...')
                pg_cur.execute(f'TRUNCATE TABLE {nomes} RESTART IDENTITY CASCADE')
            else:
                nao_vazias = []
                for tabela, *_ in TABELAS_CONFIG:
                    pg_cur.execute(f'SELECT COUNT(*) FROM public.{tabela}')
                    cnt = pg_cur.fetchone()[0]
                    if cnt > 0:
                        nao_vazias.append((tabela, cnt))
                if nao_vazias:
                    detalhe = ', '.join(f'{t} ({c})' for t, c in nao_vazias)
                    raise RuntimeError(
                        f'Tabelas já possuem dados no Supabase: {detalhe}. '
                        'Use --reset para limpar antes de reimportar.'
                    )

            print('Migrando dados (usando COPY binário/texto)...')
            for tabela, cols, bool_cols, ts_cols, pk_col in TABELAS_CONFIG:
                col_list = ', '.join(cols)
                sq_cur.execute(f'SELECT {col_list} FROM {tabela}')
                rows = sq_cur.fetchall()

                if rows:
                    copy_sql = f'COPY public.{tabela} ({col_list}) FROM STDIN'
                    with pg_cur.copy(copy_sql) as copy:
                        for row in rows:
                            copy.write_row([
                                normalizar_valor(v, c, bool_cols, ts_cols)
                                for v, c in zip(row, cols)
                            ])

                if pk_col:
                    pg_cur.execute(
                        f"""
                        SELECT setval(
                            pg_get_serial_sequence('public.{tabela}', '{pk_col}'),
                            COALESCE((SELECT MAX({pk_col}) FROM public.{tabela}), 1),
                            (SELECT COUNT(*) > 0 FROM public.{tabela})
                        )
                        """
                    )

                pg_cur.execute(f'SELECT COUNT(*) FROM public.{tabela}')
                pg_cnt = pg_cur.fetchone()[0]
                status = 'OK' if pg_cnt == len(rows) else 'DIVERGENTE'
                print(f'  [{status}] {tabela:<34} SQLite={len(rows):>7}  Supabase={pg_cnt:>7}')
                if pg_cnt != len(rows):
                    raise RuntimeError(f'Contagem divergente em {tabela}!')

        pg_con.commit()

    sq_con.close()
    print('Migração do banco de dados concluída com sucesso!')


def migrar_fotos(sqlite_path: Path) -> None:
    access_key = os.environ.get('R2_ACCESS_KEY_ID', '').strip()
    secret_key = os.environ.get('R2_SECRET_ACCESS_KEY', '').strip()
    bucket = os.environ.get('R2_BUCKET_NAME', '').strip()
    account_id = os.environ.get('R2_ACCOUNT_ID', '').strip()
    endpoint_url = (
        os.environ.get('R2_ENDPOINT_URL', '').strip()
        or (f'https://{account_id}.r2.cloudflarestorage.com' if account_id else '')
    )

    if not (access_key and secret_key and bucket and endpoint_url):
        print(
            '\n[AVISO] Credenciais do Cloudflare R2 não configuradas no .env.\n'
            '        Preencha R2_ACCESS_KEY_ID, R2_SECRET_ACCESS_KEY, R2_BUCKET_NAME e\n'
            '        R2_ENDPOINT_URL (ou R2_ACCOUNT_ID) e rode:\n'
            '        python scripts/migrar_para_supabase.py --apenas-fotos'
        )
        return

    import boto3
    from botocore.config import Config

    s3 = boto3.client(
        's3',
        endpoint_url=endpoint_url,
        aws_access_key_id=access_key,
        aws_secret_access_key=secret_key,
        region_name='auto',
        config=Config(signature_version='s3v4'),
    )

    sq_con = sqlite3.connect(str(sqlite_path))
    sq_cur = sq_con.cursor()
    fotos = [r[0] for r in sq_cur.execute('SELECT foto FROM devolucoes_fotoitemsolicitacao ORDER BY id').fetchall()]
    sq_con.close()

    print(f'\nEnviando {len(fotos)} fotos para o bucket "{bucket}" no Cloudflare R2...')
    enviadas = 0
    for rel_path in fotos:
        local_file = BASE_DIR / rel_path
        if not local_file.exists():
            print(f'  [FALTANDO] {rel_path}')
            continue
        content_type, _ = mimetypes.guess_type(local_file.name)
        extra_args = {'ContentType': content_type or 'application/octet-stream'}
        key = rel_path.replace('\\', '/')
        s3.upload_file(str(local_file), bucket, key, ExtraArgs=extra_args)
        print(f'  [OK] {key} ({extra_args["ContentType"]})')
        enviadas += 1

    print(f'Upload de fotos finalizado: {enviadas}/{len(fotos)} enviadas.')


def main() -> int:
    parser = argparse.ArgumentParser(description='Migrar tabelas para o Supabase Postgres e fotos para o Cloudflare R2.')
    parser.add_argument('--reset', action='store_true', help='Limpa as tabelas no Supabase antes de importar.')
    parser.add_argument('--apenas-banco', action='store_true', help='Executa somente a migração das tabelas para o Supabase.')
    parser.add_argument('--apenas-fotos', action='store_true', help='Executa somente o upload das fotos para o Cloudflare R2.')
    args = parser.parse_args()

    sqlite_path = BASE_DIR / 'db.sqlite3'

    if not args.apenas_fotos:
        database_url = os.environ.get('DATABASE_URL', '').strip()
        if not database_url:
            print(
                '[ERRO] Variável DATABASE_URL não encontrada no .env.\n'
                '       Copie .env.example para .env e preencha a URL do Postgres do Supabase.',
                file=sys.stderr,
            )
            return 1
        migrar_banco(sqlite_path, database_url, reset=args.reset)

    if not args.apenas_banco:
        migrar_fotos(sqlite_path)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
