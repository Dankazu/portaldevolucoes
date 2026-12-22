"""Carga do cadastro de lojas a partir da planilha Listado_Tiendas.

A planilha vem com a primeira coluna vazia e o cabeçalho com
"Nª Tienda", "Tienda", "Estado" etc. Tudo é lido em memória
(a Vercel não grava em disco).

Regras:
- a loja é identificada pelo número: se já existe, atualiza; se não, cria;
- "Estado" diferente de "Activa" deixa a loja inativa;
- linhas sem número ou sem nome, e números repetidos na planilha,
  são ignorados (e contados no resumo).
"""

import unicodedata

from django.db import transaction
from openpyxl import load_workbook

from devolucoes.models import Loja


ABA_PADRAO = "Listado_Tiendas"

# Quantas linhas do topo procurar pelo cabeçalho.
LINHAS_BUSCA_CABECALHO = 30


class PlanilhaInvalida(Exception):
    """A planilha não tem o formato esperado."""


def _normalizar(texto):
    """Minúsculas, sem acento e sem símbolos: "Nª Tienda" -> "ntienda"."""

    texto = unicodedata.normalize("NFKD", str(texto or ""))
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return "".join(c for c in texto.lower() if c.isalnum())


def _coluna_numero(chave):
    return chave.startswith("n") and chave.endswith("tienda") and chave != "tienda" \
        or chave in {"numerotienda", "numtienda", "notienda", "nrotienda"}


def _texto(valor):
    if valor is None:
        return ""
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    return str(valor).strip()


def _numero(valor):
    """101, 101.0 e " 101 " viram "101"; zeros à esquerda ficam como vieram."""

    texto = _texto(valor)
    if texto.endswith(".0") and texto[:-2].isdigit():
        texto = texto[:-2]
    return texto


def _achar_cabecalho(planilha):
    for indice, linha in enumerate(
        planilha.iter_rows(max_row=LINHAS_BUSCA_CABECALHO, values_only=True)
    ):
        chaves = [_normalizar(celula) for celula in linha]
        col_numero = next(
            (i for i, chave in enumerate(chaves) if _coluna_numero(chave)), None
        )
        col_nome = next(
            (i for i, chave in enumerate(chaves) if chave == "tienda"), None
        )
        if col_numero is not None and col_nome is not None:
            col_estado = next(
                (i for i, chave in enumerate(chaves) if chave == "estado"), None
            )
            return indice, col_numero, col_nome, col_estado
    raise PlanilhaInvalida(
        'Não encontrei as colunas "Nª Tienda" e "Tienda" na planilha.'
    )


def ler_planilha(arquivo):
    """Devolve as linhas da planilha como dicionários
    {numero, nome, ativo, linha} e a lista de linhas ignoradas."""

    try:
        livro = load_workbook(arquivo, read_only=True, data_only=True)
    except Exception as erro:
        raise PlanilhaInvalida(
            "Não consegui abrir o arquivo. Envie a planilha em .xlsx."
        ) from erro

    try:
        if ABA_PADRAO in livro.sheetnames:
            planilha = livro[ABA_PADRAO]
        else:
            planilha = livro[livro.sheetnames[0]]

        inicio, col_numero, col_nome, col_estado = _achar_cabecalho(planilha)

        lojas = []
        ignoradas = []
        vistos = set()

        for numero_linha, linha in enumerate(
            planilha.iter_rows(min_row=inicio + 2, values_only=True),
            start=inicio + 2,
        ):
            linha = list(linha)

            def celula(i):
                return linha[i] if i is not None and i < len(linha) else None

            numero = _numero(celula(col_numero))
            nome = _texto(celula(col_nome))
            estado = _texto(celula(col_estado))

            if not numero and not nome:
                continue  # linha em branco: nem conta

            if not numero or not nome:
                ignoradas.append((numero_linha, "sem número ou sem nome"))
                continue

            if len(numero) > Loja._meta.get_field("numero_loja").max_length:
                ignoradas.append((numero_linha, f"número {numero} grande demais"))
                continue

            if numero in vistos:
                ignoradas.append((numero_linha, f"número {numero} repetido"))
                continue

            vistos.add(numero)

            nome_max = Loja._meta.get_field("nome_loja").max_length
            ativo = (
                _normalizar(estado) == "activa" if col_estado is not None else True
            )

            lojas.append({
                "numero": numero,
                "nome": nome[:nome_max],
                "ativo": ativo,
                "linha": numero_linha,
            })

        return lojas, ignoradas
    finally:
        livro.close()


def importar_lojas(arquivo):
    """Cria as lojas novas e atualiza as existentes pelo número.
    Devolve o resumo da carga."""

    lojas, ignoradas = ler_planilha(arquivo)

    existentes = {
        loja.numero_loja: loja
        for loja in Loja.objects.filter(
            numero_loja__in=[loja["numero"] for loja in lojas]
        )
    }

    novas = []
    atualizar = []
    sem_mudanca = 0

    for dados in lojas:
        loja = existentes.get(dados["numero"])

        if loja is None:
            novas.append(Loja(
                numero_loja=dados["numero"],
                nome_loja=dados["nome"],
                ativo=dados["ativo"],
            ))
            continue

        if loja.nome_loja != dados["nome"] or loja.ativo != dados["ativo"]:
            loja.nome_loja = dados["nome"]
            loja.ativo = dados["ativo"]
            atualizar.append(loja)
        else:
            sem_mudanca += 1

    with transaction.atomic():
        Loja.objects.bulk_create(novas, batch_size=500)
        Loja.objects.bulk_update(
            atualizar, ["nome_loja", "ativo"], batch_size=500
        )

    return {
        "novas": len(novas),
        "atualizadas": len(atualizar),
        "sem_mudanca": sem_mudanca,
        "ignoradas": len(ignoradas),
        "detalhes_ignoradas": ignoradas,
        "inativas": sum(1 for loja in lojas if not loja["ativo"]),
        "total": len(lojas),
    }
