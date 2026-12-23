"""Compila locale/pt_BR/LC_MESSAGES/*.po em .mo, sem precisar do gettext.

Uso: python scripts/compilar_traducoes.py

As traduções do projeto completam o que o Django ainda não traz em
português (LOCALE_PATHS). Suporta msgid/msgstr simples e com plural.
"""

import ast
import struct
import sys
from pathlib import Path


def ler_po(caminho):
    """{msgid: msgstr}; plurais viram "singular\0plural": "f0\0f1"."""

    entradas, atual, campo = {}, {}, None

    def fechar():
        if "msgid" in atual:
            chave = atual["msgid"]
            if "msgid_plural" in atual:
                chave += "\0" + atual["msgid_plural"]
                formas = [atual[k] for k in sorted(k for k in atual if k.startswith("msgstr["))]
                valor = "\0".join(formas)
            else:
                valor = atual.get("msgstr", "")
            if valor.replace("\0", "") and not atual.get("fuzzy"):
                entradas[chave] = valor

    for linha in Path(caminho).read_text(encoding="utf-8").splitlines():
        linha = linha.strip()
        if not linha:
            continue
        if linha.startswith("#"):
            if linha.startswith("#,") and "fuzzy" in linha:
                fechar(); atual, campo = {"fuzzy": True}, None
            continue
        if linha.startswith('"'):
            atual[campo] += ast.literal_eval(linha)
            continue
        nome, _, texto = linha.partition(" ")
        if nome == "msgid" and ("msgid" in atual):
            fechar(); atual = {"fuzzy": atual.get("fuzzy")} if "msgid" not in atual else {}
        campo = nome
        atual[campo] = ast.literal_eval(texto)

    fechar()
    return entradas


def gravar_mo(entradas, destino):
    chaves = sorted(entradas)
    ids = b"".join(k.encode("utf-8") + b"\0" for k in chaves)
    strs = b"".join(entradas[k].encode("utf-8") + b"\0" for k in chaves)
    n = len(chaves)
    inicio_ids = 7 * 4 + 16 * n
    inicio_strs = inicio_ids + len(ids)
    tab_ids, tab_strs, pos_i, pos_s = [], [], 0, 0
    for k in chaves:
        bi, bs = k.encode("utf-8"), entradas[k].encode("utf-8")
        tab_ids += [len(bi), inicio_ids + pos_i]
        tab_strs += [len(bs), inicio_strs + pos_s]
        pos_i += len(bi) + 1
        pos_s += len(bs) + 1
    cabecalho = struct.pack("Iiiiiii", 0x950412DE, 0, n, 7 * 4, 7 * 4 + 8 * n, 0, 0)
    dados = cabecalho + struct.pack(f"{2 * n}i", *tab_ids) + struct.pack(f"{2 * n}i", *tab_strs) + ids + strs
    Path(destino).write_bytes(dados)


def main():
    base = Path(__file__).resolve().parent.parent / "locale"
    for po in sorted(base.glob("*/LC_MESSAGES/*.po")):
        entradas = ler_po(po)
        gravar_mo(entradas, po.with_suffix(".mo"))
        print(f"{po.relative_to(base)}: {len(entradas)} entradas")


if __name__ == "__main__":
    sys.exit(main())
