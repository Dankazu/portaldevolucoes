# Sistema de Devoluções (TODOMODA)

Portal web desenvolvido em **Django** para gestão de solicitações de devolução, importação de produtos e lojas, leitura de XMLs de Nota Fiscal (NF-e), análise de divergências e fluxo de aprovações.

## Funcionalidades

- **Solicitações de devolução**: abertura de solicitações por loja e motivo (`LOGISTICA`, `ENXOVAL`, `LOTE`), inclusão/remoção de itens e upload de fotos.
- **Análise e aprovação**: fila de solicitações em análise com aprovação/reprovação e geração da devolução correspondente.
- **Importação de produtos**: carga em lote (SKU, EAN e Família) via planilha Excel.
- **Importação de lojas**: comando de gerenciamento (`importar_lojas`) a partir de planilha `Listado_Tiendas*.xlsx`.
- **Validação de XML (NF-e)**: leitura de XMLs de origem e devolução para conferência de SKU, EAN, CFOP e quantidades.
- **Análise de divergências**: comparação automática entre os itens da devolução e os itens dos XMLs importados.
- **Painel administrativo**: gestão completa pelo Django Admin.

## Tecnologias

- Python 3.12+
- Django 6.1
- SQLite (banco local de desenvolvimento)
- Pandas / NumPy (importação de planilhas Excel)
- Pillow (upload de imagens)

## Estrutura do Projeto

```text
sistema_devolucao/
├── manage.py
├── requirements.txt
├── .env.example
├── .gitignore
├── iniciar.bat
├── comandos.txt
├── sistema_devolucao/        # Configurações principais do Django
│   ├── settings.py
│   ├── urls.py
│   ├── asgi.py
│   └── wsgi.py
└── devolucoes/               # App principal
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

> Arquivos locais e sensíveis como `db.sqlite3`, `venv/`, planilhas `.xlsx` e fotos enviadas em `/solicitacoes/` são ignorados pelo `.gitignore`.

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

4. Configure as variáveis de ambiente (opcional em desenvolvimento):
   - Use `.env.example` como referência para definir `DJANGO_SECRET_KEY`, `DJANGO_DEBUG` e `DJANGO_ALLOWED_HOSTS` em produção.
   - Em desenvolvimento local, `settings.py` já possui valores padrão para `DEBUG=True`.

5. Aplique as migrations e crie um superusuário:
   ```powershell
   python manage.py migrate
   python manage.py createsuperuser
   ```

6. (Opcional) Importe as lojas a partir de uma planilha `Listado_Tiendas*.xlsx` na raiz do projeto:
   ```powershell
   python manage.py importar_lojas
   ```

7. Inicie o servidor:
   ```powershell
   python manage.py runserver
   ```

   No Windows, também é possível iniciar pelo arquivo `iniciar.bat` (ajuste o caminho caso o projeto esteja em outra pasta).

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
python manage.py shell
```
