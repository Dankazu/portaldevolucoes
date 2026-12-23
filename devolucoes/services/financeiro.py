"""Etapa depois da conferência no CD até o financeiro.

Conferência concluída com divergência: primeiro o Operador (ou admin)
decide se segue com os ajustes fiscais. Se não seguir, a devolução fica
pronta para o financeiro sem as notas. Se seguir:
- devolveu a mais (sobra, peça fora do XML ou não identificada): aguarda
  a nota complementar da loja (Importar XML → Nota complementar);
- devolveu a menos (falta): aguarda a nota fiscal da BSG, anexada em XML
  pelo Operador;
- sem pendência: pronta para o financeiro.

A sobra vem primeiro porque a nota complementar muda o fiscal e, com ele,
a própria falta. O Operador (ou admin) envia ao financeiro; o contas a
receber (administrador) marca o encontro de contas como feito e a
devolução fica concluída.

O status é recalculado sempre que algo muda depois da conferência
(conclusão, ajuste forçado, nova carga de XML, nota BSG, decisão). Depois de
enviada ao financeiro, não volta atrás.
"""

import logging
from decimal import Decimal

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from devolucoes.models import (
    AceiteNotaComDiferenca,
    ConferenciaFisica,
    ImportacaoXML,
    DecisaoAjusteFiscal,
    Devolucao,
    EtapaFinanceira,
    NotaBSG,
)


logger = logging.getLogger(__name__)


# Status que a etapa controla (os de antes ficam como estão).
ETAPA_POS_CONFERENCIA = (
    "CONFERENCIA", "AG_DECISAO_AJUSTE", "AG_NOTA_BSG", "AG_NOTA_COMPLEMENTAR", "PRONTA_FINANCEIRO",
)
DEPOIS_DO_ENVIO = ("NO_FINANCEIRO", "CONCLUIDA")

# Para o Conferente (às cegas): o status não pode contar se faltou ou sobrou.
STATUS_SO_DO_ESCRITORIO = ETAPA_POS_CONFERENCIA[1:] + DEPOIS_DO_ENVIO


class ErroFinanceiro(Exception):
    """Ação recusada. A mensagem pode ser mostrada ao usuário."""


def _conferencia_concluida(devolucao):
    return ConferenciaFisica.objects.filter(devolucao=devolucao, status="CONCLUIDA").first()


def _somar(destino, chave, quantidade):
    if quantidade:
        destino[chave] = destino.get(chave, 0) + quantidade


def pendencias(devolucao):
    """Peças a mais e a menos na conferência concluída, ou None sem ela.

    Também por SKU (EAN, quando não cadastrado): o que faltou, o que sobrou
    e o que as notas da BSG cobrem. A nota da BSG só resolve a falta se a
    soma das notas bater, SKU a SKU, com o que faltou.
    """

    from .comparador import normalizar_sku
    from .conferencia import linhas_da_conferencia

    conferencia = _conferencia_concluida(devolucao)

    if conferencia is None:
        return None

    faltas, sobras, bsg = {}, {}, {}

    for linha in linhas_da_conferencia(conferencia):
        chave = linha["sku"] or f"EAN {linha['ean']}"
        if linha["resultado"] == "FALTA":
            _somar(faltas, chave, -linha["diferenca"])
        elif linha["resultado"] in ("SOBRA", "NAO_FATURADO", "NAO_IDENTIFICADO"):
            _somar(sobras, chave, linha["diferenca"])

    notas_bsg = list(NotaBSG.objects.filter(devolucao=devolucao).only("itens"))

    for nota in notas_bsg:
        for item in nota.itens:
            _somar(bsg, normalizar_sku(str(item.get("sku", ""))), int(item.get("quantidade") or 0))

    return {
        "falta": sum(faltas.values()),
        "sobra": sum(sobras.values()),
        "tem_nota_bsg": bool(notas_bsg),
        "bsg_bate": bsg == faltas,
        # O que o aceite guarda: se mudar, o aceite deixa de valer.
        "situacao": {
            "faltas": dict(sorted(faltas.items())),
            "sobras": dict(sorted(sobras.items())),
            "bsg": dict(sorted(bsg.items())),
        },
    }


def diferencas_das_notas(devolucao, p=None):
    """Linhas para a tela: o que a etapa espera e o que as notas trouxeram,
    só onde não bate. Vazio quando não há nada pendente."""

    p = p if p is not None else pendencias(devolucao)

    if p is None:
        return []

    situacao = p["situacao"]
    linhas = []

    if devolucao.status == "AG_NOTA_COMPLEMENTAR":
        for chave, quantidade in situacao["sobras"].items():
            linhas.append({"sku": chave, "esperado": quantidade, "na_nota": 0,
                           "texto": f"{quantidade} peça(s) a mais sem nota complementar"})

    elif devolucao.status == "AG_NOTA_BSG":
        for chave in sorted(set(situacao["faltas"]) | set(situacao["bsg"])):
            faltou = situacao["faltas"].get(chave, 0)
            na_nota = situacao["bsg"].get(chave, 0)
            if faltou != na_nota:
                linhas.append({"sku": chave, "esperado": faltou, "na_nota": na_nota,
                               "texto": f"faltou {faltou}, nota da BSG com {na_nota}"})

    return linhas


def aceite_vigente(devolucao, p=None):
    """O aceite mais recente, se a situação ainda é a mesma que foi aceita."""

    p = p if p is not None else pendencias(devolucao)

    if p is None:
        return None

    aceite = (
        AceiteNotaComDiferenca.objects
        .select_related("aceito_por")
        .filter(devolucao=devolucao)
        .first()
    )

    if aceite is not None and aceite.situacao == p["situacao"]:
        return aceite

    return None


def recebeu_nota_de_ajuste(devolucao):
    """Já chegou nota de ajuste (da BSG ou complementar) para aceitar?"""

    return (
        NotaBSG.objects.filter(devolucao=devolucao).exists()
        or ImportacaoXML.objects.filter(
            devolucao=devolucao, modo=ImportacaoXML.COMPLEMENTAR
        ).exists()
    )


def pode_aceitar_com_diferenca(devolucao):
    return (
        devolucao.status in ("AG_NOTA_BSG", "AG_NOTA_COMPLEMENTAR")
        and recebeu_nota_de_ajuste(devolucao)
    )


def aceitar_nota_com_diferenca(devolucao, usuario, justificativa):
    """Opção do Dan: a nota não bateu e o Operador aceita mesmo assim,
    com justificativa. A devolução fica pronta para o financeiro."""

    justificativa = (justificativa or "").strip()

    if not justificativa:
        raise ErroFinanceiro("Escreva a justificativa para aceitar a nota com diferença.")

    with transaction.atomic():

        devolucao = Devolucao.objects.select_for_update().get(id=devolucao.id)

        if not pode_aceitar_com_diferenca(devolucao):
            raise ErroFinanceiro(
                "Só dá para aceitar com diferença quando a devolução espera a nota "
                "complementar ou a da BSG e alguma nota já chegou."
            )

        p = pendencias(devolucao)

        aceite = AceiteNotaComDiferenca.objects.create(
            devolucao=devolucao,
            situacao=p["situacao"],
            justificativa=justificativa[:2000],
            aceito_por=usuario,
        )

        atualizar_status(devolucao)

    return aceite


def decisao_atual(devolucao):
    """A decisão mais recente sobre os ajustes fiscais, ou None."""

    return (
        DecisaoAjusteFiscal.objects
        .select_related("decidida_por")
        .filter(devolucao=devolucao)
        .order_by("-decidida_em", "-id")
        .first()
    )


def decidir_ajuste(devolucao, usuario, seguir, observacao=""):
    """Registra a decisão (quem e quando) e recalcula o status. Pode ser
    revista enquanto a devolução não foi enviada ao financeiro."""

    with transaction.atomic():

        devolucao = Devolucao.objects.select_for_update().get(id=devolucao.id)

        if devolucao.status in DEPOIS_DO_ENVIO:
            raise ErroFinanceiro("Esta devolução já foi enviada ao financeiro.")

        if devolucao.status not in ETAPA_POS_CONFERENCIA:
            raise ErroFinanceiro("A decisão vem depois da conferência no CD concluída.")

        p = pendencias(devolucao)

        if p is None:
            raise ErroFinanceiro("A decisão vem depois da conferência no CD concluída.")

        if not p["falta"] and not p["sobra"]:
            raise ErroFinanceiro("A conferência não teve divergência: não há ajuste a decidir.")

        decisao = DecisaoAjusteFiscal.objects.create(
            devolucao=devolucao,
            seguir=bool(seguir),
            observacao=(observacao or "").strip()[:2000],
            decidida_por=usuario,
        )

        atualizar_status(devolucao)

    return decisao


def status_esperado(devolucao):
    """O status que a etapa daria agora (None: a etapa ainda não começou)."""

    p = pendencias(devolucao)

    if p is None:
        return None
    if not p["falta"] and not p["sobra"]:
        return "PRONTA_FINANCEIRO"

    decisao = decisao_atual(devolucao)

    if decisao is None:
        return "AG_DECISAO_AJUSTE"
    if not decisao.seguir:
        return "PRONTA_FINANCEIRO"

    pendente = p["sobra"] or (p["falta"] and not p["bsg_bate"])

    if pendente and aceite_vigente(devolucao, p) is not None:
        return "PRONTA_FINANCEIRO"
    if p["sobra"]:
        return "AG_NOTA_COMPLEMENTAR"
    if p["falta"] and not p["bsg_bate"]:
        return "AG_NOTA_BSG"
    return "PRONTA_FINANCEIRO"


def atualizar_status(devolucao):
    """Recalcula o status depois da conferência. Devolve o status final."""

    with transaction.atomic():

        devolucao = Devolucao.objects.select_for_update().get(id=devolucao.id)

        if devolucao.status not in ETAPA_POS_CONFERENCIA:
            return devolucao.status

        novo = status_esperado(devolucao)

        if novo and novo != devolucao.status:
            devolucao.status = novo
            devolucao.save(update_fields=["status"])

        return devolucao.status


def anexar_nota_bsg(devolucao, arquivo, usuario):
    """Guarda a NF da BSG (XML válido de NF-e) e recalcula o status."""

    from .importar_xml import XMLInvalido, _ler_nota

    try:
        chave, itens, conteudo = _ler_nota(arquivo)
    except XMLInvalido as erro:
        raise ErroFinanceiro(str(erro))

    with transaction.atomic():

        devolucao = Devolucao.objects.select_for_update().get(id=devolucao.id)

        if devolucao.status in DEPOIS_DO_ENVIO:
            raise ErroFinanceiro("Esta devolução já foi enviada ao financeiro.")

        if _conferencia_concluida(devolucao) is None:
            raise ErroFinanceiro("A nota da BSG entra depois da conferência no CD concluída.")

        if NotaBSG.objects.filter(devolucao=devolucao, chave_nota=chave).exists():
            raise ErroFinanceiro("Esta nota da BSG já está anexada nesta devolução.")

        nota = NotaBSG.objects.create(
            devolucao=devolucao,
            chave_nota=chave,
            numero_nf=itens[0]["numero_nf"],
            arquivo=arquivo.name[:255],
            conteudo=conteudo,
            itens=itens,
            pecas=sum(item["quantidade"] for item in itens),
            anexada_por=usuario,
        )

        atualizar_status(devolucao)

    return nota


def destinatarios_do_aviso():
    """Contas a receber e administradores (configuração), sem repetir."""

    vistos, lista = set(), []

    for email in getattr(settings, "FINANCEIRO_AVISO_PARA", []):
        email = (email or "").strip()
        if email and email.lower() not in vistos:
            vistos.add(email.lower())
            lista.append(email)

    return lista


def _avisar(devolucao_id, enviada_por):
    """E-mail ao financeiro. Sem senha configurada ou com o servidor fora,
    o envio ao financeiro continua valendo (só registra no log)."""

    if not getattr(settings, "AVISOS_EMAIL_SENHA", ""):
        logger.info("Aviso ao financeiro não enviado: EMAIL_HOST_PASSWORD não configurada.")
        return

    destinatarios = destinatarios_do_aviso()

    if not destinatarios:
        logger.info("Aviso ao financeiro não enviado: sem destinatários.")
        return

    devolucao = Devolucao.objects.select_related("loja").get(id=devolucao_id)
    p = pendencias(devolucao) or {"falta": 0, "sobra": 0}
    endereco = getattr(settings, "PORTAL_URL", "").rstrip("/")

    linhas = [
        f"A devolução {devolucao.codigo_processo} foi enviada ao financeiro para o encontro de contas.",
        "",
        f"Loja: {devolucao.loja}",
        f"Enviada por: {enviada_por.get_full_name() or enviada_por.username}",
        f"Peças a menos (nota BSG): {p['falta']}",
        f"Peças a mais (nota complementar): {p['sobra']}",
    ]

    decisao = decisao_atual(devolucao)

    if decisao is not None and not decisao.seguir:
        quem = decisao.decidida_por.get_full_name() or decisao.decidida_por.username
        linhas += [
            f"Ajustes fiscais: não seguir (sem nota complementar ou da BSG), decidido por {quem}.",
        ]
        if decisao.observacao:
            linhas.append(f"Motivo: {decisao.observacao}")

    aceite = aceite_vigente(devolucao)

    if aceite is not None and decisao is not None and decisao.seguir:
        quem = aceite.aceito_por.get_full_name() or aceite.aceito_por.username
        linhas += [
            f"Nota aceita com diferença por {quem}.",
            f"Justificativa: {aceite.justificativa}",
        ]

    if endereco:
        linhas += ["", f"Fila do financeiro: {endereco}/financeiro/"]

    try:
        send_mail(
            f"Devolução {devolucao.codigo_processo} enviada ao financeiro",
            "\n".join(linhas),
            settings.DEFAULT_FROM_EMAIL,
            destinatarios,
        )
    except Exception:
        logger.exception("Falha ao enviar o aviso ao financeiro da devolução %s", devolucao.codigo_processo)
        return

    EtapaFinanceira.objects.filter(devolucao_id=devolucao_id).update(
        aviso_enviado_para=", ".join(destinatarios)
    )


def enviar_ao_financeiro(devolucao, usuario):
    """Pronta para o financeiro → no financeiro, com aviso por e-mail."""

    with transaction.atomic():

        devolucao = Devolucao.objects.select_for_update().get(id=devolucao.id)

        if devolucao.status in ETAPA_POS_CONFERENCIA:
            atualizar_status(devolucao)
            devolucao.refresh_from_db()

        if devolucao.status != "PRONTA_FINANCEIRO":
            raise ErroFinanceiro(
                f"Esta devolução está em \"{devolucao.get_status_display()}\": "
                "só vai ao financeiro quando estiver pronta."
            )

        etapa = EtapaFinanceira.objects.create(devolucao=devolucao, enviada_por=usuario)
        devolucao.status = "NO_FINANCEIRO"
        devolucao.save(update_fields=["status"])

        transaction.on_commit(lambda: _avisar(devolucao.id, usuario))

    return etapa


def _valor(texto):
    texto = (texto or "").strip().replace("R$", "").replace(" ", "")
    if not texto:
        return None
    if "," in texto:
        texto = texto.replace(".", "").replace(",", ".")
    try:
        valor = Decimal(texto)
    except Exception:
        raise ErroFinanceiro("Valor inválido. Use, por exemplo, 1.234,56.")
    if not valor.is_finite() or valor < 0 or valor >= Decimal("1e10"):
        raise ErroFinanceiro("Valor inválido. Use, por exemplo, 1.234,56.")
    return valor.quantize(Decimal("0.01"))


def concluir_encontro_de_contas(devolucao, usuario, valor="", data=None, observacao=""):
    """No financeiro → concluída. Valor, data e observação são opcionais."""

    valor = _valor(valor)

    with transaction.atomic():

        devolucao = Devolucao.objects.select_for_update().get(id=devolucao.id)

        if devolucao.status != "NO_FINANCEIRO":
            raise ErroFinanceiro("Esta devolução não está aguardando o encontro de contas.")

        etapa = EtapaFinanceira.objects.select_for_update().get(devolucao=devolucao)
        etapa.concluida_por = usuario
        etapa.concluida_em = timezone.now()
        etapa.valor = valor
        etapa.data_encontro = data
        etapa.observacao = (observacao or "").strip()[:2000]
        etapa.save()

        devolucao.status = "CONCLUIDA"
        devolucao.save(update_fields=["status"])

    return etapa
