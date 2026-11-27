// Em TODAS as páginas (o base.html carrega-o): os 3 LEDs da breadboard e a ligação USB Pi <-> Nano, por cima do menu.
// Pergunta ao /hardware a cada 500 ms. É leve: o banco e o ESC vêm dos eventos que o servidor já recebe,
// e só a bateria é perguntada ao Nano (um comando), para não atrasar um ensaio a correr.

async function atualizarHardware() {
    try {
        const r = await fetch("/hardware");
        const h = await r.json();
        if (!r.ok) {
            // 503 = sem Nano; outro erro (p. ex. 404: o servidor a correr é antigo e não conhece o /hardware)
            usb(false, r.status === 503 ? "not connected" : `server error ${r.status} (restart Run Server?)`);
            leds(null);
            return;
        }
        usb(true, "connected");
        leds(h);
    } catch (e) {
        usb(false, "no answer from the server");
        leds(null);
    }
}

// A ligação USB Pi <-> Nano: ligada = a ficha encaixa e os dados correm no cabo; desligada = a ficha sai
function usb(ligado, texto) {
    document.getElementById("usb").className = "usb " + (ligado ? "ligado" : "desligado");
    document.getElementById("usb-texto").textContent = "Raspberry Pi ⇄ Arduino: " + texto;
}

// Os 3 LEDs da breadboard, com as MESMAS regras do firmware (bench.cpp e battery.cpp):
//   vermelho: LOCKED aceso | UNLOCKING a piscar      verde: UNLOCKED aceso
//   amarelo:  sem bateria apagado | pronta aceso | fraca ou baixa a piscar
//   ESC a armar: os 3 à roda (e mais nada)
// h = null: sem Nano, tudo apagado. (Não são os pinos lidos: é o estado do banco, desenhado como o Nano o mostra.)
function leds(h) {
    const semaforo = document.querySelector(".semaforo");
    const red = document.getElementById("led-red");
    const green = document.getElementById("led-green");
    const yellow = document.getElementById("led-yellow");
    for (const led of [red, green, yellow]) led.classList.remove("on", "pisca");
    semaforo.classList.toggle("a-armar", h !== null && h.esc === "ARMING");
    if (h === null || h.esc === "ARMING" || h.bench === null) return;

    const estado = h.bench.state;
    if (estado === "LOCKED") red.classList.add("on");
    if (estado === "UNLOCKING") red.classList.add("on", "pisca");
    if (estado === "UNLOCKED") green.classList.add("on");

    if (h.esc === "ARMED") {
        yellow.classList.add("on");
        if (h.battery === "WEAK" || h.battery === "LOW") yellow.classList.add("pisca");
    }
}

atualizarHardware();
setInterval(atualizarHardware, 500);
