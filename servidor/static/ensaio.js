// JavaScript da página Ensaio (templates/ensaio.html).
// O ensaio corre no servidor (servidor/ensaio.py); esta página só o arranca, o pára e o mostra.
// UM gráfico em tempo real, com todas as séries "tempo" do /ensaio/config (cada uma com o seu eixo) e o throttle.
// Uma medida nova no servidor = uma linha nova aqui, sozinha.

let config = null;        // o /ensaio/config: as séries e os valores por omissão
let idAtual = null;       // o id do ensaio que está no gráfico (muda: limpa tudo)
let ultimo = 0;           // o n do último ponto recebido
let grafico = null;       // o gráfico (Chart.js)
const indice = {};        // nome da série -> o seu dataset no gráfico

const CORES = ["#08519c", "#d94801", "#31a354", "#756bb1", "#636363", "#e7298a"];

// ----- construir a página -----

async function arrancar() {
    config = await (await fetch("/ensaio/config")).json();
    const o = config.omissao;
    document.getElementById("degraus").value = o.degraus.join(", ");
    document.getElementById("estabilizar").value = o.estabilizar_s;
    document.getElementById("medir").value = o.medir_s;

    grafico = novoGrafico(document.getElementById("graficos"), config.series.filter(s => s.tempo));

    atualizar();
    setInterval(atualizar, 300);
}

// O gráfico: o throttle em degraus no eixo da esquerda (0..100 %), e uma linha por série, cada uma no seu
// eixo do lado direito
function novoGrafico(caixa, series) {
    const h = document.createElement("h3");
    h.textContent = "Real time";
    const canvas = document.createElement("canvas");
    caixa.append(h, canvas);
    const datasets = [];
    const scales = { x: { type: "linear", title: { display: true, text: "time (s)" } } };
    series.forEach((s, i) => {
        const cor = CORES[i % CORES.length];
        const eixo = "y_" + s.nome;
        indice[s.nome] = datasets.length;
        datasets.push({ label: `${s.rotulo} (${s.unidade})`, data: [], borderColor: cor, backgroundColor: cor,
                        pointRadius: 0, borderWidth: 2, tension: 0, yAxisID: eixo });
        scales[eixo] = { position: "right", grid: { drawOnChartArea: false },
                         title: { display: true, text: s.unidade, color: cor }, ticks: { color: cor } };
    });
    indice.throttle_pct = datasets.length;
    datasets.push({ label: "Throttle (%)", data: [], borderColor: "#fdae6b", backgroundColor: "#fdae6b",
                    pointRadius: 0, borderWidth: 1, stepped: true, yAxisID: "y_throttle" });
    // até 105 %, para a linha dos 100 % não colar ao topo; mas as marcas só vão até 100 (a dos 105 fica sem número)
    scales.y_throttle = { position: "left", min: 0, max: 105, grid: { drawOnChartArea: true },
                          title: { display: true, text: "%", color: "#e6550d" },
                          ticks: { color: "#e6550d", stepSize: 20, callback: v => (v <= 100 ? v : "") } };
    return new Chart(canvas, { type: "line", data: { datasets },
                               options: { animation: false, interaction: { mode: "index", intersect: false }, scales } });
}

function limpar() {
    grafico.data.datasets.forEach(d => d.data.length = 0);
    grafico.update("none");
    ultimo = 0;
}

// ----- os botões -----

async function iniciar() {
    const degraus = document.getElementById("degraus").value.split(/[ ,;]+/).filter(x => x !== "").map(Number);
    const corpo = {
        degraus,
        estabilizar_s: Number(document.getElementById("estabilizar").value),
        medir_s: Number(document.getElementById("medir").value),
    };
    if (degraus.some(isNaN)) { mostrar("Steps: numbers only, e.g. 0, 10, 20, 0", "error"); return; }
    try {
        const r = await fetch("/ensaio/start", { method: "POST", headers: { "Content-Type": "application/json" },
                                                 body: JSON.stringify(corpo) });
        const resposta = await r.json();
        if (!r.ok) mostrar("START: " + resposta.detail, "error");
    } catch (e) {
        mostrar("START: no answer from the server", "error");
    }
}

async function parar() {
    try { await fetch("/ensaio/stop", { method: "POST" }); } catch (e) { /* o atualizar() mostra o estado */ }
}

// ----- seguir o ensaio -----

async function atualizar() {
    let d;
    try {
        d = await (await fetch("/ensaio/dados?after=" + ultimo)).json();
    } catch (e) {
        mostrar("No answer from the server", "error");
        return;
    }
    if (d.id === null) return;                         // ainda não houve nenhum ensaio
    if (d.id !== idAtual) {                            // um ensaio novo (ou a página acabou de abrir): recomeça
        idAtual = d.id;
        limpar();
        if (d.pontos.length && d.pontos[0].n > 1) return;   // pediu "depois do ultimo" de outro ensaio: na próxima vem tudo
    }

    for (const p of d.pontos) {
        for (const nome in indice) {
            if (p[nome] === null || p[nome] === undefined) continue;
            grafico.data.datasets[indice[nome]].data.push({ x: p.t_s, y: p[nome] });
        }
        ultimo = p.n;
    }
    if (d.pontos.length) grafico.update("none");

    const e = d.estado;
    mostrarEstado(e);
    mostrarResumo(e.resumo);
    mostrarVerificacoes(e.verificacoes);
    mostrarFicheiros(e.ficheiros);
    document.getElementById("btn-iniciar").disabled = e.a_correr;
    document.getElementById("btn-parar").disabled = !e.a_correr;
}

function mostrarEstado(e) {
    const classe = e.a_correr ? "standby" : (e.fase === "terminado" ? "ok" : "error");
    mostrar(`${e.fase.toUpperCase()}: ${e.mensagem}`, classe);
}

// A tabela do resumo: uma linha por degrau, uma coluna por série (as que estão no resumo)
function mostrarResumo(resumo) {
    const tabela = document.getElementById("resumo");
    if (!resumo.length) { tabela.innerHTML = ""; return; }
    const series = config.series.filter(s => s.nome in resumo[0]);
    let html = "<tr><th>Throttle</th>" + series.map(s => `<th>${s.rotulo} (${s.unidade})</th>`).join("") + "</tr>";
    for (const r of resumo) {
        html += `<tr><td>${r.throttle_pct} %</td>` +
                series.map(s => `<td>${r[s.nome] === null || r[s.nome] === undefined ? "-" : Number(r[s.nome]).toFixed(2)}</td>`).join("") +
                "</tr>";
    }
    tabela.innerHTML = html;
}

function mostrarVerificacoes(lista) {
    document.getElementById("verificacoes").innerHTML = lista.map(v =>
        `<tr><td>${v.ok ? "&#10004;" : "&#10008;"}</td><th>${v.nome}</th><td>${v.detalhe}</td></tr>`).join("");
}

function mostrarFicheiros(lista) {
    const p = document.getElementById("ficheiros");
    p.innerHTML = lista.length
        ? lista.map(n => `<a href="/ensaio/ficheiro/${encodeURIComponent(n)}" download>&#11015; ${n}</a>`).join("<br>")
        : "-";
}

function mostrar(texto, classe) {
    const caixa = document.getElementById("nano-answer");
    caixa.textContent = texto;
    caixa.className = classe;
}

arrancar();
