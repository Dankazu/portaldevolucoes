from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from .models import Devolucao, ItemXMLOrigem, Loja, SolicitacaoDevolucao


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
        self.client.get(reverse("aprovar_solicitacao", args=[solicitacao.id]))
        solicitacao.refresh_from_db()
        self.assertEqual(solicitacao.status, "EM_ANALISE")
        self.assertFalse(Devolucao.objects.exists())

    def test_entrar_e_sair(self):
        url = reverse("solicitacoes_em_analise")
        resposta = self.client.post(reverse("login"), {
            "username": "maria", "password": "senha-teste-1", "next": url,
        })
        self.assertRedirects(resposta, url)
        self.assertRedirects(
            self.client.post(reverse("logout")), reverse("login")
        )
        self.assertEqual(self.client.get(url).status_code, 302)

    def test_senha_errada(self):
        resposta = self.client.post(reverse("login"), {
            "username": "maria", "password": "errada",
        })
        self.assertContains(resposta, "Usuário ou senha incorretos.")


class ImportarXMLTests(TestCase):

    def test_tela_importa_xml(self):
        usuario = User.objects.create_user("maria", password="senha-teste-1")
        self.client.force_login(usuario)
        devolucao = Devolucao.objects.create(
            codigo_processo="DEVLOG-0001", tipo="DEVLOG",
            loja=Loja.objects.create(numero_loja="1", nome_loja="Loja 1"),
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
        self.assertEqual(resposta.status_code, 200)
        item = ItemXMLOrigem.objects.get(devolucao=devolucao)
        self.assertEqual((item.sku, item.quantidade), ("123", 2))
