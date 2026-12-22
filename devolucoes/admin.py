from django.contrib import admin

from .models import (
    Loja,
    Produto,
    Devolucao,
    ItemDevolucao,
    ItemXMLOrigem,
    Divergencia,
    DemandaAprovacao,
    SolicitacaoDevolucao,
    ItemSolicitacao,
    FotoItemSolicitacao
)


class PadraoAdmin(admin.ModelAdmin):
    """Padrão de todas as abas da Administração: busca no topo,
    filtros na mesma ordem (status, tipo, loja, data) e 50 linhas
    por página."""

    list_per_page = 50

    empty_value_display = "-"


class PadraoAdmin(PadraoAdmin):
    """Padrão de todas as abas da Administração: busca no topo,
    filtros na mesma ordem (status, tipo, loja, data) e 50 linhas
    por página."""

    list_per_page = 50

    empty_value_display = "-"


class FotoItemSolicitacaoInline(
    admin.TabularInline
):
    model = FotoItemSolicitacao

    extra = 0

    readonly_fields = (
        "foto",
        "criado_em"
    )


class ItemSolicitacaoInline(
    admin.TabularInline
):
    model = ItemSolicitacao

    extra = 0

    readonly_fields = (
        "produto",
        "quantidade"
    )

    can_delete = False


class ItemDevolucaoInline(
    admin.TabularInline
):
    model = ItemDevolucao

    extra = 0

    readonly_fields = (
        "produto",
        "sku",
        "ean",
        "quantidade_solicitada",
        "status_validacao",
        "aprovado",
        "divergencia"
    )

    can_delete = False


@admin.register(Loja)
class LojaAdmin(PadraoAdmin):

    list_display = (
        "numero_loja",
        "nome_loja",
        "ativo"
    )

    search_fields = (
        "numero_loja",
        "nome_loja"
    )

    list_filter = (
        "ativo",
    )

    ordering = (
        "numero_loja",
    )


@admin.register(SolicitacaoDevolucao)
class SolicitacaoDevolucaoAdmin(PadraoAdmin):

    list_display = (
        "codigo",
        "loja",
        "motivo",
        "status",
        "criado_em"
    )

    list_filter = (
        "status",
        "motivo",
        "loja",
        "criado_em",
    )

    search_fields = (
        "codigo",
        "loja__numero_loja",
        "loja__nome_loja"
    )

    ordering = (
        "-criado_em",
    )

    inlines = [
        ItemSolicitacaoInline
    ]

    date_hierarchy = "criado_em"


@admin.register(Produto)
class ProdutoAdmin(PadraoAdmin):

    list_display = (
        "ean",
        "sku",
        "familia",
        "ativo"
    )

    search_fields = (
        "ean",
        "sku",
        "familia"
    )

    list_filter = (
        "ativo",
        "familia"
    )

    ordering = (
        "familia",
        "sku"
    )


@admin.register(Devolucao)
class DevolucaoAdmin(PadraoAdmin):

    list_display = (
        "codigo_processo",
        "solicitacao_origem",
        "tipo",
        "loja",
        "status",
        "data_solicitacao"
    )

    list_filter = (
        "status",
        "tipo",
        "loja",
        "criado_em",
    )

    search_fields = (
        "codigo_processo",
        "nota_fiscal_origem",
        "loja__numero_loja",
        "loja__nome_loja"
    )

    ordering = (
        "-criado_em",
    )

    inlines = [
        ItemDevolucaoInline
    ]

    date_hierarchy = "criado_em"


@admin.register(ItemDevolucao)
class ItemDevolucaoAdmin(PadraoAdmin):

    list_display = (
        "devolucao",
        "sku",
        "ean",
        "quantidade_solicitada",
        "status_validacao",
        "aprovado",
        "divergencia"
    )

    list_filter = (
        "status_validacao",
        "aprovado",
        "divergencia",
        "devolucao__loja",
    )

    search_fields = (
        "sku",
        "ean",
        "devolucao__codigo_processo"
    )


@admin.register(ItemXMLOrigem)
class ItemXMLOrigemAdmin(PadraoAdmin):

    list_display = (
        "devolucao",
        "numero_nf",
        "sku",
        "ean",
        "cfop",
        "quantidade",
        "data_importacao",
    )

    search_fields = (
        "numero_nf",
        "sku",
        "ean",
        "devolucao__codigo_processo",
    )

    list_filter = (
        "devolucao__loja",
        "data_importacao",
    )

    date_hierarchy = "data_importacao"


@admin.register(Divergencia)
class DivergenciaAdmin(PadraoAdmin):

    list_display = (
        "devolucao",
        "sku",
        "quantidade_planilha",
        "quantidade_xml",
        "status",
        "criado_em",
    )

    list_filter = (
        "status",
        "devolucao__loja",
        "criado_em",
    )

    search_fields = (
        "sku",
        "ean",
        "devolucao__codigo_processo",
    )

    date_hierarchy = "criado_em"


@admin.register(DemandaAprovacao)
class DemandaAprovacaoAdmin(PadraoAdmin):

    list_display = (
        "id",
        "devolucao",
        "status",
        "data_criacao"
    )

    list_filter = (
        "status",
        "devolucao__loja",
        "data_criacao",
    )

    search_fields = (
        "id",
        "devolucao__codigo_processo",
    )

    ordering = (
        "-data_criacao",
    )

    date_hierarchy = "data_criacao"


@admin.register(ItemSolicitacao)
class ItemSolicitacaoAdmin(PadraoAdmin):

    list_display = (
        "solicitacao",
        "produto",
        "quantidade"
    )

    search_fields = (
        "solicitacao__codigo",
        "produto__sku",
        "produto__ean"
    )

    inlines = [
        FotoItemSolicitacaoInline
    ]

    list_filter = (
        "solicitacao__status",
        "solicitacao__loja",
    )

@admin.register(FotoItemSolicitacao)
class FotoItemSolicitacaoAdmin(PadraoAdmin):

    list_display = (
        "item_solicitacao",
        "criado_em"
    )

    search_fields = (
        "item_solicitacao__produto__sku",
        "item_solicitacao__produto__ean",
        "item_solicitacao__solicitacao__codigo",
    )

    ordering = (
        "-criado_em",
    )

    list_filter = (
        "item_solicitacao__solicitacao__loja",
        "criado_em",
    )

    date_hierarchy = "criado_em"


# Aparência da Administração: o menu lateral do portal substitui a lista
# de tabelas do Django, e os títulos seguem o nome do portal.
admin.site.enable_nav_sidebar = False
admin.site.site_header = "TODOMODA | Administração"
admin.site.site_title = "TODOMODA"
admin.site.index_title = "Administração do portal"
