from django import forms
from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.utils.text import format_lazy

from .services.importar_lojas import PlanilhaInvalida, importar_lojas

from django.contrib.auth.admin import GroupAdmin, UserAdmin
from django.contrib.auth.forms import AdminPasswordChangeForm, SetUnusablePasswordMixin
from django.contrib.auth.models import Group, Permission, User

from .models import (
    AjusteConferencia,
    ConferenciaFisica,
    ItemConferencia,
    PerfilUsuario,
    Loja,
    Produto,
    Devolucao,
    ImportacaoXML,
    NotaXML,
    NotaBSG,
    DecisaoAjusteFiscal,
    AceiteNotaComDiferenca,
    EtapaFinanceira,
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


class ImportarLojasForm(forms.Form):

    arquivo = forms.FileField(
        label="Planilha Listado_Tiendas (.xlsx)",
        widget=forms.ClearableFileInput(attrs={
            "accept": ".xlsx,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        }),
    )

    def clean_arquivo(self):
        arquivo = self.cleaned_data["arquivo"]
        if not arquivo.name.lower().endswith(".xlsx"):
            raise forms.ValidationError("Envie a planilha em .xlsx.")
        return arquivo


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

    # Mesma ordem numérica do cadastro (2, 19, 20...), não como texto.
    ordering = Loja._meta.ordering

    # Até 5 MB: a Listado_Tiendas tem poucas centenas de linhas.
    TAMANHO_MAXIMO_PLANILHA = 5 * 1024 * 1024

    def get_urls(self):
        return [
            path(
                "importar/",
                self.admin_site.admin_view(self.importar_planilha),
                name="devolucoes_loja_importar",
            ),
        ] + super().get_urls()

    def pode_importar(self, request):
        return self.has_add_permission(request) and self.has_change_permission(request)

    def changelist_view(self, request, extra_context=None):
        extra_context = extra_context or {}
        extra_context["pode_importar_lojas"] = self.pode_importar(request)
        return super().changelist_view(request, extra_context)

    def importar_planilha(self, request):
        """Carrega a planilha Listado_Tiendas: cria as lojas novas e
        atualiza as existentes pelo número, sem duplicar."""

        if not self.pode_importar(request):
            raise PermissionDenied

        form = ImportarLojasForm(request.POST or None, request.FILES or None)
        resumo = None

        if request.method == "POST" and form.is_valid():
            arquivo = form.cleaned_data["arquivo"]

            if arquivo.size > self.TAMANHO_MAXIMO_PLANILHA:
                form.add_error("arquivo", "Arquivo grande demais (máximo 5 MB).")
            else:
                try:
                    resumo = importar_lojas(arquivo)
                except PlanilhaInvalida as erro:
                    form.add_error("arquivo", str(erro))
                else:
                    messages.success(
                        request,
                        f"Planilha carregada: {resumo['novas']} novas, "
                        f"{resumo['atualizadas']} atualizadas, "
                        f"{resumo['ignoradas']} ignoradas.",
                    )

        contexto = {
            **self.admin_site.each_context(request),
            "opts": self.model._meta,
            "title": "Carregar planilha de lojas",
            "subtitle": None,
            "form": form,
            "resumo": resumo,
            "url_lista": reverse("admin:devolucoes_loja_changelist"),
        }

        return TemplateResponse(
            request, "admin/devolucoes/loja/importar.html", contexto
        )


@admin.register(SolicitacaoDevolucao)
class SolicitacaoDevolucaoAdmin(PadraoAdmin):

    list_display = (
        "codigo",
        "loja",
        "motivo",
        "status",
        "criado_em",
        "decidido_por",
        "decidido_em"
    )

    # O histórico da decisão vem da aprovação/reprovação, não de edição.
    readonly_fields = (
        "decidido_por",
        "decidido_em",
        "justificativa_reprovacao"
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


class SomenteLeituraInline(admin.TabularInline):
    """Histórico: só para consulta, nunca editado nem apagado aqui."""

    extra = 0
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False

    def has_change_permission(self, request, obj=None):
        return False


class ImportacaoXMLInline(SomenteLeituraInline):
    model = ImportacaoXML
    fields = ("importado_em", "importado_por", "modo", "pecas_antes", "pecas_depois", "justificativa")
    readonly_fields = fields


class NotaXMLInline(SomenteLeituraInline):
    model = NotaXML
    fk_name = "devolucao"
    fields = ("numero_nf", "arquivo", "chave_nota", "pecas", "importacao", "substituida_por")
    readonly_fields = fields


class NotaBSGInline(SomenteLeituraInline):
    model = NotaBSG
    fields = ("numero_nf", "arquivo", "pecas", "anexada_por", "anexada_em")
    readonly_fields = fields


class DecisaoAjusteFiscalInline(SomenteLeituraInline):
    model = DecisaoAjusteFiscal
    fields = ("decidida_em", "decidida_por", "seguir", "observacao")
    readonly_fields = fields


class AceiteNotaComDiferencaInline(SomenteLeituraInline):
    model = AceiteNotaComDiferenca
    fields = ("aceito_em", "aceito_por", "justificativa")
    readonly_fields = fields


class EtapaFinanceiraInline(SomenteLeituraInline):
    model = EtapaFinanceira
    fields = (
        "enviada_por", "enviada_em", "aviso_enviado_para",
        "concluida_por", "concluida_em", "valor", "data_encontro", "observacao",
    )
    readonly_fields = fields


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
        ItemDevolucaoInline,
        ImportacaoXMLInline,
        NotaXMLInline,
        NotaBSGInline,
        DecisaoAjusteFiscalInline,
        AceiteNotaComDiferencaInline,
        EtapaFinanceiraInline,
    ]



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



# Aparência da Administração: o menu lateral do portal substitui a lista
# de tabelas do Django, e os títulos seguem o nome do portal.
admin.site.enable_nav_sidebar = False
admin.site.site_header = "TODOMODA | Administração"
admin.site.site_title = "TODOMODA"
admin.site.index_title = "Administração do portal"


class PerfilUsuarioInline(admin.StackedInline):
    """Visão de loja: a loja do usuário fica no próprio cadastro dele."""

    model = PerfilUsuario

    can_delete = False

    verbose_name = "Perfil e loja do usuário"

    verbose_name_plural = "Perfil e loja do usuário"

    fields = ("papel", "loja")

    autocomplete_fields = ("loja",)

    extra = 1

    max_num = 1


# Permissões: o Django grava o nome em inglês no banco ("Can add loja").
# Na tela, mostramos em português, sem mudar o que está gravado.
ACOES_DA_PERMISSAO = {
    "add": "Pode adicionar",
    "change": "Pode modificar",
    "delete": "Pode excluir",
    "view": "Pode ver",
}


def permissao_em_portugues(permissao):
    acao = permissao.codename.split("_", 1)[0]
    modelo = permissao.content_type.model_class()
    if acao in ACOES_DA_PERMISSAO and modelo is not None:
        nome = f"{ACOES_DA_PERMISSAO[acao]} {modelo._meta.verbose_name}"
    else:
        nome = permissao.name
    return f"{permissao.content_type} | {nome}"


class PermissoesEmPortuguesMixin:

    def formfield_for_manytomany(self, db_field, request, **kwargs):
        campo = super().formfield_for_manytomany(db_field, request, **kwargs)
        if campo is not None and campo.queryset.model is Permission:
            campo.label_from_instance = permissao_em_portugues
        return campo


class TrocaDeSenhaForm(AdminPasswordChangeForm):
    """O aviso desta tela vem só em inglês no Django 6.1."""

    usable_password_help_text = format_lazy(
        "{}{}",
        SetUnusablePasswordMixin.usable_password_help_text,
        '<ul id="id_unusable_warning" class="messagelist"><li class="warning">'
        "Se desabilitar, a senha atual deste usuário será perdida.</li></ul>",
    )

    def save(self, commit=True):
        # Senha definida pela Administração é provisória: a pessoa troca
        # no próximo login.
        from .services.troca_senha import exigir_troca

        usuario = super().save(commit=commit)
        if commit and usuario.has_usable_password():
            exigir_troca(usuario)
        return usuario


admin.site.unregister(User)
admin.site.unregister(Group)


@admin.register(Group)
class GrupoAdmin(PermissoesEmPortuguesMixin, GroupAdmin):
    pass


@admin.register(User)
class UsuarioAdmin(PermissoesEmPortuguesMixin, UserAdmin):

    change_password_form = TrocaDeSenhaForm

    # Cadastro de usuário: o aviso de privacidade diz o que o portal guarda.
    add_fieldsets = (
        (None, {
            **UserAdmin.add_fieldsets[0][1],
            "description": (
                'O portal guarda os dados do usuário conforme o '
                '<a href="/privacidade/" target="_blank" rel="noopener">aviso de privacidade</a>. '
                'Informe só o necessário.'
            ),
        }),
    )

    inlines = [PerfilUsuarioInline]

    def save_related(self, request, form, formsets, change):
        super().save_related(request, form, formsets, change)
        # Cadastro novo com senha: provisória, troca no primeiro login.
        if not change and form.instance.has_usable_password():
            from .services.troca_senha import exigir_troca
            exigir_troca(form.instance)

    list_display = UserAdmin.list_display + ("perfil_do_usuario", "loja_do_usuario")

    list_select_related = ("perfil__loja",)

    @admin.display(description="perfil", ordering="perfil__papel")
    def perfil_do_usuario(self, usuario):
        if usuario.is_superuser:
            return "Administrador"
        perfil = getattr(usuario, "perfil", None)
        return perfil.get_papel_display() if perfil else "Loja"

    @admin.display(description="loja", ordering="perfil__loja__numero_loja")
    def loja_do_usuario(self, usuario):
        perfil = getattr(usuario, "perfil", None)
        return perfil.loja if perfil and perfil.loja else "-"


class ItemConferenciaInline(admin.TabularInline):

    model = ItemConferencia

    extra = 0

    can_delete = False

    fields = readonly_fields = (
        "volume",
        "sku",
        "ean",
        "quantidade_recebida",
        "quantidade_faturada",
        "resultado",
    )

    def has_add_permission(self, request, obj=None):
        return False


class AjusteConferenciaInline(admin.TabularInline):
    """Histórico dos ajustes forçados (feitos pelo Operador no portal)."""

    model = AjusteConferencia

    extra = 0

    can_delete = False

    fields = readonly_fields = (
        "ajustado_em",
        "ajustado_por",
        "volume",
        "sku",
        "ean",
        "quantidade_anterior",
        "quantidade_nova",
        "motivo",
    )

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(ConferenciaFisica)
class ConferenciaFisicaAdmin(PadraoAdmin):
    """Consulta das conferências; quem bipa é o Conferente, no portal."""

    list_display = (
        "devolucao",
        "status",
        "resultado",
        "conferente",
        "iniciada_em",
        "concluida_em",
    )

    list_filter = (
        "status",
        "resultado",
        "iniciada_em",
    )

    search_fields = (
        "devolucao__codigo_processo",
        "devolucao__loja__numero_loja",
        "devolucao__loja__nome_loja",
    )

    readonly_fields = (
        "devolucao",
        "conferente",
        "status",
        "resultado",
        "iniciada_em",
        "concluida_em",
        "concluida_por",
    )

    inlines = [ItemConferenciaInline, AjusteConferenciaInline]
