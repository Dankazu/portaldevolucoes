from django.urls import path
from django.conf import settings
from django.conf.urls.static import static

from . import views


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


]

if settings.DEBUG and settings.MEDIA_ROOT:

    urlpatterns += static(
        settings.MEDIA_URL,
        document_root=settings.MEDIA_ROOT
    )