from django.db import models
from django.contrib.auth.models import User


class Loja(models.Model):

    numero_loja = models.CharField(
        max_length=20,
        unique=True,
        db_index=True
    )

    nome_loja = models.CharField(
        max_length=200
    )

    ativo = models.BooleanField(
        default=True
    )

    class Meta:
        verbose_name = "Loja"
        verbose_name_plural = "Lojas"
        ordering = ["numero_loja"]

    def __str__(self):
        return f"{self.numero_loja} - {self.nome_loja}"


class Produto(models.Model):

    sku = models.CharField(
        max_length=50,
        unique=True,
        db_index=True
    )

    ean = models.CharField(
        max_length=20,
        db_index=True
    )

    familia = models.CharField(
        max_length=100
    )

    ativo = models.BooleanField(
        default=True
    )

    data_cadastro = models.DateTimeField(
        auto_now_add=True
    )

    data_atualizacao = models.DateTimeField(
        auto_now=True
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
        ("CONCLUIDA", "Concluída"),
    ]

    solicitacao_origem = models.ForeignKey(
        "SolicitacaoDevolucao",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="devolucoes_geradas"
)

    codigo_processo = models.CharField(
        max_length=20,
        unique=True,
        db_index=True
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
        null=True
    )

    data_solicitacao = models.DateField()

    data_prevista_cd = models.DateField(
        blank=True,
        null=True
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
        related_name="devolucoes_criadas"
    )

    criado_em = models.DateTimeField(
        auto_now_add=True
    )

    class Meta:

        verbose_name = "Devolução"

        verbose_name_plural = "Devoluções"

        ordering = [
            "-criado_em"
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
        on_delete=models.CASCADE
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
        null=True
    )

    sku = models.CharField(
        max_length=50
    )

    ean = models.CharField(
        max_length=50,
        blank=True,
        null=True
    )

    cfop = models.CharField(
        max_length=10,
        blank=True,
        null=True
    )

    quantidade_solicitada = models.IntegerField()

    quantidade_xml_origem = models.IntegerField(
        default=0
    )

    quantidade_xml_devolucao = models.IntegerField(
        default=0
    )

    aprovado = models.BooleanField(
        default=False
    )

    divergencia = models.BooleanField(
        default=False
    )

    status_validacao = models.CharField(
        max_length=30,
        choices=STATUS_VALIDACAO,
        default="PENDENTE"
    )

    valor_unitario = models.DecimalField(
        max_digits=12,
        decimal_places=2,
        default=0
    )

    class Meta:

        verbose_name = "Item de Devolução"

        verbose_name_plural = "Itens de Devolução"

    def __str__(self):

        return self.sku


class ItemXMLOrigem(models.Model):

    devolucao = models.ForeignKey(
        Devolucao,
        on_delete=models.CASCADE
    )

    numero_nf = models.CharField(
        max_length=50,
        blank=True,
        null=True
    )

    sku = models.CharField(
        max_length=50,
        db_index=True
    )

    ean = models.CharField(
        max_length=50,
        blank=True,
        null=True
    )

    cfop = models.CharField(
        max_length=10,
        blank=True,
        null=True
    )

    quantidade = models.IntegerField(
        default=0
    )

    arquivo_xml = models.CharField(
        max_length=255,
        blank=True,
        null=True
    )

    data_importacao = models.DateTimeField(
        auto_now_add=True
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
        on_delete=models.CASCADE
    )

    sku = models.CharField(
        max_length=50
    )

    quantidade_planilha = models.IntegerField(
        default=0
    )

    quantidade_xml = models.IntegerField(
        default=0
    )

    ean = models.CharField(
        max_length=50,
        blank=True,
        null=True
    )

    cfop = models.CharField(
        max_length=10,
        blank=True,
        null=True
    )

    status = models.CharField(
        max_length=50,
        choices=STATUS_CHOICES
    )

    criado_em = models.DateTimeField(
        auto_now_add=True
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
        on_delete=models.CASCADE
    )

    motivo = models.TextField()

    status = models.CharField(
        max_length=20,
        choices=STATUS,
        default="PENDENTE"
    )

    observacao_admin = models.TextField(
        blank=True,
        null=True
    )

    data_criacao = models.DateTimeField(
        auto_now_add=True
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
        unique=True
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
        null=True
    )

    criado_por = models.ForeignKey(
        User,
        on_delete=models.PROTECT
    )

    criado_em = models.DateTimeField(
        auto_now_add=True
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
        on_delete=models.CASCADE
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
        related_name="fotos"
    )

    foto = models.ImageField(
        upload_to="solicitacoes/%Y/%m/"
    )

    criado_em = models.DateTimeField(
        auto_now_add=True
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