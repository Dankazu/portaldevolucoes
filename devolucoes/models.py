from django.db import models
from django.contrib.auth.models import User
from django.db.models.functions import Length

import re


class Loja(models.Model):

    numero_loja = models.CharField(
        max_length=20,
        unique=True,
        db_index=True,
        verbose_name="número da loja"
    )

    nome_loja = models.CharField(
        max_length=200,
        verbose_name="nome da loja"
    )

    ativo = models.BooleanField(
        default=True,
        verbose_name="ativo"
    )

    class Meta:
        verbose_name = "Loja"
        verbose_name_plural = "Lojas"
        # Número em ordem crescente (2, 19, 20, 21), não como texto
        # (19, 2, 20): primeiro pelo tamanho, depois pelo número.
        ordering = [Length("numero_loja"), "numero_loja"]

    def __str__(self):
        return f"{self.numero_loja} - {self.nome_loja}"


class PerfilUsuario(models.Model):
    """Perfil de acesso do usuário.

    - Loja: só vê e abre as solicitações e devoluções da sua loja.
    - Operador: vê todas as lojas, aprova/reprova solicitações e
      importa/valida o XML e as divergências.
    - Conferente: vê todas as lojas e confere a mercadoria física
      (bipagem); não aprova nem mexe no XML.
    O administrador (superusuário) continua podendo tudo.
    """

    LOJA = "LOJA"
    OPERADOR = "OPERADOR"
    CONFERENTE = "CONFERENTE"

    PAPEIS = [
        (LOJA, "Loja"),
        (OPERADOR, "Operador"),
        (CONFERENTE, "Conferente"),
    ]

    papel = models.CharField(
        max_length=20,
        choices=PAPEIS,
        default=LOJA,
        db_default=LOJA,
        verbose_name="perfil"
    )

    usuario = models.OneToOneField(
        User,
        on_delete=models.CASCADE,
        related_name="perfil",
        verbose_name="usuário"
    )

    loja = models.ForeignKey(
        Loja,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="usuarios",
        verbose_name="loja"
    )

    class Meta:
        verbose_name = "Perfil do usuário"
        verbose_name_plural = "Perfis dos usuários"

    def __str__(self):
        if self.papel != self.LOJA:
            return f"{self.usuario} - {self.get_papel_display()}"
        return f"{self.usuario} - {self.loja or 'sem loja'}"


class Produto(models.Model):

    sku = models.CharField(
        max_length=50,
        unique=True,
        db_index=True,
        verbose_name="SKU"
    )

    ean = models.CharField(
        max_length=20,
        db_index=True,
        verbose_name="EAN"
    )

    familia = models.CharField(
        max_length=100,
        verbose_name="família"
    )

    ativo = models.BooleanField(
        default=True,
        verbose_name="ativo"
    )

    data_cadastro = models.DateTimeField(
        auto_now_add=True,
        verbose_name="data de cadastro"
    )

    data_atualizacao = models.DateTimeField(
        auto_now=True,
        verbose_name="data de atualização"
    )

    class Meta:

        verbose_name = "Produto"

        verbose_name_plural = "Produtos"

        ordering = [
            "familia",
            "sku"
        ]

        indexes = [
            models.Index(fields=["sku"]),
            models.Index(fields=["ean"]),
            models.Index(fields=["familia"]),
        ]

    def __str__(self):

        return f"{self.sku} - {self.familia}"


class Devolucao(models.Model):

    TIPOS_DEVOLUCAO = [
        ("DEVENX", "Devolução Enxoval"),
        ("DEVLOG", "Devolução Logística"),
        ("DEVLOT", "Devolução por Lote"),
    ]

    STATUS_CHOICES = [
        ("REGISTRADA", "Registrada"),
        ("VALIDACAO_XML", "Validação XML"),
        ("AG_APROVACAO", "Aguardando Aprovação"),
        ("APROVADA", "Aprovada"),
        ("RECUSADA", "Recusada"),
        ("NF_EMITIDA", "NF Emitida"),
        ("CONFERENCIA", "Conferência"),
        # Depois da conferência concluída (ver services/financeiro.py).
        ("AG_DECISAO_AJUSTE", "Aguardando decisão dos ajustes"),
        ("AG_NOTA_BSG", "Aguardando nota BSG"),
        ("AG_NOTA_COMPLEMENTAR", "Aguardando nota complementar"),
        ("PRONTA_FINANCEIRO", "Pronta para o financeiro"),
        ("NO_FINANCEIRO", "No financeiro"),
        ("CONCLUIDA", "Concluída"),
    ]

    # Enviada ao financeiro ou concluída: não volta atrás. O XML e a
    # conferência não mudam mais (nem substituir nota, nem ajustar quantidade).
    STATUS_ENCERRADOS = ("NO_FINANCEIRO", "CONCLUIDA")

    @property
    def encerrada(self):
        return self.status in self.STATUS_ENCERRADOS

    solicitacao_origem = models.ForeignKey(
        "SolicitacaoDevolucao",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="devolucoes_geradas",
        verbose_name="solicitação de origem"
    )

    codigo_processo = models.CharField(
        max_length=20,
        unique=True,
        db_index=True,
        verbose_name="código do processo"
    )

    tipo = models.CharField(
        max_length=10,
        choices=TIPOS_DEVOLUCAO
    )

    loja = models.ForeignKey(
        Loja,
        on_delete=models.PROTECT
    )

    nota_fiscal_origem = models.CharField(
        max_length=255,
        blank=True,
        null=True,
        verbose_name="nota fiscal de origem"
    )

    data_solicitacao = models.DateField(verbose_name="data da solicitação")

    data_prevista_cd = models.DateField(
        blank=True,
        null=True,
        verbose_name="data prevista no CD"
    )

    status = models.CharField(
        max_length=30,
        choices=STATUS_CHOICES,
        default="REGISTRADA"
    )

    motivo = models.TextField(
        blank=True,
        null=True
    )

    criado_por = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="devolucoes_criadas",
        verbose_name="criado por"
    )

    criado_em = models.DateTimeField(
        auto_now_add=True,
        verbose_name="criado em"
    )

    class Meta:

        verbose_name = "Devolução"

        verbose_name_plural = "Devoluções"

        ordering = [
            "-criado_em"
        ]

        constraints = [
            # Uma solicitação aprovada gera uma única devolução.
            models.UniqueConstraint(
                fields=["solicitacao_origem"],
                condition=models.Q(solicitacao_origem__isnull=False),
                name="uma_devolucao_por_solicitacao",
            ),
        ]

    def __str__(self):

        return self.codigo_processo


class ItemDevolucao(models.Model):

    STATUS_VALIDACAO = [

        ("PENDENTE", "Pendente"),

        ("APROVADO", "Aprovado"),

        ("REJEITADO", "Rejeitado"),

        ("DIVERGENTE", "Divergente"),
    ]

    devolucao = models.ForeignKey(
        Devolucao,
        on_delete=models.CASCADE,
        verbose_name="devolução"
    )

    produto = models.ForeignKey(
        Produto,
        on_delete=models.PROTECT,
        blank=True,
        null=True
    )

    nota_fiscal_origem = models.CharField(
        max_length=50,
        blank=True,
        null=True,
        verbose_name="nota fiscal de origem"
    )

    sku = models.CharField(
        max_length=50,
        verbose_name="SKU"
    )

    ean = models.CharField(
        max_length=50,
        blank=True,
        null=True,
        verbose_name="EAN"
    )

    cfop = models.CharField(
        max_length=10,
        blank=True,
        null=True,
        verbose_name="CFOP"
    )

    quantidade_solicitada = models.IntegerField(verbose_name="quantidade solicitada")

    quantidade_xml_origem = models.IntegerField(
        default=0,
        verbose_name="quantidade no XML de origem"
    )

    quantidade_xml_devolucao = models.IntegerField(
        default=0,
        verbose_name="quantidade no XML de devolução"
    )

    aprovado = models.BooleanField(
        default=False
    )

    divergencia = models.BooleanField(
        default=False,
        verbose_name="divergência"
    )

    status_validacao = models.CharField(
        max_length=30,
        choices=STATUS_VALIDACAO,
        default="PENDENTE",
        verbose_name="status da validação"
    )

    valor_unitario = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0,
        verbose_name="valor unitário"
    )

    class Meta:

        verbose_name = "Item de Devolução"

        verbose_name_plural = "Itens de Devolução"

    def __str__(self):

        return self.sku


class ItemXMLOrigem(models.Model):

    devolucao = models.ForeignKey(
        Devolucao,
        on_delete=models.CASCADE,
        verbose_name="devolução"
    )

    numero_nf = models.CharField(
        max_length=50,
        blank=True,
        null=True,
        verbose_name="número da NF"
    )

    sku = models.CharField(
        max_length=50,
        db_index=True,
        verbose_name="SKU"
    )

    ean = models.CharField(
        max_length=50,
        blank=True,
        null=True,
        verbose_name="EAN"
    )

    cfop = models.CharField(
        max_length=10,
        blank=True,
        null=True,
        verbose_name="CFOP"
    )

    quantidade = models.IntegerField(
        default=0
    )

    arquivo_xml = models.CharField(
        max_length=255,
        blank=True,
        null=True,
        verbose_name="arquivo XML"
    )

    data_importacao = models.DateTimeField(
        auto_now_add=True,
        verbose_name="data de importação"
    )

    # Chave de acesso da NF-e (atributo Id de infNFe) ou, sem ela, o hash
    # do arquivo. Impede que a mesma nota entre em duas devoluções.
    chave_nota = models.CharField(
        max_length=64,
        blank=True,
        default="",
        db_default="",
        db_index=True,
        verbose_name="chave da nota"
    )

    class Meta:

        verbose_name = "Item XML de Origem"

        verbose_name_plural = "Itens XML de Origem"

    def __str__(self):

        return f"{self.sku} - NF {self.numero_nf}"


class Divergencia(models.Model):

    STATUS_CHOICES = [

        ("OK", "OK"),

        ("DIVERGENTE", "Divergente"),

        (
            "NAO_ENCONTRADO_NO_XML",
            "Não Encontrado no XML"
        ),

        (
            "EXISTE_APENAS_NO_XML",
            "Existe Apenas no XML"
        ),
    ]

    devolucao = models.ForeignKey(
        Devolucao,
        on_delete=models.CASCADE,
        verbose_name="devolução"
    )

    sku = models.CharField(
        max_length=50,
        verbose_name="SKU"
    )

    quantidade_planilha = models.IntegerField(
        default=0,
        verbose_name="quantidade na planilha"
    )

    quantidade_xml = models.IntegerField(
        default=0,
        verbose_name="quantidade no XML"
    )

    ean = models.CharField(
        max_length=50,
        blank=True,
        null=True,
        verbose_name="EAN"
    )

    cfop = models.CharField(
        max_length=10,
        blank=True,
        null=True,
        verbose_name="CFOP"
    )

    status = models.CharField(
        max_length=50,
        choices=STATUS_CHOICES
    )

    criado_em = models.DateTimeField(
        auto_now_add=True,
        verbose_name="criado em"
    )

    class Meta:

        verbose_name = "Divergência"

        verbose_name_plural = "Divergências"

    def __str__(self):

        return f"{self.sku} - {self.status}"


class DemandaAprovacao(models.Model):

    STATUS = [
        ("PENDENTE", "Pendente"),
        ("APROVADA", "Aprovada"),
        ("RECUSADA", "Recusada"),
    ]

    devolucao = models.ForeignKey(
        Devolucao,
        on_delete=models.CASCADE,
        verbose_name="devolução"
    )

    motivo = models.TextField()

    status = models.CharField(
        max_length=20,
        choices=STATUS,
        default="PENDENTE"
    )

    observacao_admin = models.TextField(
        blank=True,
        null=True,
        verbose_name="observação do administrador"
    )

    data_criacao = models.DateTimeField(
        auto_now_add=True,
        verbose_name="data de criação"
    )

    class Meta:

        verbose_name = "Demanda de Aprovação"

        verbose_name_plural = "Demandas de Aprovação"

    def __str__(self):

        return f"Demanda {self.id}"

class SolicitacaoDevolucao(models.Model):

    STATUS_CHOICES = [

        ("ABERTA", "Aberta"),

        ("EM_ANALISE", "Em Análise"),

        ("APROVADA", "Aprovada"),

        ("REPROVADA", "Reprovada"),

    ]

    MOTIVO_CHOICES = [

        ("LOGISTICA", "Logística"),

        ("ENXOVAL", "Enxoval"),

        ("LOTE", "Lote"),
    ]

    codigo = models.CharField(
        max_length=20,
        unique=True,
        verbose_name="código"
    )

    loja = models.ForeignKey(
        Loja,
        on_delete=models.PROTECT
    )

    motivo = models.CharField(
        max_length=20,
        choices=MOTIVO_CHOICES
    )

    status = models.CharField(
        max_length=30,
        choices=STATUS_CHOICES,
        default="ABERTA"
    )

    observacao = models.TextField(
        blank=True,
        null=True,
        verbose_name="observação"
    )

    criado_por = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        verbose_name="criado por"
    )

    criado_em = models.DateTimeField(
        auto_now_add=True,
        verbose_name="criado em"
    )

    # Histórico da decisão (aprovação ou reprovação).
    decidido_por = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="solicitacoes_decididas",
        verbose_name="decidido por"
    )

    decidido_em = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="decidido em"
    )

    # db_default: o banco preenche sozinho se uma versão anterior do
    # código gravar sem este campo (por exemplo, durante um deploy).
    justificativa_reprovacao = models.TextField(
        blank=True,
        default="",
        db_default="",
        verbose_name="justificativa da reprovação"
    )

    class Meta:

        verbose_name = "Solicitação"

        verbose_name_plural = "Solicitações"

        ordering = [
            "-criado_em"
        ]

    def __str__(self):

        return self.codigo

class ItemSolicitacao(models.Model):

    solicitacao = models.ForeignKey(
        SolicitacaoDevolucao,
        on_delete=models.CASCADE,
        verbose_name="solicitação"
    )

    produto = models.ForeignKey(
        Produto,
        on_delete=models.PROTECT
    )

    quantidade = models.IntegerField(
        default=1
    )

    class Meta:

        verbose_name = (
            "Item da Solicitação"
        )

        verbose_name_plural = (
            "Itens da Solicitação"
        )

    def __str__(self):

        return (
            f"{self.produto.sku}"
        )

class FotoItemSolicitacao(models.Model):

    item_solicitacao = models.ForeignKey(
        ItemSolicitacao,
        on_delete=models.CASCADE,
        related_name="fotos",
        verbose_name="item da solicitação"
    )

    foto = models.ImageField(
        upload_to="solicitacoes/%Y/%m/"
    )

    criado_em = models.DateTimeField(
        auto_now_add=True,
        verbose_name="criado em"
    )

    class Meta:

        verbose_name = (
            "Foto do Item"
        )

        verbose_name_plural = (
            "Fotos dos Itens"
        )

    def __str__(self):

        return (
            f"Foto Item {self.item_solicitacao.id}"
        )


class VersaoRegra(models.Model):
    """Texto completo das regras de negócio em cada versão."""

    numero = models.PositiveIntegerField(
        unique=True,
        verbose_name="número"
    )

    titulo = models.CharField(
        max_length=200,
        verbose_name="título"
    )

    texto = models.TextField()

    criado_por = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        verbose_name="criado por"
    )

    criado_em = models.DateTimeField(
        auto_now_add=True,
        verbose_name="criado em"
    )

    class Meta:

        verbose_name = "Versão das Regras"

        verbose_name_plural = "Versões das Regras"

        ordering = ["-numero"]

    def __str__(self):

        return f"Versão {self.numero} - {self.titulo}"


class TesteRegra(models.Model):
    """
    Uma alteração a ser testada. Formato da descrição:

        [Novo] Título
        Antes: ...
        Agora: ...
        Onde testar: Nome da tela | /endereco/
        1. Primeiro passo
        2. Segundo passo
    """

    TIPOS = ("Novo", "Alterado")

    ROTULOS = ("Antes", "Agora", "Como testar")

    versao = models.ForeignKey(
        VersaoRegra,
        on_delete=models.CASCADE,
        related_name="testes",
        verbose_name="versão"
    )

    descricao = models.TextField(verbose_name="descrição")

    class Meta:

        verbose_name = "Teste da Regra"

        verbose_name_plural = "Testes das Regras"

        ordering = ["id"]

    def __str__(self):

        return self.titulo

    @property
    def tipo(self):

        for tipo in self.TIPOS:

            if self.descricao.lower().startswith(f"[{tipo.lower()}]"):
                return tipo

        return ""

    @property
    def titulo(self):

        linha = self.descricao.split("\n")[0]

        if self.tipo:
            linha = linha[len(self.tipo) + 2:]

        return linha.strip()

    PASSO = re.compile(r"\d+[.)]\s+")

    ONDE = re.compile(r"onde testar:\s*(.+?)\s*\|\s*(/(?!/)\S*)$", re.I)

    @property
    def linhas(self):

        return self.descricao.split("\n")[1:]

    @property
    def onde(self):
        """(nome, endereço) da tela. Só aceita endereços do portal."""

        for linha in self.linhas:

            tela = self.ONDE.match(linha)

            if tela:
                return tela.groups()

        return None

    @property
    def passos(self):

        return [
            self.PASSO.sub("", linha, count=1)
            for linha in self.linhas
            if self.PASSO.match(linha)
        ]

    @property
    def detalhes(self):
        """Pares (rótulo, texto); o rótulo pode ser vazio."""

        pares = []

        for linha in self.linhas:

            if self.PASSO.match(linha) or self.ONDE.match(linha):
                continue

            rotulo, separador, texto = linha.partition(":")

            if separador and rotulo.strip().capitalize() in self.ROTULOS:
                pares.append((rotulo.strip().capitalize(), texto.strip()))
            else:
                pares.append(("", linha))

        return pares


class ResultadoTeste(models.Model):
    """Cada marcação fica guardada: vale a mais recente."""

    teste = models.ForeignKey(
        TesteRegra,
        on_delete=models.CASCADE,
        related_name="resultados"
    )

    funcionou = models.BooleanField()

    observacao = models.TextField(
        blank=True,
        verbose_name="observação"
    )

    usuario = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        verbose_name="usuário"
    )

    criado_em = models.DateTimeField(
        auto_now_add=True,
        verbose_name="criado em"
    )

    class Meta:

        verbose_name = "Resultado do Teste"

        verbose_name_plural = "Resultados dos Testes"

        ordering = ["-id"]


class ConferenciaFisica(models.Model):
    """Conferência física da devolução no CD (seção 11 do descritivo):
    o Conferente bipa as peças recebidas e o sistema compara com o XML."""

    STATUS_CHOICES = [
        ("EM_ANDAMENTO", "Em andamento"),
        ("CONCLUIDA", "Concluída"),
    ]

    RESULTADO_CHOICES = [
        ("OK", "Sem divergência"),
        ("DIVERGENTE", "Com divergência"),
    ]

    devolucao = models.OneToOneField(
        Devolucao,
        on_delete=models.PROTECT,
        related_name="conferencia",
        verbose_name="devolução"
    )

    conferente = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="conferencias",
        verbose_name="conferente"
    )

    status = models.CharField(
        max_length=20,
        choices=STATUS_CHOICES,
        default="EM_ANDAMENTO",
        verbose_name="status"
    )

    resultado = models.CharField(
        max_length=20,
        choices=RESULTADO_CHOICES,
        blank=True,
        default="",
        verbose_name="resultado"
    )

    iniciada_em = models.DateTimeField(
        auto_now_add=True,
        verbose_name="iniciada em"
    )

    concluida_em = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="concluída em"
    )

    concluida_por = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="conferencias_concluidas",
        verbose_name="concluída por"
    )

    class Meta:
        verbose_name = "Conferência física"
        verbose_name_plural = "Conferências físicas"
        ordering = ["-iniciada_em"]

    def __str__(self):
        return f"Conferência {self.devolucao}"


class VolumeConferencia(models.Model):
    """Caixa (volume/BIN) da conferência: o Conferente bipa a etiqueta
    (ex.: CCG0000001), bipa as peças até lotar e encerra antes de abrir a
    próxima. Serve para achar em que caixa está uma divergência."""

    ABERTA = "ABERTA"
    ENCERRADA = "ENCERRADA"

    STATUS_CHOICES = [
        (ABERTA, "Aberta"),
        (ENCERRADA, "Encerrada"),
    ]

    conferencia = models.ForeignKey(
        ConferenciaFisica,
        on_delete=models.CASCADE,
        related_name="volumes",
        verbose_name="conferência"
    )

    etiqueta = models.CharField(
        max_length=30,
        verbose_name="etiqueta"
    )

    status = models.CharField(
        max_length=10,
        choices=STATUS_CHOICES,
        default=ABERTA,
        db_default=ABERTA,
        verbose_name="status"
    )

    aberta_por = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="volumes_abertos",
        verbose_name="aberta por"
    )

    aberta_em = models.DateTimeField(
        auto_now_add=True,
        verbose_name="aberta em"
    )

    encerrada_por = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="volumes_encerrados",
        verbose_name="encerrada por"
    )

    encerrada_em = models.DateTimeField(
        null=True,
        blank=True,
        verbose_name="encerrada em"
    )

    class Meta:
        verbose_name = "Caixa da conferência"
        verbose_name_plural = "Caixas da conferência"
        ordering = ["aberta_em", "id"]
        constraints = [
            models.UniqueConstraint(
                fields=["conferencia", "etiqueta"],
                name="etiqueta_unica_na_conferencia",
            ),
            # No máximo uma caixa aberta por vez em cada conferência.
            models.UniqueConstraint(
                fields=["conferencia"],
                condition=models.Q(status="ABERTA"),
                name="uma_caixa_aberta_por_conferencia",
            ),
        ]

    def __str__(self):
        return self.etiqueta


class ItemConferencia(models.Model):
    """Uma linha da conferência: peças recebidas de um SKU (ou de um EAN
    não cadastrado). Ao concluir, grava também o faturado e o resultado."""

    RESULTADO_CHOICES = [
        ("OK", "OK"),
        ("FALTA", "Falta"),
        ("SOBRA", "Sobra"),
        ("NAO_FATURADO", "Não está no XML"),
        ("NAO_IDENTIFICADO", "EAN não cadastrado"),
    ]

    conferencia = models.ForeignKey(
        ConferenciaFisica,
        on_delete=models.CASCADE,
        related_name="itens",
        verbose_name="conferência"
    )

    # Vazio só nas faltas gravadas ao concluir (SKU do XML que não chegou).
    volume = models.ForeignKey(
        VolumeConferencia,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="itens",
        verbose_name="caixa"
    )

    sku = models.CharField(
        max_length=50,
        blank=True,
        default="",
        verbose_name="SKU"
    )

    ean = models.CharField(
        max_length=20,
        blank=True,
        default="",
        verbose_name="EAN"
    )

    quantidade_recebida = models.PositiveIntegerField(
        default=0,
        verbose_name="quantidade recebida"
    )

    quantidade_faturada = models.PositiveIntegerField(
        null=True,
        blank=True,
        verbose_name="quantidade faturada"
    )

    resultado = models.CharField(
        max_length=20,
        choices=RESULTADO_CHOICES,
        blank=True,
        default="",
        verbose_name="resultado"
    )

    class Meta:
        verbose_name = "Item conferido"
        verbose_name_plural = "Itens conferidos"
        ordering = ["sku", "ean"]
        constraints = [
            models.UniqueConstraint(
                fields=["conferencia", "volume", "sku", "ean"],
                condition=models.Q(volume__isnull=False),
                name="item_conferencia_unico_na_caixa",
            ),
            models.UniqueConstraint(
                fields=["conferencia", "sku", "ean"],
                condition=models.Q(volume__isnull=True),
                name="item_conferencia_unico_sem_caixa",
            ),
        ]

    @property
    def quantidade_divergente(self):
        if self.quantidade_faturada is None:
            return None
        return self.quantidade_recebida - self.quantidade_faturada

    def __str__(self):
        return f"{self.sku or self.ean}: {self.quantidade_recebida}"


class AjusteConferencia(models.Model):
    """Ajuste forçado de quantidade feito pelo Operador (quem, quando, de
    quanto para quanto). A bipagem soma sempre uma peça por leitura."""

    conferencia = models.ForeignKey(
        ConferenciaFisica,
        on_delete=models.CASCADE,
        related_name="ajustes",
        verbose_name="conferência"
    )

    volume = models.ForeignKey(
        VolumeConferencia,
        on_delete=models.PROTECT,
        related_name="ajustes",
        verbose_name="caixa"
    )

    sku = models.CharField(max_length=50, blank=True, default="", verbose_name="SKU")

    ean = models.CharField(max_length=20, verbose_name="EAN")

    quantidade_anterior = models.PositiveIntegerField(verbose_name="quantidade anterior")

    quantidade_nova = models.PositiveIntegerField(verbose_name="quantidade nova")

    motivo = models.CharField(max_length=200, blank=True, default="", verbose_name="motivo")

    ajustado_por = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="ajustes_conferencia",
        verbose_name="ajustado por"
    )

    ajustado_em = models.DateTimeField(auto_now_add=True, verbose_name="ajustado em")

    class Meta:
        verbose_name = "Ajuste forçado da conferência"
        verbose_name_plural = "Ajustes forçados da conferência"
        ordering = ["-ajustado_em", "-id"]

    def __str__(self):
        return f"{self.volume} {self.sku or self.ean}: {self.quantidade_anterior} → {self.quantidade_nova}"


class ImportacaoXML(models.Model):
    """Histórico das cargas de XML de uma devolução: quem, quando, como e
    por quê. Depois da primeira carga, o Operador escolhe entre somar uma
    nota complementar ou substituir as notas, sempre com justificativa."""

    INICIAL = "INICIAL"
    COMPLEMENTAR = "COMPLEMENTAR"
    SUBSTITUICAO = "SUBSTITUICAO"

    MODOS = [
        (INICIAL, "Primeira carga"),
        (COMPLEMENTAR, "Nota complementar"),
        (SUBSTITUICAO, "Substituição de nota"),
    ]

    devolucao = models.ForeignKey(
        Devolucao,
        on_delete=models.CASCADE,
        related_name="importacoes_xml",
        verbose_name="devolução"
    )

    modo = models.CharField(max_length=20, choices=MODOS, verbose_name="modo")

    justificativa = models.TextField(blank=True, default="", verbose_name="justificativa")

    importado_por = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="importacoes_xml",
        verbose_name="importado por"
    )

    importado_em = models.DateTimeField(auto_now_add=True, verbose_name="importado em")

    pecas_antes = models.PositiveIntegerField(default=0, verbose_name="peças no fiscal antes")

    pecas_depois = models.PositiveIntegerField(default=0, verbose_name="peças no fiscal depois")

    class Meta:
        verbose_name = "Importação de XML"
        verbose_name_plural = "Importações de XML"
        ordering = ["-importado_em", "-id"]

    def __str__(self):
        return f"{self.devolucao} · {self.get_modo_display()} · {self.importado_em:%d/%m/%Y %H:%M}"


class NotaXML(models.Model):
    """Cada nota (arquivo XML) que entrou numa devolução, guardada como
    chegou. Uma nota substituída sai do fiscal, mas fica aqui para sempre,
    marcada com a importação que a substituiu."""

    devolucao = models.ForeignKey(
        Devolucao,
        on_delete=models.CASCADE,
        related_name="notas_xml",
        verbose_name="devolução"
    )

    # Vazia nas notas carregadas antes do histórico existir: elas são
    # guardadas (só os itens lidos) quando forem substituídas.
    importacao = models.ForeignKey(
        ImportacaoXML,
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="notas",
        verbose_name="importação"
    )

    chave_nota = models.CharField(max_length=64, db_index=True, verbose_name="chave da nota")

    numero_nf = models.CharField(max_length=50, blank=True, default="", verbose_name="número da NF")

    arquivo = models.CharField(max_length=255, blank=True, default="", verbose_name="arquivo")

    conteudo = models.TextField(blank=True, default="", verbose_name="conteúdo do XML")

    itens = models.JSONField(default=list, verbose_name="itens lidos")

    pecas = models.PositiveIntegerField(default=0, verbose_name="peças")

    substituida_por = models.ForeignKey(
        ImportacaoXML,
        on_delete=models.RESTRICT,
        null=True,
        blank=True,
        related_name="notas_substituidas",
        verbose_name="substituída por"
    )

    class Meta:
        verbose_name = "Nota XML guardada"
        verbose_name_plural = "Notas XML guardadas"
        ordering = ["id"]

    @property
    def ativa(self):
        return self.substituida_por_id is None

    def __str__(self):
        return f"NF {self.numero_nf or '?'} ({self.arquivo or self.chave_nota[:12]})"


class NotaBSG(models.Model):
    """Nota fiscal emitida pela BSG quando a loja devolveu a menos do que
    faturou: guardada como chegou. Não entra no fiscal da devolução."""

    devolucao = models.ForeignKey(
        Devolucao,
        on_delete=models.CASCADE,
        related_name="notas_bsg",
        verbose_name="devolução"
    )

    chave_nota = models.CharField(max_length=64, db_index=True, verbose_name="chave da nota")

    numero_nf = models.CharField(max_length=50, blank=True, default="", verbose_name="número da NF")

    arquivo = models.CharField(max_length=255, blank=True, default="", verbose_name="arquivo")

    conteudo = models.TextField(verbose_name="conteúdo do XML")

    itens = models.JSONField(default=list, verbose_name="itens lidos")

    pecas = models.PositiveIntegerField(default=0, verbose_name="peças")

    anexada_por = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="notas_bsg_anexadas",
        verbose_name="anexada por"
    )

    anexada_em = models.DateTimeField(auto_now_add=True, verbose_name="anexada em")

    class Meta:
        verbose_name = "Nota fiscal BSG"
        verbose_name_plural = "Notas fiscais BSG"
        ordering = ["-anexada_em", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["devolucao", "chave_nota"],
                name="nota_bsg_unica_na_devolucao",
            ),
        ]

    def __str__(self):
        return f"NF BSG {self.numero_nf or '?'} · {self.devolucao}"


class EtapaFinanceira(models.Model):
    """Envio ao financeiro (quem e quando) e o encontro de contas feito
    pelo contas a receber, com valor, data e observação opcionais."""

    devolucao = models.OneToOneField(
        Devolucao,
        on_delete=models.CASCADE,
        related_name="financeiro",
        verbose_name="devolução"
    )

    enviada_por = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="devolucoes_enviadas_ao_financeiro",
        verbose_name="enviada por"
    )

    enviada_em = models.DateTimeField(auto_now_add=True, verbose_name="enviada em")

    aviso_enviado_para = models.TextField(blank=True, default="", verbose_name="aviso enviado para")

    concluida_por = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="encontros_de_contas",
        verbose_name="encontro de contas feito por"
    )

    concluida_em = models.DateTimeField(null=True, blank=True, verbose_name="encontro de contas feito em")

    valor = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True, verbose_name="valor")

    data_encontro = models.DateField(null=True, blank=True, verbose_name="data do encontro de contas")

    observacao = models.TextField(blank=True, default="", verbose_name="observação")

    class Meta:
        verbose_name = "Etapa do financeiro"
        verbose_name_plural = "Etapas do financeiro"
        ordering = ["-enviada_em"]

    def __str__(self):
        return f"{self.devolucao} · {'concluída' if self.concluida_em else 'no financeiro'}"


class DecisaoAjusteFiscal(models.Model):
    """Divergência na conferência: o Operador (ou admin) decide se segue
    com os ajustes fiscais (nota complementar / nota da BSG) ou se a
    devolução vai direto ao financeiro sem as notas. Vale a mais recente;
    as anteriores ficam no histórico."""

    devolucao = models.ForeignKey(
        Devolucao,
        on_delete=models.CASCADE,
        related_name="decisoes_ajuste",
        verbose_name="devolução"
    )

    seguir = models.BooleanField(verbose_name="seguir com os ajustes fiscais")

    observacao = models.TextField(blank=True, default="", verbose_name="observação")

    decidida_por = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="decisoes_de_ajuste",
        verbose_name="decidida por"
    )

    decidida_em = models.DateTimeField(auto_now_add=True, verbose_name="decidida em")

    class Meta:
        verbose_name = "Decisão dos ajustes fiscais"
        verbose_name_plural = "Decisões dos ajustes fiscais"
        ordering = ["-decidida_em", "-id"]

    def __str__(self):
        return f"{self.devolucao} · {'com ajustes' if self.seguir else 'sem ajustes'}"


class AceiteNotaComDiferenca(models.Model):
    """A nota (da BSG ou complementar) não bateu com a diferença da
    conferência e o Operador (ou admin) aceitou mesmo assim, com
    justificativa: não há controle do banco de dados do PDV e pode faltar lastro
    fiscal. Guarda a situação aceita (o que faltou, sobrou e o que as notas
    da BSG cobrem): se ela mudar depois, o aceite deixa de valer."""

    devolucao = models.ForeignKey(
        Devolucao,
        on_delete=models.CASCADE,
        related_name="aceites_nota",
        verbose_name="devolução"
    )

    situacao = models.JSONField(default=dict, verbose_name="situação aceita")

    justificativa = models.TextField(verbose_name="justificativa")

    aceito_por = models.ForeignKey(
        User,
        on_delete=models.PROTECT,
        related_name="aceites_de_nota",
        verbose_name="aceito por"
    )

    aceito_em = models.DateTimeField(auto_now_add=True, verbose_name="aceito em")

    class Meta:
        verbose_name = "Nota aceita com diferença"
        verbose_name_plural = "Notas aceitas com diferença"
        ordering = ["-aceito_em", "-id"]

    def __str__(self):
        return f"{self.devolucao} · nota aceita com diferença"


class TentativaLogin(models.Model):
    """Erros de senha recentes, para bloquear tentativas em série.
    A chave é um código (HMAC) do usuário ou do endereço IP: o portal não
    guarda o IP nem o nome digitado. Registros antigos são apagados."""

    chave = models.CharField(max_length=64, unique=True, verbose_name="chave")

    falhas = models.PositiveIntegerField(default=0, verbose_name="falhas")

    primeira_em = models.DateTimeField(verbose_name="primeira falha em")

    bloqueado_ate = models.DateTimeField(null=True, blank=True, verbose_name="bloqueado até")

    class Meta:
        verbose_name = "Tentativa de login"
        verbose_name_plural = "Tentativas de login"

    def __str__(self):
        return f"{self.chave[:8]}… · {self.falhas} falha(s)"
