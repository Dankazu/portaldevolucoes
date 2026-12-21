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
class LojaAdmin(admin.ModelAdmin):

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
class SolicitacaoDevolucaoAdmin(admin.ModelAdmin):

    list_display = (
        "codigo",
        "loja",
        "motivo",
        "status",
        "criado_em"
    )

    list_filter = (
        "motivo",
        "status"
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


@admin.register(Produto)
class ProdutoAdmin(admin.ModelAdmin):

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

    list_per_page = 100


@admin.register(Devolucao)
class DevolucaoAdmin(admin.ModelAdmin):

    list_display = (
        "codigo_processo",
        "solicitacao_origem",
        "tipo",
        "loja",
        "status",
        "data_solicitacao"
    )

    list_filter = (
        "tipo",
        "status"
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


@admin.register(ItemDevolucao)
class ItemDevolucaoAdmin(admin.ModelAdmin):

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
        "divergencia"
    )

    search_fields = (
        "sku",
        "ean",
        "devolucao__codigo_processo"
    )

    list_per_page = 100


@admin.register(ItemXMLOrigem)
class ItemXMLOrigemAdmin(admin.ModelAdmin):

    list_display = (
        "numero_nf",
        "sku",
        "ean",
        "cfop",
        "quantidade"
    )

    search_fields = (
        "numero_nf",
        "sku",
        "ean"
    )

    list_per_page = 100


@admin.register(Divergencia)
class DivergenciaAdmin(admin.ModelAdmin):

    list_display = (
        "sku",
        "quantidade_planilha",
        "quantidade_xml",
        "status"
    )

    list_filter = (
        "status",
    )

    search_fields = (
        "sku",
    )

    list_per_page = 100


@admin.register(DemandaAprovacao)
class DemandaAprovacaoAdmin(admin.ModelAdmin):

    list_display = (
        "id",
        "devolucao",
        "status",
        "data_criacao"
    )

    list_filter = (
        "status",
    )

    search_fields = (
        "id",
    )

    ordering = (
        "-data_criacao",
    )


@admin.register(ItemSolicitacao)
class ItemSolicitacaoAdmin(admin.ModelAdmin):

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

    list_per_page = 100

    inlines = [
        FotoItemSolicitacaoInline
    ]


@admin.register(FotoItemSolicitacao)
class FotoItemSolicitacaoAdmin(
    admin.ModelAdmin
):

    list_display = (
        "item_solicitacao",
        "criado_em"
    )

    search_fields = (
        "item_solicitacao__produto__sku",
        "item_solicitacao__produto__ean"
    )

    ordering = (
        "-criado_em",
    )