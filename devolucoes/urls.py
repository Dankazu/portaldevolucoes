from django.urls import path
from django.conf import settings
from django.conf.urls.static import static

from . import views, views_conferencia, views_regras


urlpatterns = [

    path(
        "",
        views.home,
        name="home"
    ),

    path(
        "devolucoes/nova/",
        views.nova_devolucao,
        name="nova_devolucao"
    ),

    path(
        "devolucoes/xml/",
        views.importar_xml,
        name="importar_xml"
    ),

    path(
        "devolucoes/divergencias/",
        views.analisar_divergencias,
        name="analisar_divergencias"
    ),

    path(
        "devolucoes/notas-xml/<int:nota_id>/baixar/",
        views.baixar_nota_xml,
        name="baixar_nota_xml"
    ),

    path(
        "devolucoes/divergencias/<int:devolucao_id>/",
        views.divergencias_devolucao,
        name="divergencias_devolucao"
    ),

    path(
        "produtos/importar/",
        views.importar_produtos_view,
        name="importar_produtos"
    ),

    path(
        "solicitacoes/nova/",
        views.nova_solicitacao,
        name="nova_solicitacao"
    ),

    path(
        "solicitacoes/<int:solicitacao_id>/itens/",
        views.adicionar_item_solicitacao,
        name="adicionar_item_solicitacao"
    ),

    path(
        "solicitacoes/item/<int:item_id>/remover/",
        views.remover_item_solicitacao,
        name="remover_item_solicitacao"
    ),

    path(
        "solicitacoes/item/<int:item_id>/foto/",
        views.upload_foto_item,
        name="upload_foto_item"
    ),

    path(
        "solicitacoes/<int:solicitacao_id>/finalizar/",
        views.finalizar_solicitacao,
        name="finalizar_solicitacao"
    ),

    path(
        "loja/",
        views.minha_loja,
        name="minha_loja"
    ),

    path(
        "solicitacoes/analise/",
        views.solicitacoes_em_analise,
        name="solicitacoes_em_analise"
    ),

    path(
        "solicitacoes/<int:solicitacao_id>/aprovar/",
        views.aprovar_solicitacao,
        name="aprovar_solicitacao"
    ),

    path(
        "solicitacoes/<int:solicitacao_id>/reprovar/",
        views.reprovar_solicitacao,
        name="reprovar_solicitacao"
    ),

    path(
        "solicitacoes/<int:solicitacao_id>/",
        views.visualizar_solicitacao,
        name="visualizar_solicitacao"
    ),

    path(
        "devolucoes/<int:devolucao_id>/",
        views.visualizar_devolucao,
        name="visualizar_devolucao"
    ),

    path(
        "devolucoes/<int:devolucao_id>/xml/",
        views.importar_xml_devolucao,
        name="importar_xml_devolucao"
    ),

    path(
        "devolucoes/<int:devolucao_id>/validar-xml/",
        views.validar_xml_devolucao,
        name="validar_xml_devolucao"
    ),

    path(
        "conferencia/",
        views_conferencia.lista_conferencia,
        name="lista_conferencia"
    ),

    path(
        "conferencia/<int:devolucao_id>/",
        views_conferencia.conferencia,
        name="conferencia"
    ),

    path(
        "conferencia/<int:devolucao_id>/iniciar/",
        views_conferencia.iniciar_conferencia,
        name="iniciar_conferencia"
    ),

    path(
        "conferencia/<int:devolucao_id>/bipar/",
        views_conferencia.bipar_peca,
        name="bipar_peca"
    ),

    path(
        "conferencia/<int:devolucao_id>/item/<int:item_id>/remover/",
        views_conferencia.remover_peca_conferencia,
        name="remover_peca_conferencia"
    ),

    path(
        "conferencia/<int:devolucao_id>/concluir/",
        views_conferencia.concluir_conferencia,
        name="concluir_conferencia"
    ),

    path(
        "conferencia/<int:devolucao_id>/caixa/<int:volume_id>/reabrir/",
        views_conferencia.reabrir_caixa,
        name="reabrir_caixa"
    ),

    path(
        "conferencia/<int:devolucao_id>/ajustar/",
        views_conferencia.ajustar_conferencia,
        name="ajustar_conferencia"
    ),

    path(
        "regras/",
        views_regras.regras,
        name="regras"
    ),

    path(
        "regras/nova/",
        views_regras.nova_versao_regras,
        name="nova_versao_regras"
    ),

    path(
        "regras/<int:numero>/",
        views_regras.regras,
        name="regras_versao"
    ),

    path(
        "regras/teste/<int:teste_id>/",
        views_regras.registrar_teste_regra,
        name="registrar_teste_regra"
    ),


]

if settings.DEBUG and settings.MEDIA_ROOT:

    urlpatterns += static(
        settings.MEDIA_URL,
        document_root=settings.MEDIA_ROOT
    )