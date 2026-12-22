// Comportamentos de todas as telas do portal.
(function () {
    "use strict";

    // 1) TABELAS: cada célula recebe o nome da coluna (para o modo cartão
    //    no celular) e o mesmo alinhamento do título da coluna.
    document.querySelectorAll("table.tabela, table.tabela-resultado").forEach(function (tabela) {
        const titulos = Array.from(tabela.querySelectorAll("thead th"));
        tabela.querySelectorAll("tbody tr").forEach(function (linha) {
            Array.from(linha.children).forEach(function (celula, i) {
                const titulo = titulos[i];
                if (!titulo || celula.colSpan > 1) return;
                celula.dataset.rotulo = titulo.textContent.trim();
                if (titulo.classList.contains("centro")) celula.classList.add("centro");
                if (titulo.classList.contains("direita")) celula.classList.add("direita");
            });
        });
        tabela.classList.add("tabela-cartoes");
    });

    // 2) CONFIRMAÇÃO no padrão TODOMODA para ações que não dá para desfazer
    //    (formulários com data-confirmar). Sem a janela cinza do navegador.
    let janela = null;

    function abrirConfirmacao(form) {
        if (!janela) {
            janela = document.createElement("dialog");
            janela.className = "confirmar";
            janela.innerHTML =
                '<form method="dialog">' +
                '<p class="confirmar-texto"></p>' +
                '<div class="confirmar-acoes">' +
                '<button value="nao" class="btn btn-secundario">Cancelar</button>' +
                '<button value="sim" class="btn confirmar-sim"></button>' +
                "</div></form>";
            document.body.appendChild(janela);
        }
        janela.querySelector(".confirmar-texto").textContent = form.dataset.confirmar;
        const sim = janela.querySelector(".confirmar-sim");
        sim.textContent = form.dataset.confirmarBotao || "Confirmar";
        sim.classList.toggle("btn-perigo", form.dataset.confirmarTom !== "ok");
        janela.onclose = function () {
            if (janela.returnValue === "sim") {
                form.dataset.confirmado = "1";
                form.requestSubmit ? form.requestSubmit() : form.submit();
            }
        };
        janela.returnValue = "";
        janela.showModal();
        janela.querySelector(".btn-secundario").focus();
    }

    // Clique fora da caixa fecha (como Cancelar).
    document.addEventListener("click", function (e) {
        if (janela && e.target === janela) janela.close("nao");
    });

    // 3) ENVIO: pede confirmação quando precisa e trava o botão para não
    //    enviar duas vezes (ex.: aprovar em dobro).
    document.addEventListener("submit", function (e) {
        const form = e.target;
        if (form.method === "dialog") return;
        if (form.dataset.confirmar && !form.dataset.confirmado) {
            e.preventDefault();
            abrirConfirmacao(form);
            return;
        }
        if (form.dataset.enviando) {
            e.preventDefault();
            return;
        }
        form.dataset.enviando = "1";
        const botao = e.submitter || form.querySelector("[type=submit], button:not([type])");
        if (botao && botao.tagName === "BUTTON") {
            // O valor do botão (ex.: resultado=sim) precisa continuar indo.
            if (botao.name) {
                const oculto = document.createElement("input");
                oculto.type = "hidden";
                oculto.name = botao.name;
                oculto.value = botao.value;
                form.appendChild(oculto);
            }
            botao.dataset.textoOriginal = botao.textContent;
            botao.classList.add("enviando");
            botao.disabled = true;
        }
    });

    // Voltar pelo navegador: botões liberados de novo.
    window.addEventListener("pageshow", function () {
        document.querySelectorAll("form[data-enviando]").forEach(function (f) {
            delete f.dataset.enviando;
            delete f.dataset.confirmado;
            f.querySelectorAll("button.enviando").forEach(function (b) {
                b.disabled = false;
                b.classList.remove("enviando");
            });
        });
    });

    // BUSCA EM LISTAS (select com data-busca, como o campo Loja): uma caixa
    // acima da lista filtra as opções. Número: lojas que começam com ele
    // (e escolhe a exata). Texto: parte do nome, sem diferenciar acentos.
    function normalizar(texto) {
        return (texto || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase().trim();
    }

    document.querySelectorAll("select[data-busca]").forEach(function (lista) {
        const caixa = document.createElement("input");
        caixa.type = "search";
        caixa.className = "busca-lista";
        caixa.placeholder = lista.dataset.busca;
        caixa.setAttribute("aria-label", lista.dataset.busca);
        caixa.autocomplete = "off";
        lista.parentNode.insertBefore(caixa, lista);

        const opcoes = Array.from(lista.options).map(function (opcao) {
            const texto = opcao.textContent;
            return {
                opcao: opcao,
                numero: (texto.split(" - ")[0] || "").trim(),
                texto: normalizar(texto),
            };
        });

        const aviso = document.createElement("p");
        aviso.className = "busca-lista-aviso";
        aviso.hidden = true;
        aviso.textContent = "Nenhuma loja encontrada.";
        lista.parentNode.insertBefore(aviso, lista.nextSibling);

        caixa.addEventListener("input", function () {
            const termo = normalizar(caixa.value);
            const soNumero = /^\d+$/.test(termo);
            let visiveis = 0;
            let exata = null;

            opcoes.forEach(function (item) {
                if (!item.opcao.value) { item.opcao.hidden = false; return; }
                const combina = !termo
                    || (soNumero ? item.numero.startsWith(termo) : item.texto.includes(termo));
                item.opcao.hidden = !combina;
                item.opcao.disabled = !combina;
                if (combina) {
                    visiveis += 1;
                    if (soNumero && item.numero === termo) exata = item.opcao;
                }
            });

            const unica = visiveis === 1
                ? opcoes.find(function (item) { return item.opcao.value && !item.opcao.hidden; })
                : null;

            if (exata) lista.value = exata.value;
            else if (unica) lista.value = unica.opcao.value;
            else if (lista.selectedOptions[0] && lista.selectedOptions[0].hidden) lista.value = "";

            aviso.hidden = !termo || visiveis > 0;
        });

        // Enter na busca não envia o formulário: só confirma a escolha.
        caixa.addEventListener("keydown", function (evento) {
            if (evento.key === "Enter") { evento.preventDefault(); lista.focus(); }
        });
    });
})();
