"""Conteúdo da aba Treinamento: uma história e o passo a passo de cada tela.

Cada capítulo diz quem o vê (pela mesma regra de acesso das telas) e traz
uma miniatura ilustrativa, com dados de exemplo, onde a mãozinha mostra
onde clicar. Nenhum dado real aparece aqui.
"""

from .acesso import (
    PerfilUsuario,
    eh_administrador,
    papel_do_usuario,
    pode_abrir_solicitacao,
    pode_conferir_fisico,
    pode_decidir,
    pode_tratar_xml,
    pode_ver_conferencia,
    pode_ver_financeiro,
)


def _equipe(user):
    """Os Cadastros abrem a Administração: só para a equipe (is_staff)."""
    return bool(user and user.is_authenticated and user.is_staff)


def _todos(user):
    return True


def _loja(user):
    return papel_do_usuario(user) == PerfilUsuario.LOJA


def _passos_analise(user):
    passos = [
        "Abra Solicitações em Análise no menu: aparecem as solicitações finalizadas, 20 por página.",
        "Clique no código da solicitação para ver os produtos, as quantidades e as fotos.",
    ]
    if pode_decidir(user):
        passos += [
            "Confira as fotos e clique em Aprovar. O portal gera a devolução sozinho (DEVLOG, DEVENX ou DEVLOT).",
            "Se algo não estiver certo, escreva o motivo e clique em Reprovar. O motivo é obrigatório e a loja vê.",
            "O portal guarda quem decidiu e quando.",
        ]
    else:
        passos += [
            "Acompanhe o status: em análise, aprovada ou reprovada. Se for reprovada, o motivo aparece na solicitação.",
        ]
    return passos


def _passos_minha_loja(user):
    passos = [
        "Clique em Minha loja no menu (para o escritório e o CD, aparece Todas as lojas).",
        "Em Solicitações, veja o que foi aberto e o status de cada uma.",
    ]
    if pode_tratar_xml(user):
        passos.append("Em Devoluções, clique no código para abrir a devolução com os itens, o XML, a validação, a conferência e o financeiro.")
    else:
        passos.append("Em Devoluções, clique no código para abrir a devolução com os itens, se a nota já chegou e a conferência.")
    if _loja(user):
        passos.append("Usuário de loja vê só a própria loja.")
    return passos


def _passos_conferencia(user):
    passos = []
    if pode_conferir_fisico(user):
        passos += [
            "Abra Conferência no CD no menu e clique na devolução que chegou.",
            "Clique em Iniciar conferência.",
            "Bipe a etiqueta da caixa (3 letras e 7 números, ex.: CCG0000001): a caixa abre.",
            "Bipe cada peça. Cada leitura soma uma peça, sem precisar apertar botão.",
            "Terminou a caixa? Clique em Encerrar caixa e bipe a etiqueta da próxima.",
            "Com todas as caixas encerradas, clique em Concluir conferência.",
        ]
    if pode_conferir_fisico(user) and not eh_administrador(user):
        passos.append(
            "A conferência é às cegas: você não vê a nota, as quantidades nem se faltou ou sobrou. Bipe só o que está na caixa."
        )
        passos.append(
            "Concluída a conferência, a devolução aparece para você só como Conferida. O resultado fica com o escritório."
        )
    if pode_decidir(user):
        passos += [
            "Depois da conferência, veja o Físico × XML: falta, sobra, peça fora do XML ou EAN não cadastrado.",
            "Se precisar corrigir uma quantidade, use o Ajuste forçado. Fica registrado quem ajustou, quando e de quanto para quanto.",
            "Depois que a devolução vai ao financeiro, o Ajuste forçado some: a conferência não muda mais.",
        ]
    return passos


def _passos_financeiro(user):
    passos = [
        "Conferência sem divergência: a devolução já fica pronta para o financeiro.",
        "Com divergência, a devolução pede uma decisão: clique em Seguir com os ajustes ou em Não seguir: direto ao financeiro (escreva o motivo).",
        "Seguindo com os ajustes: se sobrou peça, a loja envia a nota complementar pelo portal; se faltou, anexe a nota da BSG em Anexar nota da BSG.",
        "A nota só libera a devolução se bater, SKU a SKU, com o que faltou ou sobrou (a nota da BSG pode vir em mais de uma; vale a soma).",
        "Não bateu? O quadro Financeiro lista as diferenças. Se estiver certo (não temos controle do banco de dados do PDV e pode haver diferença por falta de lastro fiscal no PDV), escreva a justificativa e clique em Aceitar com diferença. A justificativa vai no aviso ao financeiro.",
        "Com tudo em ordem, clique em Enviar ao financeiro. O contas a receber recebe um e-mail com o resumo.",
        "A decisão pode ser mudada até o envio. Depois de enviada, a devolução não volta atrás.",
    ]
    if eh_administrador(user):
        passos.append(
            "No Financeiro, o contas a receber clica em Encontro de contas feito (valor, data e observação são opcionais) e a devolução fica concluída."
        )
    return passos


CAPITULOS = [
    {
        "id": "inicio",
        "titulo": "Início",
        "icone": "i-home",
        "url": "home",
        "quem": _todos,
        "historia": "Primeiro acesso do dia. O Início mostra o caminho de uma devolução, da loja até o encontro de contas, e leva para cada etapa.",
        "passos": lambda user: [
            "Entre com seu usuário e senha. No primeiro acesso, o portal pede para você trocar a senha provisória.",
            "No Início, clique numa etapa do Caminho de uma devolução para ir direto para ela.",
            "O menu da esquerda mostra só as telas do seu perfil. No celular, ele abre pelo botão ☰.",
            "Seu nome fica no canto de cima: ali estão Trocar senha, o Aviso de privacidade e Sair.",
        ],
        "demo": {
            "titulo": "Portal de Devoluções",
            "chips": ["Solicitação", "Análise", "Conferência", "Financeiro"],
            "linhas": [("Nova Solicitação", "Etapa 1", "cinza"), ("Análise e aprovação", "Etapa 2", "azul"), ("Conferência no CD", "Etapa 6", "cinza")],
            "botao": "",
            "dica": "clique na etapa Análise e aprovação",
            "dica_curta": "Clique na etapa",
        },
    },
    {
        "id": "solicitacao",
        "titulo": "Nova Solicitação",
        "icone": "i-nova",
        "url": "nova_solicitacao",
        "quem": pode_abrir_solicitacao,
        "historia": "Chegou na loja uma caixa de peças para devolver. Antes de mandar ao CD, a loja registra tudo no portal: o motivo, cada peça e as fotos.",
        "passos": lambda user: [
            "Clique em Nova Solicitação no menu.",
            "Escolha a loja e o motivo (Logística, Enxoval ou Lote), escreva uma observação se precisar e clique em Criar Solicitação.",
            "Na tela de leitura, bipe o EAN de cada peça. Registra sozinho ao completar o código, e cada leitura soma uma peça.",
            "Na linha do produto, clique em Foto e anexe a imagem (até 4 MB; o portal reduz sozinho).",
            "Logística e Lote precisam de foto de cada SKU. Sem foto, o portal não deixa finalizar.",
            "Conferiu tudo? Clique em Finalizar Solicitação. Ela vai para a análise do escritório.",
        ],
        "demo": {
            "titulo": "SOL-00012 · Leitura por EAN",
            "chips": ["EAN", "Quantidade", "Foto"],
            "linhas": [("7890000000017 · Brinco exemplo", "3 peças", "cinza"), ("7890000000024 · Colar exemplo", "Foto ok", "verde"), ("7890000000031 · Anel exemplo", "Sem foto", "azul")],
            "botao": "Finalizar Solicitação",
        },
    },
    {
        "id": "analise",
        "titulo": "Solicitações em Análise",
        "icone": "i-analise",
        "url": "solicitacoes_em_analise",
        "quem": _todos,
        "historia": "A solicitação foi finalizada. Agora o escritório confere as fotos e decide se a devolução segue.",
        "passos": _passos_analise,
        "demo": {
            "titulo": "Solicitações em Análise",
            "chips": ["20 por página"],
            "linhas": [("SOL-00012 · Loja Exemplo", "Em análise", "azul"), ("SOL-00011 · Loja Exemplo", "Aprovada", "verde"), ("SOL-00010 · Loja Exemplo", "Reprovada", "vermelho")],
            "botao": "Aprovar",
        },
        # Quem não decide (loja, CD) não clica em Aprovar: abre a solicitação.
        "demo_de": lambda user: None if pode_decidir(user) else {
            "titulo": "Solicitações em Análise",
            "chips": ["20 por página"],
            "linhas": [("SOL-00012 · Loja Exemplo", "Em análise", "azul"), ("SOL-00011 · Loja Exemplo", "Aprovada", "verde"), ("SOL-00010 · Loja Exemplo", "Reprovada", "vermelho")],
            "botao": "",
            "dica": "clique no código da solicitação para ver o status",
            "dica_curta": "Clique no código",
        },
    },
    {
        "id": "loja",
        "titulo": "Minha loja",
        "icone": "i-devolucao",
        "url": "minha_loja",
        "quem": _todos,
        "historia": "A loja quer saber em que pé está cada devolução. Aqui ficam todas as solicitações e devoluções, com o status de cada uma.",
        "passos": _passos_minha_loja,
        "demo": {
            "titulo": "Minha loja",
            "chips": ["Solicitações", "Devoluções"],
            "linhas": [("DEVLOG-0007 · Loja Exemplo", "Na conferência", "azul"), ("DEVENX-0005 · Loja Exemplo", "No financeiro", "cinza"), ("DEVLOT-0002 · Loja Exemplo", "Concluída", "verde")],
            "botao": "",
            "dica": "clique no código da devolução, DEVENX-0005",
            "dica_curta": "Clique no código",
        },
    },
    {
        "id": "xml_loja",
        "titulo": "Enviar XML da nota",
        "icone": "i-importar",
        "url": "minha_loja",
        "quem": _loja,
        "historia": "A solicitação foi aprovada e virou devolução. Antes, o XML da nota ia por e-mail; agora a loja anexa o arquivo direto na devolução.",
        "passos": lambda user: [
            "Em Minha loja, clique no código da devolução (DEVLOG, DEVENX ou DEVLOT).",
            "No quadro Nota fiscal (XML), clique em Enviar XML da nota.",
            "Escolha o arquivo .xml da nota fiscal (pode ser mais de um), escreva uma observação se quiser e clique em Enviar.",
            "Pronto: o escritório recebe e confere a nota com os produtos. Não precisa mandar por e-mail.",
            "Se o CD receber peças a mais do que a nota, a devolução mostra Enviar nota complementar: envie o XML dessa nota do mesmo jeito.",
            "Enviada a nota, a devolução mostra XML recebido, com o número da nota. A conferência dos produtos e das quantidades da nota fica com o escritório.",
            "Depois que a nota está na devolução, só o escritório pode trocá-la. Se precisar, fale com o escritório.",
        ],
        "demo": {
            "titulo": "DEVLOG-0007 · Nota fiscal (XML)",
            "chips": ["Itens", "Nota fiscal"],
            "linhas": [("Envie aqui o XML da nota fiscal", "", "cinza"), ("nota-000123.xml", "Enviado", "verde"), ("XML recebido · NF 000123", "", "cinza")],
            "botao": "Enviar XML da nota",
        },
    },
    {
        "id": "xml",
        "titulo": "Devolução e XML",
        "icone": "i-importar",
        "url": "minha_loja",
        "quem": pode_tratar_xml,
        "historia": "A solicitação foi aprovada e virou devolução. Chegou a nota fiscal: é hora de ligar o XML à devolução e ver se bate com o que foi pedido.",
        "passos": lambda user: [
            "Abra a devolução (por Todas as lojas ou pelo código).",
            "A loja já envia o XML da nota pela própria devolução. Se precisar, clique em Importar XML e envie você mesmo (pode ser mais de uma nota).",
            "Clique em Validar XML: o portal compara a nota com os produtos aprovados.",
            "Em Solicitado × fiscal × físico, veja lado a lado o que foi pedido, o que está na nota e o que o CD recebeu.",
            "Se a loja devolveu a mais do que faturou, importe a nota complementar em Importar XML → Nota complementar.",
            "Tudo o que é importado fica no Histórico do XML.",
            "Só o escritório vê os itens da nota, o histórico e o resultado da validação. A loja e o CD veem só que a nota chegou.",
            "Depois que a devolução vai ao financeiro, o XML não muda mais: o botão Importar XML some.",
        ],
        "demo": {
            "titulo": "DEVLOG-0007",
            "chips": ["Itens", "XMLs importados", "Validação"],
            "linhas": [("Nota 000123 · 3 itens", "Importada", "verde"), ("SKU 00001 · 3 solicitado / 3 nota", "OK", "verde"), ("SKU 00002 · 2 solicitado / 1 nota", "Divergente", "vermelho")],
            "botao": "Validar XML",
        },
    },
    {
        "id": "divergencias",
        "titulo": "Divergências",
        "icone": "i-divergencia",
        "url": "analisar_divergencias",
        "quem": pode_tratar_xml,
        "historia": "A nota não bateu com o pedido. Antes da conferência, o escritório olha cada diferença e registra a análise.",
        "passos": lambda user: [
            "Clique em Divergências no menu para ver as devoluções com diferença.",
            "Abra a devolução: cada linha mostra o SKU, o solicitado e o que veio na nota.",
            "Clique em Gravar análise do XML para registrar o resultado da comparação.",
            "Ver devolução leva direto para a devolução. Depois que o CD conferir, aparece também Ver conferência.",
        ],
        "demo": {
            "titulo": "Divergências",
            "chips": ["Por SKU"],
            "linhas": [("SKU 00002 · Colar exemplo", "Falta 1", "vermelho"), ("SKU 00005 · Pulseira exemplo", "Fora do XML", "vermelho"), ("SKU 00001 · Brinco exemplo", "OK", "verde")],
            "botao": "Gravar análise do XML",
        },
    },
    {
        "id": "conferencia",
        "titulo": "Conferência no CD",
        "icone": "i-aprovacao",
        "url": "lista_conferencia",
        "quem": pode_ver_conferencia,
        "historia": "As caixas da loja chegaram ao CD. O conferente abre caixa por caixa e bipa cada peça: é isso que mostra o que realmente voltou.",
        "passos": _passos_conferencia,
        "demo": {
            "titulo": "Conferência · DEVLOG-0007",
            "chips": ["Caixa CCG0000001", "Bipar"],
            "linhas": [("7890000000017", "+1 peça", "verde"), ("7890000000024", "+1 peça", "verde"), ("Caixa aberta · 2 peças", "", "cinza")],
            "botao": "Encerrar caixa",
        },
    },
    {
        "id": "financeiro",
        "titulo": "Financeiro",
        "icone": "i-analise",
        "url": "fila_financeiro",
        "quem": pode_ver_financeiro,
        "historia": "A conferência terminou. Se faltou ou sobrou peça, alguém decide se segue com as notas; depois, a devolução vai ao financeiro para o encontro de contas.",
        "passos": _passos_financeiro,
        "demo": {
            "titulo": "Financeiro",
            "chips": ["Pronta", "No financeiro", "Concluída"],
            "linhas": [("DEVLOG-0007 · Loja Exemplo", "Aguardando decisão", "azul"), ("DEVENX-0005 · Loja Exemplo", "Pronta", "azul"), ("DEVLOT-0002 · Loja Exemplo", "Concluída", "verde")],
            "botao": "Enviar ao financeiro",
        },
    },
    {
        "id": "convite",
        "titulo": "Convidar usuário",
        "icone": "i-convite",
        "url": "convidar_usuario",
        "quem": eh_administrador,
        "historia": "Uma loja nova vai usar o portal. Em vez de inventar e repassar uma senha, o administrador manda um convite e a própria pessoa cria a senha.",
        "passos": lambda user: [
            "Clique em Convidar usuário no menu (grupo Usuários).",
            "Preencha nome completo, e-mail, usuário de login, perfil e, no perfil Loja, a loja.",
            "Clique em Enviar convite. A pessoa recebe um e-mail com o link para criar a senha.",
            "O link vale 3 dias e só funciona uma vez. Perdeu o e-mail? Use Reenviar convite na lista da mesma tela.",
            "Usuário cadastrado pela Administração com senha provisória troca a senha no primeiro login.",
        ],
        "demo": {
            "titulo": "Convidar usuário",
            "chips": ["Nome", "E-mail", "Perfil", "Loja"],
            "linhas": [("Maria Exemplo · maria@exemplo.com", "Loja", "cinza"), ("Convites sem senha criada", "1", "azul"), ("joao.exemplo", "Reenviar convite", "azul")],
            "botao": "Enviar convite",
        },
    },
    {
        "id": "produtos",
        "titulo": "Importar Produtos",
        "icone": "i-importar",
        "url": "importar_produtos",
        "quem": eh_administrador,
        "historia": "Chegaram produtos novos na coleção. Sem eles no cadastro, a loja não consegue bipar o EAN. O administrador atualiza a base com a planilha.",
        "passos": lambda user: [
            "Clique em Importar Produtos no menu.",
            "Escolha a planilha Excel (.xlsx) com as colunas SKU, EAN e FAMILIA.",
            "Clique em Importar Produtos. SKU novo é inserido; SKU que já existe tem o EAN e a família atualizados.",
            "Confira o resultado: inseridos, atualizados, erros (linha sem SKU ou SKU repetido) e sem EAN.",
            "O EAN é lido como texto: o zero à esquerda fica e não aparece \".0\". Importar a planilha de novo corrige EANs gravados errado antes.",
            "Arquivo que não é Excel, ou sem as três colunas, é recusado com aviso e nada muda.",
        ],
        "demo": {
            "titulo": "Importar Produtos",
            "chips": ["Base de Produtos (.xlsx)"],
            "linhas": [("produtos.xlsx · SKU, EAN, FAMILIA", "Planilha", "cinza"), ("Inseridos 120 · Atualizados 35", "OK", "verde"), ("Sem EAN: 2", "Aviso", "azul")],
            "botao": "Importar Produtos",
        },
    },
    {
        "id": "regras",
        "titulo": "Regras de Negócio",
        "icone": "i-regras",
        "url": "regras",
        "quem": eh_administrador,
        "historia": "Alguém pergunta por que a devolução travou ou quem pode aprovar. A resposta está nas Regras de Negócio, sempre na versão em vigor.",
        "passos": lambda user: [
            "Clique em Regras de Negócio no menu.",
            "A tela principal mostra só o texto em vigor, já com tudo o que foi aprovado.",
            "Em Versões e o que mudou em cada uma, clique numa versão.",
            "O portal mostra o documento com as alterações marcadas, como no Word: riscado é como era, sublinhado é como ficou.",
            "Use Só as seções alteradas para ler apenas o que mudou naquela versão.",
        ],
        "demo": {
            "titulo": "Regras de Negócio",
            "chips": ["Em vigor", "Versões"],
            "linhas": [("Versão 9 · Correções do Dan", "Em vigor", "verde"), ("Versão 8 · Envio do XML pela loja", "Ver o que mudou", "azul"), ("Versão 7 · Convite de usuário", "", "cinza")],
            "botao": "",
            "dica": "clique numa versão para ver o que mudou",
            "dica_curta": "Clique na versão",
        },
    },
    {
        "id": "cadastros",
        "titulo": "Cadastros",
        "icone": "i-admin",
        "url": "admin:index",
        "quem": _equipe,
        "historia": "Precisa achar uma devolução antiga, conferir um produto ou acertar o cadastro de uma loja? Os Cadastros abrem a Administração do portal.",
        "passos": lambda user: [
            "No menu, grupo Cadastros, escolha Aprovações, Produtos, Devoluções ou Administração.",
            "Na Administração, cada cadastro aparece num cartão, com Adicionar e Modificar. Modificar abre a lista.",
            "Em toda lista, a busca fica no topo, os filtros em botões (no celular, dentro de Filtros) e o botão + Adicionar ao lado do título.",
            "Aprovações: as demandas de aprovação de cada devolução, com filtro por status, loja e data.",
            "Produtos: digite o EAN, o SKU ou a família e clique em Pesquisar. Filtre por ativo e família.",
            "Devoluções: pesquise pelo código, pela nota ou pela loja e filtre por status, tipo, loja e data. Ao abrir, aparecem os itens, as notas, as decisões e o financeiro, só para consulta.",
            "Administração: lojas (inclusive importar a planilha de lojas), usuários e grupos. Senha definida aqui é provisória: a pessoa troca no primeiro login.",
            "Só o administrador abre os Cadastros. Outros perfis que tentarem voltam ao Início com um aviso.",
        ],
        "demo": {
            "titulo": "Devoluções · Administração",
            "chips": ["Status", "Tipo", "Loja"],
            "linhas": [("DEVLOG-0007 · Loja Exemplo", "No financeiro", "cinza"), ("DEVENX-0005 · Loja Exemplo", "Concluída", "verde"), ("DEVLOT-0002 · Loja Exemplo", "Conferência", "azul")],
            "botao": "Pesquisar",
            "dica": "digite o código e clique em Pesquisar",
            "dica_curta": "Clique em Pesquisar",
        },
    },
    {
        "id": "senha",
        "titulo": "Trocar senha",
        "icone": "i-admin",
        "url": "trocar_senha",
        "quem": _todos,
        "historia": "Recebeu uma senha provisória ou quer uma senha nova? A troca é rápida e a senha passa a ser só sua.",
        "passos": lambda user: [
            "Clique no seu nome, no canto de cima, e depois em Trocar senha.",
            "Digite a senha atual e a nova duas vezes. A nova precisa ser diferente da atual, ter pelo menos 8 caracteres e não ser só números.",
            "Clique em Trocar senha.",
            "No primeiro acesso com senha provisória, o portal abre esta tela sozinho e só libera o resto depois da troca.",
            "Errou a senha 5 vezes em 15 minutos? O login fica bloqueado por 15 minutos.",
        ],
        "demo": {
            "titulo": "Trocar senha",
            "chips": ["Senha atual", "Nova senha"],
            "linhas": [("Senha atual", "••••••••", "cinza"), ("Nova senha", "••••••••••", "cinza"), ("Repita a nova senha", "••••••••••", "cinza")],
            "botao": "Trocar senha",
        },
    },
]


# O que a mãozinha mostra: sem dica própria, é clicar no botão da miniatura.
for _capitulo in CAPITULOS:
    _capitulo["demo"].setdefault("dica", f"clique em {_capitulo['demo']['botao']}")


CAMINHO = [
    ("i-nova", "A loja abre a solicitação, bipa as peças e anexa as fotos."),
    ("i-analise", "O escritório analisa e aprova: a devolução é gerada."),
    ("i-importar", "A loja envia o XML da nota pelo portal e o escritório compara com o pedido."),
    ("i-aprovacao", "O CD confere as caixas peça por peça."),
    ("i-divergencia", "Faltou ou sobrou? Decide-se sobre as notas de ajuste."),
    ("i-analise", "O financeiro faz o encontro de contas e a devolução é concluída."),
]


def capitulos_do_usuario(user):
    """Só os capítulos das telas que o usuário acessa, já com os passos dele."""

    lista = []

    for capitulo in CAPITULOS:
        if not capitulo["quem"](user):
            continue
        passos = capitulo["passos"](user)
        if not passos:
            continue
        demo = capitulo.get("demo_de", lambda u: None)(user) or capitulo["demo"]
        lista.append({**capitulo, "passos": passos, "demo": demo})

    return lista
