// Comportamentos de todas as telas do portal.
(function () {
    "use strict";

    // 1) TABELAS: cada célula recebe o nome da coluna (para o modo cartão
    //    no celular) e o mesmo alinhamento do título da coluna.
    let bipagensPendentes = 0;

    function prepararTabelas(raiz) {
        raiz.querySelectorAll("table.tabela, table.tabela-resultado").forEach(function (tabela) {
            const titulos = Array.from(tabela.querySelectorAll("thead th"));
            // Sem cabeçalho (tabelas das Regras) não há rótulo para o cartão.
            if (!titulos.length) return;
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
    }

    prepararTabelas(document);

    // 2) CONFIRMAÇÃO no padrão TODOMODA para ações que não dá para desfazer
    //    (formulários com data-confirmar). Sem a janela cinza do navegador.
    let janela = null;

    function montarJanela() {
        if (janela) return;
        janela = document.createElement("dialog");
        janela.className = "confirmar";
        janela.setAttribute("aria-labelledby", "confirmar-titulo");
        janela.innerHTML =
            '<form method="dialog">' +
            '<div class="confirmar-topo">' +
            '<h2 class="confirmar-titulo" id="confirmar-titulo"></h2>' +
            '<button value="nao" class="alerta-fechar" aria-label="Fechar">×</button>' +
            "</div>" +
            '<p class="confirmar-texto"></p>' +
            '<div class="confirmar-acoes">' +
            '<button value="nao" class="btn btn-secundario">Cancelar</button>' +
            '<button value="sim" class="btn confirmar-sim"></button>' +
            "</div></form>";
        document.body.appendChild(janela);
    }

    // tom: "perigo" (vermelho), "ok" ou "aviso" (azul). Sem "aoConfirmar", é
    // só um aviso, com um botão.
    function abrirJanela(texto, rotulo, tom, aoConfirmar) {
        montarJanela();
        janela.classList.toggle("tom-ok", tom === "ok");
        janela.classList.toggle("tom-aviso", tom === "aviso");
        janela.querySelector(".confirmar-titulo").textContent = aoConfirmar && tom === "ok" ? "Confirmar" : "Atenção";
        janela.querySelector(".confirmar-texto").textContent = texto;
        const cancelar = janela.querySelector(".btn-secundario");
        cancelar.hidden = !aoConfirmar;
        const sim = janela.querySelector(".confirmar-sim");
        sim.textContent = rotulo;
        sim.classList.toggle("btn-perigo", tom === "perigo");
        janela.onclose = function () {
            if (janela.returnValue === "sim" && aoConfirmar) aoConfirmar();
        };
        janela.returnValue = "";
        if (!janela.open) janela.showModal();
        (aoConfirmar ? cancelar : sim).focus();
    }

    function abrirConfirmacao(form) {
        abrirJanela(
            form.dataset.confirmar,
            form.dataset.confirmarBotao || "Confirmar",
            form.dataset.confirmarTom === "ok" ? "ok" : "perigo",
            function () {
                form.dataset.confirmado = "1";
                form.requestSubmit ? form.requestSubmit() : form.submit();
            }
        );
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
        if ("bipagem" in form.dataset) return; // tratado na BIPAGEM, abaixo
        // Outras ações (concluir, tirar peça...) esperam as leituras da fila,
        // para nada ser enviado depois de a caixa ou a conferência fechar.
        if (bipagensPendentes > 0) {
            e.preventDefault();
            abrirJanela("Aguarde: ainda há leituras sendo enviadas.", "Entendi", "aviso");
            return;
        }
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

    // BIPAGEM SEM RECARREGAR (formulários com data-bipagem): o leitor digita
    // o EAN e aperta Enter; a leitura vai por trás e só a lista
    // (data-bipagem-area) e as mensagens são trocadas. O campo fica livre na
    // hora: leituras feitas enquanto a anterior ainda está indo entram numa
    // fila e são enviadas na ordem, sem perder nenhuma.
    document.querySelectorAll("form[data-bipagem]").forEach(function (form) {
        if (!window.fetch || !window.DOMParser || !window.FormData) return;

        const campoEan = form.querySelector("[data-bipagem-campo]") || form.querySelector("[name=ean]");
        const campoQtd = form.querySelector("[name=quantidade]");
        const aviso = document.createElement("p");
        aviso.className = "bipagem-status";
        aviso.setAttribute("aria-live", "polite");
        form.appendChild(aviso);

        const fila = [];
        let enviando = false;
        // EANs cuja leitura não chegou ao servidor: o aviso fica na tela até
        // o mesmo EAN ser bipado de novo com sucesso.
        const falhas = [];

        function atualizarAviso() {
            const pendentes = fila.length + (enviando ? 1 : 0);
            bipagensPendentes = pendentes;
            aviso.textContent = pendentes === 0 ? "" :
                pendentes === 1 ? "Enviando 1 leitura…" : "Enviando " + pendentes + " leituras…";
        }

        function mostrarFalhas() {
            const caixa = document.getElementById("mensagens");
            if (!caixa) return;
            const antigo = caixa.querySelector(".bipagem-falhas");
            if (antigo) antigo.remove();
            if (falhas.length === 0) return;
            const div = document.createElement("div");
            div.className = "mensagem mensagem-error bipagem-falhas";
            div.setAttribute("role", "alert");
            div.textContent = (falhas.length === 1 ?
                "Leitura não registrada (falha de conexão): EAN " :
                "Leituras não registradas (falha de conexão): EANs ") +
                falhas.join(", ") + ". Bipe de novo.";
            caixa.prepend(div);
        }

        function trocar(doc) {
            const novas = doc.getElementById("mensagens");
            const atuais = document.getElementById("mensagens");
            if (novas && atuais) atuais.innerHTML = novas.innerHTML;
            document.querySelectorAll("[data-bipagem-area]").forEach(function (area) {
                const nova = doc.querySelector('[data-bipagem-area="' + area.dataset.bipagemArea + '"]');
                if (!nova) return;
                const copia = document.importNode(nova, true);
                area.replaceWith(copia);
                prepararTabelas(copia);
            });
        }

        function proxima() {
            if (enviando || fila.length === 0) { atualizarAviso(); return; }
            enviando = true;
            atualizarAviso();
            const dados = fila.shift();
            const ean = dados.get(campoEan.name) || (dados.get("acao") ? "(encerrar caixa)" : "");
            fetch(form.action || window.location.href, {
                method: "POST",
                body: dados,
                credentials: "same-origin",
                headers: { "X-Bipagem": "1" },
            })
                .then(function (resposta) {
                    // Redirecionou (sessão expirou, solicitação já enviada...):
                    // segue para onde o servidor mandou.
                    if (resposta.redirected) { window.location.href = resposta.url; return null; }
                    if (!resposta.ok) throw new Error("HTTP " + resposta.status);
                    return resposta.text();
                })
                .then(function (html) {
                    if (html === null) return;
                    const doc = new DOMParser().parseFromString(html, "text/html");
                    // A tela mudou (ex.: conferência concluída): recarrega.
                    if (!doc.querySelector("form[data-bipagem]")) { window.location.reload(); return; }
                    const i = falhas.indexOf(ean);
                    if (i >= 0) falhas.splice(i, 1);
                    trocar(doc);
                    mostrarFalhas();
                })
                .catch(function () {
                    if (falhas.indexOf(ean) < 0) falhas.push(ean);
                    mostrarFalhas();
                })
                .finally(function () {
                    enviando = false;
                    proxima();
                });
        }

        // REGISTRO AUTOMÁTICO: ao completar um código válido, envia sem
        // precisar de botão ou Enter. Espera um instante sem digitação para
        // não cortar um código maior (o leitor digita tudo em poucos ms e, se
        // mandar Enter, ele chega antes e o campo já está vazio aqui).
        const formatos = {
            ean: /^[0-9]{13}$/,
            caixa: /^[A-Za-z]{3}[0-9]{7}$/,
        };
        const aceitos = (campoEan.dataset.bipagemAuto || "").split(/\s+/)
            .map(function (nome) { return formatos[nome]; })
            .filter(Boolean);
        let espera = null;

        if (aceitos.length) {
            campoEan.addEventListener("input", function () {
                window.clearTimeout(espera);
                espera = window.setTimeout(function () {
                    const valor = (campoEan.value || "").trim();
                    if (aceitos.some(function (formato) { return formato.test(valor); })) {
                        form.requestSubmit();
                    }
                }, 120);
            });
        }

        form.addEventListener("submit", function (e) {
            e.preventDefault();
            window.clearTimeout(espera);
            // Botão com ação (ex.: Encerrar caixa) vai pela mesma fila, depois
            // das leituras que ainda estão indo.
            const botao = e.submitter;
            const comAcao = botao && botao.name;
            const ean = (campoEan.value || "").trim();
            if (!ean && !comAcao) { campoEan.focus(); return; }
            const dados = new FormData(form);
            if (comAcao) {
                dados.set(campoEan.name, "");
                dados.set(botao.name, botao.value);
            }
            fila.push(dados);
            campoEan.value = "";
            if (campoQtd) campoQtd.value = campoQtd.defaultValue || "1";
            campoEan.focus();
            proxima();
        });
    });
})();
