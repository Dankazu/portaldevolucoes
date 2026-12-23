"""Conferência física no CD: bipagem das peças recebidas, por caixa
(volume/BIN), e comparação com o XML da devolução (seção 11 do descritivo).

Fluxo do Conferente, tudo no mesmo campo do leitor:
- bipa a etiqueta da caixa (3 letras e 7 números, ex.: CCG0000001): a caixa abre;
- bipa as peças (EAN, só números): cada leitura soma uma peça na caixa aberta;
- encerra a caixa e bipa a etiqueta da próxima.

Quantidade digitada só no ajuste forçado do Operador (quem, quando, de
quanto para quanto). O Conferente confere às cegas: não vê o faturado.

Resultado por SKU, somando todas as caixas:
- OK: recebido igual ao faturado no XML;
- FALTA: recebido menor que o faturado (inclui SKU do XML não bipado);
- SOBRA: recebido maior que o faturado;
- NAO_FATURADO: bipado, mas não está no XML;
- NAO_IDENTIFICADO: EAN bipado que não está no cadastro de produtos.
"""

import re
from collections import defaultdict

from django.db import transaction
from django.db.models import Count, F, Sum
from django.utils import timezone

from devolucoes.models import (
    AjusteConferencia,
    ConferenciaFisica,
    Devolucao,
    ItemConferencia,
    ItemDevolucao,
    ItemXMLOrigem,
    Produto,
    VolumeConferencia,
)

from .comparador import normalizar_sku


QUANTIDADE_MAXIMA_AJUSTE = 9999

# Formato confirmado pelo Dan: 3 letras e 7 números (ex.: CCG0000001).
_ETIQUETA_VALIDA = re.compile(r"^[A-Z]{3}[0-9]{7}$")


class ErroConferencia(Exception):
    """Leitura ou ação que não pode ser feita (mensagem para a tela)."""


def normalizar_codigo(codigo):
    return str(codigo or "").strip().upper()


def eh_etiqueta(codigo):
    """Código com letra é etiqueta de caixa (inválida se fugir do formato);
    só números é EAN de peça."""

    return bool(codigo) and not codigo.isdigit()


def _travar(conferencia, aberta=True):
    """Trava a conferência para ações simultâneas; por padrão exige que
    esteja em andamento."""

    conferencia = (
        ConferenciaFisica.objects
        .select_for_update()
        .get(id=conferencia.id)
    )

    if aberta and conferencia.status != "EM_ANDAMENTO":
        raise ErroConferencia("Esta conferência já foi concluída.")

    return conferencia


def _sku_do_ean(ean):
    produtos = list(Produto.objects.filter(ean=ean).values_list("sku", flat=True)[:5])

    if len(produtos) > 1:
        raise ErroConferencia(
            f"EAN {ean} cadastrado em mais de um SKU ({', '.join(produtos)}). "
            f"Peça a correção do cadastro."
        )

    # EAN fora do cadastro também é registrado: é uma sobra a explicar.
    return normalizar_sku(produtos[0]) if produtos else ""


def _validar_ean(ean):
    if not ean:
        raise ErroConferencia("Leia ou digite o código.")

    if len(ean) > ItemConferencia._meta.get_field("ean").max_length:
        raise ErroConferencia(f"Código {ean} grande demais.")


def volume_aberto(conferencia):
    return conferencia.volumes.filter(status=VolumeConferencia.ABERTA).first()


# ---------------------------------------------------------------- caixas

def abrir_volume(conferencia, etiqueta, usuario):
    """Abre a caixa da etiqueta bipada (só uma aberta por vez)."""

    etiqueta = normalizar_codigo(etiqueta)

    if not _ETIQUETA_VALIDA.match(etiqueta):
        raise ErroConferencia(
            f"Etiqueta {etiqueta[:30]} inválida: a etiqueta da caixa tem 3 letras "
            f"e 7 números (ex.: CCG0000001). Nada foi registrado."
        )

    with transaction.atomic():

        conferencia = _travar(conferencia)

        aberta = volume_aberto(conferencia)

        if aberta:
            raise ErroConferencia(
                f"A caixa {aberta.etiqueta} ainda está aberta. "
                f"Encerre-a antes de abrir a {etiqueta}."
            )

        usada = (
            VolumeConferencia.objects
            .filter(etiqueta=etiqueta)
            .select_related("conferencia__devolucao")
            .first()
        )

        if usada and usada.conferencia_id == conferencia.id:
            raise ErroConferencia(
                f"A caixa {etiqueta} já foi bipada nesta conferência. "
                f"Para continuar nela, use Reabrir na lista de caixas."
            )

        if usada:
            # Etiqueta é única no portal: não se repete em outro recebimento.
            raise ErroConferencia(
                f"A etiqueta {etiqueta} já foi usada no recebimento "
                f"{usada.conferencia.devolucao.codigo_processo}. Use outra etiqueta."
            )

        return VolumeConferencia.objects.create(
            conferencia=conferencia,
            etiqueta=etiqueta,
            aberta_por=usuario,
        )


def _encerrar(volume, usuario):
    """Encerra a caixa; caixa sem peça é descartada (etiqueta bipada por
    engano fica livre de novo). Devolve True se encerrou, False se descartou."""

    if not volume.itens.exists():
        volume.delete()
        return False

    volume.status = VolumeConferencia.ENCERRADA
    volume.encerrada_por = usuario
    volume.encerrada_em = timezone.now()
    volume.save(update_fields=["status", "encerrada_por", "encerrada_em"])
    return True


def encerrar_volume(conferencia, usuario):
    """Encerra a caixa aberta. Devolve (etiqueta, encerrada?)."""

    with transaction.atomic():

        conferencia = _travar(conferencia)

        volume = conferencia.volumes.select_for_update().filter(
            status=VolumeConferencia.ABERTA
        ).first()

        if volume is None:
            raise ErroConferencia("Nenhuma caixa aberta para encerrar.")

        etiqueta = volume.etiqueta

        return etiqueta, _encerrar(volume, usuario)


def reabrir_volume(conferencia, volume_id):
    """Reabre uma caixa encerrada (só com nenhuma outra aberta)."""

    with transaction.atomic():

        conferencia = _travar(conferencia)

        aberta = volume_aberto(conferencia)

        if aberta:
            raise ErroConferencia(
                f"A caixa {aberta.etiqueta} está aberta. Encerre-a antes de reabrir outra."
            )

        volume = conferencia.volumes.select_for_update().filter(id=volume_id).first()

        if volume is None:
            raise ErroConferencia("Caixa não encontrada nesta conferência.")

        volume.status = VolumeConferencia.ABERTA
        volume.encerrada_por = None
        volume.encerrada_em = None
        volume.save(update_fields=["status", "encerrada_por", "encerrada_em"])

        return volume


# ---------------------------------------------------------------- peças

def bipar(conferencia, ean):
    """Soma UMA peça do EAN na caixa aberta. Devolve (caixa, sku).

    Feito para ser rápido com milhares de peças: trava só a caixa aberta
    (e a conferência, no mesmo SELECT) e soma no próprio banco."""

    ean = normalizar_codigo(ean)

    _validar_ean(ean)

    sku = _sku_do_ean(ean)

    with transaction.atomic():

        volume = (
            VolumeConferencia.objects
            .select_for_update()
            .filter(
                conferencia_id=conferencia.id,
                conferencia__status="EM_ANDAMENTO",
                status=VolumeConferencia.ABERTA,
            )
            .first()
        )

        if volume is None:

            if ConferenciaFisica.objects.filter(
                id=conferencia.id, status="CONCLUIDA"
            ).exists():
                raise ErroConferencia("Esta conferência já foi concluída.")

            raise ErroConferencia(
                "Nenhuma caixa aberta. Bipe primeiro a etiqueta da caixa (ex.: CCG0000001)."
            )

        somou = ItemConferencia.objects.filter(
            conferencia_id=conferencia.id, volume=volume, sku=sku, ean=ean
        ).update(quantidade_recebida=F("quantidade_recebida") + 1)

        if not somou:
            ItemConferencia.objects.create(
                conferencia_id=conferencia.id,
                volume=volume,
                sku=sku,
                ean=ean,
                quantidade_recebida=1,
            )

    return volume, sku


def remover_peca(conferencia, item_id):
    """Desfaz uma leitura da caixa aberta (tira uma peça); some com a
    linha ao zerar. Caixa encerrada só muda reabrindo ou por ajuste."""

    with transaction.atomic():

        conferencia = _travar(conferencia)

        item = (
            conferencia.itens.select_for_update()
            .filter(id=item_id, volume__status=VolumeConferencia.ABERTA)
            .first()
        )

        if item is None:
            raise ErroConferencia("Peça não encontrada na caixa aberta.")

        if item.quantidade_recebida <= 1:
            item.delete()
        else:
            item.quantidade_recebida -= 1
            item.save(update_fields=["quantidade_recebida"])


def ajustar(conferencia, volume_id, ean, quantidade, usuario, motivo=""):
    """Ajuste forçado do Operador: define a quantidade de um EAN numa
    caixa e registra quem, quando e de quanto para quanto. Vale também
    depois de concluída: o resultado é recalculado."""

    ean = normalizar_codigo(ean)

    _validar_ean(ean)

    if not 0 <= quantidade <= QUANTIDADE_MAXIMA_AJUSTE:
        raise ErroConferencia(f"Quantidade deve ser de 0 a {QUANTIDADE_MAXIMA_AJUSTE}.")

    sku = _sku_do_ean(ean)

    with transaction.atomic():

        conferencia = _travar(conferencia, aberta=False)

        if Devolucao.objects.get(id=conferencia.devolucao_id).encerrada:
            raise ErroConferencia(
                "Esta devolução já foi enviada ao financeiro: a conferência não muda mais."
            )

        volume = conferencia.volumes.filter(id=volume_id).first()

        if volume is None:
            raise ErroConferencia("Escolha uma caixa desta conferência.")

        item = (
            conferencia.itens.select_for_update()
            .filter(volume=volume, sku=sku, ean=ean)
            .first()
        )

        anterior = item.quantidade_recebida if item else 0

        if anterior == quantidade:
            raise ErroConferencia(
                f"O EAN {ean} já está com {quantidade} peça(s) na caixa {volume.etiqueta}."
            )

        if quantidade == 0:
            item.delete()
        elif item:
            item.quantidade_recebida = quantidade
            item.save(update_fields=["quantidade_recebida"])
        else:
            ItemConferencia.objects.create(
                conferencia=conferencia, volume=volume, sku=sku, ean=ean,
                quantidade_recebida=quantidade,
            )

        ajuste = AjusteConferencia.objects.create(
            conferencia=conferencia,
            volume=volume,
            sku=sku,
            ean=ean,
            quantidade_anterior=anterior,
            quantidade_nova=quantidade,
            motivo=(motivo or "").strip()[:200],
            ajustado_por=usuario,
        )

        if conferencia.status == "CONCLUIDA":
            linhas = _gravar_resultados(conferencia)
            conferencia.resultado = "DIVERGENTE" if resumo(linhas)["divergente"] else "OK"
            conferencia.save(update_fields=["resultado"])
            _atualizar_etapa(conferencia.devolucao_id)

    return ajuste


# ---------------------------------------------------------------- consultas

def itens_da_caixa(volume):
    return list(volume.itens.order_by("sku", "ean")) if volume else []


def totais(conferencia):
    """Peças e caixas lidas até agora (uma consulta)."""

    dados = conferencia.itens.filter(volume__isnull=False).aggregate(
        pecas=Sum("quantidade_recebida"),
        caixas=Count("volume", distinct=True),
    )
    return {"pecas": dados["pecas"] or 0, "caixas": dados["caixas"] or 0}


def caixas_com_totais(conferencia):
    """Todas as caixas com peças e linhas (uma consulta, qualquer quantidade)."""

    return list(
        conferencia.volumes
        .select_related("aberta_por", "encerrada_por")
        .annotate(pecas=Sum("itens__quantidade_recebida"), linhas=Count("itens"))
        .order_by("aberta_em", "id")
    )


def _caixas_por_chave(itens):
    caixas = defaultdict(set)
    for item in itens:
        if item.volume_id:
            caixas[item.sku or f"EAN:{item.ean}"].add(item.volume.etiqueta)
    return {chave: sorted(etiquetas) for chave, etiquetas in caixas.items()}


def comparar(conferencia):
    """Linhas da comparação físico × XML, da pior para a melhor, com as
    caixas em que cada SKU foi lido (para achar a divergência)."""

    devolucao = conferencia.devolucao

    faturado = defaultdict(int)
    ean_xml = {}

    for item in ItemXMLOrigem.objects.filter(devolucao=devolucao):
        sku = normalizar_sku(item.sku)
        faturado[sku] += item.quantidade
        ean_xml.setdefault(sku, item.ean or "")

    aprovado = defaultdict(int)

    for item in ItemDevolucao.objects.filter(devolucao=devolucao):
        aprovado[normalizar_sku(item.sku)] += item.quantidade_solicitada

    itens = list(conferencia.itens.select_related("volume"))
    caixas = _caixas_por_chave(itens)

    recebido = defaultdict(int)
    ean_lido = {}
    nao_identificados = defaultdict(int)

    for item in itens:
        if item.sku:
            recebido[item.sku] += item.quantidade_recebida
            ean_lido.setdefault(item.sku, item.ean)
        else:
            nao_identificados[item.ean] += item.quantidade_recebida

    familias = dict(
        Produto.objects
        .filter(sku__in=list(set(faturado) | set(recebido) | set(aprovado)))
        .values_list("sku", "familia")
    )

    linhas = []

    for sku in sorted(set(faturado) | set(recebido)):

        qtd_faturada = faturado.get(sku, 0)
        qtd_recebida = recebido.get(sku, 0)

        if sku not in faturado:
            resultado = "NAO_FATURADO"
        elif qtd_recebida == qtd_faturada:
            resultado = "OK"
        elif qtd_recebida < qtd_faturada:
            resultado = "FALTA"
        else:
            resultado = "SOBRA"

        linhas.append({
            "sku": sku,
            "ean": ean_lido.get(sku) or ean_xml.get(sku, ""),
            "familia": familias.get(sku, ""),
            "aprovada": aprovado.get(sku, 0),
            "faturada": qtd_faturada if sku in faturado else None,
            "recebida": qtd_recebida,
            "diferenca": qtd_recebida - qtd_faturada,
            "resultado": resultado,
            "caixas": caixas.get(sku, []),
        })

    for ean, quantidade in nao_identificados.items():
        linhas.append({
            "sku": "",
            "ean": ean,
            "familia": "",
            "aprovada": 0,
            "faturada": None,
            "recebida": quantidade,
            "diferenca": quantidade,
            "resultado": "NAO_IDENTIFICADO",
            "caixas": caixas.get(f"EAN:{ean}", []),
        })

    ordem = {"FALTA": 0, "SOBRA": 1, "NAO_FATURADO": 2, "NAO_IDENTIFICADO": 3, "OK": 4}
    linhas.sort(key=lambda linha: (ordem[linha["resultado"]], linha["sku"], linha["ean"]))

    return linhas


def resumo(linhas):
    contagem = defaultdict(int)
    for linha in linhas:
        contagem[linha["resultado"]] += 1
    return {
        "ok": contagem["OK"],
        "falta": contagem["FALTA"],
        "sobra": contagem["SOBRA"],
        "nao_faturado": contagem["NAO_FATURADO"],
        "nao_identificado": contagem["NAO_IDENTIFICADO"],
        "pecas_recebidas": sum(linha["recebida"] for linha in linhas),
        "pecas_faturadas": sum(linha["faturada"] or 0 for linha in linhas),
        "divergente": any(linha["resultado"] != "OK" for linha in linhas),
    }


def _gravar_resultados(conferencia):
    """Grava faturado e resultado em cada linha (faltas incluídas).
    Pode rodar de novo após um ajuste: refaz tudo do zero."""

    conferencia.itens.filter(volume__isnull=True, quantidade_recebida=0).delete()
    conferencia.itens.update(quantidade_faturada=None, resultado="")

    linhas = comparar(conferencia)

    for linha in linhas:

        if linha["resultado"] == "NAO_IDENTIFICADO":
            conferencia.itens.filter(sku="", ean=linha["ean"]).update(
                resultado="NAO_IDENTIFICADO"
            )
            continue

        primeiro = conferencia.itens.filter(sku=linha["sku"]).order_by("id").first()

        if primeiro is None:
            # SKU do XML que não chegou: falta registrada com zero, sem caixa.
            primeiro = ItemConferencia.objects.create(
                conferencia=conferencia,
                sku=linha["sku"],
                ean=linha["ean"],
                quantidade_recebida=0,
            )

        # O SKU pode estar em várias caixas e EANs: o total faturado fica
        # na primeira linha e o resultado em todas.
        conferencia.itens.filter(sku=linha["sku"]).update(resultado=linha["resultado"])
        conferencia.itens.filter(id=primeiro.id).update(
            quantidade_faturada=linha["faturada"] or 0
        )

    return linhas


def concluir(conferencia, usuario):
    """Encerra a caixa aberta, grava o resultado de cada SKU e encerra a
    conferência."""

    with transaction.atomic():

        conferencia = _travar(conferencia)

        aberta = conferencia.volumes.select_for_update().filter(
            status=VolumeConferencia.ABERTA
        ).first()

        if aberta:
            _encerrar(aberta, usuario)

        if not conferencia.itens.filter(quantidade_recebida__gt=0).exists():
            raise ErroConferencia("Bipe ao menos uma peça antes de concluir.")

        linhas = _gravar_resultados(conferencia)

        if not linhas:
            raise ErroConferencia("Nada a conferir: a devolução não tem itens no XML.")

        conferencia.status = "CONCLUIDA"
        conferencia.resultado = "DIVERGENTE" if resumo(linhas)["divergente"] else "OK"
        conferencia.concluida_em = timezone.now()
        conferencia.concluida_por = usuario
        conferencia.save()

        _atualizar_etapa(conferencia.devolucao_id)

    return conferencia


def _atualizar_etapa(devolucao_id):
    """Status depois da conferência: nota BSG, complementar ou financeiro."""

    from devolucoes.models import Devolucao
    from .financeiro import atualizar_status

    atualizar_status(Devolucao(id=devolucao_id))


def recalcular_apos_xml(devolucao):
    """O fiscal mudou (nota complementar ou substituída): refaz o resultado
    de uma conferência já concluída com o que foi bipado, sem refazer a
    bipagem. Em andamento, a comparação já é ao vivo. Devolve o novo
    resultado, ou None se não havia conferência concluída."""

    conferencia = ConferenciaFisica.objects.filter(
        devolucao=devolucao, status="CONCLUIDA"
    ).first()

    if conferencia is None:
        return None

    conferencia = _travar(conferencia, aberta=False)
    linhas = _gravar_resultados(conferencia)
    conferencia.resultado = "DIVERGENTE" if resumo(linhas)["divergente"] else "OK"
    conferencia.save(update_fields=["resultado"])
    _atualizar_etapa(devolucao.id)

    return conferencia.resultado


def linhas_da_conferencia(conferencia):
    """Em andamento: comparação ao vivo. Concluída: o que foi gravado ao
    concluir (não muda se o XML for trocado depois)."""

    if conferencia.status != "CONCLUIDA":
        return comparar(conferencia)

    itens = list(conferencia.itens.select_related("volume"))
    caixas = _caixas_por_chave(itens)

    por_chave = {}

    for item in itens:
        chave = item.sku or f"EAN:{item.ean}"
        linha = por_chave.setdefault(chave, {
            "sku": item.sku,
            "ean": item.ean,
            "familia": "",
            "aprovada": None,
            "faturada": None,
            "recebida": 0,
            "resultado": item.resultado,
            "caixas": caixas.get(chave, []),
        })
        linha["recebida"] += item.quantidade_recebida
        if item.quantidade_faturada is not None:
            linha["faturada"] = (linha["faturada"] or 0) + item.quantidade_faturada

    familias = dict(
        Produto.objects
        .filter(sku__in=[linha["sku"] for linha in por_chave.values() if linha["sku"]])
        .values_list("sku", "familia")
    )

    linhas = []

    for linha in por_chave.values():
        linha["familia"] = familias.get(linha["sku"], "")
        linha["diferenca"] = linha["recebida"] - (linha["faturada"] or 0)
        if linha["resultado"] == "NAO_FATURADO":
            linha["faturada"] = None
        linhas.append(linha)

    ordem = {"FALTA": 0, "SOBRA": 1, "NAO_FATURADO": 2, "NAO_IDENTIFICADO": 3, "OK": 4}
    linhas.sort(key=lambda linha: (ordem.get(linha["resultado"], 5), linha["sku"], linha["ean"]))

    return linhas
