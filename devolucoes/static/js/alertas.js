// Mensagens do portal e da Administração: flutuam no topo, com botão de
// fechar. Sucesso e informação somem sozinhos; erro e atenção ficam.
(function () {
    "use strict";

    const caixa = document.getElementById("mensagens")
        || document.querySelector("ul.messagelist:not([id])");
    if (!caixa) return;

    function preparar(item) {
        if (item.nodeType !== 1 || item.querySelector(".alerta-fechar")) return;

        const texto = item.textContent.trim();
        const grave = /(^|[\s-])(error|warning)(\s|$)/.test(item.className);

        if (item.classList.contains("mensagem-error") || item.classList.contains("error")) {
            item.setAttribute("role", "alert");
        }

        const fechar = document.createElement("button");
        fechar.type = "button";
        fechar.className = "alerta-fechar";
        fechar.setAttribute("aria-label", "Fechar aviso");
        fechar.textContent = "×";
        fechar.addEventListener("click", function () { item.remove(); });
        item.appendChild(fechar);

        // Erro e atenção ficam até fechar (ou até a próxima leitura): quem
        // está bipando pode estar olhando para a caixa.
        if (grave) return;

        // Texto comprido ganha tempo para ser lido; o mouse ou o dedo segura.
        const tempo = Math.max(4000, texto.length * 70);
        let relogio = window.setTimeout(function () { item.remove(); }, tempo);
        ["pointerenter", "pointerdown", "focusin"].forEach(function (nome) {
            item.addEventListener(nome, function () { window.clearTimeout(relogio); });
        });
    }

    function prepararTodas() {
        Array.from(caixa.children).forEach(preparar);
    }

    caixa.classList.add("alertas-flutuantes");
    prepararTodas();
    // A bipagem troca as mensagens sem recarregar a página.
    new MutationObserver(prepararTodas).observe(caixa, { childList: true });
})();
