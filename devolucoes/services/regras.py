"""
Texto das regras de negócio, em um formato simples de uma linha por parágrafo:

    ## Seção        ### Subseção        **Destaque**
    - item          | célula | célula |
"""

import re
import zipfile
import xml.etree.ElementTree as ET
from difflib import SequenceMatcher

from django.db import transaction

from devolucoes.models import TesteRegra, VersaoRegra


W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
TAMANHO_MAXIMO = 20 * 1024 * 1024


class RegraInvalida(Exception):
    """A mensagem pode ser mostrada ao usuário."""


# ---------------------------------------
# LEITURA DO WORD
# ---------------------------------------

def _texto(elemento):

    partes = []

    for no in elemento.iter():

        if no.tag == W + "t":
            partes.append(no.text or "")
        elif no.tag == W + "br":
            partes.append("\n")
        elif no.tag == W + "tab":
            partes.append(" ")

    return "".join(partes).replace("\xa0", " ").strip()


def _negrito(paragrafo):

    trechos = [
        trecho for trecho in paragrafo.iter(W + "r") if _texto(trecho)
    ]

    return bool(trechos) and all(
        trecho.find(f"{W}rPr/{W}b") is not None for trecho in trechos
    )


def _linhas_paragrafo(paragrafo):

    texto = _texto(paragrafo)

    if not texto:
        return []

    if _negrito(paragrafo):

        titulo = " ".join(texto.split())

        if re.match(r"\d+\. ", titulo):
            return [f"## {titulo}"]

        if re.match(r"(\d+\.\d+|Etapa \d+)", titulo):
            return [f"### {titulo}"]

        return [f"**{titulo}**"]

    prefixo = (
        "- " if paragrafo.find(f"{W}pPr/{W}numPr") is not None else ""
    )

    return [
        prefixo + linha.strip()
        for linha in texto.split("\n")
        if linha.strip()
    ]


def ler_docx(arquivo):

    try:

        with zipfile.ZipFile(arquivo) as pacote:

            dados = pacote.getinfo("word/document.xml")

            if dados.file_size > TAMANHO_MAXIMO:
                raise RegraInvalida("O documento é grande demais.")

            corpo = ET.fromstring(pacote.read(dados)).find(W + "body")

    except (zipfile.BadZipFile, KeyError, ET.ParseError):

        raise RegraInvalida("Envie um arquivo Word (.docx) válido.")

    linhas = []

    for elemento in corpo if corpo is not None else []:

        if elemento.tag == W + "p":

            linhas += _linhas_paragrafo(elemento)

        elif elemento.tag == W + "tbl":

            for linha in elemento.iter(W + "tr"):

                celulas = [
                    " ".join(_texto(celula).split()).replace("|", "/")
                    for celula in linha.findall(W + "tc")
                ]

                linhas.append("| " + " | ".join(celulas) + " |")

    return "\n".join(linhas)


def normalizar(texto):

    return "\n".join(
        linha.strip() for linha in texto.splitlines() if linha.strip()
    )


# ---------------------------------------
# PUBLICAÇÃO
# ---------------------------------------

def separar_testes(texto):
    """Cada alteração é um bloco; uma linha em branco separa os blocos."""

    blocos = re.split(r"\n\s*\n", "\n".join(texto.splitlines()))

    return [normalizar(bloco) for bloco in blocos if bloco.strip()]


@transaction.atomic
def publicar(texto, titulo, usuario, testes=""):

    texto = normalizar(texto)
    anterior = VersaoRegra.objects.first()

    if not texto:
        raise RegraInvalida("O texto das regras está vazio.")

    if anterior and anterior.texto == texto:
        raise RegraInvalida("O texto é igual ao da versão atual.")

    versao = VersaoRegra.objects.create(
        numero=anterior.numero + 1 if anterior else 1,
        titulo=titulo,
        texto=texto,
        criado_por=usuario
    )

    TesteRegra.objects.bulk_create([
        TesteRegra(versao=versao, descricao=bloco)
        for bloco in separar_testes(testes)
    ])

    return versao


# ---------------------------------------
# COMPARAÇÃO
# ---------------------------------------

def _separar(linha):
    """Devolve (estilo, conteúdo), sem os marcadores."""

    if linha.startswith("### "):
        return "subsecao", linha[4:]

    if linha.startswith("## "):
        return "secao", linha[3:]

    if linha.startswith("- "):
        return "item", linha[2:]

    if linha.startswith("|"):
        return "tabela", linha.strip("|").strip()

    if len(linha) > 4 and linha.startswith("**") and linha.endswith("**"):
        return "destaque", linha[2:-2]

    return "texto", linha


def _palavras(antes, depois):
    """Trechos (estado, texto) da troca de um texto por outro."""

    a = re.findall(r"\s+|\S+", antes)
    b = re.findall(r"\s+|\S+", depois)
    trechos = []

    for acao, a1, a2, b1, b2 in SequenceMatcher(
        None, a, b, autojunk=False
    ).get_opcodes():

        if acao == "equal":
            trechos.append(("igual", "".join(b[b1:b2])))
            continue

        if a2 > a1:
            trechos.append(("removido", "".join(a[a1:a2])))

        if b2 > b1:
            trechos.append(("novo", "".join(b[b1:b2])))

    return trechos


def _celulas(conteudo):

    return [celula.strip() for celula in conteudo.split("|")]


def _linha(estado, linha, antes=None):

    estilo, conteudo = _separar(linha)
    anterior = _separar(antes)[1] if antes is not None else None

    if estilo == "tabela":

        if anterior is None:
            partes = [[(estado, celula)] for celula in _celulas(conteudo)]
        else:
            partes = [
                _palavras(velha, nova)
                for velha, nova in zip(
                    _celulas(anterior), _celulas(conteudo)
                )
            ]

        return {"estado": estado, "estilo": estilo, "celulas": partes}

    return {
        "estado": estado,
        "estilo": estilo,
        "partes": (
            [(estado, conteudo)]
            if anterior is None
            else _palavras(anterior, conteudo)
        ),
    }


def _parecidas(a, b):

    estilo_a, texto_a = _separar(a)
    estilo_b, texto_b = _separar(b)

    if estilo_a != estilo_b:
        return False

    if estilo_a == "tabela":

        celulas_a, celulas_b = _celulas(texto_a), _celulas(texto_b)

        return (
            len(celulas_a) == len(celulas_b)
            and celulas_a[0] == celulas_b[0]
        )

    return SequenceMatcher(
        None, texto_a.split(), texto_b.split(), autojunk=False
    ).ratio() >= 0.5


def _trocadas(antigas, novas):

    resultado = []

    for nova in novas:

        par = next(
            (
                i for i, antiga in enumerate(antigas)
                if _parecidas(antiga, nova)
            ),
            None
        )

        if par is None:
            resultado.append(_linha("novo", nova))
            continue

        resultado += [_linha("removido", x) for x in antigas[:par]]
        resultado.append(_linha("alterado", nova, antigas[par]))
        antigas = antigas[par + 1:]

    return resultado + [_linha("removido", x) for x in antigas]


def comparar(antes, depois):
    """
    Seções do texto novo, com cada linha marcada como
    igual, novo, removido ou alterado.
    """

    b = depois.splitlines()
    a = b if antes is None else antes.splitlines()
    linhas = []

    for acao, a1, a2, b1, b2 in SequenceMatcher(
        None, a, b, autojunk=False
    ).get_opcodes():

        if acao == "equal":
            linhas += [_linha("igual", x) for x in b[b1:b2]]
        else:
            linhas += _trocadas(a[a1:a2], b[b1:b2])

    secoes = []

    for linha in linhas:

        if linha["estilo"] == "secao" or not secoes:
            secoes.append({"blocos": [], "mudancas": 0})

        secao = secoes[-1]

        if linha["estado"] != "igual":
            secao["mudancas"] += 1

        tabela = linha["estilo"] == "tabela"

        if tabela and secao["blocos"] and secao["blocos"][-1]["tabela"]:
            secao["blocos"][-1]["linhas"].append(linha)
        else:
            secao["blocos"].append({"tabela": tabela, "linhas": [linha]})

    return secoes
