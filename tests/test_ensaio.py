#!/usr/bin/env python3
# Pequeno ensaio COM A HÉLICE: a força, a corrente, a potência e a eficiência em função do throttle.
#
#   !!! O MOTOR VAI RODAR COM A HÉLICE: motor bem preso, ninguém à frente nem ao lado da hélice !!!
#
# Antes de desbloquear, com tudo parado: TARE (o zero da força) e POWER_ZERO (o zero da corrente).
# Em cada degrau de throttle: espera ESTABILIZAR_S (o motor acelera) e mede durante MEDIR_S
# (THRUST e POWER em contínuo, ~8 leituras/s: força, corrente, tensão e potência). O primeiro e o último degrau são
# a 0 %: o zero da célula e da corrente antes e depois. A força e a corrente são corrigidas pelo 0 % de antes
# (já com o banco desbloqueado: ao desbloquear, os LEDs trocam e a referência do sensor de corrente mexe
# ~0,1 A, que o POWER_ZERO, feito bloqueado, não apanha). A diferença entre os dois 0 % é a deriva.
#
# No fim mostra a curva no terminal e grava em ensaios/:
#   <data>_resumo.csv     uma linha por degrau (a curva)
#   <data>_leituras.csv   todas as leituras, também as de estabilização (para ver os transitórios)
#   <data>.png            os gráficos: a força e a corrente no tempo, a força e a potência em função do
#                         throttle, e a eficiência (gf/W)
#                         (abre-se no VS Code com um clique; não precisa de janela nem de X11)
#
# Se algo parecer errado: um toque no botão bloqueia sempre, ou Ctrl+C (o script envia STOP e grava
# o que já mediu).
#
# Correr (com a dashboard e o monitor FECHADOS):
#   /usr/bin/python3 tests/test_ensaio.py
#   /usr/bin/python3 tests/test_ensaio.py /dev/ttyUSB1      (outra porta)
# (o /usr/bin/python3: o python3 do terminal do VS Code pode ser o do .venv-design, que não tem o pyserial)

import csv
import os
import statistics
import sys
import time

import matplotlib
matplotlib.use("Agg")                 # só grava ficheiros: nunca abre janelas (corre no terminal do VS Code)
import matplotlib.pyplot as plt

import test_commands as tc
import test_motor as tm               # barra(), linha_viva(), confirmar(), mostrar_estado(), desbloquear()
from communication import NanoError
from test_commands import negrito, tenue, verde, vermelho, amarelo, ciano

DEGRAUS = [0, 10, 20, 30, 40, 50, 60, 70, 80, 90, 100, 0]  # % de throttle (o MOTOR_MAX_PERCENT do Nano é 100)
ESTABILIZAR_S = 2                     # s à espera que o motor estabilize em cada degrau
MEDIR_S = 3                           # s a medir em cada degrau (~30 leituras)
PASTA = os.path.join(tc.ROOT, "ensaios")
SOSSEGO_S = 2                         # s com tudo quieto antes dos zeros (ninguém a tocar na bancada)


def ler_potencia(nano):
    """POWER -> {"corrente_A": 1.10, "tensao_V": 11.73, "potencia_W": 12.95}. Demora ~22 ms."""
    a, v, w = (float(x[:-1]) for x in nano._command("POWER").split()[2:5])     # "1.10A" -> 1.10
    return {"corrente_A": a, "tensao_V": v, "potencia_W": w}


def fazer_zeros(nano):
    """Com o banco bloqueado e o motor parado: a tara da célula e o zero da corrente."""
    tc.seccao("Zeros · não toque na bancada")
    time.sleep(SOSSEGO_S)
    offset = nano.tare_thrust_sensor()                          # ~1 s
    tc.registar("TARE (o zero da força)", True, f"offset {offset}")
    zero = nano._command("POWER_ZERO").split()[2]               # ~100 ms
    tc.registar("POWER_ZERO (o zero da corrente)", True, f"zero {zero}")
    p = ler_potencia(nano)
    ok = abs(p["corrente_A"]) < 0.05
    tc.registar("corrente parada ~0", ok, f"{p['corrente_A']:.2f} A",
                "" if ok else "o zero não ficou bem: algo a mexer, ou o ESC a apitar?")


def medir_degrau(nano, percent, t0, leituras):
    """Um degrau: põe o throttle, espera e mede. Junta as leituras a 'leituras'. Devolve o resumo do degrau."""
    nano.set_motor(percent)
    inicio = time.monotonic()
    fim = inicio + ESTABILIZAR_S + MEDIR_S
    gfs, volts, amps, watts = [], [], [], []
    while (agora := time.monotonic()) < fim:
        fase = "estabilizar" if agora - inicio < ESTABILIZAR_S else "medir"
        forca = nano.thrust_readings()                 # espera pela leitura seguinte (~100 ms)
        p = ler_potencia(nano)                         # corrente, tensão e potência (~22 ms)
        leituras.append({"t_s": round(time.monotonic() - t0, 3), "throttle_pct": percent, "fase": fase,
                         "forca_gf": forca["gf"], "forca_N": forca["newtons"], "bateria_V": p["tensao_V"],
                         "corrente_A": p["corrente_A"], "potencia_W": p["potencia_W"]})
        if fase == "medir":
            gfs.append(forca["gf"])
            volts.append(p["tensao_V"])
            amps.append(p["corrente_A"])
            watts.append(p["potencia_W"])
        cor_fase = amarelo if fase == "estabilizar" else verde
        tm.linha_viva(f"    {tm.barra(percent)} {percent:3d} %   {forca['gf']:7.0f} gf   {p['corrente_A']:5.2f} A   "
                      f"{p['potencia_W']:6.2f} W   {p['tensao_V']:5.2f} V   {cor_fase(fase)} {tenue(f'{fim - agora:3.1f} s')}")
    ar = nano.air_readings()
    return {
        "throttle_pct": percent,
        "n": len(gfs),
        "forca_gf": statistics.mean(gfs),
        "desvio_gf": statistics.pstdev(gfs),
        "bateria_V": statistics.mean(volts),
        "corrente_A": statistics.mean(amps),
        "potencia_W": statistics.mean(watts),
        "temp_C": ar["temperature"] if ar else None,
        "pressao_hPa": ar["pressure"] if ar else None,
        "densidade_kg_m3": ar["density"] if ar else None,
    }


def mostrar_curva(degraus, zero, zero_a):
    """A curva no terminal: uma barra por degrau, com a força e a corrente já corrigidas pelo 0 % inicial."""
    tc.seccao("Curva · em função do throttle (força e corrente corrigidas pelo 0 % inicial)")
    maximo = max((d["forca_corrigida_gf"] for d in degraus), default=1) or 1
    print(tenue("                                                          força     desvio  corrente  potência  eficiência"))
    for d in degraus:
        f = d["forca_corrigida_gf"]
        cheio = max(0, round(30 * f / maximo))
        ef = f"{d['eficiencia_gf_W']:5.2f} gf/W" if d["eficiencia_gf_W"] is not None else "     -"
        extra = tenue(f"±{d['desvio_gf']:4.1f}   {d['corrente_corrigida_A']:5.2f} A  {d['potencia_corrigida_W']:6.2f} W  ") + negrito(ef)
        print(f"    {d['throttle_pct']:3d} %  {ciano('█' * cheio)}{' ' * (30 - cheio)} {negrito(f'{f:7.1f}')} gf  {extra}")
    print(tenue(f"    0 % inicial (descontado): {zero:.1f} gf   {zero_a:.3f} A"))


def gravar(nome, degraus, leituras):
    """Grava os dois CSV. Devolve os caminhos."""
    ficheiros = []
    for sufixo, linhas in (("resumo", degraus), ("leituras", leituras)):
        if not linhas:
            continue
        caminho = os.path.join(PASTA, f"{nome}_{sufixo}.csv")
        with open(caminho, "w", newline="") as f:
            escritor = csv.DictWriter(f, fieldnames=list(linhas[0].keys()))
            escritor.writeheader()
            escritor.writerows(linhas)
        ficheiros.append(caminho)
    return ficheiros


def grafico(nome, degraus, leituras, zero, zero_a=0.0):
    """Grava o PNG: a força e o throttle no tempo; a corrente e o throttle no tempo; a força e a potência em função
    do throttle; a eficiência."""
    fig, (cima, corr, baixo, efic) = plt.subplots(4, 1, figsize=(10, 15), gridspec_kw={"height_ratios": [3, 2, 2, 2]})
    fig.suptitle(f"Ensaio {nome}", fontweight="bold")

    # 1) No tempo: cada leitura (as de estabilização mais claras) e o throttle por trás, noutro eixo
    for fase, cor, rotulo in (("estabilizar", "#9ecae1", "a estabilizar"), ("medir", "#08519c", "medida")):
        pontos = [l for l in leituras if l["fase"] == fase]
        cima.plot([l["t_s"] for l in pontos], [l["forca_gf"] - zero for l in pontos],
                  ".", color=cor, markersize=4, label=f"força ({rotulo})")
    cima.set_xlabel("tempo (s)")
    cima.set_ylabel("força (gf, corrigida pelo zero)")
    cima.grid(True, alpha=0.3)
    throttle = cima.twinx()
    throttle.step([l["t_s"] for l in leituras], [l["throttle_pct"] for l in leituras],
                  where="post", color="#e6550d", alpha=0.6, label="throttle")
    throttle.set_ylabel("throttle (%)", color="#e6550d")
    throttle.set_ylim(0, 100)
    linhas_a, rotulos_a = cima.get_legend_handles_labels()
    linhas_b, rotulos_b = throttle.get_legend_handles_labels()
    cima.legend(linhas_a + linhas_b, rotulos_a + rotulos_b, loc="upper left")

    # 1b) A corrente no tempo (corrigida pelo 0 % inicial), também com o throttle por trás
    for fase, cor, rotulo in (("estabilizar", "#fdae6b", "a estabilizar"), ("medir", "#d94801", "medida")):
        pontos = [l for l in leituras if l["fase"] == fase]
        corr.plot([l["t_s"] for l in pontos], [l["corrente_A"] - zero_a for l in pontos],
                  ".", color=cor, markersize=4, label=f"corrente ({rotulo})")
    corr.set_xlabel("tempo (s)")
    corr.set_ylabel("corrente (A, corrigida)")
    corr.set_xlim(cima.get_xlim())
    corr.grid(True, alpha=0.3)
    thr2 = corr.twinx()
    thr2.step([l["t_s"] for l in leituras], [l["throttle_pct"] for l in leituras],
              where="post", color="#e6550d", alpha=0.35, label="throttle")
    thr2.set_ylabel("throttle (%)", color="#e6550d")
    thr2.set_ylim(0, 100)
    linhas_a, rotulos_a = corr.get_legend_handles_labels()
    linhas_b, rotulos_b = thr2.get_legend_handles_labels()
    corr.legend(linhas_a + linhas_b, rotulos_a + rotulos_b, loc="upper left")

    # 2) A curva: a média de cada degrau com o desvio. O 0 % final fica à parte: mostra a deriva do zero
    curva = degraus[:-1] if len(degraus) > 1 and degraus[-1]["throttle_pct"] == 0 else degraus
    baixo.errorbar([d["throttle_pct"] for d in curva], [d["forca_corrigida_gf"] for d in curva],
                   yerr=[d["desvio_gf"] for d in curva], fmt="o-", color="#08519c", capsize=4, label="média ± desvio")
    if curva is not degraus:
        baixo.plot(0, degraus[-1]["forca_corrigida_gf"], "x", color="#e6550d", markersize=10,
                   label=f"zero no fim (deriva {degraus[-1]['forca_corrigida_gf']:+.1f} gf)")
    baixo.legend(loc="upper left")
    for d in degraus:
        if d["throttle_pct"] > 0:
            baixo.annotate(f"{d['forca_corrigida_gf']:.0f} gf", (d["throttle_pct"], d["forca_corrigida_gf"]),
                           textcoords="offset points", xytext=(-8, 8), ha="right", fontsize=9)
    baixo.set_xlabel("throttle (%)")
    baixo.set_ylabel("força (gf)", color="#08519c")
    baixo.grid(True, alpha=0.3)
    pot = baixo.twinx()                                    # a potência no eixo da direita
    pot.plot([d["throttle_pct"] for d in curva], [d["potencia_corrigida_W"] for d in curva], "s--", color="#31a354",
             label="potência")
    pot.set_ylabel("potência elétrica (W)", color="#31a354")

    # 3) A eficiência: gramas de força por watt (só com o motor a rodar)
    com_ef = [d for d in degraus if d["eficiencia_gf_W"] is not None]
    efic.plot([d["throttle_pct"] for d in com_ef], [d["eficiencia_gf_W"] for d in com_ef], "o-", color="#756bb1")
    for d in com_ef:
        efic.annotate(f"{d['eficiencia_gf_W']:.1f}", (d["throttle_pct"], d["eficiencia_gf_W"]),
                      textcoords="offset points", xytext=(0, 8), ha="center", fontsize=9)
    efic.set_xlabel("throttle (%)")
    efic.set_ylabel("eficiência (gf/W)")
    efic.set_xlim(baixo.get_xlim())
    efic.grid(True, alpha=0.3)

    fig.tight_layout()
    caminho = os.path.join(PASTA, f"{nome}.png")
    fig.savefig(caminho, dpi=120)
    plt.close(fig)
    return caminho


def main():
    tc.titulo("Ensaio com a hélice", f"degraus {DEGRAUS} %  ·  {ESTABILIZAR_S} s a estabilizar + {MEDIR_S} s a medir")
    if not tm.confirmar("O MOTOR VAI RODAR COM A HÉLICE.",
                        "Motor bem preso e ninguém à frente nem ao lado da hélice?"):
        print("  Cancelado.")
        return 2

    nano = tc.ligar()
    if nano is None:
        return 2
    degraus, leituras = [], []
    try:
        pronta, ha_celula = tm.mostrar_estado(nano)
        if not ha_celula:
            print(vermelho("    O ensaio precisa da célula de carga."))
        if not pronta or not ha_celula:
            return 1
        fazer_zeros(nano)
        if not tm.desbloquear(nano):
            return 1

        tc.seccao("Ensaio")
        t0 = time.monotonic()
        for percent in DEGRAUS:
            d = medir_degrau(nano, percent, t0, leituras)
            degraus.append(d)
            desvio = tenue(f"±{d['desvio_gf']:.1f}")
            tm.fim_linha_viva(f"    {tm.barra(percent)} {percent:3d} %   {d['forca_gf']:7.1f} gf  {desvio}   "
                              f"{d['corrente_A']:5.2f} A   {d['potencia_W']:6.2f} W   {d['bateria_V']:5.2f} V")
        nano.set_motor(0)
        tc.registar("ensaio completo", True, f"{len(DEGRAUS)} degraus, {len(leituras)} leituras")
    except KeyboardInterrupt:
        print(amarelo("\n  Interrompido: grava o que já foi medido."))
    except NanoError as e:
        print(vermelho(f"\n  O Nano recusou ({e}): o banco bloqueou? Grava o que já foi medido."))
        tc.registar("ensaio completo", False, "-", str(e))
    finally:
        nano.close()                   # STOP + fechar: motor a 0 e banco bloqueado, aconteça o que acontecer
        print(tenue("  STOP enviado: motor a 0 %, banco bloqueado."))

    if degraus:
        inicial = degraus[0] if degraus[0]["throttle_pct"] == 0 else None
        zero = inicial["forca_gf"] if inicial else 0.0           # a força com o motor parado
        zero_a = inicial["corrente_A"] if inicial else 0.0       # a corrente com o motor parado (o desvio do desbloqueio)
        for d in degraus:
            d["forca_corrigida_gf"] = round(d["forca_gf"] - zero, 1)
            d["forca_corrigida_N"] = round(d["forca_corrigida_gf"] * 0.00980665, 3)
            d["corrente_corrigida_A"] = round(d["corrente_A"] - zero_a, 3)
            d["potencia_corrigida_W"] = round(d["corrente_corrigida_A"] * d["bateria_V"], 2)
            # só com o motor a rodar: parado, seria a deriva da célula a dividir pela deriva da corrente
            rodar = d["throttle_pct"] > 0 and d["potencia_corrigida_W"] > 0.5
            d["eficiencia_gf_W"] = round(d["forca_corrigida_gf"] / d["potencia_corrigida_W"], 2) if rodar else None
        mostrar_curva([d for d in degraus if d["throttle_pct"] > 0], zero, zero_a)
        if len(degraus) == len(DEGRAUS) and DEGRAUS[-1] == 0:
            deriva = degraus[-1]["forca_gf"] - zero
            ok = abs(deriva) < 10
            tc.registar("deriva do zero da força", ok, f"{deriva:+.1f} gf",
                        "" if ok else "o zero mudou muito: a célula aqueceu ou a montagem cedeu?")
            deriva_a = degraus[-1]["corrente_A"] - zero_a
            ok = abs(deriva_a) < 0.05
            tc.registar("deriva do zero da corrente", ok, f"{deriva_a:+.3f} A",
                        "" if ok else "o zero da corrente mudou durante o ensaio: o sensor aqueceu?")
        tc.seccao("Ficheiros")
        os.makedirs(PASTA, exist_ok=True)
        nome = time.strftime("%Y-%m-%d_%H%M%S")
        ficheiros = gravar(nome, degraus, leituras)
        if leituras:
            ficheiros.append(grafico(nome, degraus, leituras, zero, zero_a))
        for caminho in ficheiros:
            print(f"    {os.path.relpath(caminho, tc.ROOT)}")
    return tc.resumo()


if __name__ == "__main__":
    sys.exit(main())
