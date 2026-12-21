# Sistema de Devoluções (TODOMODA)

Portal web desenvolvido em **Django** para gestão de solicitações de devolução, importação de produtos e lojas, leitura de XMLs de Nota Fiscal (NF-e), análise de divergências e fluxo de aprovações.

## Arquitetura

- **Aplicação**: Django 6.1 (Python 3.12+)
- **Banco de dados (tabelas)**: **Supabase Postgres** (`lwafjbjbxgrljzrboerj`, região `sa-east-1`) com RLS ativado e acesso da Data API revogado para `anon`/`authenticated`
- **Imagens / mídia (fotos das solicitações)**: **Cloudflare R2** (via protocolo S3 / `django-storages[s3]`)
- **Desenvolvimento local**: fallback automático para `db.sqlite3` e pasta `media/` quando `DATABASE_URL` / variáveis `R2_*` não estão definidas

## Funcionalidades

- **Solicitações de devolução**: abertura de solicitações por loja e motivo (`LOGISTICA`, `ENXOVAL`, `LOTE`), inclusão/remoção de itens e upload de fotos.
- **Análise e aprovação**: fila de solicitações em análise com aprovação/reprovação e geração da devolução correspondente.
- **Importação de produtos**: carga em lote (SKU, EAN e Família) via planilha Excel.
- **Importação de lojas**: comando de gerenciamento (`importar_lojas`) a partir de planilha `Listado_Tiendas*.xlsx`.
- **Validação de XML (NF-e)**: leitura de XMLs de origem e devolução para conferência de SKU, EAN, CFOP e quantidades.
- **Análise de divergências**: comparação automática entre os itens da devolução e os itens dos XMLs importados.
- **Painel administrativo**: gestão completa pelo Django Admin.

## Estrutura do Projeto

```text
sistema_devolucao/
├── manage.py
├── requirements.txt
├── .env.example
├── .gitignore
├── iniciar.bat
├── comandos.txt
├── scripts/
│   └── migrar_para_supabase.py  # Migra SQLite -> Supabase Postgres e fotos -> Cloudflare R2
├── sistema_devolucao/           # Configurações principais do Django
│   ├── settings.py
│   ├── urls.py
│   ├── asgi.py
│   └── wsgi.py
└── devolucoes/                  # App principal
    ├── models.py
    ├── views.py
    ├── forms.py
    ├── urls.py
    ├── admin.py
    ├── management/commands/
    │   └── importar_lojas.py
    ├── services/
    │   ├── comparador.py
    │   └── importar_produtos.py
    ├── static/
    ├── templates/
    └── migrations/
```

> Arquivos locais e sensíveis como `.env`, `db.sqlite3`, `venv/`, planilhas `.xlsx` e fotos enviadas em `/solicitacoes/` são ignorados pelo `.gitignore`.

## Como Executar Localmente

1. Clone o repositório:
   ```bash
   git clone https://github.com/Dankazu/portaldevolucoes.git
   cd portaldevolucoes
   ```

2. Crie e ative o ambiente virtual:
   ```powershell
   python -m venv venv
   venv\Scripts\activate
   ```

3. Instale as dependências:
   ```powershell
   pip install -r requirements.txt
   ```
   > Observação: para ler arquivos `.xlsx` com `pandas.read_excel`, também pode ser necessário instalar o engine `openpyxl` (`pip install openpyxl`).

4. Configure o arquivo `.env` a partir do `.env.example`:
   - `DATABASE_URL`: encontrada no Supabase Dashboard → **Connect** (use *Session pooler* porta `5432` ou *Transaction pooler* porta `6543`; na porta `6543` o `settings.py` ativa automaticamente `DISABLE_SERVER_SIDE_CURSORS=True` e `CONN_MAX_AGE=0`).
   - `R2_ACCOUNT_ID` / `R2_ENDPOINT_URL`, `R2_BUCKET_NAME`, `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`: mesmas credenciais do Cloudflare R2 configuradas na Vercel.
   - `R2_PUBLIC_DOMAIN` (opcional): se preenchido, gera URLs públicas diretas; se vazio, gera URLs assinadas temporárias.

5. Para migrar os dados existentes do `db.sqlite3` e as fotos locais para a nuvem:
   ```powershell
   python scripts/migrar_para_supabase.py
   ```
   Opções úteis:
   ```powershell
   python scripts/migrar_para_supabase.py --apenas-banco   # somente tabelas -> Supabase
   python scripts/migrar_para_supabase.py --apenas-fotos   # somente fotos -> Cloudflare R2
   python scripts/migrar_para_supabase.py --reset          # limpa tabelas no Supabase antes de reimportar
   ```

6. Verifique migrations e inicie o servidor:
   ```powershell
   python manage.py migrate
   python manage.py runserver
   ```

## Principais Rotas

| Rota | Descrição |
| --- | --- |
| `/` | Página inicial do portal |
| `/solicitacoes/nova/` | Nova solicitação de devolução |
| `/solicitacoes/analise/` | Solicitações em análise |
| `/produtos/importar/` | Importação de produtos via Excel |
| `/devolucoes/xml/` | Importação e validação de XMLs |
| `/devolucoes/divergencias/` | Análise de divergências |
| `/admin/` | Painel administrativo do Django |

## Comandos Úteis

```powershell
python manage.py check
python manage.py makemigrations
python manage.py migrate
python manage.py importar_lojas
python manage.py shell
```
