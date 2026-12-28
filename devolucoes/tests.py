import io

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.db.models import Sum
from django.test.utils import CaptureQueriesContext
from django.test import TestCase, override_settings
from django.urls import reverse
from PIL import Image

from .models import (
    Devolucao,
    ImportacaoXML,
    ItemXMLOrigem,
    Loja,
    PerfilUsuario,
    Produto,
    SolicitacaoDevolucao,
    TesteRegra,
    VersaoRegra,
)

# Os testes nunca devem gravar no bucket real.
STORAGES_TESTE = {
    "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
    },
}


class LoginObrigatorioTests(TestCase):

    def setUp(self):
        self.usuario = User.objects.create_user("maria", password="senha-teste-1")
        self.loja = Loja.objects.create(numero_loja="1", nome_loja="Loja 1")

    def test_telas_exigem_login(self):
        rotas = [
            "home", "nova_devolucao", "importar_xml", "analisar_divergencias",
            "importar_produtos", "nova_solicitacao", "solicitacoes_em_analise",
        ]
        for rota in rotas:
            with self.subTest(rota=rota):
                url = reverse(rota)
                self.assertRedirects(
                    self.client.get(url), f"{reverse('login')}?next={url}"
                )

    def test_anonimo_nao_aprova(self):
        solicitacao = SolicitacaoDevolucao.objects.create(
            codigo="SOL-00001", loja=self.loja, motivo="LOGISTICA",
            status="EM_ANALISE", criado_por=self.usuario,
        )
        self.client.post(reverse("aprovar_solicitacao", args=[solicitacao.id]))
        solicitacao.refresh_from_db()
        self.assertEqual(solicitacao.status, "EM_ANALISE")
        self.assertFalse(Devolucao.objects.exists())

    def test_entrar_e_sair(self):
        from django.utils import timezone
        # Já entrou antes (no primeiro login a troca de senha é obrigatória).
        User.objects.filter(id=self.usuario.id).update(last_login=timezone.now())
        url = reverse("solicitacoes_em_analise")
        resposta = self.client.post(reverse("login"), {
            "username": "maria", "password": "senha-teste-1", "next": url,
        })
        self.assertRedirects(resposta, url)
        self.assertRedirects(
            self.client.post(reverse("logout")), reverse("login")
        )
        self.assertEqual(self.client.get(url).status_code, 302)

    def test_formulario_vencido_volta_com_aviso(self):
        from django.test import Client
        cliente = Client(enforce_csrf_checks=True)
        resposta = cliente.post(reverse("login") + "?next=/", {
            "username": "maria", "password": "x",
            "csrfmiddlewaretoken": "vencido",
        })
        self.assertRedirects(
            resposta, reverse("login") + "?next=/",
            fetch_redirect_response=False,
        )
        tela = cliente.get(reverse("login") + "?next=/")
        self.assertContains(tela, "A página estava desatualizada")
        self.assertNotContains(tela, "Proibido")

    def test_senha_errada(self):
        resposta = self.client.post(reverse("login"), {
            "username": "maria", "password": "errada",
        })
        # Volta para a tela por redirecionamento (sem "reenviar formulário").
        self.assertRedirects(
            resposta, reverse("login"), fetch_redirect_response=False
        )
        tela = self.client.get(reverse("login"))
        self.assertContains(tela, "Usuário ou senha incorretos.")
        self.assertContains(tela, 'value="maria"')
        # Ao atualizar de novo, o aviso some.
        self.assertNotContains(
            self.client.get(reverse("login")), "Usuário ou senha incorretos."
        )


class ImportarXMLTests(TestCase):

    def test_tela_importa_xml(self):
        usuario = User.objects.create_user("maria", password="senha-teste-1")
        loja = Loja.objects.create(numero_loja="1", nome_loja="Loja 1")
        PerfilUsuario.objects.create(usuario=usuario, papel="OPERADOR")
        self.client.force_login(usuario)
        devolucao = Devolucao.objects.create(
            codigo_processo="DEVLOG-0001", tipo="DEVLOG",
            loja=loja,
            data_solicitacao="2026-12-21", criado_por=usuario,
        )
        self.assertContains(self.client.get(reverse("importar_xml")), "Validar XML")
        xml = (
            b'<NFe xmlns="http://www.portalfiscal.inf.br/nfe"><infNFe>'
            b"<ide><nNF>10</nNF></ide><det><prod><cProd>123</cProd>"
            b"<cEAN>789</cEAN><CFOP>5202</CFOP><qCom>2.0</qCom></prod></det>"
            b"</infNFe></NFe>"
        )
        resposta = self.client.post(reverse("importar_xml"), {
            "devolucao": devolucao.id,
            "arquivos_xml": SimpleUploadedFile("nota.xml", xml),
        })
        self.assertRedirects(
            resposta, reverse("visualizar_devolucao", args=[devolucao.id])
        )
        item = ItemXMLOrigem.objects.get(devolucao=devolucao)
        self.assertEqual((item.sku, item.quantidade), ("123", 2))


def foto():
    saida = io.BytesIO()
    Image.new("RGB", (5, 5)).save(saida, "PNG")
    return SimpleUploadedFile("foto.png", saida.getvalue(), "image/png")


def nota(itens, numero="10", nome=None, chave=None):
    produtos = "".join(
        f"<det><prod><cProd>{sku}</cProd><cEAN>1</cEAN><CFOP>5202</CFOP>"
        f"<qCom>{qtd}</qCom></prod></det>"
        for sku, qtd in itens
    )
    xml = (
        f'<NFe xmlns="http://www.portalfiscal.inf.br/nfe">'
        f'<infNFe Id="{chave or "NFe" + numero}">'
        f"<ide><nNF>{numero}</nNF></ide>{produtos}</infNFe></NFe>"
    )
    return SimpleUploadedFile(nome or f"nota{numero}.xml", xml.encode())


@override_settings(STORAGES=STORAGES_TESTE)
class FluxoBase(TestCase):

    def setUp(self):
        self.admin = User.objects.create_superuser("chefe", password="x")
        self.comum = User.objects.create_user("loja", password="x")
        self.client.force_login(self.admin)
        self.loja = Loja.objects.create(numero_loja="1", nome_loja="Loja 1")
        PerfilUsuario.objects.create(usuario=self.comum, loja=self.loja)
        for i in (1, 2, 3):
            Produto.objects.create(
                sku=f"8426370{i}", ean=f"779924704728{i}", familia="Acessórios"
            )

    def abrir(self, motivo="ENXOVAL"):
        self.client.post(reverse("nova_solicitacao"), {
            "loja": self.loja.id, "motivo": motivo, "observacao": "",
        })
        return SolicitacaoDevolucao.objects.order_by("-id").first()

    def bipar(self, solicitacao, produto, vezes=1):
        for _ in range(vezes):
            resposta = self.client.post(
                reverse("adicionar_item_solicitacao", args=[solicitacao.id]),
                {"ean": f"779924704728{produto}"},
            )
        return resposta

    def acao(self, nome, objeto, **dados):
        resposta = self.client.post(reverse(nome, args=[objeto.id]), dados)
        objeto.refresh_from_db()
        return resposta

    def em_analise(self):
        solicitacao = self.abrir()
        self.bipar(solicitacao, 1, 2)
        self.bipar(solicitacao, 2, 2)
        self.bipar(solicitacao, 3, 3)
        self.acao("finalizar_solicitacao", solicitacao)
        self.assertEqual(solicitacao.status, "EM_ANALISE")
        return solicitacao

    def aprovada(self):
        solicitacao = self.em_analise()
        self.acao("aprovar_solicitacao", solicitacao)
        return solicitacao.devolucoes_geradas.get()

    def importar(self, devolucao, *arquivos, **dados):
        return self.client.post(
            reverse("importar_xml_devolucao", args=[devolucao.id]),
            {"arquivos_xml": list(arquivos), **dados}, follow=True,
        )


@override_settings(STORAGES=STORAGES_TESTE)
class FluxoTests(FluxoBase):

    def test_foto_obrigatoria_por_motivo(self):
        for motivo, exige, tipo in (
            ("LOGISTICA", True, "DEVLOG"),
            ("LOTE", True, "DEVLOT"),
            ("ENXOVAL", False, "DEVENX"),
        ):
            with self.subTest(motivo=motivo):
                solicitacao = self.abrir(motivo)
                self.acao("finalizar_solicitacao", solicitacao)
                self.assertEqual(solicitacao.status, "ABERTA")
                self.bipar(solicitacao, 1)
                self.acao("finalizar_solicitacao", solicitacao)
                if exige:
                    self.assertEqual(solicitacao.status, "ABERTA")
                    item = solicitacao.itemsolicitacao_set.get()
                    self.client.post(
                        reverse("upload_foto_item", args=[item.id]),
                        {"foto": foto()},
                    )
                    self.acao("finalizar_solicitacao", solicitacao)
                self.assertEqual(solicitacao.status, "EM_ANALISE")
                self.acao("aprovar_solicitacao", solicitacao)
                self.assertEqual(
                    solicitacao.devolucoes_geradas.get().tipo, tipo
                )

    def test_aprovar_duas_vezes_gera_uma_devolucao(self):
        solicitacao = self.em_analise()
        self.acao("aprovar_solicitacao", solicitacao)
        self.acao("aprovar_solicitacao", solicitacao)
        self.assertEqual(solicitacao.devolucoes_geradas.count(), 1)

    def test_so_aprova_o_que_esta_em_analise(self):
        aberta = self.abrir()
        self.acao("aprovar_solicitacao", aberta)
        self.assertEqual(aberta.status, "ABERTA")

        reprovada = self.em_analise()
        resposta = self.acao(
            "reprovar_solicitacao", reprovada, justificativa="Fora do prazo"
        )
        self.assertRedirects(resposta, reverse("solicitacoes_em_analise"))
        self.acao("aprovar_solicitacao", reprovada)
        self.assertEqual(reprovada.status, "REPROVADA")
        self.assertFalse(Devolucao.objects.exists())

    def test_so_administrador_decide(self):
        solicitacao = self.em_analise()
        self.client.force_login(self.comum)
        for nome in ("aprovar_solicitacao", "reprovar_solicitacao"):
            self.acao(nome, solicitacao)
            self.assertEqual(solicitacao.status, "EM_ANALISE")
        for url in (
            reverse("solicitacoes_em_analise"),
            reverse("visualizar_solicitacao", args=[solicitacao.id]),
        ):
            tela = self.client.get(url)
            self.assertNotContains(tela, "Reprovar")
            self.assertNotContains(tela, 'name="justificativa"')

    def test_link_nao_altera_dados(self):
        solicitacao = self.em_analise()
        for nome in (
            "aprovar_solicitacao", "reprovar_solicitacao",
            "finalizar_solicitacao",
        ):
            resposta = self.client.get(reverse(nome, args=[solicitacao.id]))
            # Por endereço a ação não roda: volta ao início com o aviso.
            self.assertRedirects(resposta, reverse("home"), fetch_redirect_response=False)
            solicitacao.refresh_from_db()
            self.assertEqual(solicitacao.status, "EM_ANALISE")

    def test_nao_altera_itens_depois_de_enviar(self):
        solicitacao = self.em_analise()
        item = solicitacao.itemsolicitacao_set.first()
        self.bipar(solicitacao, 1)
        self.client.post(reverse("remover_item_solicitacao", args=[item.id]))
        self.client.post(
            reverse("upload_foto_item", args=[item.id]), {"foto": foto()}
        )
        self.assertEqual(
            sum(solicitacao.itemsolicitacao_set.values_list(
                "quantidade", flat=True)), 7,
        )
        self.assertFalse(item.fotos.exists())

    def test_remover_item_em_aberto(self):
        solicitacao = self.abrir()
        self.bipar(solicitacao, 1)
        item = solicitacao.itemsolicitacao_set.get()
        self.client.post(reverse("remover_item_solicitacao", args=[item.id]))
        self.assertFalse(solicitacao.itemsolicitacao_set.exists())

    def test_ean_repetido_avisa(self):
        Produto.objects.create(sku="99", ean="7799247047281", familia="B")
        solicitacao = self.abrir()
        self.assertContains(self.bipar(solicitacao, 1), "mais de um SKU")

    def test_recusa_arquivo_que_nao_e_imagem(self):
        solicitacao = self.abrir()
        self.bipar(solicitacao, 1)
        item = solicitacao.itemsolicitacao_set.get()
        resposta = self.client.post(
            reverse("upload_foto_item", args=[item.id]),
            {"foto": SimpleUploadedFile("a.jpg", b"texto")},
        )
        self.assertContains(resposta, "não é uma imagem válida")
        self.assertFalse(item.fotos.exists())

    def test_registro_inexistente(self):
        for nome in (
            "visualizar_solicitacao", "visualizar_devolucao",
            "adicionar_item_solicitacao", "upload_foto_item",
        ):
            resposta = self.client.get(reverse(nome, args=[9999]))
            self.assertEqual(resposta.status_code, 404)

    def test_comparacao_do_documento(self):
        devolucao = self.aprovada()
        self.importar(
            devolucao,
            nota([("0000084263701", "2.0000"), ("84263702", 1)], "10"),
            nota([("84263704", 5)], "11"),
        )
        resposta = self.client.post(
            reverse("divergencias_devolucao", args=[devolucao.id]), follow=True
        )
        self.assertContains(resposta, "Análise do XML gravada")
        self.assertContains(resposta, "84263704")
        self.assertEqual(
            list(devolucao.divergencia_set.order_by("sku").values_list(
                "sku", "quantidade_planilha", "quantidade_xml", "status")),
            [
                ("84263701", 2, 2, "OK"),
                ("84263702", 2, 1, "DIVERGENTE"),
                ("84263703", 3, 0, "NAO_ENCONTRADO_NO_XML"),
                ("84263704", 0, 5, "EXISTE_APENAS_NO_XML"),
            ],
        )
        self.assertEqual(
            list(devolucao.itemdevolucao_set.order_by("sku").values_list(
                "status_validacao", "divergencia")),
            [("APROVADO", False), ("DIVERGENTE", True), ("DIVERGENTE", True)],
        )

        # Já com nota, um novo XML exige escolher o modo: sem ele, nada muda.
        resposta = self.importar(devolucao, nota([("84263701", 2)], "12"))
        self.assertContains(resposta, "Escolha se o XML")
        self.assertEqual(devolucao.divergencia_set.count(), 4)

        # Substituir troca as notas e recalcula a comparação na hora.
        resposta = self.importar(
            devolucao, nota([("84263701", 2)], "12"),
            modo="SUBSTITUICAO", justificativa="Nota refeita pela loja",
        )
        self.assertContains(resposta, "Validação recalculada")
        self.assertEqual(
            list(devolucao.divergencia_set.order_by("sku").values_list("sku", "status")),
            [("84263701", "OK"), ("84263702", "NAO_ENCONTRADO_NO_XML"),
             ("84263703", "NAO_ENCONTRADO_NO_XML")],
        )

    def test_xml_ruim_mantem_o_anterior(self):
        devolucao = self.aprovada()
        self.importar(devolucao, nota([("84263701", 2)]))
        for ruim in (
            SimpleUploadedFile("ruim.xml", b"<quebrado"),
            SimpleUploadedFile("outro.xml", b"<a/>"),
            nota([("84263701", "abc")], "20"),
            nota([("84263701", "1.5")], "21"),
        ):
            self.importar(devolucao, nota([("84263702", 9)], "30"), ruim)
            self.assertEqual(
                list(ItemXMLOrigem.objects.values_list("sku", "quantidade")),
                [("84263701", 2)],
            )

    def test_mesma_nota_nao_soma_em_dobro(self):
        devolucao = self.aprovada()
        resposta = self.importar(
            devolucao,
            nota([("84263701", 2)], nome="a.xml"),
            nota([("84263701", 2)], nome="b.xml"),
        )
        self.assertContains(resposta, "Notas repetidas ignoradas: 1")
        self.assertEqual(ItemXMLOrigem.objects.get().quantidade, 2)

    def test_divergencias_sem_xml(self):
        devolucao = self.aprovada()
        resposta = self.client.post(
            reverse("divergencias_devolucao", args=[devolucao.id]), follow=True
        )
        self.assertContains(resposta, "Importe o XML desta devolução")
        self.assertFalse(devolucao.divergencia_set.exists())


class RegrasTests(TestCase):

    def setUp(self):
        self.admin = User.objects.create_superuser("chefe", password="x")
        self.client.force_login(self.admin)

    def publicar(self, texto, testes="", base=None):
        if base is None:
            base = VersaoRegra.objects.count()
        return self.client.post(reverse("nova_versao_regras"), {
            "titulo": "Resumo", "texto": texto, "testes": testes, "base": base,
        }, follow=True)

    def test_so_administrador(self):
        self.publicar("## 1. Regra\nTexto sigiloso")
        self.client.force_login(User.objects.create_user("loja", password="x"))
        for url in (reverse("regras"), reverse("regras_versao", args=[1]),
                    reverse("nova_versao_regras")):
            resposta = self.client.get(url, follow=True)
            self.assertRedirects(resposta, reverse("home"))
            self.assertNotContains(resposta, "Texto sigiloso")
            self.assertNotContains(resposta, "Regras de Negócio")

    def test_pagina_vazia(self):
        self.assertContains(
            self.client.get(reverse("regras")), "Nenhuma versão publicada"
        )

    def test_em_vigor_limpo_e_versao_com_alteracoes(self):
        self.publicar("## 1. Um\nNada muda aqui\n## 2. Dois\nPrazo de 10 dias\n| A | velho |")
        resposta = self.publicar(
            "## 1. Um\nNada muda aqui\n## 2. Dois\nPrazo de 30 dias\n| A | atual |"
            "\n<script>x</script>"
        )
        # Depois de publicar, abre a versão nova com as marcas.
        for trecho in (
            "<del>10</del><ins>30</ins>", "<del>velho</del><ins>atual</ins>",
            "<ins>&lt;script&gt;x&lt;/script&gt;</ins>", "Nada muda aqui",
            "Alterações da Versão 2 em relação à Versão 1",
        ):
            self.assertContains(resposta, trecho)
        alteradas = self.client.get(reverse("regras_versao", args=[2]) + "?alteradas")
        self.assertContains(alteradas, "<del>10</del><ins>30</ins>")
        self.assertNotContains(alteradas, "Nada muda aqui")
        # A tela principal mostra só o texto em vigor, sem marcas.
        vigor = self.client.get(reverse("regras"))
        self.assertContains(vigor, "Prazo de 30 dias")
        self.assertContains(vigor, "Regras em vigor")
        self.assertNotContains(vigor, "<del>")
        self.assertNotContains(vigor, "<ins>")
        self.assertNotContains(vigor, "Prazo de 10")
        self.assertContains(vigor, "Versões e o que mudou em cada uma (2)")
        self.assertNotContains(vigor, reverse("nova_versao_regras"))
        primeira = self.client.get(reverse("regras_versao", args=[1]))
        self.assertContains(primeira, "Primeira versão")
        self.assertContains(primeira, "Prazo de 10 dias")
        self.assertNotContains(primeira, "<ins>")

    def test_recusa_texto_igual_ou_desatualizado(self):
        self.publicar("Texto")
        self.assertContains(self.publicar("Texto"), "igual ao da versão atual")
        self.assertContains(self.publicar("Outro", base=0), "Outra versão foi publicada")
        self.assertEqual(VersaoRegra.objects.count(), 1)

    def test_tela_sem_testes_e_resultados_guardados(self):
        from .models import ResultadoTeste
        self.publicar("## 1. Um\nPrazo de 10 dias")
        teste = TesteRegra.objects.create(
            versao=VersaoRegra.objects.get(), descricao="[Novo] Antigo"
        )
        ResultadoTeste.objects.create(
            teste=teste, funcionou=True, observacao="", usuario=self.admin
        )
        resposta = self.publicar("## 1. Um\nPrazo de 30 dias", "[Novo] Ignorado")
        self.assertContains(resposta, "<del>10</del><ins>30</ins>")
        self.assertContains(resposta, "Versões e o que mudou em cada uma (2)")
        for trecho in ("como testar", "Funcionou", "Antigo", "Ignorado"):
            self.assertNotContains(resposta, trecho)
        self.assertNotContains(
            self.client.get(reverse("nova_versao_regras")), "como testar"
        )
        self.assertEqual(TesteRegra.objects.count(), 1)
        self.assertEqual(ResultadoTeste.objects.count(), 1)

    def test_recusa_word_invalido(self):
        resposta = self.client.post(reverse("nova_versao_regras"), {
            "titulo": "R", "base": 0,
            "arquivo": SimpleUploadedFile("a.docx", b"nada"),
        })
        self.assertContains(resposta, "Word (.docx) válido")

def planilha_lojas(linhas, aba="Listado_Tiendas", cabecalho=None):
    """Monta em memória uma Listado_Tiendas como a real:
    primeira coluna vazia e cabeçalho "Nª Tienda", "Tienda", "Estado"."""

    from openpyxl import Workbook

    livro = Workbook()
    folha = livro.active
    folha.title = aba
    folha.append([None] + (cabecalho or ["Nª Tienda", "Tienda", "Estado", "Ciudad"]))
    for linha in linhas:
        folha.append([None] + list(linha))
    conteudo = io.BytesIO()
    livro.save(conteudo)
    return SimpleUploadedFile(
        "Listado_Tiendas_2026.xlsx",
        conteudo.getvalue(),
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@override_settings(STORAGES=STORAGES_TESTE)
class ImportarLojasTests(TestCase):

    def setUp(self):
        self.admin = User.objects.create_superuser("dan", "", "senha-forte-123")
        self.client.force_login(self.admin)
        self.url = reverse("admin:devolucoes_loja_importar")

    def enviar(self, arquivo):
        return self.client.post(self.url, {"arquivo": arquivo})

    def test_botao_na_lista_de_lojas(self):
        resposta = self.client.get(reverse("admin:devolucoes_loja_changelist"))
        self.assertContains(resposta, self.url)
        self.assertContains(resposta, "Carregar planilha")

    def test_tela_abre(self):
        self.assertContains(self.client.get(self.url), "Listado_Tiendas")

    def test_cria_atualiza_sem_duplicar(self):
        Loja.objects.create(numero_loja="101", nome_loja="Nome antigo", ativo=True)
        Loja.objects.create(numero_loja="102", nome_loja="Centro", ativo=True)

        resposta = self.enviar(planilha_lojas([
            (101, "Shopping Norte", "Activa", "X"),   # atualiza o nome
            (102, "Centro", "Cerrada", "X"),          # vira inativa
            (103.0, "Nova Loja", "Activa", "X"),      # nova (número como 103)
            ("104", "Outra Nova", "Activa", "X"),     # nova
            (None, "Sem número", "Activa", "X"),      # ignorada
            (103, "Repetida", "Activa", "X"),         # ignorada
            (None, None, None, None),                 # em branco: nem conta
        ]))

        self.assertEqual(resposta.status_code, 200)
        resumo = resposta.context["resumo"]
        self.assertEqual(
            (resumo["novas"], resumo["atualizadas"], resumo["ignoradas"]), (2, 2, 2)
        )
        self.assertContains(resposta, "Resumo da carga")
        self.assertEqual(Loja.objects.count(), 4)
        self.assertEqual(Loja.objects.get(numero_loja="101").nome_loja, "Shopping Norte")
        self.assertFalse(Loja.objects.get(numero_loja="102").ativo)
        self.assertEqual(Loja.objects.get(numero_loja="103").nome_loja, "Nova Loja")

        # Mandar a mesma planilha de novo não duplica nem muda nada.
        resumo = self.enviar(planilha_lojas([
            (101, "Shopping Norte", "Activa", "X"),
            (102, "Centro", "Cerrada", "X"),
        ])).context["resumo"]
        self.assertEqual((resumo["novas"], resumo["atualizadas"]), (0, 0))
        self.assertEqual(resumo["sem_mudanca"], 2)
        self.assertEqual(Loja.objects.count(), 4)

    def test_loja_reativada(self):
        Loja.objects.create(numero_loja="200", nome_loja="Sul", ativo=False)
        self.enviar(planilha_lojas([(200, "Sul", "Activa", "X")]))
        self.assertTrue(Loja.objects.get(numero_loja="200").ativo)

    def test_aba_com_outro_nome_e_cabecalho_mais_abaixo(self):
        from openpyxl import Workbook

        livro = Workbook()
        folha = livro.active
        folha.title = "Planilha1"
        folha.append([None, "Listado de tiendas"])
        folha.append([])
        folha.append([None, "Nº Tienda", "Tienda", "Estado"])
        folha.append([None, 7, "Sete", "Activa"])
        conteudo = io.BytesIO()
        livro.save(conteudo)
        self.enviar(SimpleUploadedFile("lojas.xlsx", conteudo.getvalue()))
        self.assertTrue(Loja.objects.filter(numero_loja="7", ativo=True).exists())

    def test_planilha_sem_colunas_esperadas(self):
        resposta = self.enviar(planilha_lojas([(1, "x")], cabecalho=["Codigo", "Nome"]))
        self.assertContains(resposta, "Nª Tienda")
        self.assertEqual(Loja.objects.count(), 0)

    def test_arquivo_que_nao_e_xlsx(self):
        resposta = self.enviar(SimpleUploadedFile("lojas.csv", b"101;Loja"))
        self.assertContains(resposta, "Envie a planilha em .xlsx")
        resposta = self.enviar(SimpleUploadedFile("lojas.xlsx", b"nao e planilha"))
        self.assertContains(resposta, "Não consegui abrir o arquivo")
        self.assertEqual(Loja.objects.count(), 0)

    def test_usuario_sem_permissao_nao_importa(self):
        comum = User.objects.create_user("loja", "", "senha-forte-123", is_staff=True)
        self.client.force_login(comum)
        resposta = self.enviar(planilha_lojas([(1, "Um", "Activa", "X")]))
        self.assertEqual(resposta.status_code, 403)
        self.assertEqual(Loja.objects.count(), 0)


@override_settings(STORAGES=STORAGES_TESTE)
class VisaoDeLojaTests(TestCase):
    """Usuário de loja só vê e abre o que é da loja dele."""

    def setUp(self):
        self.loja_a = Loja.objects.create(numero_loja="10", nome_loja="Loja A")
        self.loja_b = Loja.objects.create(numero_loja="20", nome_loja="Loja B")
        self.admin = User.objects.create_superuser("chefe", password="x")
        self.ana = User.objects.create_user("ana", password="x")
        self.beto = User.objects.create_user("beto", password="x")
        self.sem_loja = User.objects.create_user("solto", password="x")
        PerfilUsuario.objects.create(usuario=self.ana, loja=self.loja_a)
        PerfilUsuario.objects.create(usuario=self.beto, loja=self.loja_b)
        self.produto = Produto.objects.create(
            sku="84263701", ean="7799247047281", familia="Acessórios"
        )

        self.sol_a = self.solicitacao(self.loja_a, self.ana, "SOL-00001")
        self.sol_b = self.solicitacao(self.loja_b, self.beto, "SOL-00002")
        self.item_b = self.sol_b.itemsolicitacao_set.get()
        self.dev_a = self.devolucao(self.loja_a, self.ana, "DEVLOG-0001")
        self.dev_b = self.devolucao(self.loja_b, self.beto, "DEVLOG-0002")

    def solicitacao(self, loja, usuario, codigo, status="EM_ANALISE"):
        from .models import ItemSolicitacao

        solicitacao = SolicitacaoDevolucao.objects.create(
            codigo=codigo, loja=loja, motivo="ENXOVAL", criado_por=usuario,
            status=status,
        )
        ItemSolicitacao.objects.create(
            solicitacao=solicitacao, produto=self.produto, quantidade=1
        )
        return solicitacao

    def devolucao(self, loja, usuario, codigo):
        return Devolucao.objects.create(
            codigo_processo=codigo, tipo="DEVLOG", loja=loja,
            data_solicitacao="2026-12-21", criado_por=usuario,
        )

    def test_nao_abre_o_que_e_de_outra_loja(self):
        self.client.force_login(self.ana)
        aberta_b = self.solicitacao(self.loja_b, self.beto, "SOL-00003", "ABERTA")
        item_aberto_b = aberta_b.itemsolicitacao_set.get()

        for url in (
            reverse("visualizar_solicitacao", args=[self.sol_b.id]),
            reverse("adicionar_item_solicitacao", args=[aberta_b.id]),
            reverse("upload_foto_item", args=[item_aberto_b.id]),
            reverse("visualizar_devolucao", args=[self.dev_b.id]),
        ):
            self.assertEqual(self.client.get(url).status_code, 404, url)

        for url in (
            reverse("adicionar_item_solicitacao", args=[aberta_b.id]),
            reverse("finalizar_solicitacao", args=[aberta_b.id]),
            reverse("remover_item_solicitacao", args=[item_aberto_b.id]),
            reverse("upload_foto_item", args=[item_aberto_b.id]),
        ):
            self.assertEqual(self.client.post(url).status_code, 404, url)

        aberta_b.refresh_from_db()
        self.assertEqual(aberta_b.status, "ABERTA")
        self.assertTrue(aberta_b.itemsolicitacao_set.exists())

    def test_abre_o_que_e_da_propria_loja(self):
        self.client.force_login(self.ana)
        for url in (
            reverse("visualizar_solicitacao", args=[self.sol_a.id]),
            reverse("visualizar_devolucao", args=[self.dev_a.id]),
        ):
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_listas_mostram_so_a_propria_loja(self):
        self.client.force_login(self.ana)

        analise = self.client.get(reverse("solicitacoes_em_analise"))
        self.assertContains(analise, "SOL-00001")
        self.assertNotContains(analise, "SOL-00002")

        nova = self.client.get(reverse("nova_solicitacao"))
        self.assertContains(nova, "Loja A")
        self.assertNotContains(nova, "Loja B")

    def test_loja_nao_trata_xml_nem_da_propria_loja(self):
        self.client.force_login(self.ana)
        for url in (
            reverse("importar_xml"),
            reverse("analisar_divergencias"),
            reverse("importar_xml_devolucao", args=[self.dev_a.id]),
        ):
            self.assertRedirects(self.client.get(url), reverse("home"))

        self.client.post(reverse("importar_xml"), {
            "devolucao": self.dev_a.id,
            "arquivos_xml": nota([("84263701", 1)]),
        })
        self.client.post(
            reverse("importar_xml_devolucao", args=[self.dev_a.id]),
            {"arquivos_xml": nota([("84263701", 1)])},
        )
        self.assertRedirects(
            self.client.post(reverse("validar_xml_devolucao", args=[self.dev_a.id])),
            reverse("home"),
        )
        self.assertFalse(ItemXMLOrigem.objects.exists())

        tela = self.client.get(reverse("visualizar_devolucao", args=[self.dev_a.id]))
        self.assertNotContains(tela, "Importar XML")
        inicio = self.client.get(reverse("home"))
        self.assertNotContains(inicio, 'href="/devolucoes/xml/"')
        self.assertNotContains(inicio, 'href="/devolucoes/divergencias/"')

    def test_nao_abre_solicitacao_para_outra_loja(self):
        self.client.force_login(self.ana)
        antes = SolicitacaoDevolucao.objects.count()
        resposta = self.client.post(reverse("nova_solicitacao"), {
            "loja": self.loja_b.id, "motivo": "ENXOVAL", "observacao": "",
        })
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual(SolicitacaoDevolucao.objects.count(), antes)

        self.client.post(reverse("nova_solicitacao"), {
            "loja": self.loja_a.id, "motivo": "ENXOVAL", "observacao": "",
        })
        self.assertEqual(
            SolicitacaoDevolucao.objects.order_by("-id").first().loja, self.loja_a
        )

    def test_usuario_sem_loja_nao_ve_nada(self):
        self.client.force_login(self.sem_loja)
        analise = self.client.get(reverse("solicitacoes_em_analise"))
        self.assertNotContains(analise, "SOL-0000")
        self.assertContains(analise, "não está ligado a uma loja")
        self.assertEqual(
            self.client.get(
                reverse("visualizar_solicitacao", args=[self.sol_a.id])
            ).status_code, 404
        )
        nova = self.client.get(reverse("nova_solicitacao"))
        self.assertNotContains(nova, "Loja A")

    def test_administrador_ve_tudo_e_aprova(self):
        self.client.force_login(self.admin)
        analise = self.client.get(reverse("solicitacoes_em_analise"))
        self.assertContains(analise, "SOL-00001")
        self.assertContains(analise, "SOL-00002")
        self.assertEqual(
            self.client.get(
                reverse("visualizar_devolucao", args=[self.dev_b.id])
            ).status_code, 200
        )
        self.client.post(reverse("aprovar_solicitacao", args=[self.sol_b.id]))
        self.sol_b.refresh_from_db()
        self.assertEqual(self.sol_b.status, "APROVADA")

    def test_loja_nao_aprova_nem_a_propria(self):
        self.client.force_login(self.ana)
        for nome in ("aprovar_solicitacao", "reprovar_solicitacao"):
            self.client.post(reverse(nome, args=[self.sol_a.id]))
            self.sol_a.refresh_from_db()
            self.assertEqual(self.sol_a.status, "EM_ANALISE")

    def test_menu_sem_cadastros_para_loja(self):
        self.client.force_login(self.ana)
        inicio = self.client.get(reverse("home"))
        self.assertNotContains(inicio, "/admin/devolucoes/demandaaprovacao/")
        self.assertNotContains(inicio, 'href="/admin/"')

    def test_vinculo_pelo_cadastro_de_usuario(self):
        self.client.force_login(self.admin)
        tela = self.client.get(reverse("admin:auth_user_change", args=[self.ana.id]))
        self.assertContains(tela, "Perfil e loja do usuário")
        self.assertContains(self.client.get(reverse("admin:auth_user_changelist")), "Loja A")


@override_settings(STORAGES=STORAGES_TESTE)
class CorrecoesTests(TestCase):
    """Nova devolução manual, Importar Produtos e a tela Minha loja."""

    def setUp(self):
        self.loja_a = Loja.objects.create(numero_loja="10", nome_loja="Loja A")
        self.loja_b = Loja.objects.create(numero_loja="20", nome_loja="Loja B")
        self.admin = User.objects.create_superuser("chefe", password="x")
        self.ana = User.objects.create_user("ana", password="x")
        PerfilUsuario.objects.create(usuario=self.ana, loja=self.loja_a)

    def test_nova_devolucao_manual_funciona_para_admin(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("nova_devolucao")).status_code, 200)
        resposta = self.client.post(reverse("nova_devolucao"), {
            "tipo": "DEVLOG", "loja": self.loja_a.id,
            "data_solicitacao": "2026-12-22", "motivo": "Teste",
        })
        devolucao = Devolucao.objects.get()
        self.assertEqual(devolucao.codigo_processo, "DEVLOG-0001")
        self.assertEqual(devolucao.criado_por, self.admin)
        self.assertRedirects(
            resposta, reverse("visualizar_devolucao", args=[devolucao.id])
        )

    def test_nova_devolucao_manual_nao_e_para_loja(self):
        self.client.force_login(self.ana)
        resposta = self.client.post(reverse("nova_devolucao"), {
            "tipo": "DEVLOG", "loja": self.loja_a.id,
            "data_solicitacao": "2026-12-22", "motivo": "Teste",
        })
        self.assertRedirects(resposta, reverse("home"))
        self.assertFalse(Devolucao.objects.exists())

    def test_importar_produtos_so_admin(self):
        from openpyxl import Workbook

        livro = Workbook()
        livro.active.append(["SKU", "EAN", "FAMILIA"])
        livro.active.append(["1", "2", "Acessórios"])
        conteudo = io.BytesIO()
        livro.save(conteudo)

        self.client.force_login(self.ana)
        self.assertRedirects(self.client.get(reverse("importar_produtos")), reverse("home"))
        self.client.post(reverse("importar_produtos"), {
            "arquivo": SimpleUploadedFile("p.xlsx", conteudo.getvalue())
        })
        self.assertFalse(Produto.objects.exists())
        self.assertNotContains(self.client.get(reverse("home")), "/produtos/importar/")

        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse("importar_produtos")).status_code, 200)
        self.assertContains(self.client.get(reverse("home")), "/produtos/importar/")

    def test_minha_loja_lista_so_a_propria_loja(self):
        for loja, codigo, dev in (
            (self.loja_a, "SOL-00001", "DEVLOG-0001"),
            (self.loja_b, "SOL-00002", "DEVLOG-0002"),
        ):
            SolicitacaoDevolucao.objects.create(
                codigo=codigo, loja=loja, motivo="ENXOVAL", criado_por=self.admin,
            )
            Devolucao.objects.create(
                codigo_processo=dev, tipo="DEVLOG", loja=loja,
                data_solicitacao="2026-12-21", criado_por=self.admin,
            )

        self.client.force_login(self.ana)
        tela = self.client.get(reverse("minha_loja"))
        self.assertContains(tela, "SOL-00001")
        self.assertContains(tela, "DEVLOG-0001")
        self.assertNotContains(tela, "SOL-00002")
        self.assertNotContains(tela, "DEVLOG-0002")
        self.assertContains(self.client.get(reverse("home")), "Minha loja")

        self.client.force_login(self.admin)
        tela = self.client.get(reverse("minha_loja"))
        self.assertContains(tela, "SOL-00002")
        self.assertContains(tela, "DEVLOG-0002")

    def test_minha_loja_sem_loja(self):
        solto = User.objects.create_user("solto", password="x")
        self.client.force_login(solto)
        tela = self.client.get(reverse("minha_loja"))
        self.assertContains(tela, "Nenhuma solicitação")
        self.assertContains(tela, "não está ligado a uma loja")


@override_settings(STORAGES=STORAGES_TESTE)
class HistoricoETravasTests(FluxoBase):
    """Quem decidiu e quando, justificativa da reprovação e as travas
    de nota em duas devoluções e de devolução duplicada."""

    def test_aprovacao_registra_quem_e_quando(self):
        solicitacao = self.em_analise()
        self.acao("aprovar_solicitacao", solicitacao)
        self.assertEqual(solicitacao.status, "APROVADA")
        self.assertEqual(solicitacao.decidido_por, self.admin)
        self.assertIsNotNone(solicitacao.decidido_em)
        tela = self.client.get(reverse("visualizar_solicitacao", args=[solicitacao.id]))
        self.assertContains(tela, "Aprovada por")
        self.assertContains(tela, "chefe")

    def test_reprovacao_exige_justificativa(self):
        solicitacao = self.em_analise()
        for vazio in ("", "   "):
            self.acao("reprovar_solicitacao", solicitacao, justificativa=vazio)
            self.assertEqual(solicitacao.status, "EM_ANALISE")
            self.assertIsNone(solicitacao.decidido_em)

        resposta = self.acao(
            "reprovar_solicitacao", solicitacao,
            justificativa="Produto sem defeito", voltar="detalhe",
        )
        self.assertRedirects(resposta, reverse("solicitacoes_em_analise"))
        self.assertEqual(solicitacao.status, "REPROVADA")
        self.assertEqual(solicitacao.decidido_por, self.admin)
        self.assertEqual(solicitacao.justificativa_reprovacao, "Produto sem defeito")
        tela = self.client.get(reverse("visualizar_solicitacao", args=[solicitacao.id]))
        self.assertContains(tela, "Produto sem defeito")

    def test_reprovacao_sem_justificativa_volta_para_o_detalhe(self):
        solicitacao = self.em_analise()
        resposta = self.acao(
            "reprovar_solicitacao", solicitacao, justificativa="", voltar="detalhe"
        )
        self.assertRedirects(
            resposta, reverse("visualizar_solicitacao", args=[solicitacao.id])
        )

    def test_campo_de_justificativa_nas_telas(self):
        solicitacao = self.em_analise()
        for url in (
            reverse("solicitacoes_em_analise"),
            reverse("visualizar_solicitacao", args=[solicitacao.id]),
        ):
            self.assertContains(self.client.get(url), 'name="justificativa"')

    def test_mesma_nota_nao_vai_para_duas_devolucoes(self):
        primeira = self.aprovada()
        segunda = self.aprovada()
        self.importar(primeira, nota([("84263701", 2)], "77"))
        self.assertTrue(ItemXMLOrigem.objects.filter(devolucao=primeira).exists())

        # Mesmo arquivo com outro nome: continua sendo a mesma nota.
        resposta = self.importar(
            segunda, nota([("84263701", 2)], "77", nome="copia.xml")
        )
        self.assertContains(resposta, primeira.codigo_processo)
        self.assertFalse(ItemXMLOrigem.objects.filter(devolucao=segunda).exists())

        # Na própria devolução a nota pode ser reenviada (substitui).
        self.importar(
            primeira, nota([("84263701", 3)], "77"),
            modo="SUBSTITUICAO", justificativa="Quantidade corrigida",
        )
        self.assertEqual(
            ItemXMLOrigem.objects.get(devolucao=primeira).quantidade, 3
        )

    def test_banco_nao_aceita_duas_devolucoes_da_mesma_solicitacao(self):
        from django.db import IntegrityError, transaction

        devolucao = self.aprovada()
        with self.assertRaises(IntegrityError), transaction.atomic():
            Devolucao.objects.create(
                codigo_processo="DEVENX-9999", tipo="DEVENX", loja=self.loja,
                data_solicitacao="2026-12-22", criado_por=self.admin,
                solicitacao_origem=devolucao.solicitacao_origem,
            )
        # Devoluções manuais (sem solicitação) continuam livres.
        for codigo in ("DEVLOG-8001", "DEVLOG-8002"):
            Devolucao.objects.create(
                codigo_processo=codigo, tipo="DEVLOG", loja=self.loja,
                data_solicitacao="2026-12-22", criado_por=self.admin,
            )


@override_settings(STORAGES=STORAGES_TESTE)
class PerfisTests(FluxoBase):
    """Operador e Conferente veem todas as lojas; só Operador e
    administrador aprovam e reprovam (alcance suposto, a confirmar)."""

    def setUp(self):
        super().setUp()
        self.outra = Loja.objects.create(numero_loja="2", nome_loja="Loja 2")
        self.operador = User.objects.create_user("oper", password="x")
        self.conferente = User.objects.create_user("conf", password="x")
        PerfilUsuario.objects.create(usuario=self.operador, papel="OPERADOR")
        PerfilUsuario.objects.create(usuario=self.conferente, papel="CONFERENTE")

    def solicitacao_da_outra_loja(self):
        self.loja = self.outra
        solicitacao = self.em_analise()
        self.loja = Loja.objects.get(numero_loja="1")
        return solicitacao

    def test_operador_ve_todas_e_aprova(self):
        solicitacao = self.solicitacao_da_outra_loja()
        self.client.force_login(self.operador)
        fila = self.client.get(reverse("solicitacoes_em_analise"))
        self.assertContains(fila, solicitacao.codigo)
        self.assertContains(fila, 'name="justificativa"')
        self.acao("aprovar_solicitacao", solicitacao)
        self.assertEqual(solicitacao.status, "APROVADA")
        self.assertEqual(solicitacao.decidido_por, self.operador)

    def test_operador_reprova_com_justificativa(self):
        solicitacao = self.solicitacao_da_outra_loja()
        self.client.force_login(self.operador)
        self.acao("reprovar_solicitacao", solicitacao, justificativa="Sem defeito")
        self.assertEqual(solicitacao.status, "REPROVADA")
        self.assertEqual(solicitacao.decidido_por, self.operador)

    def test_conferente_ve_todas_mas_nao_decide(self):
        solicitacao = self.solicitacao_da_outra_loja()
        self.client.force_login(self.conferente)
        fila = self.client.get(reverse("solicitacoes_em_analise"))
        self.assertContains(fila, solicitacao.codigo)
        self.assertNotContains(fila, 'name="justificativa"')
        self.assertNotContains(fila, "Aprovar")
        detalhe = self.client.get(
            reverse("visualizar_solicitacao", args=[solicitacao.id])
        )
        self.assertEqual(detalhe.status_code, 200)
        self.assertNotContains(detalhe, "Aprovar")
        for nome, dados in (
            ("aprovar_solicitacao", {}),
            ("reprovar_solicitacao", {"justificativa": "x"}),
        ):
            self.acao(nome, solicitacao, **dados)
            self.assertEqual(solicitacao.status, "EM_ANALISE")

    def test_conferente_nao_trata_xml(self):
        self.loja = self.outra
        devolucao = self.aprovada()
        self.client.force_login(self.conferente)
        self.assertEqual(
            self.client.get(reverse("visualizar_devolucao", args=[devolucao.id])).status_code,
            200,
        )
        for url in (
            reverse("importar_xml"),
            reverse("analisar_divergencias"),
            reverse("importar_xml_devolucao", args=[devolucao.id]),
        ):
            self.assertRedirects(self.client.get(url), reverse("home"))
        self.importar(devolucao, nota([("84263701", 2)], "56"))
        self.assertFalse(ItemXMLOrigem.objects.filter(devolucao=devolucao).exists())

    def test_operador_trata_xml_e_divergencias_de_qualquer_loja(self):
        self.loja = self.outra
        devolucao = self.aprovada()
        self.client.force_login(self.operador)
        self.assertContains(self.client.get(reverse("importar_xml")), devolucao.codigo_processo)
        self.importar(devolucao, nota([("84263701", 2)], "55"))
        self.assertTrue(ItemXMLOrigem.objects.filter(devolucao=devolucao).exists())
        resposta = self.client.post(
            reverse("validar_xml_devolucao", args=[devolucao.id]), follow=True
        )
        self.assertContains(resposta, "Validação concluída")
        lista = self.client.get(reverse("analisar_divergencias"))
        self.assertContains(lista, devolucao.codigo_processo)
        detalhe = self.client.get(reverse("divergencias_devolucao", args=[devolucao.id]))
        self.assertEqual(detalhe.status_code, 200)

    def test_operador_e_conferente_nao_sao_avisados_por_falta_de_loja(self):
        for usuario in (self.operador, self.conferente):
            self.client.force_login(usuario)
            tela = self.client.get(reverse("minha_loja"))
            self.assertNotContains(tela, "não está ligado a uma loja")
            self.assertContains(tela, "Todas as lojas")

    def test_perfil_nao_libera_funcoes_de_administrador(self):
        for usuario in (self.operador, self.conferente):
            self.client.force_login(usuario)
            for nome in ("importar_produtos", "nova_devolucao", "regras"):
                self.assertRedirects(self.client.get(reverse(nome)), reverse("home"))

    def test_perfil_no_cadastro_de_usuario(self):
        self.client.force_login(self.admin)
        lista = self.client.get(reverse("admin:auth_user_changelist"))
        self.assertContains(lista, "Operador")
        self.assertContains(lista, "Conferente")
        tela = self.client.get(reverse("admin:auth_user_change", args=[self.operador.id]))
        self.assertContains(tela, 'name="perfil-0-papel"')


@override_settings(STORAGES=STORAGES_TESTE)
class ConferenciaBase(FluxoBase):
    """Bipagem do Conferente por caixa, uma peça por leitura, às cegas:
    físico × XML com faltas, sobras e produtos fora do XML ou do cadastro."""

    def setUp(self):
        super().setUp()
        self.conferente = User.objects.create_user("conf", password="x")
        self.operador = User.objects.create_user("oper", password="x")
        PerfilUsuario.objects.create(usuario=self.conferente, papel="CONFERENTE")
        PerfilUsuario.objects.create(usuario=self.operador, papel="OPERADOR")
        # Aprovada: SKU1 x2, SKU2 x2, SKU3 x3. XML: SKU1 x2, SKU2 x2 (SKU3 fora).
        self.devolucao = self.aprovada()
        self.importar(self.devolucao, nota([("84263701", 2), ("084263702", 2)], "90"))
        self.client.force_login(self.conferente)

    def url(self, nome, *args):
        return reverse(nome, args=[self.devolucao.id, *args])

    def bipar_cd(self, codigo, vezes=1, **extra):
        for _ in range(vezes):
            resposta = self.client.post(
                self.url("bipar_peca"), {"codigo": codigo, **extra}, follow=True
            )
        return resposta

    def encerrar(self):
        return self.client.post(self.url("bipar_peca"), {"acao": "encerrar"}, follow=True)

    def iniciar(self, caixa="CCG0000001"):
        self.client.post(self.url("iniciar_conferencia"))
        if caixa:
            self.bipar_cd(caixa)
        from .models import ConferenciaFisica
        return ConferenciaFisica.objects.get(devolucao=self.devolucao)

    def linhas(self):
        """O Operador vê o físico × XML (o Conferente confere às cegas)."""
        self.client.force_login(self.operador)
        tela = self.client.get(self.url("conferencia"))
        self.client.force_login(self.conferente)
        return {
            (linha["sku"] or linha["ean"]): linha for linha in tela.context["linhas"]
        }



@override_settings(STORAGES=STORAGES_TESTE)
class ConferenciaFisicaTests(ConferenciaBase):

    def test_lista_mostra_devolucoes_com_xml(self):
        tela = self.client.get(reverse("lista_conferencia"))
        self.assertContains(tela, self.devolucao.codigo_processo)
        self.assertContains(tela, "A conferir")

    def test_bipagem_soma_e_compara_com_o_xml(self):
        conferencia = self.iniciar()
        self.devolucao.refresh_from_db()
        self.assertEqual(self.devolucao.status, "CONFERENCIA")
        self.assertEqual(conferencia.conferente, self.conferente)

        self.bipar_cd("7799247047281")          # SKU1: 1 de 2 -> falta
        self.bipar_cd("7799247047282", 3)       # SKU2: 3 de 2 -> sobra
        self.bipar_cd("7799247047283")          # SKU3: não está no XML
        self.bipar_cd("0000000000000")          # EAN fora do cadastro

        linhas = self.linhas()
        self.assertEqual(
            (linhas["84263701"]["faturada"], linhas["84263701"]["recebida"],
             linhas["84263701"]["resultado"]),
            (2, 1, "FALTA"),
        )
        self.assertEqual(linhas["84263702"]["resultado"], "SOBRA")
        self.assertEqual(linhas["84263702"]["diferenca"], 1)
        self.assertEqual(linhas["84263703"]["resultado"], "NAO_FATURADO")
        self.assertEqual(linhas["0000000000000"]["resultado"], "NAO_IDENTIFICADO")

        self.bipar_cd("7799247047281")
        self.assertEqual(self.linhas()["84263701"]["resultado"], "OK")

    def test_sem_botao_bipar_visivel_e_registro_automatico(self):
        self.iniciar()
        tela = self.client.get(self.url("conferencia"))
        self.assertContains(tela, 'data-bipagem-auto="ean caixa"')
        self.assertNotContains(tela, '<button class="btn" type="submit">Bipar</button>')
        # O botão padrão (Enter sem JavaScript) vem antes do Encerrar caixa.
        html = tela.content.decode()
        self.assertLess(
            html.index('class="visualmente-oculto" type="submit"'),
            html.index('value="encerrar"'),
        )
        self.client.force_login(self.admin)
        solicitacao = self.abrir()
        tela = self.client.get(reverse("adicionar_item_solicitacao", args=[solicitacao.id]))
        self.assertContains(tela, 'data-bipagem-auto="ean"')

    def test_cada_bipada_e_uma_peca_mesmo_com_quantidade_digitada(self):
        conferencia = self.iniciar()
        self.bipar_cd("7799247047281", quantidade=5)
        self.assertEqual(conferencia.itens.get().quantidade_recebida, 1)
        tela = self.client.get(self.url("conferencia"))
        self.assertNotContains(tela, 'name="quantidade"')

    def test_tirar_uma_peca(self):
        conferencia = self.iniciar()
        self.bipar_cd("7799247047281", 2)
        item = conferencia.itens.get()
        self.client.post(self.url("remover_peca_conferencia", item.id))
        item.refresh_from_db()
        self.assertEqual(item.quantidade_recebida, 1)
        self.client.post(self.url("remover_peca_conferencia", item.id))
        self.assertFalse(conferencia.itens.exists())

    def test_concluir_grava_resultado_e_faltas(self):
        conferencia = self.iniciar()
        self.bipar_cd("7799247047281", 2)       # SKU1 ok; SKU2 não chegou
        resposta = self.client.post(self.url("concluir_conferencia"), follow=True)
        # Às cegas também no fim: o Conferente não vê se houve divergência.
        self.assertContains(resposta, "O Operador analisa o resultado")
        self.assertNotContains(resposta, "divergência")
        conferencia.refresh_from_db()
        self.assertEqual(
            (conferencia.status, conferencia.resultado, conferencia.concluida_por),
            ("CONCLUIDA", "DIVERGENTE", self.conferente),
        )
        falta = conferencia.itens.get(sku="84263702")
        self.assertEqual(
            (falta.quantidade_recebida, falta.quantidade_faturada, falta.resultado),
            (0, 2, "FALTA"),
        )
        self.assertEqual(falta.quantidade_divergente, -2)
        self.assertEqual(conferencia.itens.get(sku="84263701").resultado, "OK")

        # Concluída: não bipa mais, e a tela mostra o que foi gravado,
        # mesmo que o XML seja trocado depois.
        self.assertContains(self.bipar_cd("7799247047281"), "já foi concluída")
        self.client.force_login(self.operador)
        self.importar(self.devolucao, nota([("84263701", 9)], "90"))
        self.client.force_login(self.conferente)
        self.assertEqual(self.linhas()["84263701"]["faturada"], 2)

    def test_concluir_sem_divergencia_pelo_administrador(self):
        self.client.force_login(self.admin)
        conferencia = self.iniciar()
        self.bipar_cd("7799247047281", 2)
        self.bipar_cd("7799247047282", 2)
        resposta = self.client.post(self.url("concluir_conferencia"), follow=True)
        self.assertContains(resposta, "sem divergência")
        conferencia.refresh_from_db()
        self.assertEqual(conferencia.resultado, "OK")

    def test_nao_conclui_sem_bipar(self):
        conferencia = self.iniciar()
        resposta = self.client.post(self.url("concluir_conferencia"), follow=True)
        self.assertContains(resposta, "Bipe ao menos uma peça")
        conferencia.refresh_from_db()
        self.assertEqual(conferencia.status, "EM_ANDAMENTO")

    def test_sem_xml_nao_inicia(self):
        from .models import ConferenciaFisica
        self.client.force_login(self.admin)
        outra = self.aprovada()
        self.client.force_login(self.conferente)
        resposta = self.client.post(
            reverse("iniciar_conferencia", args=[outra.id]), follow=True
        )
        self.assertContains(resposta, "ainda não tem XML")
        self.assertFalse(ConferenciaFisica.objects.filter(devolucao=outra).exists())

    def test_leituras_invalidas(self):
        conferencia = self.iniciar()
        self.assertContains(self.bipar_cd(""), "Leia ou digite o código")
        self.assertContains(self.bipar_cd("7" * 21), "grande demais")
        Produto.objects.create(sku="99", ean="7799247047281", familia="X")
        self.assertContains(self.bipar_cd("7799247047281"), "mais de um SKU")
        self.assertFalse(conferencia.itens.exists())

    def test_quem_confere_quem_ve_e_quem_nao_entra(self):
        conferencia = self.iniciar()
        loja = User.objects.create_user("lojista", password="x")
        PerfilUsuario.objects.create(usuario=loja, loja=self.loja)

        # Loja não entra.
        self.client.force_login(loja)
        for url in (reverse("lista_conferencia"), self.url("conferencia")):
            self.assertRedirects(self.client.get(url), reverse("home"))
        self.assertNotContains(self.client.get(reverse("home")), 'href="/conferencia/"')

        # Operador vê (para analisar e ajustar), mas não bipa.
        self.client.force_login(self.operador)
        self.assertEqual(self.client.get(self.url("conferencia")).status_code, 200)
        self.assertContains(self.client.get(reverse("home")), 'href="/conferencia/"')

        for usuario in (self.operador, loja):
            self.client.force_login(usuario)
            self.client.post(self.url("bipar_peca"), {"codigo": "7799247047281"})
        self.assertFalse(conferencia.itens.exists())

        self.client.force_login(self.admin)
        self.bipar_cd("7799247047281")
        self.assertTrue(conferencia.itens.exists())

    def test_atalhos_para_o_conferente(self):
        self.assertContains(self.client.get(reverse("home")), 'href="/conferencia/"')
        tela = self.client.get(reverse("visualizar_devolucao", args=[self.devolucao.id]))
        self.assertContains(tela, "Conferir no CD", count=1)
        html = tela.content.decode()
        # O Conferente vê só que a nota chegou (quadro Nota fiscal).
        self.assertGreater(html.index("Conferir no CD"), html.index("Nota fiscal (XML)"))


@override_settings(STORAGES=STORAGES_TESTE)
class CaixasAjusteECegoTests(ConferenciaBase):
    """Etiqueta de caixa (volume/BIN), ajuste forçado do Operador e
    recebimento às cegas."""

    def caixas(self, conferencia):
        return {c.etiqueta: c for c in conferencia.volumes.all()}

    def test_sem_caixa_aberta_nao_bipa_peca(self):
        conferencia = self.iniciar(caixa=None)
        resposta = self.bipar_cd("7799247047281")
        self.assertContains(resposta, "Nenhuma caixa aberta")
        self.assertFalse(conferencia.itens.exists())

    def test_caixa_por_caixa(self):
        conferencia = self.iniciar("ccg0000001")   # minúscula vira maiúscula
        self.bipar_cd("7799247047281", 2)

        resposta = self.bipar_cd("CCG0000002")
        self.assertContains(resposta, "A caixa CCG0000001 ainda está aberta")

        self.assertContains(self.encerrar(), "Caixa CCG0000001 encerrada")
        self.bipar_cd("CCG0000002")
        self.bipar_cd("7799247047281")
        self.bipar_cd("7799247047282", 2)

        caixas = self.caixas(conferencia)
        self.assertEqual(caixas["CCG0000001"].status, "ENCERRADA")
        self.assertEqual(caixas["CCG0000001"].encerrada_por, self.conferente)
        self.assertEqual(caixas["CCG0000002"].status, "ABERTA")
        self.assertEqual(
            sorted((i.volume.etiqueta, i.sku, i.quantidade_recebida)
                   for i in conferencia.itens.select_related("volume")),
            [("CCG0000001", "84263701", 2), ("CCG0000002", "84263701", 1),
             ("CCG0000002", "84263702", 2)],
        )

        # O Operador vê o total por SKU e em que caixas ele está.
        linhas = self.linhas()
        self.assertEqual(linhas["84263701"]["recebida"], 3)
        self.assertEqual(linhas["84263701"]["caixas"], ["CCG0000001", "CCG0000002"])
        self.assertEqual(linhas["84263702"]["caixas"], ["CCG0000002"])

        # Etiqueta já usada não abre de novo; Reabrir continua nela.
        self.encerrar()
        self.assertContains(self.bipar_cd("CCG0000001"), "já foi bipada nesta conferência")
        self.client.post(self.url("reabrir_caixa", caixas["CCG0000001"].id))
        self.bipar_cd("7799247047281")
        self.assertEqual(
            conferencia.itens.get(volume=caixas["CCG0000001"]).quantidade_recebida, 3
        )

    def test_formato_da_etiqueta(self):
        conferencia = self.iniciar(caixa=None)
        for invalida in ("CCG00001", "CCG00000001", "CC0000001", "CCGG000001",
                         "CCG000000A", "C1G0000001", "CCG-000001", "7799247047281X"):
            with self.subTest(invalida):
                resposta = self.bipar_cd(invalida)
                self.assertContains(resposta, "inválida: a etiqueta da caixa tem 3 letras")
        self.assertFalse(conferencia.volumes.exists())
        self.assertFalse(conferencia.itens.exists())

        # Só números continua sendo peça (sem caixa aberta, é recusada).
        self.assertContains(self.bipar_cd("7799247047281"), "Nenhuma caixa aberta")

        self.bipar_cd(" ccg0000001 ")           # espaços e minúsculas: aceita
        self.assertEqual(conferencia.volumes.get().etiqueta, "CCG0000001")

    def test_caixa_vazia_e_descartada_ao_encerrar(self):
        conferencia = self.iniciar("CCG0000009")
        self.assertContains(self.encerrar(), "estava vazia e foi descartada")
        self.assertFalse(conferencia.volumes.exists())
        self.bipar_cd("CCG0000009")
        self.assertTrue(conferencia.volumes.filter(etiqueta="CCG0000009").exists())

    def test_concluir_encerra_a_caixa_aberta(self):
        conferencia = self.iniciar()
        self.bipar_cd("7799247047281", 2)
        self.client.post(self.url("concluir_conferencia"))
        self.assertEqual(conferencia.volumes.get().status, "ENCERRADA")

    def test_recebimento_as_cegas(self):
        conferencia = self.iniciar()
        self.bipar_cd("7799247047281")

        tela = self.client.get(self.url("conferencia"))
        self.assertNotIn("linhas", tela.context)
        for texto in ("Físico × XML", "Faturada", "faturada", "Falta", "Ajuste forçado"):
            self.assertNotContains(tela, texto)
        self.assertContains(tela, "CCG0000001")

        por_tras = self.client.post(
            self.url("bipar_peca"), {"codigo": "7799247047281"}, HTTP_X_BIPAGEM="1"
        )
        self.assertNotContains(por_tras, "Faturada")

        quantidade = '<th class="centro">Quantidade</th>'
        devolucao = self.client.get(reverse("visualizar_devolucao", args=[self.devolucao.id]))
        solicitacao = self.client.get(reverse(
            "visualizar_solicitacao", args=[self.devolucao.solicitacao_origem_id]
        ))
        for pagina in (devolucao, solicitacao):
            self.assertNotContains(pagina, quantidade)
        self.assertNotContains(devolucao, "Qtd. XML")

        # O Operador vê tudo.
        self.client.force_login(self.operador)
        tela = self.client.get(self.url("conferencia"))
        self.assertContains(tela, "Físico × XML")
        self.assertContains(tela, "Ajuste forçado")
        devolucao = self.client.get(reverse("visualizar_devolucao", args=[self.devolucao.id]))
        self.assertContains(devolucao, quantidade)

        # Concluída: o Conferente não vê o resultado (com/sem divergência).
        self.client.force_login(self.conferente)
        self.client.post(self.url("concluir_conferencia"))
        conferencia.refresh_from_db()
        self.assertEqual(conferencia.resultado, "DIVERGENTE")
        for pagina in (
            self.client.get(self.url("conferencia")),
            self.client.get(reverse("lista_conferencia")),
            self.client.get(reverse("visualizar_devolucao", args=[self.devolucao.id])),
        ):
            self.assertNotContains(pagina, "Com divergência")

    def ajustar(self, caixa, ean, quantidade, motivo=""):
        return self.client.post(self.url("ajustar_conferencia"), {
            "caixa": caixa.id, "ean": ean, "quantidade": quantidade, "motivo": motivo,
        }, follow=True)

    def test_ajuste_forcado_so_pelo_operador_e_registrado(self):
        from .models import AjusteConferencia

        conferencia = self.iniciar()
        self.bipar_cd("7799247047281")
        caixa = conferencia.volumes.get()

        # Conferente não ajusta.
        self.ajustar(caixa, "7799247047281", 50)
        self.assertEqual(conferencia.itens.get().quantidade_recebida, 1)
        self.assertFalse(AjusteConferencia.objects.exists())

        self.client.force_login(self.operador)
        resposta = self.ajustar(caixa, "7799247047281", 2, "Caixa recontada")
        self.assertContains(resposta, "1 → 2")
        self.assertEqual(conferencia.itens.get().quantidade_recebida, 2)
        ajuste = AjusteConferencia.objects.get()
        self.assertEqual(
            (ajuste.volume, ajuste.sku, ajuste.quantidade_anterior, ajuste.quantidade_nova,
             ajuste.ajustado_por, ajuste.motivo),
            (caixa, "84263701", 1, 2, self.operador, "Caixa recontada"),
        )
        self.assertIsNotNone(ajuste.ajustado_em)
        self.assertContains(self.client.get(self.url("conferencia")), "Caixa recontada")

        # Peça que não foi bipada entra pelo ajuste; zero tira a linha.
        self.ajustar(caixa, "7799247047282", 2)
        self.ajustar(caixa, "7799247047281", 0)
        self.assertEqual(
            list(conferencia.itens.values_list("sku", "quantidade_recebida")),
            [("84263702", 2)],
        )
        self.assertContains(self.ajustar(caixa, "7799247047282", 2), "já está com 2")
        self.assertContains(self.ajustar(caixa, "7799247047282", 10000), "Quantidade deve ser")
        self.assertEqual(AjusteConferencia.objects.count(), 3)

    def test_ajuste_depois_de_concluida_recalcula_o_resultado(self):
        conferencia = self.iniciar()
        self.bipar_cd("7799247047281", 2)
        self.bipar_cd("7799247047282")          # SKU2: 1 de 2 -> falta
        self.client.post(self.url("concluir_conferencia"))
        conferencia.refresh_from_db()
        self.assertEqual(conferencia.resultado, "DIVERGENTE")

        self.client.force_login(self.operador)
        self.ajustar(conferencia.volumes.get(), "7799247047282", 2, "Achada no fundo")
        conferencia.refresh_from_db()
        self.assertEqual((conferencia.status, conferencia.resultado), ("CONCLUIDA", "OK"))
        linhas = self.linhas()
        self.assertEqual((linhas["84263702"]["recebida"], linhas["84263702"]["resultado"]),
                         (2, "OK"))

    def test_bipada_rapida_com_muitas_caixas_e_pecas(self):
        """Consultas fixas por bipada: com 120 caixas e milhares de peças
        é o mesmo número que com uma caixa."""
        from .models import ItemConferencia, VolumeConferencia

        conferencia = self.iniciar(caixa=None)

        def bipada():
            with CaptureQueriesContext(connection) as consultas:
                resposta = self.client.post(
                    self.url("bipar_peca"), {"codigo": "7799247047281"}, HTTP_X_BIPAGEM="1"
                )
            self.assertEqual(resposta.status_code, 200)
            return len(consultas)

        self.bipar_cd("CCG0000000")
        bipada()
        poucas = bipada()

        self.encerrar()
        for n in range(1, 121):
            caixa = VolumeConferencia.objects.create(
                conferencia=conferencia, etiqueta=f"CCG{n:07d}", aberta_por=self.conferente,
                status="ENCERRADA",
            )
            ItemConferencia.objects.create(
                conferencia=conferencia, volume=caixa, sku="84263701",
                ean="7799247047281", quantidade_recebida=40,
            )
        self.bipar_cd("CCG0099999")
        bipada()
        muitas = bipada()

        self.assertEqual(muitas, poucas)
        self.assertLessEqual(muitas, 12)


@override_settings(STORAGES=STORAGES_TESTE)
class CorrecoesTestesDoDanTests(TestCase):
    """500 em Nova Solicitação, ordem das lojas e busca no campo Loja."""

    def setUp(self):
        for numero, nome in (
            ("19", "TM Shopping D"), ("2", "TM Centro"), ("20", "TM Itaquera"),
            ("21", "TM Mooca Plaza Shopping"), ("100", "TM Interior"),
        ):
            Loja.objects.create(numero_loja=numero, nome_loja=nome)
        self.admin = User.objects.create_superuser("dan", password="x")
        self.client.force_login(self.admin)

    def test_admin_com_perfil_loja_sem_loja_cria_solicitacao(self):
        """Superusuário salvo pelo admin com o inline vazio: papel Loja, sem loja."""
        PerfilUsuario.objects.create(usuario=self.admin, papel=PerfilUsuario.LOJA, loja=None)
        loja = Loja.objects.get(numero_loja="21")
        resposta = self.client.post(reverse("nova_solicitacao"), {
            "loja": loja.id, "motivo": "LOGISTICA", "observacao": "Teste",
        })
        solicitacao = SolicitacaoDevolucao.objects.get()
        self.assertRedirects(
            resposta, reverse("adicionar_item_solicitacao", args=[solicitacao.id])
        )

    def test_admin_sem_perfil_cria_solicitacao_como_o_dan(self):
        self.assertFalse(PerfilUsuario.objects.filter(usuario=self.admin).exists())
        loja = Loja.objects.get(numero_loja="21")
        resposta = self.client.post(reverse("nova_solicitacao"), {
            "loja": loja.id, "motivo": "LOGISTICA", "observacao": "Teste",
        })
        solicitacao = SolicitacaoDevolucao.objects.get()
        self.assertRedirects(
            resposta, reverse("adicionar_item_solicitacao", args=[solicitacao.id])
        )
        self.assertEqual(solicitacao.justificativa_reprovacao, "")

    def test_banco_preenche_colunas_novas_se_codigo_antigo_gravar(self):
        """A causa do 500: durante o deploy, o código anterior gravava sem
        as colunas novas obrigatórias. Agora o próprio banco as preenche."""
        from django.db import connection
        from django.utils import timezone

        loja = Loja.objects.get(numero_loja="21")
        devolucao = Devolucao.objects.create(
            codigo_processo="DEVLOG-0001", tipo="DEVLOG", loja=loja,
            data_solicitacao="2026-12-22", criado_por=self.admin,
        )
        agora = timezone.now()
        with connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO devolucoes_solicitacaodevolucao "
                "(codigo, loja_id, motivo, status, observacao, criado_por_id, criado_em) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                ["SOL-00099", loja.id, "LOGISTICA", "ABERTA", "Teste", self.admin.id, agora],
            )
            cursor.execute(
                "INSERT INTO devolucoes_itemxmlorigem "
                "(devolucao_id, numero_nf, sku, ean, cfop, quantidade, arquivo_xml, data_importacao) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                [devolucao.id, "10", "1", "2", "5202", 1, "nota.xml", agora],
            )
            cursor.execute(
                "INSERT INTO devolucoes_perfilusuario (usuario_id, loja_id) VALUES (%s, %s)",
                [User.objects.create_user("antigo").id, loja.id],
            )
        self.assertEqual(
            SolicitacaoDevolucao.objects.get(codigo="SOL-00099").justificativa_reprovacao, ""
        )
        self.assertEqual(ItemXMLOrigem.objects.get().chave_nota, "")
        self.assertEqual(PerfilUsuario.objects.get().papel, "LOJA")

    def test_lojas_em_ordem_numerica(self):
        esperado = ["2", "19", "20", "21", "100"]
        self.assertEqual(
            list(Loja.objects.values_list("numero_loja", flat=True)), esperado
        )
        tela = self.client.get(reverse("nova_solicitacao")).content.decode()
        posicoes = [tela.index(f">{n} - ") for n in esperado]
        self.assertEqual(posicoes, sorted(posicoes))
        lista = self.client.get(reverse("admin:devolucoes_loja_changelist")).content.decode()
        posicoes = [lista.index(f">{n}</a>") for n in esperado]
        self.assertEqual(posicoes, sorted(posicoes))

    def test_campo_loja_tem_busca(self):
        for nome in ("nova_solicitacao", "nova_devolucao"):
            self.assertContains(
                self.client.get(reverse(nome)),
                'data-busca="Buscar loja pelo número ou nome"',
            )


@override_settings(STORAGES=STORAGES_TESTE)
class BipagemRapidaTests(FluxoBase):
    """Bipada por trás (portal.js): uma ida ao servidor, sem recarregar a
    página, e um número fixo de consultas, qualquer que seja o tamanho da lista."""

    POR_TRAS = {"HTTP_X_BIPAGEM": "1"}

    def bipar_por_tras(self, solicitacao, produto):
        return self.client.post(
            reverse("adicionar_item_solicitacao", args=[solicitacao.id]),
            {"ean": f"779924704728{produto}"}, **self.POR_TRAS,
        )

    def test_solicitacao_responde_a_tela_atualizada_sem_redirecionar(self):
        solicitacao = self.abrir()
        self.bipar_por_tras(solicitacao, 1)
        resposta = self.bipar_por_tras(solicitacao, 1)
        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, "Produto 84263701 adicionado.")
        self.assertContains(resposta, 'data-bipagem-area="itens"')
        self.assertContains(resposta, "data-bipagem")
        self.assertEqual(resposta.context["total_quantidade"], 2)
        # O campo volta vazio para a próxima leitura.
        self.assertFalse(resposta.context["form"].is_bound)

    def test_solicitacao_sem_o_cabecalho_continua_redirecionando(self):
        solicitacao = self.abrir()
        resposta = self.bipar(solicitacao, 1)
        self.assertEqual(resposta.status_code, 302)

    def test_ean_nao_encontrado_por_tras_mostra_a_mensagem(self):
        solicitacao = self.abrir()
        resposta = self.client.post(
            reverse("adicionar_item_solicitacao", args=[solicitacao.id]),
            {"ean": "0000000000000"}, **self.POR_TRAS,
        )
        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, "EAN não encontrado.")

    def test_solicitacao_ja_enviada_redireciona_mesmo_por_tras(self):
        solicitacao = self.em_analise()
        resposta = self.bipar_por_tras(solicitacao, 1)
        self.assertRedirects(resposta, reverse("visualizar_solicitacao", args=[solicitacao.id]))

    def test_consultas_da_bipada_nao_crescem_com_a_lista(self):
        from .models import FotoItemSolicitacao, ItemSolicitacao

        solicitacao = self.abrir("LOGISTICA")
        self.bipar(solicitacao, 1)
        with CaptureQueriesContext(connection) as poucos:
            self.bipar_por_tras(solicitacao, 1)

        for i in range(4, 34):
            produto = Produto.objects.create(sku=f"9{i:07d}", ean=f"78900000{i:05d}", familia="X")
            item = ItemSolicitacao.objects.create(solicitacao=solicitacao, produto=produto)
            FotoItemSolicitacao.objects.create(item_solicitacao=item, foto=foto())
        with CaptureQueriesContext(connection) as muitos:
            resposta = self.bipar_por_tras(solicitacao, 1)

        self.assertEqual(len(muitos), len(poucos))
        self.assertLessEqual(len(muitos), 10)
        self.assertContains(resposta, "1\n                            foto(s)")

    def iniciar_com_caixa(self, numero):
        devolucao = self.aprovada()
        self.importar(devolucao, nota([("84263701", 2)], numero))
        self.client.post(reverse("iniciar_conferencia", args=[devolucao.id]))
        url = reverse("bipar_peca", args=[devolucao.id])
        self.client.post(url, {"codigo": "CCG0000001"})
        return devolucao, url

    def test_conferencia_por_tras_responde_so_a_caixa_atualizada(self):
        devolucao, url = self.iniciar_com_caixa("91")
        self.client.post(url, {"codigo": "7799247047281"}, **self.POR_TRAS)

        with CaptureQueriesContext(connection) as consultas:
            resposta = self.client.post(url, {"codigo": "7799247047281"}, **self.POR_TRAS)

        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, "SKU 84263701: +1 peça.")
        self.assertContains(resposta, 'data-bipagem-area="caixa"')
        self.assertContains(resposta, "2 peças nesta caixa")
        # A bipada não recalcula o resto da tela (caixas, físico × XML).
        self.assertNotContains(resposta, 'data-bipagem-area="caixas"')
        self.assertNotIn("linhas", resposta.context)
        self.assertLessEqual(len(consultas), 12)

    def test_conferencia_concluida_por_tras_volta_sem_o_formulario(self):
        devolucao, url = self.iniciar_com_caixa("92")
        self.client.post(url, {"codigo": "7799247047281"})
        self.client.post(reverse("concluir_conferencia", args=[devolucao.id]))

        resposta = self.client.post(url, {"codigo": "7799247047281"}, **self.POR_TRAS)
        self.assertContains(resposta, "Esta conferência já foi concluída.")
        # Sem o formulário de bipagem, o portal.js recarrega a página.
        self.assertNotContains(resposta, "data-bipagem>")


@override_settings(STORAGES=STORAGES_TESTE)
class DivergenciasTresViasTests(ConferenciaBase):
    """Etiqueta de caixa única entre recebimentos e a análise
    solicitado × fiscal (XML) × físico (bipado)."""

    def test_etiqueta_nao_repete_em_outro_recebimento(self):
        self.iniciar("CCG0000001")
        self.bipar_cd("7799247047281")
        self.encerrar()
        self.client.force_login(self.admin)
        outra = self.aprovada()
        self.importar(outra, nota([("84263701", 2)], "91"))
        self.client.force_login(self.conferente)
        self.client.post(reverse("iniciar_conferencia", args=[outra.id]))
        resposta = self.client.post(
            reverse("bipar_peca", args=[outra.id]), {"codigo": "CCG0000001"}, follow=True
        )
        self.assertContains(resposta, "já foi usada no recebimento")
        self.assertContains(resposta, self.devolucao.codigo_processo)
        self.assertFalse(outra.conferencia.volumes.exists())
        resposta = self.client.post(
            reverse("bipar_peca", args=[outra.id]), {"codigo": "CCG0000002"}, follow=True
        )
        self.assertTrue(outra.conferencia.volumes.filter(etiqueta="CCG0000002").exists())

    def test_mesma_etiqueta_na_mesma_conferencia_pede_reabrir(self):
        self.iniciar("CCG0000001")
        self.bipar_cd("7799247047281")
        self.encerrar()
        self.assertContains(self.bipar_cd("CCG0000001"), "use Reabrir")

    def test_detalhe_mostra_onde_esta_a_falha(self):
        # Solicitado: SKU1 x2, SKU2 x2, SKU3 x3. XML: SKU1 x2, SKU2 x2.
        self.iniciar("CCG0000001")
        self.bipar_cd("7799247047281", 2)
        self.bipar_cd("7799247047282", 1)
        self.client.force_login(self.operador)
        resposta = self.client.get(reverse("divergencias_devolucao", args=[self.devolucao.id]))
        linhas = {l["sku"]: l for l in resposta.context["analise"]["linhas"]}
        self.assertEqual(
            (linhas["84263701"]["solicitado"], linhas["84263701"]["fiscal"], linhas["84263701"]["fisico"]),
            (2, 2, 2),
        )
        self.assertFalse(linhas["84263701"]["falha_nota"] or linhas["84263701"]["falha_fisico"])
        self.assertEqual(linhas["84263701"]["caixas"], ["CCG0000001"])
        self.assertTrue(linhas["84263702"]["falha_fisico"])
        self.assertFalse(linhas["84263702"]["falha_nota"])
        self.assertTrue(linhas["84263703"]["falha_nota"])
        self.assertEqual(linhas["84263703"]["fiscal"], 0)
        self.assertEqual(resposta.context["analise"]["situacao"], "DIVERGENTE")

    def test_lista_filtra_por_situacao_busca_e_loja(self):
        self.client.force_login(self.operador)
        url = reverse("analisar_divergencias")
        codigo = self.devolucao.codigo_processo
        self.assertContains(self.client.get(url), codigo)
        self.assertContains(self.client.get(url, {"situacao": "DIVERGENTE"}), codigo)
        self.assertNotContains(self.client.get(url, {"situacao": "OK"}), codigo)
        self.assertContains(self.client.get(url, {"q": codigo}), codigo)
        self.assertContains(self.client.get(url, {"q": "1"}), codigo)
        self.assertNotContains(self.client.get(url, {"q": "nada-disso"}), codigo)
        self.assertContains(self.client.get(url, {"loja": self.loja.id}), codigo)
        outra = Loja.objects.create(numero_loja="2", nome_loja="Loja 2")
        self.assertNotContains(self.client.get(url, {"loja": outra.id}), codigo)
        self.assertContains(self.client.get(url, {"de": "x", "ate": "2999-01-01"}), codigo)
        self.assertNotContains(self.client.get(url, {"de": "2999-01-01"}), codigo)

    def test_conferente_e_loja_nao_abrem(self):
        for usuario in (self.conferente, self.comum):
            self.client.force_login(usuario)
            for url in (
                reverse("analisar_divergencias"),
                reverse("divergencias_devolucao", args=[self.devolucao.id]),
            ):
                with self.subTest(usuario=usuario.username, url=url):
                    self.assertEqual(self.client.get(url).status_code, 302)



@override_settings(STORAGES=STORAGES_TESTE)
class NovaCargaDeXMLTests(ConferenciaBase):
    """Depois da primeira nota: complementar (soma) ou substituir (troca,
    com a antiga guardada), com justificativa, quem e quando, e tudo
    recalculado na hora, inclusive a conferência já concluída."""

    def setUp(self):
        super().setUp()
        self.client.force_login(self.operador)

    def fiscal(self):
        from .models import ItemXMLOrigem
        return dict(
            ItemXMLOrigem.objects.filter(devolucao=self.devolucao)
            .values_list("sku").annotate(total=Sum("quantidade"))
        )

    def concluir_no_cd(self):
        # Bipou o solicitado inteiro: SKU1 x2, SKU2 x2, SKU3 x3 (SKU3 fora do XML).
        self.client.force_login(self.conferente)
        self.iniciar()
        self.bipar_cd("7799247047281", 2)
        self.bipar_cd("7799247047282", 2)
        self.bipar_cd("7799247047283", 3)
        self.client.post(self.url("concluir_conferencia"))
        self.client.force_login(self.operador)
        from .models import ConferenciaFisica
        return ConferenciaFisica.objects.get(devolucao=self.devolucao)

    def test_primeira_carga_fica_no_historico_com_o_xml(self):
        from .models import ImportacaoXML
        carga = ImportacaoXML.objects.get(devolucao=self.devolucao)
        self.assertEqual(carga.modo, "INICIAL")
        self.assertEqual(carga.importado_por, self.admin)
        self.assertEqual(carga.pecas_depois, 4)
        nota_guardada = carga.notas.get()
        self.assertIn("<nNF>90</nNF>", nota_guardada.conteudo)
        baixar = self.client.get(reverse("baixar_nota_xml", args=[nota_guardada.id]))
        self.assertEqual(baixar.status_code, 200)
        self.assertIn(b"<nNF>90</nNF>", baixar.content)
        self.assertIn("attachment", baixar["Content-Disposition"])

    def test_exige_modo_e_justificativa(self):
        tela = self.client.get(reverse("importar_xml_devolucao", args=[self.devolucao.id]))
        self.assertContains(tela, "Nota complementar")
        self.assertContains(tela, "Substituir nota")
        self.assertContains(tela, "Notas atuais desta devolução")
        self.assertContains(
            self.importar(self.devolucao, nota([("84263703", 3)], "91")), "Escolha se o XML"
        )
        self.assertContains(
            self.importar(self.devolucao, nota([("84263703", 3)], "91"), modo="COMPLEMENTAR",
                          justificativa="   "),
            "Escreva a justificativa",
        )
        self.assertEqual(self.fiscal(), {"84263701": 2, "84263702": 2})
        self.assertEqual(self.devolucao.importacoes_xml.count(), 1)

    def test_complementar_soma_ao_fiscal(self):
        resposta = self.importar(
            self.devolucao, nota([("84263703", 3), ("84263701", 1)], "91"),
            modo="COMPLEMENTAR", justificativa="Faltou o SKU3 na primeira nota",
        )
        self.assertContains(resposta, "Nota complementar somada ao fiscal")
        self.assertContains(resposta, "4 → 8 peças")
        self.assertEqual(self.fiscal(), {"84263701": 3, "84263702": 2, "84263703": 3})
        carga = self.devolucao.importacoes_xml.first()
        self.assertEqual(
            (carga.modo, carga.importado_por, carga.pecas_antes, carga.pecas_depois),
            ("COMPLEMENTAR", self.operador, 4, 8),
        )
        self.assertContains(resposta, "Histórico do XML")
        self.assertContains(resposta, "Faltou o SKU3 na primeira nota")

    def test_complementar_recusa_nota_que_ja_esta(self):
        resposta = self.importar(
            self.devolucao, nota([("84263701", 9)], "90"),
            modo="COMPLEMENTAR", justificativa="x",
        )
        self.assertContains(resposta, "use Substituir nota")
        self.assertEqual(self.fiscal(), {"84263701": 2, "84263702": 2})

    def test_substituir_guarda_a_nota_antiga(self):
        from .models import NotaXML
        resposta = self.importar(
            self.devolucao, nota([("84263701", 2), ("84263702", 2), ("84263703", 3)], "92"),
            modo="SUBSTITUICAO", justificativa="Nota cancelada e reemitida",
        )
        self.assertContains(resposta, "a anterior ficou no histórico")
        self.assertEqual(self.fiscal(), {"84263701": 2, "84263702": 2, "84263703": 3})
        antiga = NotaXML.objects.get(devolucao=self.devolucao, numero_nf="90")
        self.assertFalse(antiga.ativa)
        self.assertEqual(antiga.substituida_por.justificativa, "Nota cancelada e reemitida")
        self.assertIn("<nNF>90</nNF>", antiga.conteudo)
        self.assertEqual(
            self.client.get(reverse("baixar_nota_xml", args=[antiga.id])).status_code, 200
        )
        self.assertContains(resposta, "Saiu: NF 90")
        self.assertContains(resposta, "substituída")

    def test_substituir_nota_de_antes_do_historico(self):
        from .models import ImportacaoXML, NotaXML
        # Carga feita antes do histórico existir: sem registro guardado.
        NotaXML.objects.filter(devolucao=self.devolucao).delete()
        ImportacaoXML.objects.filter(devolucao=self.devolucao).delete()
        self.importar(
            self.devolucao, nota([("84263701", 5)], "93"),
            modo="SUBSTITUICAO", justificativa="Troca",
        )
        antiga = NotaXML.objects.get(devolucao=self.devolucao, numero_nf="90")
        self.assertEqual(antiga.conteudo, "")
        self.assertEqual(antiga.pecas, 4)
        self.assertEqual(
            sorted((item["sku"], item["quantidade"]) for item in antiga.itens),
            [("84263701", 2), ("84263702", 2)],
        )
        resposta = self.client.get(reverse("visualizar_devolucao", args=[self.devolucao.id]))
        self.assertContains(resposta, "carga anterior ao histórico")
        self.assertEqual(
            self.client.get(reverse("baixar_nota_xml", args=[antiga.id])).status_code, 404
        )

    def test_recalcula_a_conferencia_concluida_sem_rebipar(self):
        conferencia = self.concluir_no_cd()
        self.assertEqual(conferencia.resultado, "DIVERGENTE")  # SKU3 veio sem nota
        pecas = conferencia.itens.filter(quantidade_recebida__gt=0).count()

        resposta = self.importar(
            self.devolucao, nota([("84263703", 3)], "91"),
            modo="COMPLEMENTAR", justificativa="Nota do SKU3",
        )
        self.assertContains(resposta, "sem refazer a bipagem")
        conferencia.refresh_from_db()
        self.assertEqual(conferencia.status, "CONCLUIDA")
        self.assertEqual(conferencia.resultado, "OK")
        self.assertEqual(conferencia.itens.filter(quantidade_recebida__gt=0).count(), pecas)
        self.assertEqual(
            set(conferencia.itens.values_list("resultado", flat=True)), {"OK"}
        )

        detalhe = self.client.get(reverse("divergencias_devolucao", args=[self.devolucao.id]))
        self.assertEqual(detalhe.context["analise"]["situacao"], "OK")

        # Substituir por uma nota menor volta a divergir, também na hora.
        self.importar(
            self.devolucao, nota([("84263701", 2), ("84263702", 2), ("84263703", 1)], "94"),
            modo="SUBSTITUICAO", justificativa="Nota reemitida",
        )
        conferencia.refresh_from_db()
        self.assertEqual(conferencia.resultado, "DIVERGENTE")
        detalhe = self.client.get(reverse("divergencias_devolucao", args=[self.devolucao.id]))
        linhas = {l["sku"]: l for l in detalhe.context["analise"]["linhas"]}
        self.assertEqual(
            (linhas["84263703"]["solicitado"], linhas["84263703"]["fiscal"], linhas["84263703"]["fisico"]),
            (3, 1, 3),
        )

    def test_conferente_nao_ve_historico_nem_baixa(self):
        from .models import NotaXML
        self.importar(
            self.devolucao, nota([("84263703", 3)], "91"),
            modo="COMPLEMENTAR", justificativa="Nota do SKU3",
        )
        self.client.force_login(self.conferente)
        tela = self.client.get(reverse("visualizar_devolucao", args=[self.devolucao.id]))
        self.assertNotContains(tela, "Histórico do XML")
        nota_guardada = NotaXML.objects.filter(devolucao=self.devolucao).first()
        self.assertEqual(
            self.client.get(reverse("baixar_nota_xml", args=[nota_guardada.id])).status_code, 302
        )

    def test_devolucao_com_historico_pode_ser_apagada(self):
        self.importar(
            self.devolucao, nota([("84263701", 2)], "95"),
            modo="SUBSTITUICAO", justificativa="Troca",
        )
        from .models import ConferenciaFisica, NotaXML
        ConferenciaFisica.objects.filter(devolucao=self.devolucao).delete()
        self.devolucao.delete()
        self.assertFalse(NotaXML.objects.exists())


@override_settings(STORAGES=STORAGES_TESTE, AVISOS_EMAIL_SENHA="")
class EtapaFinanceiroTests(ConferenciaBase):
    """Depois da conferência: a menos → nota BSG; a mais → complementar;
    sem pendência → pronta; Operador envia ao financeiro (com aviso por
    e-mail) e o contas a receber (admin) marca o encontro de contas."""

    # Aprovada: SKU1 x2, SKU2 x2, SKU3 x3. XML: SKU1 x2, SKU2 x2.
    EAN = {1: "7799247047281", 2: "7799247047282", 3: "7799247047283"}

    def concluir_com(self, **pecas):
        self.client.force_login(self.conferente)
        self.iniciar()
        for produto, vezes in pecas.items():
            self.bipar_cd(self.EAN[int(produto[-1])], vezes)
        self.client.post(self.url("concluir_conferencia"))
        self.client.force_login(self.operador)
        self.devolucao.refresh_from_db()
        return self.devolucao.status

    def tela(self, usuario=None):
        if usuario:
            self.client.force_login(usuario)
        return self.client.get(reverse("visualizar_devolucao", args=[self.devolucao.id]))

    def enviar(self):
        with self.captureOnCommitCallbacks(execute=True):
            resposta = self.client.post(
                reverse("enviar_ao_financeiro", args=[self.devolucao.id]), follow=True
            )
        self.devolucao.refresh_from_db()
        return resposta

    def decidir(self, seguir="sim", observacao="", usuario=None):
        if usuario:
            self.client.force_login(usuario)
        resposta = self.client.post(
            reverse("decidir_ajuste", args=[self.devolucao.id]),
            {"seguir": seguir, "observacao": observacao}, follow=True,
        )
        self.devolucao.refresh_from_db()
        return resposta

    def nota_bsg(self, itens=(("84263702", 1),), numero="500"):
        return self.client.post(
            reverse("anexar_nota_bsg", args=[self.devolucao.id]),
            {"arquivo_xml": nota(list(itens), numero, nome=f"bsg{numero}.xml", chave=f"NFeBSG{numero}")},
            follow=True,
        )

    def test_conferencia_exata_fica_pronta_e_conferente_nao_ve_a_etapa(self):
        self.assertEqual(self.concluir_com(sku1=2, sku2=2), "PRONTA_FINANCEIRO")
        self.assertContains(self.tela(), "Enviar ao financeiro")
        tela = self.tela(self.conferente)
        self.assertNotContains(tela, "Pronta para o financeiro")
        self.assertNotContains(tela, "Enviar ao financeiro")
        self.assertContains(tela, "Conferida")
        lista = self.client.get(reverse("lista_conferencia"))
        self.assertNotContains(lista, "Pronta para o financeiro")

    def test_a_menos_aguarda_a_nota_da_bsg(self):
        from .models import ItemXMLOrigem, NotaBSG
        self.assertEqual(self.concluir_com(sku1=2, sku2=1), "AG_DECISAO_AJUSTE")
        self.decidir("sim")
        self.assertEqual(self.devolucao.status, "AG_NOTA_BSG")
        tela = self.tela()
        self.assertContains(tela, "1 peça a menos")
        self.assertContains(tela, "Anexar nota da BSG")

        self.enviar()
        self.assertEqual(self.devolucao.status, "AG_NOTA_BSG")

        ruim = self.client.post(
            reverse("anexar_nota_bsg", args=[self.devolucao.id]),
            {"arquivo_xml": SimpleUploadedFile("x.xml", b"<quebrado")}, follow=True,
        )
        self.assertContains(ruim, "não é um XML válido")

        fiscal_antes = ItemXMLOrigem.objects.filter(devolucao=self.devolucao).count()
        resposta = self.nota_bsg()
        self.assertContains(resposta, "Nota da BSG 500 anexada")
        self.devolucao.refresh_from_db()
        self.assertEqual(self.devolucao.status, "PRONTA_FINANCEIRO")
        self.assertEqual(ItemXMLOrigem.objects.filter(devolucao=self.devolucao).count(), fiscal_antes)

        self.assertContains(self.nota_bsg(), "já está anexada")
        guardada = NotaBSG.objects.get(devolucao=self.devolucao)
        self.assertEqual((guardada.pecas, guardada.anexada_por), (1, self.operador))
        baixar = self.client.get(reverse("baixar_nota_bsg", args=[guardada.id]))
        self.assertIn(b"<nNF>500</nNF>", baixar.content)

    def test_a_mais_aguarda_a_complementar(self):
        self.assertEqual(self.concluir_com(sku1=2, sku2=2, sku3=3), "AG_DECISAO_AJUSTE")
        self.decidir("sim")
        self.assertEqual(self.devolucao.status, "AG_NOTA_COMPLEMENTAR")
        self.assertContains(self.tela(), "3 peças a mais")
        self.importar(
            self.devolucao, nota([("84263703", 3)], "91"),
            modo="COMPLEMENTAR", justificativa="Nota do SKU3",
        )
        self.devolucao.refresh_from_db()
        self.assertEqual(self.devolucao.status, "PRONTA_FINANCEIRO")

    def test_a_mais_e_a_menos_complementar_primeiro(self):
        self.assertEqual(self.concluir_com(sku1=1, sku2=2, sku3=3), "AG_DECISAO_AJUSTE")
        self.decidir("sim")
        self.assertEqual(self.devolucao.status, "AG_NOTA_COMPLEMENTAR")
        self.importar(
            self.devolucao, nota([("84263703", 3)], "91"),
            modo="COMPLEMENTAR", justificativa="Nota do SKU3",
        )
        self.devolucao.refresh_from_db()
        self.assertEqual(self.devolucao.status, "AG_NOTA_BSG")
        self.nota_bsg((("84263701", 1),))
        self.devolucao.refresh_from_db()
        self.assertEqual(self.devolucao.status, "PRONTA_FINANCEIRO")

    def test_ajuste_forcado_recalcula_a_etapa(self):
        from .models import ConferenciaFisica
        self.assertEqual(self.concluir_com(sku1=2, sku2=1), "AG_DECISAO_AJUSTE")
        self.decidir("sim")
        self.assertEqual(self.devolucao.status, "AG_NOTA_BSG")
        caixa = ConferenciaFisica.objects.get(devolucao=self.devolucao).volumes.get()
        self.client.post(self.url("ajustar_conferencia"), {
            "caixa": caixa.id, "ean": self.EAN[2], "quantidade": 2, "motivo": "Recontagem",
        })
        self.devolucao.refresh_from_db()
        self.assertEqual(self.devolucao.status, "PRONTA_FINANCEIRO")

    def test_envio_ao_financeiro_com_aviso_por_email(self):
        from django.core import mail
        from .models import EtapaFinanceira
        self.concluir_com(sku1=2, sku2=2)
        para = ["kaelle@x.com", "aline@x.com", "KAELLE@x.com", "dan@x.com"]
        with self.settings(AVISOS_EMAIL_SENHA="senha-de-teste", FINANCEIRO_AVISO_PARA=para):
            resposta = self.enviar()
        self.assertContains(resposta, "enviada ao financeiro")
        self.assertEqual(self.devolucao.status, "NO_FINANCEIRO")
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["kaelle@x.com", "aline@x.com", "dan@x.com"])
        self.assertIn(self.devolucao.codigo_processo, mail.outbox[0].subject)
        etapa = EtapaFinanceira.objects.get(devolucao=self.devolucao)
        self.assertEqual(etapa.enviada_por, self.operador)
        self.assertIn("dan@x.com", etapa.aviso_enviado_para)
        # Não envia duas vezes.
        self.enviar()
        self.assertEqual(EtapaFinanceira.objects.filter(devolucao=self.devolucao).count(), 1)

    def test_envio_sem_senha_segue_sem_email(self):
        from django.core import mail
        self.concluir_com(sku1=2, sku2=2)
        self.enviar()
        self.assertEqual(self.devolucao.status, "NO_FINANCEIRO")
        self.assertEqual(len(mail.outbox), 0)

    def test_falha_no_servidor_de_email_nao_desfaz_o_envio(self):
        from unittest import mock
        self.concluir_com(sku1=2, sku2=2)
        with self.settings(AVISOS_EMAIL_SENHA="x"), \
                mock.patch("devolucoes.services.financeiro.send_mail", side_effect=OSError("fora")):
            self.enviar()
        self.assertEqual(self.devolucao.status, "NO_FINANCEIRO")

    def test_encontro_de_contas_so_pelo_admin(self):
        from decimal import Decimal
        from .models import EtapaFinanceira
        self.concluir_com(sku1=2, sku2=2)
        self.enviar()
        url = reverse("encontro_de_contas", args=[self.devolucao.id])

        self.client.post(url, {"valor": "10"})
        self.devolucao.refresh_from_db()
        self.assertEqual(self.devolucao.status, "NO_FINANCEIRO")  # Operador não marca

        fila = self.client.get(reverse("fila_financeiro"))
        self.assertContains(fila, self.devolucao.codigo_processo)
        self.assertNotContains(fila, "Encontro de contas feito")

        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse("fila_financeiro")), "Encontro de contas feito")
        self.assertContains(self.client.post(url, {"valor": "abc"}, follow=True), "Valor inválido")
        resposta = self.client.post(url, {
            "valor": "1.234,56", "data_encontro": "2026-12-20", "observacao": "Abatido na fatura",
        }, follow=True)
        self.assertContains(resposta, "Devolução concluída")
        self.devolucao.refresh_from_db()
        self.assertEqual(self.devolucao.status, "CONCLUIDA")
        etapa = EtapaFinanceira.objects.get(devolucao=self.devolucao)
        self.assertEqual(
            (etapa.valor, str(etapa.data_encontro), etapa.observacao, etapa.concluida_por),
            (Decimal("1234.56"), "2026-12-20", "Abatido na fatura", self.admin),
        )
        concluidas = self.client.get(reverse("fila_financeiro"), {"aba": "concluidas"})
        self.assertContains(concluidas, "Abatido na fatura")

    def test_encontro_sem_campos_opcionais(self):
        self.concluir_com(sku1=2, sku2=2)
        self.enviar()
        self.client.force_login(self.admin)
        self.client.post(reverse("encontro_de_contas", args=[self.devolucao.id]), {})
        self.devolucao.refresh_from_db()
        self.assertEqual(self.devolucao.status, "CONCLUIDA")

    def test_depois_do_envio_novo_xml_nao_mexe_na_etapa(self):
        self.concluir_com(sku1=2, sku2=2)
        self.enviar()
        self.importar(
            self.devolucao, nota([("84263703", 3)], "91"),
            modo="COMPLEMENTAR", justificativa="Depois do envio",
        )
        self.devolucao.refresh_from_db()
        self.assertEqual(self.devolucao.status, "NO_FINANCEIRO")

    def test_quem_nao_e_do_escritorio_nao_abre(self):
        self.concluir_com(sku1=2, sku2=2)
        for usuario in (self.conferente, self.comum):
            self.client.force_login(usuario)
            with self.subTest(usuario=usuario.username):
                self.assertEqual(self.client.get(reverse("fila_financeiro")).status_code, 302)
                self.client.post(reverse("enviar_ao_financeiro", args=[self.devolucao.id]))
                self.devolucao.refresh_from_db()
                self.assertEqual(self.devolucao.status, "PRONTA_FINANCEIRO")

    def test_comando_acerta_as_conferencias_ja_concluidas(self):
        from io import StringIO
        from django.core.management import call_command
        self.concluir_com(sku1=2, sku2=1)
        Devolucao.objects.filter(id=self.devolucao.id).update(status="CONFERENCIA")
        saida = StringIO()
        call_command("atualizar_etapa_financeiro", "--simular", stdout=saida)
        self.assertIn("CONFERENCIA -> AG_DECISAO_AJUSTE", saida.getvalue())
        self.devolucao.refresh_from_db()
        self.assertEqual(self.devolucao.status, "CONFERENCIA")
        call_command("atualizar_etapa_financeiro", stdout=StringIO())
        self.devolucao.refresh_from_db()
        self.assertEqual(self.devolucao.status, "AG_DECISAO_AJUSTE")
        # Quem já está aguardando nota (antes desta decisão existir) volta
        # para a decisão quando o comando roda.
        Devolucao.objects.filter(id=self.devolucao.id).update(status="AG_NOTA_COMPLEMENTAR")
        call_command("atualizar_etapa_financeiro", stdout=StringIO())
        self.devolucao.refresh_from_db()
        self.assertEqual(self.devolucao.status, "AG_DECISAO_AJUSTE")

    def test_divergencia_pede_decisao_antes_dos_ajustes(self):
        self.assertEqual(self.concluir_com(sku1=2, sku2=1, sku3=3), "AG_DECISAO_AJUSTE")
        tela = self.tela()
        self.assertContains(tela, "Seguir com os ajustes")
        self.assertContains(tela, "Não seguir: direto ao financeiro")
        self.assertNotContains(tela, "Anexar nota da BSG")
        self.assertNotContains(tela, "Enviar ao financeiro</button>")
        # Às cegas, o Conferente não vê a decisão.
        cego = self.tela(self.conferente)
        self.assertNotContains(cego, "Seguir com os ajustes")
        self.assertContains(cego, "Conferida")
        # Sem decisão, não vai ao financeiro.
        self.client.force_login(self.operador)
        self.enviar()
        self.assertEqual(self.devolucao.status, "AG_DECISAO_AJUSTE")

    def test_nao_seguir_vai_direto_ao_financeiro_sem_as_notas(self):
        from django.core import mail
        from .models import DecisaoAjusteFiscal, NotaBSG
        self.concluir_com(sku1=2, sku2=1, sku3=3)
        resposta = self.decidir("nao", "Combinado com a loja")
        self.assertContains(resposta, "sem ajustes fiscais")
        self.assertEqual(self.devolucao.status, "PRONTA_FINANCEIRO")
        decisao = DecisaoAjusteFiscal.objects.get(devolucao=self.devolucao)
        self.assertEqual((decisao.seguir, decisao.decidida_por, decisao.observacao),
                         (False, self.operador, "Combinado com a loja"))
        self.assertIsNotNone(decisao.decidida_em)
        tela = self.tela()
        self.assertContains(tela, "não seguir (direto ao financeiro, sem as notas)")
        self.assertContains(tela, "Combinado com a loja")
        with self.settings(AVISOS_EMAIL_SENHA="x", FINANCEIRO_AVISO_PARA=["dan@x.com"]):
            self.enviar()
        self.assertEqual(self.devolucao.status, "NO_FINANCEIRO")
        self.assertFalse(NotaBSG.objects.filter(devolucao=self.devolucao).exists())
        self.assertIn("Ajustes fiscais: não seguir", mail.outbox[0].body)
        self.assertIn("Motivo: Combinado com a loja", mail.outbox[0].body)
        # Depois do envio, a decisão não muda mais.
        self.decidir("sim")
        self.assertEqual(self.devolucao.status, "NO_FINANCEIRO")
        self.assertEqual(DecisaoAjusteFiscal.objects.filter(devolucao=self.devolucao).count(), 1)

    def test_decisao_pode_ser_revista_antes_do_envio_e_fica_no_historico(self):
        from .models import DecisaoAjusteFiscal
        self.concluir_com(sku1=2, sku2=1)
        self.decidir("sim")
        self.assertEqual(self.devolucao.status, "AG_NOTA_BSG")
        self.assertContains(self.tela(), "Mudar a decisão")
        self.decidir("nao", usuario=self.admin)
        self.assertEqual(self.devolucao.status, "PRONTA_FINANCEIRO")
        self.assertEqual(DecisaoAjusteFiscal.objects.filter(devolucao=self.devolucao).count(), 2)
        tela = self.tela()
        self.assertContains(tela, "Decisões anteriores (1)")
        self.decidir("talvez")
        self.assertEqual(DecisaoAjusteFiscal.objects.filter(devolucao=self.devolucao).count(), 2)

    def test_sem_divergencia_nao_ha_decisao(self):
        from .models import DecisaoAjusteFiscal
        self.assertEqual(self.concluir_com(sku1=2, sku2=2), "PRONTA_FINANCEIRO")
        self.assertNotContains(self.tela(), "Seguir com os ajustes")
        self.assertContains(self.decidir("nao"), "não teve divergência")
        self.assertFalse(DecisaoAjusteFiscal.objects.exists())

    def test_loja_nao_ve_o_quadro_financeiro(self):
        self.concluir_com(sku1=2, sku2=1)
        self.decidir("nao", "Observação interna")
        self.enviar()
        self.client.force_login(self.admin)
        self.client.post(reverse("encontro_de_contas", args=[self.devolucao.id]), {"valor": "99,90"})
        tela_loja = self.tela(self.comum)
        self.assertEqual(tela_loja.status_code, 200)
        self.assertNotContains(tela_loja, 'id="financeiro"')
        self.assertNotContains(tela_loja, "Observação interna")
        self.assertNotContains(tela_loja, "99.90")
        self.assertContains(self.tela(self.operador), 'id="financeiro"')

    def test_so_operador_ou_admin_decidem(self):
        from .models import DecisaoAjusteFiscal
        self.concluir_com(sku1=2, sku2=1)
        for usuario in (self.conferente, self.comum):
            with self.subTest(usuario=usuario.username):
                self.decidir("nao", usuario=usuario)
                self.assertEqual(self.devolucao.status, "AG_DECISAO_AJUSTE")
        self.assertFalse(DecisaoAjusteFiscal.objects.exists())


@override_settings(STORAGES=STORAGES_TESTE)
class FotosAdminEPaginacaoTests(FluxoBase):
    """Limite das fotos, admin em português e lista "Em análise" paginada."""

    def item_aberto(self):
        solicitacao = self.abrir()
        self.bipar(solicitacao, 1)
        return solicitacao.itemsolicitacao_set.get()

    def enviar_foto(self, item, arquivo):
        return self.client.post(
            reverse("upload_foto_item", args=[item.id]), {"foto": arquivo}, follow=True
        )

    def test_foto_grande_e_reduzida_e_guardada_em_jpeg(self):
        item = self.item_aberto()
        saida = io.BytesIO()
        Image.new("RGBA", (3000, 2000), (200, 10, 10, 128)).save(saida, "PNG")
        self.enviar_foto(item, SimpleUploadedFile("grande.png", saida.getvalue(), "image/png"))
        guardada = item.fotos.get()
        self.assertTrue(guardada.foto.name.endswith(".jpg"))
        with guardada.foto.open("rb") as arquivo:
            imagem = Image.open(arquivo)
            self.assertEqual((imagem.format, imagem.size), ("JPEG", (1600, 1067)))

    def test_foto_acima_de_4_mb_e_recusada(self):
        import os
        item = self.item_aberto()
        lado = 1300
        saida = io.BytesIO()
        Image.frombytes("RGB", (lado, lado), os.urandom(lado * lado * 3)).save(saida, "PNG")
        self.assertGreater(len(saida.getvalue()), 4 * 1024 * 1024)
        resposta = self.enviar_foto(item, SimpleUploadedFile("ruido.png", saida.getvalue(), "image/png"))
        self.assertContains(resposta, "máximo de 4 MB")
        self.assertFalse(item.fotos.exists())

    def test_foto_com_resolucao_absurda_e_recusada(self):
        from unittest import mock
        item = self.item_aberto()
        with mock.patch("devolucoes.forms.FOTO_PIXELS_MAXIMO", 10):
            resposta = self.enviar_foto(item, foto())
        self.assertContains(resposta, "resolução grande demais")
        self.assertFalse(item.fotos.exists())

    def test_admin_de_usuarios_e_grupos_em_portugues(self):
        usuario = self.client.get(reverse("admin:auth_user_change", args=[self.comum.id]))
        self.assertContains(usuario, "Pode adicionar Loja")
        self.assertContains(usuario, "Pode ver Devolução")
        self.assertNotContains(usuario, "Can add")
        grupo = self.client.get(reverse("admin:auth_group_add"))
        self.assertContains(grupo, "Pode excluir Loja")
        self.assertNotContains(grupo, "Can delete")
        senha = self.client.get(reverse("admin:auth_user_password_change", args=[self.comum.id]))
        self.assertContains(senha, "Se desabilitar, a senha atual deste usuário será perdida.")
        self.assertNotContains(senha, "If disabled")
        self.assertContains(self.client.get("/admin/"), "Início")
        calendario = self.client.get("/admin/jsi18n/")
        self.assertContains(calendario, "Hoje (%(date)s)")
        self.assertContains(calendario, "Hoje")

    def test_em_analise_paginada(self):
        from unittest import mock
        codigos = [
            f'href="{reverse("visualizar_solicitacao", args=[self.em_analise().id])}"'
            for _ in range(3)
        ]
        with mock.patch("devolucoes.views.SOLICITACOES_POR_PAGINA", 2):
            primeira = self.client.get(reverse("solicitacoes_em_analise"))
            segunda = self.client.get(reverse("solicitacoes_em_analise"), {"pagina": 2})
            fora = self.client.get(reverse("solicitacoes_em_analise"), {"pagina": "x"})
        self.assertContains(primeira, "Página 1 de 2")
        self.assertContains(primeira, "3 no total")
        self.assertContains(primeira, codigos[2])
        self.assertContains(primeira, codigos[1])
        self.assertNotContains(primeira, codigos[0])
        self.assertContains(segunda, codigos[0])
        self.assertContains(segunda, "← Anterior")
        self.assertEqual(fora.status_code, 200)


class AvisoDePrivacidadeTests(TestCase):

    def test_abre_sem_login_e_tem_o_essencial(self):
        resposta = self.client.get(reverse("privacidade"))
        self.assertEqual(resposta.status_code, 200)
        for trecho in (
            "Aviso de privacidade",
            "BSG Bijou Brasil Comércio Varejista Ltda",
            "Encarregado pelo tratamento",
            "5 anos, contados a partir do ano seguinte ao do registro",
            "enquanto a pessoa usa o portal",
            "hash",
        ):
            self.assertContains(resposta, trecho)

    def test_link_no_login_no_menu_e_no_cadastro_de_usuario(self):
        url = reverse("privacidade")
        self.assertContains(self.client.get(reverse("login")), f'href="{url}"')
        admin = User.objects.create_superuser("adm", password="x")
        self.client.force_login(admin)
        self.assertContains(self.client.get("/"), f'href="{url}"')
        self.assertContains(self.client.get(reverse("admin:auth_user_add")), 'href="/privacidade/"')


class ProtecaoDasTabelasTests(TestCase):

    def test_todas_as_tabelas_com_rls_no_postgres(self):
        if connection.vendor != "postgresql":
            self.skipTest("Só no Postgres.")
        with connection.cursor() as cursor:
            cursor.execute(
                "select c.relname from pg_class c join pg_namespace n on n.oid = c.relnamespace "
                "where n.nspname = 'public' and c.relkind = 'r' and not c.relrowsecurity"
            )
            self.assertEqual(cursor.fetchall(), [])
        # O dono das tabelas (o portal) continua lendo e gravando normalmente.
        Loja.objects.create(numero_loja="99", nome_loja="Teste RLS")
        self.assertTrue(Loja.objects.filter(numero_loja="99").exists())

    def test_sem_postgres_nao_faz_nada(self):
        from .seguranca_banco import proteger_tabelas

        class Falsa:
            vendor = "sqlite"

            def cursor(self):
                raise AssertionError("não deveria abrir cursor")

        proteger_tabelas(Falsa())


class LimiteDeLoginTests(TestCase):

    def setUp(self):
        self.usuario = User.objects.create_user("maria", password="senha-certa-123")

    def entrar(self, usuario="maria", senha="errada", ip="10.0.0.1"):
        return self.client.post(
            reverse("login"), {"username": usuario, "password": senha},
            follow=True, HTTP_X_FORWARDED_FOR=ip,
        )

    def test_cinco_erros_bloqueiam_o_usuario(self):
        for _ in range(4):
            self.assertContains(self.entrar(), "Usuário ou senha incorretos")
        self.assertContains(self.entrar(), "Muitas tentativas")
        # Nem a senha certa entra enquanto estiver bloqueado.
        resposta = self.entrar(senha="senha-certa-123")
        self.assertContains(resposta, "Muitas tentativas")
        self.assertFalse(resposta.context["user"].is_authenticated)
        # Outro usuário, de outro IP, segue normal.
        User.objects.create_user("joao", password="outra-senha-123")
        self.assertTrue(self.entrar("joao", "outra-senha-123", ip="10.0.0.2").context["user"].is_authenticated)

    def test_bloqueio_vence_e_acerto_zera_o_contador(self):
        from datetime import timedelta
        from django.utils import timezone
        from .models import TentativaLogin
        for _ in range(5):
            self.entrar()
        TentativaLogin.objects.update(bloqueado_ate=timezone.now() - timedelta(seconds=1))
        self.assertTrue(self.entrar(senha="senha-certa-123").context["user"].is_authenticated)
        self.client.logout()
        # Depois do acerto, o usuário volta a ter 5 tentativas.
        for _ in range(4):
            self.assertContains(self.entrar(), "Usuário ou senha incorretos")

    def test_muitos_erros_do_mesmo_ip_bloqueiam_o_ip(self):
        for i in range(20):
            self.entrar(usuario=f"chute{i}")
        resposta = self.entrar(senha="senha-certa-123")
        self.assertContains(resposta, "Muitas tentativas")
        self.assertTrue(self.entrar(senha="senha-certa-123", ip="10.0.0.9").context["user"].is_authenticated)

    def test_nao_guarda_usuario_nem_ip(self):
        from .models import TentativaLogin
        self.entrar(ip="203.0.113.7")
        chaves = list(TentativaLogin.objects.values_list("chave", flat=True))
        self.assertEqual(len(chaves), 2)
        for chave in chaves:
            self.assertNotIn("maria", chave)
            self.assertNotIn("203.0.113.7", chave)



@override_settings(AVISOS_EMAIL_SENHA="senha-de-teste", PORTAL_URL="https://portal.teste")
class ConviteTests(TestCase):

    def setUp(self):
        self.admin = User.objects.create_superuser("chefe", password="x", first_name="Dan")
        self.loja = Loja.objects.create(numero_loja="7", nome_loja="Loja 7")
        self.client.force_login(self.admin)

    def convidar(self, **extra):
        dados = {
            "nome": "Luisa de Souza", "email": "Luisa@Exemplo.com",
            "usuario": "luisa.souza", "papel": "LOJA", "loja": self.loja.id,
        }
        dados.update(extra)
        return self.client.post(reverse("convidar_usuario"), dados, follow=True)

    def link_do_email(self, indice=-1):
        from django.core import mail
        import re
        corpo = mail.outbox[indice].body
        caminho = re.search(r"https://portal\.teste(/convite/\S+)", corpo).group(1)
        return caminho

    def test_so_administrador(self):
        operador = User.objects.create_user("op", password="x")
        PerfilUsuario.objects.create(usuario=operador, papel="OPERADOR")
        self.client.force_login(operador)
        resposta = self.client.get(reverse("convidar_usuario"), follow=True)
        self.assertRedirects(resposta, reverse("home"))
        self.assertNotContains(resposta, "Convidar usuário")
        self.convidar()
        self.assertFalse(User.objects.filter(username="luisa.souza").exists())

    def test_convite_cria_usuario_sem_senha_e_envia_email(self):
        from django.core import mail
        resposta = self.convidar()
        self.assertContains(resposta, "Convite enviado para luisa@exemplo.com")
        novo = User.objects.get(username="luisa.souza")
        self.assertEqual((novo.first_name, novo.last_name, novo.email),
                         ("Luisa", "de Souza", "luisa@exemplo.com"))
        self.assertFalse(novo.has_usable_password())
        self.assertFalse(novo.is_staff or novo.is_superuser)
        self.assertEqual((novo.perfil.papel, novo.perfil.loja), ("LOJA", self.loja))
        self.assertEqual(mail.outbox[0].to, ["luisa@exemplo.com"])
        self.assertIn("Seu usuário: luisa.souza", mail.outbox[0].body)
        self.assertIn("vale por 3 dias", mail.outbox[0].body)
        self.assertContains(resposta, "Reenviar convite")
        # Sem senha, não entra.
        self.client.logout()
        self.assertFalse(self.client.login(username="luisa.souza", password=""))

    def test_pessoa_cria_a_senha_e_link_so_vale_uma_vez(self):
        self.convidar()
        caminho = self.link_do_email()
        self.client.logout()
        tela = self.client.get(caminho, follow=True)
        self.assertContains(tela, "Criar senha")
        self.assertContains(tela, "luisa.souza")
        # O código sai do endereço antes de mostrar a tela.
        self.assertNotIn(caminho.rstrip("/").split("/")[-1], tela.redirect_chain[-1][0])
        url_senha = tela.redirect_chain[-1][0]
        fraca = self.client.post(url_senha, {"new_password1": "123", "new_password2": "123"})
        self.assertContains(fraca, "login-erro")
        resposta = self.client.post(url_senha, {
            "new_password1": "Portal-Devol-2026", "new_password2": "Portal-Devol-2026",
        }, follow=True)
        # Já entra no portal, sem troca obrigatória (a senha é dela).
        self.assertRedirects(resposta, reverse("home"))
        self.assertContains(resposta, "Senha criada")
        self.client.logout()
        entrou = self.client.post(reverse("login"), {
            "username": "luisa.souza", "password": "Portal-Devol-2026",
        })
        self.assertRedirects(entrou, reverse("home"), fetch_redirect_response=False)
        self.client.logout()
        de_novo = self.client.get(caminho, follow=True)
        self.assertContains(de_novo, "Link inválido")
        self.assertNotContains(de_novo, "new_password1")
        self.client.force_login(self.admin)
        lista = self.client.get(reverse("convidar_usuario"))
        self.assertContains(lista, "Nenhum convite esperando")

    def test_link_vence_no_prazo(self):
        self.convidar()
        caminho = self.link_do_email()
        self.client.logout()
        with self.settings(PASSWORD_RESET_TIMEOUT=-1):
            self.assertContains(self.client.get(caminho, follow=True), "Link inválido")

    def test_link_de_troca_de_senha_nao_serve_como_convite(self):
        from django.contrib.auth.tokens import default_token_generator
        from django.utils.encoding import force_bytes
        from django.utils.http import urlsafe_base64_encode
        self.convidar()
        novo = User.objects.get(username="luisa.souza")
        falso = reverse("aceitar_convite", args=[
            urlsafe_base64_encode(force_bytes(novo.pk)),
            default_token_generator.make_token(novo),
        ])
        self.client.logout()
        self.assertContains(self.client.get(falso, follow=True), "Link inválido")

    def test_validacoes(self):
        self.convidar()
        repetido = self.convidar(usuario="Luisa.Souza", email="outra@exemplo.com")
        self.assertContains(repetido, "Este usuário já existe")
        mesmo_email = self.convidar(usuario="outra", email="LUISA@exemplo.com")
        self.assertContains(mesmo_email, "Já existe um usuário com este e-mail")
        sem_loja = self.convidar(usuario="semloja", email="s@exemplo.com", loja="")
        self.assertContains(sem_loja, "Escolha a loja da pessoa")
        espaco = self.convidar(usuario="com espaco", email="e@exemplo.com")
        self.assertContains(espaco, "sem espaço")
        operador = self.convidar(usuario="op2", email="op@exemplo.com", papel="OPERADOR")
        self.assertIsNone(User.objects.get(username="op2").perfil.loja)
        self.assertContains(operador, "Convite enviado")

    def test_sem_senha_de_email_avisa_e_reenvia(self):
        from django.core import mail
        with self.settings(AVISOS_EMAIL_SENHA=""):
            resposta = self.convidar()
        self.assertContains(resposta, "mas o e-mail não saiu")
        self.assertEqual(len(mail.outbox), 0)
        novo = User.objects.get(username="luisa.souza")
        reenvio = self.client.post(reverse("reenviar_convite", args=[novo.id]), follow=True)
        self.assertContains(reenvio, "Convite reenviado")
        self.assertEqual(len(mail.outbox), 1)
        # Por endereço não reenvia: volta ao início.
        self.assertRedirects(
            self.client.get(reverse("reenviar_convite", args=[novo.id])),
            reverse("home"), fetch_redirect_response=False,
        )
        self.assertEqual(len(mail.outbox), 1)


class TrocaDeSenhaTests(TestCase):

    def setUp(self):
        self.loja = Loja.objects.create(numero_loja="9", nome_loja="Pátio Paulista")
        self.usuario = User.objects.create_user("teste.loja", password="Provisoria-2026")
        PerfilUsuario.objects.create(usuario=self.usuario, papel="LOJA", loja=self.loja)

    def entrar(self, senha="Provisoria-2026"):
        return self.client.post(reverse("login"), {
            "username": "teste.loja", "password": senha,
        })

    def trocar(self, atual="Provisoria-2026", nova="Nova-Senha-Loja-9"):
        return self.client.post(reverse("trocar_senha"), {
            "old_password": atual, "new_password1": nova, "new_password2": nova,
        }, follow=True)

    def test_primeiro_login_obriga_a_trocar(self):
        self.assertRedirects(self.entrar(), reverse("trocar_senha"))
        for rota in ("home", "nova_solicitacao", "minha_loja"):
            self.assertRedirects(self.client.get(reverse(rota)), reverse("trocar_senha"))
        tela = self.client.get(reverse("trocar_senha"))
        self.assertContains(tela, "troque a senha provisória")
        self.assertEqual(self.client.get(reverse("privacidade")).status_code, 200)
        # Sair e entrar de novo não livra da troca.
        self.client.post(reverse("logout"))
        self.assertRedirects(self.entrar(), reverse("trocar_senha"))
        # A nova senha não pode ser a mesma.
        self.assertContains(self.trocar(nova="Provisoria-2026"), "precisa ser diferente")
        self.assertContains(self.trocar(atual="errada"), "senha antiga")
        resposta = self.trocar()
        self.assertRedirects(resposta, reverse("home"))
        self.assertContains(resposta, "Senha trocada")
        self.assertEqual(self.client.get(reverse("minha_loja")).status_code, 200)
        self.client.post(reverse("logout"))
        self.assertRedirects(
            self.entrar("Nova-Senha-Loja-9"), reverse("home"), fetch_redirect_response=False
        )
        self.assertFalse(self.usuario.groups.exists())

    def test_quem_ja_entrou_troca_quando_quiser(self):
        from django.utils import timezone
        User.objects.filter(id=self.usuario.id).update(last_login=timezone.now())
        self.assertRedirects(self.entrar(), reverse("home"), fetch_redirect_response=False)
        self.assertContains(self.client.get(reverse("home")), reverse("trocar_senha"))
        tela = self.client.get(reverse("trocar_senha"))
        self.assertContains(tela, "Informe a senha atual")
        self.assertRedirects(self.trocar(), reverse("home"))

    def test_senha_definida_na_administracao_e_provisoria(self):
        from django.utils import timezone
        admin = User.objects.create_superuser("chefe", password="x")
        self.client.force_login(admin)
        self.client.post(reverse("admin:auth_user_add"), {
            "username": "nova.loja", "usable_password": "true",
            "password1": "Provisoria-2026", "password2": "Provisoria-2026",
            "_save": "Salvar",
            "perfil-TOTAL_FORMS": "1", "perfil-INITIAL_FORMS": "0",
            "perfil-MIN_NUM_FORMS": "0", "perfil-MAX_NUM_FORMS": "1",
            "perfil-0-papel": "LOJA", "perfil-0-loja": self.loja.id,
        })
        from .services.troca_senha import precisa_trocar
        self.assertTrue(precisa_trocar(User.objects.get(username="nova.loja")))
        User.objects.filter(id=self.usuario.id).update(last_login=timezone.now())
        self.client.post(
            reverse("admin:auth_user_password_change", args=[self.usuario.id]),
            {"usable_password": "true", "password1": "Outra-Provisoria-1", "password2": "Outra-Provisoria-1"},
        )
        self.usuario.refresh_from_db()
        self.assertTrue(precisa_trocar(self.usuario))
        self.client.logout()
        self.assertRedirects(self.entrar("Outra-Provisoria-1"), reverse("trocar_senha"))


class TreinamentoTests(TestCase):

    def setUp(self):
        from django.utils import timezone
        self.loja = Loja.objects.create(numero_loja="3", nome_loja="Exemplo")
        self.usuarios = {}
        for nome, papel in (("loja", "LOJA"), ("operador", "OPERADOR"), ("conferente", "CONFERENTE")):
            u = User.objects.create_user(nome, password="x", last_login=timezone.now())
            PerfilUsuario.objects.create(
                usuario=u, papel=papel, loja=self.loja if papel == "LOJA" else None
            )
            self.usuarios[nome] = u
        self.usuarios["admin"] = User.objects.create_superuser("admin", password="x")

    def telas(self, nome, tela=""):
        import re
        self.client.force_login(self.usuarios[nome])
        resposta = self.client.get(reverse("treinamento") + (f"?tela={tela}" if tela else ""))
        self.assertEqual(resposta.status_code, 200)
        indice = resposta.content.decode().split('class="treino-indice"')[1].split("</nav>")[0]
        return resposta, re.findall(r'\?tela=([a-z_]+)', indice)

    def test_exige_login(self):
        resposta = self.client.get(reverse("treinamento"))
        self.assertEqual(resposta.status_code, 302)

    def test_cada_perfil_ve_so_as_suas_telas(self):
        esperado = {
            "loja": ["inicio", "solicitacao", "analise", "loja", "xml_loja", "senha"],
            # Operador e Conferente não abrem solicitação.
            "conferente": ["inicio", "analise", "loja", "conferencia", "senha"],
            "operador": ["inicio", "analise", "loja", "xml", "divergencias", "conferencia", "financeiro", "senha"],
            "admin": ["inicio", "solicitacao", "analise", "loja", "xml", "divergencias", "conferencia", "financeiro", "convite",
                      "produtos", "regras", "cadastros", "senha"],
        }
        for nome, telas in esperado.items():
            with self.subTest(perfil=nome):
                self.assertEqual(self.telas(nome)[1], telas)

    def test_tela_de_outro_perfil_nao_abre(self):
        resposta, _ = self.telas("loja", "financeiro")
        self.assertContains(resposta, "<h2>Início</h2>", html=False)
        self.assertNotContains(resposta, "Enviar ao financeiro")

    def test_passos_mudam_com_o_perfil(self):
        loja, _ = self.telas("loja", "analise")
        self.assertNotContains(loja, "clique em Aprovar")
        self.assertContains(loja, "Acompanhe o status")
        operador, _ = self.telas("operador", "analise")
        self.assertContains(operador, "clique em Aprovar")
        conferente, _ = self.telas("conferente", "conferencia")
        self.assertContains(conferente, "às cegas")
        self.assertNotContains(conferente, "Ajuste forçado")
        operador, _ = self.telas("operador", "conferencia")
        self.assertContains(operador, "Ajuste forçado")
        self.assertNotContains(operador, "Iniciar conferência")
        financeiro, _ = self.telas("operador", "financeiro")
        self.assertNotContains(financeiro, "Encontro de contas feito")
        financeiro, _ = self.telas("admin", "financeiro")
        self.assertContains(financeiro, "Encontro de contas feito")
        self.assertContains(financeiro, "Aceitar com diferença")

    def test_maozinha_presa_ao_alvo_em_todas_as_telas(self):
        """A mãozinha fica dentro do botão (ou da linha) que mostra: chega
        nele em qualquer largura, sem posição fixa em porcentagem."""
        import re
        for nome in ("loja", "operador", "conferente", "admin"):
            _, telas = self.telas(nome)
            for tela in telas:
                with self.subTest(perfil=nome, tela=tela):
                    html = self.telas(nome, tela)[0].content.decode()
                    figura = html.split('class="treino-figura"')[1].split("</figure>")[0]
                    self.assertEqual(figura.count('class="treino-cursor"'), 1)
                    self.assertEqual(len(re.findall(r'class="[^"]*treino-alvo', figura)), 1)
                    alvo = figura.split("treino-alvo", 1)[1]
                    self.assertIn('class="treino-cursor"', alvo)
                    self.assertRegex(figura, r'class="treino-dica">Clique ')
                    self.assertIn("Onde clicar:", figura)
                    self.assertNotIn("--alvo-x", html)

    def test_capitulos_do_administrador(self):
        for tela, texto in (("produtos", "Clique em Importar Produtos"),
                            ("regras", "riscado é como era"),
                            ("cadastros", "Pesquisar")):
            with self.subTest(tela=tela):
                self.assertContains(self.telas("admin", tela)[0], texto)
        _, telas = self.telas("operador")
        self.assertNotIn("cadastros", telas)
        self.assertNotIn("regras", telas)

    def test_treinamento_explica_as_correcoes_de_dezembro(self):
        conferente, _ = self.telas("conferente", "conferencia")
        self.assertContains(conferente, "só como Conferida")
        loja, _ = self.telas("loja", "xml_loja")
        self.assertContains(loja, "XML recebido")
        self.assertNotContains(loja, "Itens XML registrados")
        operador, _ = self.telas("operador", "xml")
        self.assertContains(operador, "o XML não muda mais")
        operador, _ = self.telas("operador", "solicitacao")
        self.assertNotContains(operador, "Abrir Nova Solicitação")

    def test_botao_abre_a_tela_e_menu_tem_treinamento(self):
        resposta, _ = self.telas("loja", "solicitacao")
        self.assertContains(resposta, f'href="{reverse("nova_solicitacao")}">Abrir Nova Solicitação')
        self.assertContains(resposta, f'href="{reverse("treinamento")}"')
        self.assertContains(resposta, "Exemplo ilustrativo, com dados fictícios")
        self.assertContains(resposta, "Solicitações em Análise →")


@override_settings(STORAGES=STORAGES_TESTE)
class XMLPelaLojaTests(TestCase):

    def setUp(self):
        from django.utils import timezone
        self.loja = Loja.objects.create(numero_loja="1", nome_loja="Loja 1")
        self.outra = Loja.objects.create(numero_loja="2", nome_loja="Loja 2")
        self.usuario = User.objects.create_user("loja1", password="x", last_login=timezone.now())
        PerfilUsuario.objects.create(usuario=self.usuario, papel="LOJA", loja=self.loja)
        self.admin = User.objects.create_superuser("chefe", password="x")
        self.devolucao = Devolucao.objects.create(
            loja=self.loja, codigo_processo="DEVLOG-0001", data_solicitacao="2026-12-22",
            criado_por=self.admin, status="REGISTRADA",
        )
        self.de_outra = Devolucao.objects.create(
            loja=self.outra, codigo_processo="DEVLOG-0002", data_solicitacao="2026-12-22",
            criado_por=self.admin, status="REGISTRADA",
        )
        self.client.force_login(self.usuario)

    def enviar(self, devolucao, arquivo, **extra):
        return self.client.post(
            reverse("enviar_xml_loja", args=[devolucao.id]),
            {"arquivos_xml": arquivo, **extra}, follow=True,
        )

    def test_loja_envia_o_primeiro_xml_da_sua_devolucao(self):
        tela = self.client.get(reverse("visualizar_devolucao", args=[self.devolucao.id]))
        self.assertContains(tela, "Enviar XML da nota")
        self.assertContains(tela, "Não precisa mais mandar por e-mail")
        self.assertNotContains(tela, "Validar XML")
        self.assertNotContains(tela, reverse("importar_xml_devolucao", args=[self.devolucao.id]))
        resposta = self.enviar(self.devolucao, nota([("84263701", 2)]))
        self.assertContains(resposta, "XML recebido")
        self.assertEqual(ItemXMLOrigem.objects.filter(devolucao=self.devolucao).count(), 1)
        importacao = ImportacaoXML.objects.get(devolucao=self.devolucao)
        self.assertEqual((importacao.modo, importacao.importado_por), ("INICIAL", self.usuario))
        self.devolucao.refresh_from_db()
        self.assertEqual(self.devolucao.status, "VALIDACAO_XML")
        # Já tem nota: trocar fica com o escritório.
        self.assertNotContains(resposta, "Enviar XML da nota")
        de_novo = self.enviar(self.devolucao, nota([("84263701", 5)], numero="11"))
        self.assertContains(de_novo, "não está esperando XML da loja")
        self.assertEqual(ImportacaoXML.objects.filter(devolucao=self.devolucao).count(), 1)

    def test_loja_nao_envia_para_outra_loja(self):
        resposta = self.client.post(
            reverse("enviar_xml_loja", args=[self.de_outra.id]),
            {"arquivos_xml": nota([("84263701", 2)])},
        )
        self.assertEqual(resposta.status_code, 404)
        self.assertFalse(ItemXMLOrigem.objects.filter(devolucao=self.de_outra).exists())

    def test_xml_invalido_nao_grava(self):
        resposta = self.enviar(self.devolucao, SimpleUploadedFile("x.xml", b"nada"))
        self.assertNotContains(resposta, "XML recebido")
        self.assertFalse(ItemXMLOrigem.objects.filter(devolucao=self.devolucao).exists())

    def test_nota_complementar_quando_o_portal_pede(self):
        self.enviar(self.devolucao, nota([("84263701", 2)]))
        Devolucao.objects.filter(id=self.devolucao.id).update(status="AG_NOTA_COMPLEMENTAR")
        tela = self.client.get(reverse("visualizar_devolucao", args=[self.devolucao.id]))
        self.assertContains(tela, "Enviar nota complementar")
        resposta = self.enviar(self.devolucao, nota([("84263701", 1)], numero="12"), observacao="Peça a mais")
        self.assertContains(resposta, "Nota complementar recebida")
        complementar = ImportacaoXML.objects.get(devolucao=self.devolucao, modo="COMPLEMENTAR")
        self.assertEqual(complementar.justificativa, "Nota complementar enviada pela loja. Peça a mais")

    def test_depois_do_envio_ao_financeiro_nao_envia(self):
        Devolucao.objects.filter(id=self.devolucao.id).update(status="NO_FINANCEIRO")
        resposta = self.enviar(self.devolucao, nota([("84263701", 2)]))
        self.assertContains(resposta, "não está esperando XML da loja")
        self.assertFalse(ItemXMLOrigem.objects.filter(devolucao=self.devolucao).exists())

    def test_outros_perfis_usam_a_tela_do_escritorio(self):
        for papel in ("OPERADOR", "CONFERENTE"):
            u = User.objects.create_user(papel.lower(), password="x")
            PerfilUsuario.objects.create(usuario=u, papel=papel)
            self.client.force_login(u)
            resposta = self.enviar(self.devolucao, nota([("84263701", 2)]))
            self.assertContains(resposta, "não está esperando XML da loja")
        self.assertFalse(ItemXMLOrigem.objects.filter(devolucao=self.devolucao).exists())
        # Validar e importar pelo escritório continuam fechados para a loja.
        self.client.force_login(self.usuario)
        self.client.post(reverse("validar_xml_devolucao", args=[self.devolucao.id]))
        self.assertRedirects(
            self.client.get(reverse("importar_xml_devolucao", args=[self.devolucao.id])),
            reverse("home"), fetch_redirect_response=False,
        )


class PlanilhaDeProdutosTests(TestCase):
    """Planilha de produtos: EAN como texto, sem ".0" e sem perder zero."""

    def setUp(self):
        self.admin = User.objects.create_superuser("chefe", password="x")
        self.client.force_login(self.admin)

    def enviar(self, linhas, cabecalho=("SKU", "EAN", "FAMILIA")):
        from openpyxl import Workbook

        livro = Workbook()
        livro.active.append(list(cabecalho))
        for linha in linhas:
            livro.active.append(list(linha))
        conteudo = io.BytesIO()
        livro.save(conteudo)
        return self.client.post(reverse("importar_produtos"), {
            "arquivo": SimpleUploadedFile("p.xlsx", conteudo.getvalue())
        }, follow=True)

    def test_linha_sem_ean_nao_estraga_os_outros_e_zero_fica(self):
        resposta = self.enviar([
            ("84263701", 7891234567890, "Acessórios"),   # número no Excel
            ("84263702", None, "Acessórios"),            # sem EAN
            ("084263703", "0789123456789", "Calçados"),  # texto com zero
        ])
        eans = dict(Produto.objects.values_list("sku", "ean"))
        self.assertEqual(eans, {
            "84263701": "7891234567890",
            "84263702": "",
            "084263703": "0789123456789",
        })
        self.assertContains(resposta, "Sem EAN: 1")

    def test_reimportar_corrige_ean_estragado(self):
        Produto.objects.create(sku="1", ean="7891234567890.0", familia="X")
        self.enviar([("1", "7891234567890", "X")])
        self.assertEqual(Produto.objects.get(sku="1").ean, "7891234567890")

    def test_arquivo_que_nao_e_excel_avisa_sem_erro(self):
        resposta = self.client.post(reverse("importar_produtos"), {
            "arquivo": SimpleUploadedFile("p.xlsx", b"isto nao e uma planilha")
        })
        self.assertEqual(resposta.status_code, 200)
        self.assertContains(resposta, "não é uma planilha Excel")
        self.assertFalse(Produto.objects.exists())

    def test_planilha_sem_as_colunas_avisa(self):
        resposta = self.enviar([("1", "2")], cabecalho=("SKU", "CODIGO"))
        self.assertContains(resposta, "Faltando: EAN, FAMILIA")
        self.assertFalse(Produto.objects.exists())


@override_settings(STORAGES=STORAGES_TESTE)
class SoOEscritorioVeOXMLTests(ConferenciaBase):
    """Loja e Conferente não veem SKUs, quantidades, histórico nem o
    resultado da validação do XML; a loja continua com os botões de envio."""

    def setUp(self):
        super().setUp()
        self.client.force_login(self.operador)
        # follow: a mensagem da validação fica com o Operador.
        self.client.post(reverse("validar_xml_devolucao", args=[self.devolucao.id]), follow=True)
        self.loja_usuario = self.comum

    def tela(self, usuario):
        self.client.force_login(usuario)
        return self.client.get(reverse("visualizar_devolucao", args=[self.devolucao.id]))

    def test_operador_ve_tudo(self):
        tela = self.tela(self.operador)
        for texto in ("Itens XML registrados", "Histórico do XML", "Resultado da Validação", "Importar XML"):
            self.assertContains(tela, texto)

    def test_loja_ve_so_que_a_nota_chegou(self):
        tela = self.tela(self.loja_usuario)
        for texto in ("Itens XML registrados", "Histórico do XML", "Resultado da Validação",
                      "Qtd. XML", "Divergente", "Aprovado"):
            self.assertNotContains(tela, texto)
        self.assertContains(tela, "XML recebido")
        self.assertContains(tela, "NF 90")

    def test_loja_mantem_o_botao_da_nota_complementar(self):
        Devolucao.objects.filter(id=self.devolucao.id).update(status="AG_NOTA_COMPLEMENTAR")
        tela = self.tela(self.loja_usuario)
        self.assertContains(tela, "Enviar nota complementar")
        self.assertNotContains(tela, "Resultado da Validação")

    def test_conferente_nao_ve_o_xml(self):
        tela = self.tela(self.conferente)
        for texto in ("Itens XML registrados", "Histórico do XML", "Resultado da Validação"):
            self.assertNotContains(tela, texto)
        self.assertContains(tela, "Conferir no CD")

    def test_conferente_nao_ve_aguardando_decisao_na_lista(self):
        Devolucao.objects.filter(id=self.devolucao.id).update(status="AG_DECISAO_AJUSTE")
        self.client.force_login(self.conferente)
        for nome in ("minha_loja", "lista_conferencia"):
            tela = self.client.get(reverse(nome))
            self.assertNotContains(tela, "Aguardando decisão dos ajustes")
            self.assertContains(tela, "Conferida")
        tela = self.tela(self.conferente)
        self.assertNotContains(tela, "Aguardando decisão dos ajustes")


@override_settings(STORAGES=STORAGES_TESTE)
class DevolucaoEncerradaTests(ConferenciaBase):
    """Enviada ao financeiro ou concluída: nem XML nem quantidade mudam."""

    def concluida(self):
        conferencia = self.iniciar()
        self.bipar_cd("7799247047281", 2)
        self.bipar_cd("7799247047282", 2)
        self.client.post(self.url("concluir_conferencia"))
        Devolucao.objects.filter(id=self.devolucao.id).update(status="CONCLUIDA")
        self.client.force_login(self.operador)
        return conferencia

    def test_nao_ajusta_quantidade(self):
        conferencia = self.concluida()
        caixa = conferencia.volumes.first()
        tela = self.client.get(self.url("conferencia"))
        self.assertNotContains(tela, "Ajuste forçado de quantidade")
        resposta = self.client.post(self.url("ajustar_conferencia"), {
            "caixa": caixa.id, "ean": "7799247047281", "quantidade": 5, "motivo": "x",
        }, follow=True)
        self.assertContains(resposta, "não muda mais")
        self.assertEqual(conferencia.ajustes.count(), 0)
        self.assertEqual(
            conferencia.itens.get(ean="7799247047281").quantidade_recebida, 2
        )

    def test_nao_substitui_xml(self):
        self.concluida()
        tela = self.client.get(reverse("visualizar_devolucao", args=[self.devolucao.id]))
        self.assertNotContains(tela, reverse("importar_xml_devolucao", args=[self.devolucao.id]))
        antes = ImportacaoXML.objects.filter(devolucao=self.devolucao).count()
        resposta = self.importar(
            self.devolucao, nota([("84263701", 9)], "91"),
            modo="SUBSTITUICAO", justificativa="troca",
        )
        self.assertContains(resposta, "não muda mais")
        self.assertEqual(ImportacaoXML.objects.filter(devolucao=self.devolucao).count(), antes)
        # Nem pela tela geral de importação.
        resposta = self.client.post(reverse("importar_xml"), {
            "devolucao": self.devolucao.id, "arquivos_xml": nota([("84263701", 9)], "92"),
            "modo": "SUBSTITUICAO", "justificativa": "troca",
        })
        self.assertEqual(ImportacaoXML.objects.filter(devolucao=self.devolucao).count(), antes)


class AdminSemLoopTests(TestCase):

    def setUp(self):
        self.loja = Loja.objects.create(numero_loja="1", nome_loja="Loja 1")

    def test_quem_nao_e_da_equipe_volta_ao_inicio(self):
        for papel in ("LOJA", "OPERADOR", "CONFERENTE"):
            usuario = User.objects.create_user(f"u-{papel}", password="x")
            PerfilUsuario.objects.create(
                usuario=usuario, papel=papel, loja=self.loja if papel == "LOJA" else None
            )
            self.client.force_login(usuario)
            resposta = self.client.get("/admin/", follow=True)
            self.assertEqual(resposta.redirect_chain[-1][0], reverse("home"))
            self.assertLess(len(resposta.redirect_chain), 4)
            self.assertContains(resposta, "A Administração é só para o administrador")

    def test_quem_nao_entrou_vai_para_o_login(self):
        resposta = self.client.get("/admin/", follow=True)
        self.assertEqual(resposta.redirect_chain[-1][0], reverse("login") + "?next=%2Fadmin%2F")

    def test_administrador_entra(self):
        self.client.force_login(User.objects.create_superuser("chefe", password="x"))
        self.assertEqual(self.client.get("/admin/").status_code, 200)


@override_settings(STORAGES=STORAGES_TESTE)
class SoALojaAbreSolicitacaoTests(FluxoBase):

    def setUp(self):
        super().setUp()
        self.operador = User.objects.create_user("oper", password="x")
        self.conferente = User.objects.create_user("conf", password="x")
        PerfilUsuario.objects.create(usuario=self.operador, papel="OPERADOR")
        PerfilUsuario.objects.create(usuario=self.conferente, papel="CONFERENTE")

    def test_operador_e_conferente_nao_abrem(self):
        aberta = self.abrir()
        for usuario in (self.operador, self.conferente):
            self.client.force_login(usuario)
            self.assertNotContains(self.client.get(reverse("home")), 'href="/solicitacoes/nova/"')
            resposta = self.client.get(reverse("nova_solicitacao"), follow=True)
            self.assertRedirects(resposta, reverse("home"))
            self.assertContains(resposta, "Somente a loja abre e preenche a solicitação")
            self.client.post(reverse("nova_solicitacao"), {
                "loja": self.loja.id, "motivo": "ENXOVAL", "observacao": "",
            })
            self.bipar(aberta, 1)
            self.acao("finalizar_solicitacao", aberta)
        self.assertEqual(SolicitacaoDevolucao.objects.count(), 1)
        self.assertFalse(aberta.itemsolicitacao_set.exists())
        self.assertEqual(aberta.status, "ABERTA")

    def test_loja_abre(self):
        self.client.force_login(self.comum)
        self.assertContains(self.client.get(reverse("home")), 'href="/solicitacoes/nova/"')
        self.client.post(reverse("nova_solicitacao"), {
            "loja": self.loja.id, "motivo": "ENXOVAL", "observacao": "",
        })
        self.assertEqual(SolicitacaoDevolucao.objects.count(), 1)


@override_settings(STORAGES=STORAGES_TESTE, AVISOS_EMAIL_SENHA="")
class NotaQueNaoBateTests(EtapaFinanceiroTests):
    """Item 5 (opção do Dan): a nota só libera se bater, SKU a SKU, com a
    diferença da conferência. Se não bater, o Operador pode aceitar mesmo
    assim, com justificativa (não há controle do banco de dados do PDV)."""

    # Aprovada: SKU1 x2, SKU2 x2, SKU3 x3. XML: SKU1 x2, SKU2 x2.

    def aceitar(self, justificativa="Sem lastro fiscal no PDV", usuario=None):
        if usuario:
            self.client.force_login(usuario)
        resposta = self.client.post(
            reverse("aceitar_nota_com_diferenca", args=[self.devolucao.id]),
            {"justificativa": justificativa}, follow=True,
        )
        self.devolucao.refresh_from_db()
        return resposta

    def falta_um_do_sku2(self):
        self.assertEqual(self.concluir_com(sku1=2, sku2=1), "AG_DECISAO_AJUSTE")
        self.decidir("sim")
        self.assertEqual(self.devolucao.status, "AG_NOTA_BSG")

    def test_nota_da_bsg_com_outro_produto_nao_libera(self):
        self.falta_um_do_sku2()
        resposta = self.nota_bsg(itens=(("84263701", 50),), numero="777")
        self.devolucao.refresh_from_db()
        self.assertEqual(self.devolucao.status, "AG_NOTA_BSG")
        self.assertContains(resposta, "não bate com o que faltou")
        self.assertContains(resposta, "84263702: faltou 1, nota da BSG com 0")
        self.assertContains(resposta, "84263701: faltou 0, nota da BSG com 50")
        self.assertContains(resposta, "Aceitar com diferença")

    def test_nota_da_bsg_com_quantidade_errada_nao_libera(self):
        self.falta_um_do_sku2()
        self.nota_bsg(itens=(("84263702", 3),), numero="778")
        self.devolucao.refresh_from_db()
        self.assertEqual(self.devolucao.status, "AG_NOTA_BSG")

    def test_nota_da_bsg_que_bate_libera(self):
        self.falta_um_do_sku2()
        self.nota_bsg(itens=(("84263702", 1),))
        self.devolucao.refresh_from_db()
        self.assertEqual(self.devolucao.status, "PRONTA_FINANCEIRO")

    def test_duas_notas_da_bsg_somam(self):
        self.assertEqual(self.concluir_com(sku1=2), "AG_DECISAO_AJUSTE")   # falta SKU2 x2
        self.decidir("sim")
        self.nota_bsg(itens=(("84263702", 1),), numero="501")
        self.devolucao.refresh_from_db()
        self.assertEqual(self.devolucao.status, "AG_NOTA_BSG")
        self.nota_bsg(itens=(("84263702", 1),), numero="502")
        self.devolucao.refresh_from_db()
        self.assertEqual(self.devolucao.status, "PRONTA_FINANCEIRO")

    def test_operador_aceita_com_justificativa_e_vai_no_aviso(self):
        from django.core import mail

        self.falta_um_do_sku2()
        self.nota_bsg(itens=(("84263701", 50),), numero="777")
        resposta = self.aceitar(justificativa="   ")
        self.assertContains(resposta, "Escreva a justificativa")
        self.assertEqual(self.devolucao.status, "AG_NOTA_BSG")

        resposta = self.aceitar()
        self.assertEqual(self.devolucao.status, "PRONTA_FINANCEIRO")
        self.assertContains(resposta, "Nota aceita com diferença")
        self.assertContains(resposta, "Sem lastro fiscal no PDV")
        self.assertNotContains(resposta, "Aceitar com diferença</button>")

        with self.settings(AVISOS_EMAIL_SENHA="x", FINANCEIRO_AVISO_PARA=["dan@x.com"]):
            self.enviar()
        self.assertEqual(self.devolucao.status, "NO_FINANCEIRO")
        self.assertIn("Justificativa: Sem lastro fiscal no PDV", mail.outbox[0].body)

    def test_aceite_deixa_de_valer_se_a_situacao_mudar(self):
        self.falta_um_do_sku2()
        self.nota_bsg(itens=(("84263701", 50),), numero="777")
        self.aceitar()
        self.assertEqual(self.devolucao.status, "PRONTA_FINANCEIRO")
        # Recontagem: agora falta também do SKU1. O aceite era de outra situação.
        caixa = self.devolucao.conferencia.volumes.first()
        self.client.post(self.url("ajustar_conferencia"), {
            "caixa": caixa.id, "ean": self.EAN[1], "quantidade": 1, "motivo": "Recontagem",
        })
        self.devolucao.refresh_from_db()
        self.assertEqual(self.devolucao.status, "AG_NOTA_BSG")

    def test_complementar_que_nao_bate_pode_ser_aceita(self):
        self.assertEqual(self.concluir_com(sku1=2, sku2=3), "AG_DECISAO_AJUSTE")   # sobra SKU2 x1
        self.decidir("sim")
        self.assertEqual(self.devolucao.status, "AG_NOTA_COMPLEMENTAR")
        tela = self.tela()
        self.assertNotContains(tela, "Aceitar com diferença")   # nenhuma nota chegou ainda
        self.importar(self.devolucao, nota([("84263701", 1)], "88"),
                      modo="COMPLEMENTAR", justificativa="complementar")
        self.devolucao.refresh_from_db()
        self.assertEqual(self.devolucao.status, "AG_NOTA_COMPLEMENTAR")
        tela = self.tela()
        self.assertContains(tela, "84263702: 1 peça(s) a mais sem nota complementar")
        self.aceitar()
        self.assertEqual(self.devolucao.status, "PRONTA_FINANCEIRO")

    def test_sem_nota_nao_ha_o_que_aceitar(self):
        self.falta_um_do_sku2()
        self.assertNotContains(self.tela(), "Aceitar com diferença")
        resposta = self.aceitar()
        self.assertContains(resposta, "alguma nota já chegou")
        self.assertEqual(self.devolucao.status, "AG_NOTA_BSG")

    def test_loja_e_conferente_nao_aceitam(self):
        self.falta_um_do_sku2()
        self.nota_bsg(itens=(("84263701", 50),), numero="777")
        for usuario in (self.comum, self.conferente):
            self.aceitar(usuario=usuario)
            self.assertEqual(self.devolucao.status, "AG_NOTA_BSG")
        self.assertNotContains(self.tela(self.comum), "Aceitar com diferença")


@override_settings(STORAGES=STORAGES_TESTE)
class RevisaoDeSegurancaTests(FluxoBase):

    def _ler(self, texto):
        from .services.importar_xml import XMLInvalido, _ler_nota
        with self.assertRaises(XMLInvalido) as contexto:
            _ler_nota(SimpleUploadedFile("n.xml", texto.encode()))
        return str(contexto.exception)

    def test_xml_com_dtd_ou_entidade_e_recusado(self):
        erro = self._ler('<?xml version="1.0"?><!DOCTYPE a [<!ENTITY x "y">]><a>&x;</a>')
        self.assertIn("não é um XML válido", erro)

    def test_xml_com_quantidade_ou_campo_exagerado_e_recusado(self):
        original = nota([("84263701", 2)], "90").read().decode()
        self.assertIn("quantidade inválida", self._ler(original.replace("<qCom>2", "<qCom>1e30")))
        self.assertIn("grande demais", self._ler(original.replace("84263701", "9" * 80)))

    def test_foto_em_formato_nao_aceito_e_recusada(self):
        from io import BytesIO
        from PIL import Image
        from .forms import FotoItemForm
        for formato, vale in (("PNG", True), ("TIFF", False)):
            saida = BytesIO()
            Image.new("RGB", (8, 8), "red").save(saida, formato)
            form = FotoItemForm({}, {"foto": SimpleUploadedFile("a.jpg", saida.getvalue())})
            self.assertEqual(form.is_valid(), vale, formato)

    def test_codigo_segue_o_maior_numero(self):
        from .views import proximo_numero
        self.assertEqual(proximo_numero(["DEVENX-0009", "DEVLOG-0002", "ANTIGO"]), 10)
        self.assertEqual(proximo_numero([]), 1)

    def test_acao_aberta_por_endereco_volta_ao_inicio(self):
        resposta = self.client.get(reverse("aprovar_solicitacao", args=[1]))
        self.assertRedirects(resposta, reverse("home"), fetch_redirect_response=False)

    def test_devolucao_enviada_nao_e_revalidada(self):
        devolucao = self.aprovada()
        self.importar(devolucao, nota([("84263701", 2)], "90"))
        devolucao.status = "NO_FINANCEIRO"
        devolucao.save(update_fields=["status"])
        for tela in ("validar_xml_devolucao", "divergencias_devolucao"):
            resposta = self.client.post(reverse(tela, args=[devolucao.id]), follow=True)
            self.assertContains(resposta, "não muda mais")
