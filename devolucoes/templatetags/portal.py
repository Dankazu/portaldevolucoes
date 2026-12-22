from django import template

register = template.Library()

# Cor do selo de cada status: ok (verde), erro (vermelho),
# aviso (amarelo, esperando alguém) ou neutro (cinza).
TONS = {
    "ok": {
        "APROVADA", "APROVADO", "OK", "CONCLUIDA", "NF_EMITIDA",
    },
    "erro": {
        "RECUSADA", "REPROVADA", "REJEITADO", "DIVERGENTE",
        "NAO_ENCONTRADO_NO_XML", "EXISTE_APENAS_NO_XML",
        "FALTA", "SOBRA", "NAO_FATURADO", "NAO_IDENTIFICADO",
    },
    "aviso": {
        "EM_ANALISE", "AG_APROVACAO", "PENDENTE", "VALIDACAO_XML",
        "CONFERENCIA", "EM_ANDAMENTO",
        "AGUARDANDO_XML", "AGUARDANDO_CONFERENCIA", "EM_CONFERENCIA",
    },
}


@register.filter
def status_tom(codigo):
    for tom, codigos in TONS.items():
        if codigo in codigos:
            return tom
    return "neutro"


@register.inclusion_tag("_status.html")
def selo_status(codigo, texto):
    return {"tom": status_tom(codigo), "texto": texto}


@register.filter
def subtract(valor, outro):
    """Diferença entre duas quantidades ({{ a|subtract:b }} = a - b)."""
    try:
        return int(valor) - int(outro)
    except (TypeError, ValueError):
        return ""
