"""Limite de tentativas de login.

- Por usuário: 5 senhas erradas em 15 minutos bloqueiam esse usuário por
  15 minutos.
- Por endereço IP: 20 erros em 15 minutos bloqueiam o endereço por 15
  minutos (vários usuários tentados da mesma máquina).
- Login certo zera o contador do usuário.

Fica no banco (e não em memória) porque na Vercel cada requisição pode
cair numa instância diferente. Guarda só um HMAC do usuário/IP.
"""

import hashlib
import hmac
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import F
from django.utils import timezone

from devolucoes.models import TentativaLogin


JANELA = timedelta(minutes=15)
BLOQUEIO = timedelta(minutes=15)
LIMITE_USUARIO = 5
LIMITE_IP = 20


def _chave(tipo, valor):
    texto = f"{tipo}:{(valor or '').strip().lower()}"
    return hmac.new(settings.SECRET_KEY.encode(), texto.encode(), hashlib.sha256).hexdigest()


def ip_do_pedido(request):
    """Na Vercel o IP do visitante vem no X-Forwarded-For (o primeiro)."""
    encaminhado = request.META.get("HTTP_X_FORWARDED_FOR", "")
    if encaminhado:
        return encaminhado.split(",")[0].strip()
    return request.META.get("HTTP_X_REAL_IP") or request.META.get("REMOTE_ADDR", "")


def _chaves(usuario, ip):
    chaves = [(_chave("ip", ip), LIMITE_IP)] if ip else []
    if usuario:
        chaves.append((_chave("usuario", usuario), LIMITE_USUARIO))
    return chaves


def minutos_bloqueado(usuario, ip):
    """0 se pode tentar; senão, quantos minutos faltam (arredondado para cima)."""

    agora = timezone.now()
    ate = (
        TentativaLogin.objects
        .filter(chave__in=[c for c, _ in _chaves(usuario, ip)], bloqueado_ate__gt=agora)
        .order_by("-bloqueado_ate")
        .values_list("bloqueado_ate", flat=True)
        .first()
    )
    if ate is None:
        return 0
    return max(1, -(-int((ate - agora).total_seconds()) // 60))


def registrar_falha(usuario, ip):
    agora = timezone.now()
    TentativaLogin.objects.filter(primeira_em__lt=agora - timedelta(days=1), bloqueado_ate__isnull=True).delete()
    TentativaLogin.objects.filter(bloqueado_ate__lt=agora - timedelta(days=1)).delete()

    for chave, limite in _chaves(usuario, ip):
        with transaction.atomic():
            try:
                registro, criado = TentativaLogin.objects.select_for_update().get_or_create(
                    chave=chave, defaults={"falhas": 0, "primeira_em": agora}
                )
            except IntegrityError:
                registro = TentativaLogin.objects.select_for_update().get(chave=chave)

            if registro.primeira_em < agora - JANELA and not (registro.bloqueado_ate and registro.bloqueado_ate > agora):
                registro.falhas = 0
                registro.primeira_em = agora
                registro.bloqueado_ate = None

            registro.falhas = F("falhas") + 1
            registro.save(update_fields=["falhas", "primeira_em", "bloqueado_ate"])
            registro.refresh_from_db(fields=["falhas"])

            if registro.falhas >= limite:
                registro.bloqueado_ate = agora + BLOQUEIO
                registro.save(update_fields=["bloqueado_ate"])


def limpar_usuario(usuario):
    TentativaLogin.objects.filter(chave=_chave("usuario", usuario)).delete()
