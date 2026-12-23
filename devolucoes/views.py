from datetime import date
from functools import wraps

from django.contrib import messages
from django.db import IntegrityError, transaction
from django.core.paginator import Paginator
from django.db.models import Count, Q, Sum
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import (
    DevolucaoForm,
    ImportarXMLForm,
    ImportarProdutosForm,
    SolicitacaoDevolucaoForm,
    ImportarXMLDevolucaoForm,
    ItemSolicitacaoForm,
    FotoItemForm
)

from .models import (
    Devolucao,
    Loja,
    ItemDevolucao,
    ItemXMLOrigem,
    NotaXML,
    Divergencia,
    SolicitacaoDevolucao,
    Produto,
    ItemSolicitacao,
    FotoItemSolicitacao
)

from .acesso import (
    devolucoes_visiveis,
    loja_do_usuario,
    lojas_visiveis,
    pode_abrir_solicitacao,
    pode_decidir,
    pode_tratar_xml,
    sem_loja,
    solicitacoes_visiveis,
    ve_todas_as_lojas,
    xml_que_a_loja_pode_enviar,
)

from .services.importar_produtos import (
    PlanilhaInvalida,
    importar_produtos
)

from .services.comparador import (
    gerar_divergencias
)

from .services.divergencias import (
    SITUACOES as SITUACOES_DIVERGENCIA,
    analisar as analisar_tres_vias,
)

from .services.importar_xml import (
    XMLInvalido,
    importar_xmls
)


def somente_administrador(view):
    """Regra provisória, até existirem os perfis de acesso."""

    @wraps(view)
    def verificar(request, *args, **kwargs):

        if not request.user.is_superuser:

            messages.error(
                request,
                "Somente administradores têm acesso a esta função."
            )

            return redirect("home")

        return view(request, *args, **kwargs)

    return verificar


def somente_quem_decide(view):
    """Aprovar e reprovar: administrador e Operador."""

    @wraps(view)
    def verificar(request, *args, **kwargs):

        if not pode_decidir(request.user):

            messages.error(
                request,
                "Somente o Operador ou o administrador aprova e reprova."
            )

            return redirect("home")

        return view(request, *args, **kwargs)

    return verificar


def somente_quem_abre_solicitacao(view):
    """Abrir e preencher solicitação: a loja e o administrador."""

    @wraps(view)
    def verificar(request, *args, **kwargs):

        if not pode_abrir_solicitacao(request.user):

            messages.error(
                request,
                "Somente a loja abre e preenche a solicitação."
            )

            return redirect("home")

        return view(request, *args, **kwargs)

    return verificar


def somente_quem_trata_xml(view):
    """Importar/validar XML e divergências: administrador e Operador."""

    @wraps(view)
    def verificar(request, *args, **kwargs):

        if not pode_tratar_xml(request.user):

            messages.error(
                request,
                "Somente o Operador ou o administrador trata o XML."
            )

            return redirect("home")

        return view(request, *args, **kwargs)

    return verificar


def bipagem_por_tras(request):
    """Bipada enviada pelo portal.js sem recarregar a página: a resposta é a
    própria tela já atualizada, sem o redirecionamento (uma ida ao servidor
    em vez de duas)."""

    return request.headers.get("X-Bipagem") == "1"


def solicitacao_editavel(request, solicitacao):

    if solicitacao.status == "ABERTA":
        return True

    messages.error(
        request,
        f"{solicitacao.codigo} não pode mais ser alterada."
    )

    return False


def mensagem_xml(request, resultado):

    modo = {
        "COMPLEMENTAR": "Nota complementar somada ao fiscal",
        "SUBSTITUICAO": "Nota substituída (a anterior ficou no histórico)",
    }.get(resultado.get("modo"), "XML processado")

    texto = f"{modo}. Notas: {resultado['notas']} | Itens: {resultado['itens']}"

    if resultado.get("modo") in ("COMPLEMENTAR", "SUBSTITUICAO"):
        texto += f" | Fiscal: {resultado['pecas_antes']} → {resultado['pecas_depois']} peças"

    messages.success(request, texto)

    validacao = resultado.get("validacao")

    if validacao:
        messages.info(
            request,
            f"Validação recalculada. Corretos: {validacao['ok']} | "
            f"Divergentes: {validacao['divergente']} | "
            f"Ausentes no XML: {validacao['nao_encontrado']} | "
            f"Somente no XML: {validacao['apenas_xml']}"
        )

    if resultado.get("conferencia"):
        messages.info(
            request,
            "Resultado da conferência no CD recalculado com o novo fiscal, "
            "sem refazer a bipagem: "
            + ("OK." if resultado["conferencia"] == "OK" else "divergente.")
        )

    if resultado["repetidas"]:

        messages.warning(
            request,
            f"Notas repetidas ignoradas: {resultado['repetidas']}"
        )


def gerar_codigo(tipo):

    ultimo_codigo = Devolucao.objects.order_by(
        "-criado_em"
    ).first()

    if ultimo_codigo:

        numero = int(
            ultimo_codigo.codigo_processo.split("-")[1]
        ) + 1

    else:

        numero = 1

    return f"{tipo}-{numero:04d}"


def avisar_sem_loja(request):
    """Usuário de loja ainda sem loja ligada: avisa em vez de mostrar tudo."""

    if sem_loja(request.user):

        messages.warning(
            request,
            "Seu usuário ainda não está ligado a uma loja. "
            "Peça ao administrador para fazer o vínculo."
        )

        return True

    return False


def home(request):

    avisar_sem_loja(request)

    return render(
        request,
        "devolucoes/home.html"
    )


@somente_administrador
def nova_devolucao(request):
    """Devolução registrada à mão, sem passar pela aprovação de uma
    solicitação: por isso só o administrador pode."""

    if request.method == "POST":

        form = DevolucaoForm(request.POST, user=request.user)

        if form.is_valid():

            devolucao = form.save(commit=False)

            devolucao.codigo_processo = gerar_codigo(
                devolucao.tipo
            )

            devolucao.criado_por = request.user

            try:

                with transaction.atomic():
                    devolucao.save()

            except IntegrityError:

                messages.error(
                    request,
                    "Outra devolução foi criada ao mesmo tempo. Tente novamente."
                )

            else:

                messages.success(
                    request,
                    f"Devolução {devolucao.codigo_processo} criada."
                )

                return redirect(
                    "visualizar_devolucao",
                    devolucao_id=devolucao.id
                )

    else:

        form = DevolucaoForm(user=request.user)

    return render(
        request,
        "devolucoes/nova_devolucao.html",
        {
            "form": form
        }
    )



@somente_quem_trata_xml
def importar_xml(request):

    form = ImportarXMLForm(
        request.POST or None,
        request.FILES or None,
        user=request.user
    )

    if request.method == "POST" and form.is_valid():

        devolucao = form.cleaned_data["devolucao"]

        try:

            resultado = importar_xmls(
                devolucao,
                request.FILES.getlist("arquivos_xml"),
                request.user,
                modo=form.cleaned_data.get("modo"),
                justificativa=form.cleaned_data.get("justificativa"),
            )

        except XMLInvalido as erro:

            messages.error(request, str(erro))

        else:

            mensagem_xml(request, resultado)

            return redirect(
                "visualizar_devolucao",
                devolucao_id=devolucao.id
            )

    return render(
        request,
        "devolucoes/importar_xml.html",
        {
            "form": form
        }
    )


@somente_quem_trata_xml
def analisar_divergencias(request):
    """Lista das devoluções com a comparação solicitado × fiscal (XML) ×
    físico (bipado), com busca e filtros, no estilo da tela Devoluções."""

    filtros = {
        chave: (request.GET.get(chave) or "").strip()
        for chave in ("q", "status", "loja", "situacao", "de", "ate")
    }

    devolucoes = (
        devolucoes_visiveis(request.user)
        .select_related("loja", "conferencia")
        .order_by("-criado_em")
    )

    if filtros["q"]:
        termo = filtros["q"]
        devolucoes = devolucoes.filter(
            Q(codigo_processo__icontains=termo)
            | Q(nota_fiscal_origem__icontains=termo)
            | Q(loja__numero_loja=termo)
            | Q(loja__nome_loja__icontains=termo)
            | Q(solicitacao_origem__codigo__icontains=termo)
        )

    if filtros["status"]:
        devolucoes = devolucoes.filter(status=filtros["status"])

    if filtros["loja"].isdigit():
        devolucoes = devolucoes.filter(loja_id=int(filtros["loja"]))

    for chave, campo in (("de", "data_solicitacao__gte"), ("ate", "data_solicitacao__lte")):
        try:
            data = date.fromisoformat(filtros[chave]) if filtros[chave] else None
        except ValueError:
            data = None
            filtros[chave] = ""
        if data:
            devolucoes = devolucoes.filter(**{campo: data})

    # A situação é calculada (três vias): filtra sobre as mais recentes.
    devolucoes = list(devolucoes[:LIMITE_ANALISE_DIVERGENCIAS])
    analise = analisar_tres_vias(devolucoes)

    linhas = [
        {
            "devolucao": devolucao,
            **analise[devolucao.id],
            "onde_falha": _onde_esta_a_falha(analise[devolucao.id]),
        }
        for devolucao in devolucoes
        if not filtros["situacao"] or analise[devolucao.id]["situacao"] == filtros["situacao"]
    ]

    pagina = Paginator(linhas, 50).get_page(request.GET.get("pagina"))

    parametros = request.GET.copy()
    parametros.pop("pagina", None)

    return render(
        request,
        "devolucoes/divergencias.html",
        {
            "pagina": pagina,
            "total": len(linhas),
            "limite_atingido": len(devolucoes) == LIMITE_ANALISE_DIVERGENCIAS,
            "filtros": filtros,
            "parametros": parametros.urlencode(),
            "status_choices": Devolucao.STATUS_CHOICES,
            "situacoes": SITUACOES_DIVERGENCIA.items(),
            "lojas": lojas_visiveis(request.user),
        }
    )


LIMITE_ANALISE_DIVERGENCIAS = 1000


def _onde_esta_a_falha(resumo):
    partes = []
    for rotulo, chave in (("Nota", "falhas_nota"), ("Físico", "falhas_fisico")):
        if resumo[chave]:
            partes.append(f"{rotulo}: {resumo[chave]} SKU{'s' if resumo[chave] > 1 else ''}")
    return " · ".join(partes) or "-"


@somente_quem_trata_xml
def divergencias_devolucao(request, devolucao_id):
    """Uma devolução, SKU a SKU: solicitado × fiscal × físico e onde está
    a falha. "Gravar análise do XML" registra o histórico de divergências
    (solicitado × XML), como a validação."""

    devolucao = get_object_or_404(
        devolucoes_visiveis(request.user).select_related(
            "loja", "conferencia", "solicitacao_origem"
        ),
        id=devolucao_id
    )

    if request.method == "POST":

        if ItemXMLOrigem.objects.filter(devolucao=devolucao).exists():
            resultado = gerar_divergencias(devolucao)
            messages.success(
                request,
                f"Análise do XML gravada. Corretos: {resultado['ok']} | "
                f"Divergentes: {resultado['divergente']} | "
                f"Ausentes no XML: {resultado['nao_encontrado']} | "
                f"Somente no XML: {resultado['apenas_xml']}"
            )
        else:
            messages.error(request, "Importe o XML desta devolução antes de analisar.")

        return redirect("divergencias_devolucao", devolucao_id=devolucao.id)

    analise = analisar_tres_vias([devolucao], com_linhas=True)[devolucao.id]

    return render(
        request,
        "devolucoes/divergencias_devolucao.html",
        {
            "devolucao": devolucao,
            "analise": analise,
        }
    )


@somente_administrador
def importar_produtos_view(request):
    """A base de produtos é a mesma para todas as lojas: só o administrador
    atualiza."""

    resultado = None

    if request.method == "POST":

        form = ImportarProdutosForm(
            request.POST,
            request.FILES
        )

        if form.is_valid():

            try:
                resultado = importar_produtos(
                    request.FILES["arquivo"]
                )
            except PlanilhaInvalida as erro:
                form.add_error("arquivo", str(erro))
            else:
                messages.success(

                    request,

                    (
                        f"Inseridos: "
                        f"{resultado['inseridos']} | "
                        f"Atualizados: "
                        f"{resultado['atualizados']} | "
                        f"Erros: "
                        f"{resultado['erros']} | "
                        f"Sem EAN: "
                        f"{resultado['sem_ean']}"
                    )

                )

    else:

        form = ImportarProdutosForm()

    return render(

        request,

        "devolucoes/importar_produtos.html",

        {
            "form": form,
            "resultado": resultado
        }

    )

@somente_quem_abre_solicitacao
def nova_solicitacao(request):

    if request.method == "POST":

        form = SolicitacaoDevolucaoForm(
            request.POST,
            user=request.user
        )

        if form.is_valid():

            solicitacao = form.save(
                commit=False
            )

            ultimo = (
                SolicitacaoDevolucao.objects
                .order_by("-id")
                .first()
            )

            numero = 1

            if ultimo:

                numero = (
                    int(
                        ultimo.codigo.split("-")[1]
                    ) + 1
                )

            solicitacao.codigo = (
                f"SOL-{numero:05d}"
            )

            solicitacao.criado_por = (
                request.user
            )

            solicitacao.save()

            messages.success(

                request,

                f"Solicitação "
                f"{solicitacao.codigo} criada."
            )

            return redirect(
                "adicionar_item_solicitacao",
                solicitacao_id=solicitacao.id
            )

    else:

        avisar_sem_loja(request)

        form = SolicitacaoDevolucaoForm(user=request.user)

        loja = loja_do_usuario(request.user)

        if loja is not None and not ve_todas_as_lojas(request.user):
            form.fields["loja"].initial = loja

    return render(

        request,

        "devolucoes/nova_solicitacao.html",

        {
            "form": form
        }

    )

@somente_quem_abre_solicitacao
def adicionar_item_solicitacao(
    request,
    solicitacao_id
):

    solicitacao = get_object_or_404(
        solicitacoes_visiveis(request.user),
        id=solicitacao_id
    )

    if not solicitacao_editavel(request, solicitacao):

        return redirect(
            "visualizar_solicitacao",
            solicitacao_id=solicitacao.id
        )

    form = ItemSolicitacaoForm(
        request.POST or None
    )

    if request.method == "POST" and form.is_valid():

        ean = form.cleaned_data["ean"]

        produtos = list(
            Produto.objects.filter(ean=ean)[:5]
        )

        if not produtos:

            messages.error(
                request,
                "EAN não encontrado."
            )

        elif len(produtos) > 1:

            skus = ", ".join(
                produto.sku for produto in produtos
            )

            messages.error(
                request,
                f"EAN cadastrado em mais de um SKU ({skus}). "
                f"Peça a correção do cadastro."
            )

        else:

            produto = produtos[0]

            with transaction.atomic():

                # A trava evita perder leituras simultâneas.
                solicitacao = (
                    SolicitacaoDevolucao.objects
                    .select_for_update()
                    .get(id=solicitacao.id)
                )

                if solicitacao_editavel(request, solicitacao):

                    item, criado = (
                        ItemSolicitacao.objects.get_or_create(
                            solicitacao=solicitacao,
                            produto=produto,
                            defaults={
                                "quantidade": 1
                            }
                        )
                    )

                    if not criado:

                        item.quantidade += 1

                        item.save()

                    messages.success(
                        request,
                        f"Produto {produto.sku} adicionado."
                    )

            if not bipagem_por_tras(request):

                return redirect(
                    "adicionar_item_solicitacao",
                    solicitacao_id=solicitacao.id
                )

            form = ItemSolicitacaoForm()

    # Uma consulta para a lista toda (antes eram duas por item, para as fotos).
    itens = list(
        ItemSolicitacao.objects
        .filter(
            solicitacao=solicitacao
        )
        .select_related(
            "produto"
        )
        .annotate(
            total_fotos=Count("fotos")
        )
        .order_by("-id")
    )

    total_itens = len(itens)

    total_quantidade = sum(
        item.quantidade
        for item in itens
    )

    return render(

        request,

        "devolucoes/adicionar_item_solicitacao.html",

        {
            "solicitacao": solicitacao,
            "form": form,
            "itens": itens,
            "total_itens": total_itens,
            "total_quantidade": total_quantidade
        }

    )

@require_POST
@somente_quem_abre_solicitacao
@transaction.atomic
def remover_item_solicitacao(
    request,
    item_id
):

    item = get_object_or_404(
        ItemSolicitacao.objects.filter(
            solicitacao__in=solicitacoes_visiveis(request.user)
        ),
        id=item_id
    )

    solicitacao = (
        SolicitacaoDevolucao.objects
        .select_for_update()
        .get(id=item.solicitacao_id)
    )

    if not solicitacao_editavel(request, solicitacao):

        return redirect(
            "visualizar_solicitacao",
            solicitacao_id=solicitacao.id
        )

    item.delete()

    messages.success(
        request,
        "Item removido."
    )

    return redirect(
        "adicionar_item_solicitacao",
        solicitacao_id=solicitacao.id
    )


@require_POST
@somente_quem_abre_solicitacao
@transaction.atomic
def finalizar_solicitacao(
    request,
    solicitacao_id
):

    solicitacao = get_object_or_404(
        solicitacoes_visiveis(request.user).select_for_update(),
        id=solicitacao_id
    )

    if not solicitacao_editavel(request, solicitacao):

        return redirect(
            "visualizar_solicitacao",
            solicitacao_id=solicitacao.id
        )

    itens = ItemSolicitacao.objects.filter(
        solicitacao=solicitacao
    )

    erro = None

    if not itens.exists():

        erro = "Adicione ao menos um item."

    elif solicitacao.motivo in ("LOGISTICA", "LOTE"):

        sem_foto = (
            itens
            .filter(fotos__isnull=True)
            .select_related("produto")
            .first()
        )

        if sem_foto:

            erro = (
                f"O produto {sem_foto.produto.sku} "
                f"não possui foto."
            )

    if erro:

        messages.error(request, erro)

        return redirect(
            "adicionar_item_solicitacao",
            solicitacao_id=solicitacao.id
        )

    solicitacao.status = "EM_ANALISE"

    solicitacao.save()

    messages.success(
        request,
        f"Solicitação {solicitacao.codigo} enviada para análise."
    )

    return redirect("home")


def minha_loja(request):
    """Solicitações e devoluções da loja do usuário (o administrador vê
    as de todas as lojas)."""

    avisar_sem_loja(request)

    solicitacoes = (
        solicitacoes_visiveis(request.user)
        .select_related("loja")
        .order_by("-criado_em")[:200]
    )

    devolucoes = (
        devolucoes_visiveis(request.user)
        .select_related("loja")
        .order_by("-criado_em")[:200]
    )

    return render(
        request,
        "devolucoes/minha_loja.html",
        {
            "loja": loja_do_usuario(request.user),
            "administrador": ve_todas_as_lojas(request.user),
            "solicitacoes": solicitacoes,
            "devolucoes": devolucoes,
        }
    )


SOLICITACOES_POR_PAGINA = 20


def solicitacoes_em_analise(request):

    avisar_sem_loja(request)

    solicitacoes = (
        solicitacoes_visiveis(request.user)
        .filter(
            status="EM_ANALISE"
        )
        .select_related("loja")
        .order_by("-criado_em", "-id")
    )

    pagina = Paginator(solicitacoes, SOLICITACOES_POR_PAGINA).get_page(
        request.GET.get("pagina")
    )

    return render(
        request,
        "devolucoes/solicitacoes_em_analise.html",
        {
            "solicitacoes": pagina.object_list,
            "pagina": pagina,
        }
    )


TIPO_POR_MOTIVO = {
    "LOGISTICA": "DEVLOG",
    "ENXOVAL": "DEVENX",
    "LOTE": "DEVLOT",
}


def solicitacao_para_decisao(request, solicitacao_id):
    """
    Trava a solicitação e devolve None se ela já foi decidida.
    Deve ser chamada dentro de uma transação.
    """

    solicitacao = get_object_or_404(
        SolicitacaoDevolucao.objects.select_for_update(),
        id=solicitacao_id
    )

    if solicitacao.status == "EM_ANALISE":
        return solicitacao

    messages.error(
        request,
        f"{solicitacao.codigo} não está em análise "
        f"({solicitacao.get_status_display()})."
    )

    return None


@require_POST
@somente_quem_decide
def aprovar_solicitacao(
    request,
    solicitacao_id
):

    try:

        # Tudo ou nada: sem devolução gravada pela metade.
        with transaction.atomic():

            solicitacao = solicitacao_para_decisao(
                request,
                solicitacao_id
            )

            if solicitacao is None:
                return redirect("solicitacoes_em_analise")

            itens = list(
                ItemSolicitacao.objects
                .filter(solicitacao=solicitacao)
                .select_related("produto")
            )

            if not itens:

                messages.error(
                    request,
                    f"{solicitacao.codigo} não possui itens."
                )

                return redirect("solicitacoes_em_analise")

            tipo = TIPO_POR_MOTIVO[solicitacao.motivo]

            devolucao = Devolucao.objects.create(
                codigo_processo=gerar_codigo(tipo),
                tipo=tipo,
                loja=solicitacao.loja,
                data_solicitacao=date.today(),
                motivo=solicitacao.observacao,
                criado_por=solicitacao.criado_por,
                solicitacao_origem=solicitacao,
                status="REGISTRADA"
            )

            ItemDevolucao.objects.bulk_create([
                ItemDevolucao(
                    devolucao=devolucao,
                    produto=item.produto,
                    sku=item.produto.sku,
                    ean=item.produto.ean,
                    quantidade_solicitada=item.quantidade
                )
                for item in itens
            ])

            solicitacao.status = "APROVADA"
            solicitacao.decidido_por = request.user
            solicitacao.decidido_em = timezone.now()

            solicitacao.save()

    except IntegrityError:

        # Duas aprovações ao mesmo tempo geraram o mesmo código.
        messages.error(
            request,
            "Outra aprovação ocorreu ao mesmo tempo. Tente novamente."
        )

        return redirect("solicitacoes_em_analise")

    messages.success(
        request,
        f"{solicitacao.codigo} aprovada. "
        f"Gerada devolução {devolucao.codigo_processo}"
    )

    return redirect(
        "visualizar_devolucao",
        devolucao_id=devolucao.id
    )


@require_POST
@somente_quem_decide
@transaction.atomic
def reprovar_solicitacao(request, solicitacao_id):

    justificativa = request.POST.get("justificativa", "").strip()

    if not justificativa:

        messages.error(
            request,
            "Informe a justificativa da reprovação."
        )

        if request.POST.get("voltar") == "detalhe":

            return redirect(
                "visualizar_solicitacao",
                solicitacao_id=solicitacao_id
            )

        return redirect("solicitacoes_em_analise")

    solicitacao = solicitacao_para_decisao(
        request,
        solicitacao_id
    )

    if solicitacao is not None:

        solicitacao.status = "REPROVADA"
        solicitacao.decidido_por = request.user
        solicitacao.decidido_em = timezone.now()
        solicitacao.justificativa_reprovacao = justificativa[:2000]

        solicitacao.save()

        messages.success(
            request,
            f"{solicitacao.codigo} reprovada."
        )

    return redirect("solicitacoes_em_analise")


def visualizar_solicitacao(
    request,
    solicitacao_id
):

    solicitacao = get_object_or_404(
        solicitacoes_visiveis(request.user),
        id=solicitacao_id
    )

    itens = (
        ItemSolicitacao.objects
        .filter(
            solicitacao=solicitacao
        )
        .select_related(
            "produto"
        )
        .order_by("-id")
    )

    return render(
        request,
        "devolucoes/visualizar_solicitacao.html",
        {
            "solicitacao": solicitacao,
            "itens": itens
        }
    )

@somente_quem_abre_solicitacao
def upload_foto_item(
    request,
    item_id
):

    item = get_object_or_404(
        ItemSolicitacao.objects.select_related(
            "solicitacao",
            "produto"
        ).filter(
            solicitacao__in=solicitacoes_visiveis(request.user)
        ),
        id=item_id
    )

    if not solicitacao_editavel(request, item.solicitacao):

        return redirect(
            "visualizar_solicitacao",
            solicitacao_id=item.solicitacao_id
        )

    if request.method == "POST":

        form = FotoItemForm(
            request.POST,
            request.FILES
        )

        if form.is_valid():

            FotoItemSolicitacao.objects.create(
                item_solicitacao=item,
                foto=form.cleaned_data["foto"]
            )

            messages.success(
                request,
                "Foto enviada com sucesso."
            )

            return redirect(
                "adicionar_item_solicitacao",
                solicitacao_id=item.solicitacao_id
            )

        for erro in form.errors.get("foto", []):

            messages.error(request, erro)

    return render(
        request,
        "devolucoes/upload_foto_item.html",
        {
            "item": item
        }
    )


def visualizar_devolucao(
    request,
    devolucao_id
):

    devolucao = get_object_or_404(
        devolucoes_visiveis(request.user),
        id=devolucao_id
    )

    itens = (
        ItemDevolucao.objects
        .filter(
            devolucao=devolucao
        )
        .order_by("sku")
    )

    xmls = (
        ItemXMLOrigem.objects
        .filter(
            devolucao=devolucao
        )
        .order_by("-data_importacao")
    )

    return render(
        request,
        "devolucoes/visualizar_devolucao.html",
        {
            "devolucao": devolucao,
            "itens": itens,
            "xmls": xmls,
            # Loja e Conferente veem só quais notas chegaram: SKUs,
            # quantidades e o resultado da validação ficam com o escritório.
            "notas_recebidas": list(
                xmls.order_by("numero_nf", "arquivo_xml")
                .values("numero_nf", "arquivo_xml").distinct()
            ),
            "xml_da_loja": xml_que_a_loja_pode_enviar(request.user, devolucao),
            "importacoes_xml": (
                devolucao.importacoes_xml
                .select_related("importado_por")
                .prefetch_related("notas", "notas_substituidas")
            ),
            **_contexto_financeiro(devolucao, request.user),
        }
    )


def _contexto_financeiro(devolucao, usuario):
    """Etapa depois da conferência: pendência, notas da BSG e financeiro.
    Só para o escritório: a loja não vê esse quadro."""

    from .acesso import pode_enviar_financeiro

    if not pode_enviar_financeiro(usuario):
        return {}

    from .models import EtapaFinanceira
    from .services.financeiro import (
        DEPOIS_DO_ENVIO,
        ETAPA_POS_CONFERENCIA,
        aceite_vigente,
        diferencas_das_notas,
        pendencias,
        pode_aceitar_com_diferenca,
    )

    if devolucao.status not in ETAPA_POS_CONFERENCIA + DEPOIS_DO_ENVIO:
        return {}

    p = pendencias(devolucao)

    if p is None and devolucao.status not in DEPOIS_DO_ENVIO:
        return {}

    decisoes = list(
        devolucao.decisoes_ajuste.select_related("decidida_por").order_by("-decidida_em", "-id")
    )

    return {
        "etapa_financeira": True,
        "pendencia": p,
        "aceite_nota": aceite_vigente(devolucao, p) if p else None,
        "diferencas_notas": (
            diferencas_das_notas(devolucao, p)
            if p and pode_aceitar_com_diferenca(devolucao) else []
        ),
        "decisao_ajuste": decisoes[0] if decisoes else None,
        "decisoes_anteriores": decisoes[1:],
        "notas_bsg": devolucao.notas_bsg.select_related("anexada_por"),
        "financeiro": (
            EtapaFinanceira.objects
            .select_related("enviada_por", "concluida_por")
            .filter(devolucao=devolucao).first()
        ),
    }


@somente_quem_trata_xml
def baixar_nota_xml(request, nota_id):
    """O XML guardado no histórico, como chegou (inclusive o substituído)."""

    nota = get_object_or_404(
        NotaXML.objects.filter(devolucao__in=devolucoes_visiveis(request.user)),
        id=nota_id,
    )

    if not nota.conteudo:
        raise Http404("Esta nota foi carregada antes do histórico: só os itens lidos foram guardados.")

    nome = (nota.arquivo or f"NF-{nota.numero_nf or nota.id}.xml").replace('"', "")

    resposta = HttpResponse(nota.conteudo, content_type="application/xml; charset=utf-8")
    resposta["Content-Disposition"] = f'attachment; filename="{nome}"'
    return resposta

@somente_quem_trata_xml
def importar_xml_devolucao(
    request,
    devolucao_id
):

    devolucao = get_object_or_404(
        devolucoes_visiveis(request.user),
        id=devolucao_id
    )

    if devolucao.encerrada:

        messages.error(
            request,
            "Esta devolução já foi enviada ao financeiro: o XML não muda mais."
        )

        return redirect("visualizar_devolucao", devolucao_id=devolucao.id)

    xmls_atuais = list(
        ItemXMLOrigem.objects.filter(devolucao=devolucao)
        .values("numero_nf", "arquivo_xml", "chave_nota")
        .annotate(pecas=Sum("quantidade"))
        .order_by("numero_nf")
    )

    form = ImportarXMLDevolucaoForm(
        request.POST or None,
        request.FILES or None,
        tem_xml=bool(xmls_atuais),
    )

    if request.method == "POST" and form.is_valid():

        try:

            resultado = importar_xmls(
                devolucao,
                request.FILES.getlist("arquivos_xml"),
                request.user,
                modo=form.cleaned_data.get("modo"),
                justificativa=form.cleaned_data.get("justificativa"),
            )

        except XMLInvalido as erro:

            messages.error(request, str(erro))

        else:

            mensagem_xml(request, resultado)

            return redirect(
                "visualizar_devolucao",
                devolucao_id=devolucao.id
            )

    return render(
        request,
        "devolucoes/importar_xml_devolucao.html",
        {
            "devolucao": devolucao,
            "form": form,
            "xmls_atuais": xmls_atuais,
        }
    )


@require_POST
@somente_quem_trata_xml
def validar_xml_devolucao(request, devolucao_id):

    devolucao = get_object_or_404(
        devolucoes_visiveis(request.user),
        id=devolucao_id
    )

    possui_xml = ItemXMLOrigem.objects.filter(
        devolucao=devolucao
    ).exists()

    if not possui_xml:

        messages.error(
            request,
            "Não existem itens XML para validar."
        )

        return redirect(
            "visualizar_devolucao",
            devolucao_id=devolucao.id
        )

    try:

        resultado = gerar_divergencias(
            devolucao
        )

        messages.success(
            request,
            (
                f"Validação concluída. "
                f"Corretos: {resultado['ok']} | "
                f"Divergentes: {resultado['divergente']} | "
                f"Ausentes no XML: "
                f"{resultado['nao_encontrado']} | "
                f"Somente no XML: "
                f"{resultado['apenas_xml']}"
            )
        )

    except Exception:

        messages.error(
            request,
            "Não foi possível concluir a validação do XML."
        )

    return redirect(
        "visualizar_devolucao",
        devolucao_id=devolucao.id
    )
