# O ensaio por degraus, a correr numa thread do servidor (o api.py arranca-o e a página "Ensaio" segue-o).
#
# Tudo gira à volta de LISTAS, para se poder acrescentar medidas sem mexer no resto:
#   LEITORES    funções que leem o Nano em cada leitura (cada uma devolve uma ou mais medidas)
#   MEDIDAS     o que essas leituras dão (nome, unidade, rótulo, se se corrige pelo 0 % inicial, se tem gráfico no tempo)
#   DERIVADAS   o que se calcula a partir das medidas (a potência, a eficiência...)
#   POR_DEGRAU  o que se lê só uma vez por degrau (o ar)
#   CURVAS      o que se desenha em função do throttle (na página e no PNG)
# Para juntar, p. ex., o RPM: um leitor em LEITORES e uma linha em MEDIDAS. Os CSV, o resumo, os gráficos em
# tempo real e o PNG passam a tê-lo sozinhos.
#
# O ensaio: verificações -> zeros (TARE e POWER_ZERO, com o banco bloqueado) -> UNLOCK (o botão físico, 2 s)
# -> os degraus (em cada um: estabilizar, depois medir) -> motor a 0 e STOP -> resumo e ficheiros em ensaios/.
# O primeiro degrau deve ser 0 %: as medidas com "corrigir" são corrigidas pelo valor dele (o que fica depois
# de desbloquear: os LEDs trocam e a referência do sensor de corrente mexe um pouco).

import csv
import os
import statistics
import threading
import time

import serial

from communication import NanoError

PASTA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ensaios")
SOSSEGO_S = 2.0             # s com tudo quieto antes dos zeros
UNLOCK_ESPERA_S = 30        # s à espera do botão (como o UNLOCK_WAIT_MS do Nano)


class Parado(Exception):
    """Pediram para parar (o botão Stop da página) antes de os degraus começarem."""


# ---------------------------------------------------------------------------
# O que se mede (acrescentar aqui)
# ---------------------------------------------------------------------------

def ler_forca(nano):
    leitura = nano.thrust_readings()             # espera pela leitura seguinte da HX711 (~100 ms)
    if leitura is None:
        raise NanoError("no load cell (ERROR THRUST no sensor)")
    return {"forca": leitura["gf"]}


def ler_potencia(nano):
    p = nano.power_readings()                    # ~22 ms
    return {"corrente": p["current"], "tensao": p["voltage"]}


def ler_ar(nano):
    ar = nano.air_readings()
    if ar is None:
        return {"temp_C": None, "pressao_hPa": None, "densidade_kg_m3": None}
    return {"temp_C": ar["temperature"], "pressao_hPa": ar["pressure"], "densidade_kg_m3": ar["density"]}


LEITORES = [ler_forca, ler_potencia]
POR_DEGRAU = [ler_ar]

MEDIDAS = [
    {"nome": "forca",    "unidade": "gf", "rotulo": "Thrust",          "corrigir": True,  "tempo": True},
    {"nome": "corrente", "unidade": "A",  "rotulo": "Current",         "corrigir": True,  "tempo": True},
    {"nome": "tensao",   "unidade": "V",  "rotulo": "Battery voltage", "corrigir": False, "tempo": False},
]

DERIVADAS = [
    {"nome": "potencia", "unidade": "W", "rotulo": "Electrical power", "tempo": True,
     "calc": lambda m: m["corrente"] * m["tensao"]},
    # só com o motor a rodar: parado, seria a deriva da célula a dividir pela deriva da corrente
    {"nome": "eficiencia", "unidade": "gf/W", "rotulo": "Efficiency", "tempo": False,
     "calc": lambda m: m["forca"] / m["potencia"] if m["throttle_pct"] > 0 and m["potencia"] > 0.5 else None},
]

CURVAS = ["forca", "potencia", "eficiencia"]


def config():
    """O que a página precisa de saber para se construir (os gráficos e os valores por omissão)."""
    campos = ("nome", "unidade", "rotulo", "tempo")
    return {
        "series": [{k: m[k] for k in campos} for m in MEDIDAS + DERIVADAS],
        "curvas": CURVAS,
        "omissao": {"degraus": [0, 10, 20, 30, 40, 50, 0], "estabilizar_s": 2.0, "medir_s": 3.0},
    }


def _derivar(m):
    """Junta ao dicionário m as DERIVADAS (pela ordem: a eficiência usa a potência)."""
    for d in DERIVADAS:
        try:
            v = d["calc"](m)
        except (TypeError, ZeroDivisionError):
            v = None
        m[d["nome"]] = round(v, 4) if v is not None else None
    return m


# ---------------------------------------------------------------------------
# O ensaio
# ---------------------------------------------------------------------------

class Ensaio:
    def __init__(self, nano, degraus, estabilizar_s, medir_s):
        self.nano = nano
        self.degraus = list(degraus)
        self.estabilizar_s = estabilizar_s
        self.medir_s = medir_s
        self.id = time.strftime("%Y-%m-%d_%H%M%S")      # também o nome dos ficheiros
        self._lock = threading.Lock()
        self._parar = threading.Event()
        self.pontos = []              # todas as leituras: {"n", "t_s", "throttle_pct", "fase", medidas..., derivadas...}
        self.brutos = []              # um por degrau: as médias SEM correção
        self.estado = {"a_correr": True, "fase": "preparar", "mensagem": "A preparar...", "degrau": None,
                       "total": len(self.degraus), "throttle_pct": 0, "fim_degrau_s": None,
                       "resumo": [], "verificacoes": [], "ficheiros": []}
        self._thread = threading.Thread(target=self._correr, daemon=True)

    # ----- para o api.py -----

    def iniciar(self):
        self._thread.start()

    def parar(self):
        self._parar.set()

    def a_correr(self):
        return self._thread.is_alive()

    def dados(self, after=0):
        """Os pontos com n > after, e o estado atual (uma cópia, para a outra thread poder continuar)."""
        with self._lock:
            return {"id": self.id, "pontos": [p for p in self.pontos if p["n"] > after], "estado": dict(self.estado)}

    # ----- por dentro -----

    def _set(self, **campos):
        with self._lock:
            self.estado.update(campos)

    def _verificar(self, nome, ok, detalhe=""):
        with self._lock:
            self.estado["verificacoes"].append({"nome": nome, "ok": ok, "detalhe": detalhe})
        return ok

    def _esperar(self, segundos):
        """Dorme, mas acorda logo se pedirem para parar. True = pediram para parar."""
        return self._parar.wait(segundos)

    def _correr(self):
        n = self.nano
        try:
            self._preparar()
            self._zeros()
            if not self._desbloquear():
                return
            t0 = time.monotonic()
            for i, percent in enumerate(self.degraus):
                if self._parar.is_set():
                    self._set(fase="parado", mensagem="Stopped by the user.")
                    break
                self._degrau(i, percent, t0)
            n.set_motor(0)
            if self._parar.is_set():
                self._set(fase="parado", mensagem="Stopped by the user.")
            else:
                self._set(mensagem="Finished.")
        except Parado:
            self._set(fase="parado", mensagem="Stopped by the user.")
        except NanoError as e:
            self._set(fase="parado", mensagem=f"The Nano refused: {e}")
        except TimeoutError as e:
            self._set(fase="erro", mensagem=f"The Nano did not answer: {e}")
        except (serial.SerialException, OSError) as e:
            self._set(fase="erro", mensagem=f"The serial port died (USB?): {e}")
        except Exception as e:                                 # nunca deixar a thread morrer com o motor a rodar
            self._set(fase="erro", mensagem=f"Unexpected error: {e!r}")
        finally:
            try:
                n.stop()                                       # motor a 0 e banco bloqueado, aconteça o que acontecer
            except Exception:
                pass
            self._fechar()

    def _preparar(self):
        n = self.nano
        self._set(fase="preparar", mensagem="Checking the bench...")
        n.stop()                                               # um estado conhecido: bloqueado, motor a 0
        if n.mode() != "SERVER":
            n.set_mode("SERVER")
        bat = n.battery_status()
        if bat["state"] not in ("GOOD", "WEAK"):
            raise NanoError(f"battery {bat['state']} ({bat['voltage']:.2f} V): connect a charged battery")
        if not n.esc_armed.wait(5):
            raise NanoError("ESC not armed: is the battery connected to the ESC?")
        if n.thrust_readings() is None:
            raise NanoError("no load cell (ERROR THRUST no sensor)")

    def _zeros(self):
        n = self.nano
        self._set(fase="zeros", mensagem="Zeros: do not touch the bench...")
        if self._esperar(SOSSEGO_S):
            raise Parado()
        offset = n.tare_thrust_sensor()
        self._verificar("TARE (thrust zero)", True, f"offset {offset}")
        zero = n.power_zero()
        self._verificar("POWER_ZERO (current zero)", True, f"zero {zero:.2f}")
        a = n.power_readings()["current"]
        self._verificar("current at rest ~0", abs(a) < 0.05, f"{a:.2f} A")

    def _desbloquear(self):
        n = self.nano
        self._set(fase="desbloquear", mensagem="Hold the button on the bench for 2 s...")
        n.bench_unlock()
        limite = time.monotonic() + UNLOCK_ESPERA_S
        while time.monotonic() < limite:
            if self._parar.is_set():
                raise Parado()
            if n.wait_unlocked(timeout=0.5):                   # acorda a cada 0,5 s para ver se pediram para parar
                return True
            if n.bench is not None and n.bench["state"] == "LOCKED":
                break                                          # o Nano desistiu (TIMEOUT, falhou uma verificação...)
        self._set(fase="parado", mensagem=f"The bench was not unlocked ({n.bench})")
        return False

    def _degrau(self, i, percent, t0):
        n = self.nano
        n.set_motor(percent)
        inicio = time.monotonic()
        fim = inicio + self.estabilizar_s + self.medir_s
        self._set(fase="degrau", degrau=i, throttle_pct=percent, mensagem=f"Step {i + 1}/{len(self.degraus)}: {percent} %",
                  fim_degrau_s=round(fim - t0, 2))
        medidos = {m["nome"]: [] for m in MEDIDAS}
        while (agora := time.monotonic()) < fim:
            if self._parar.is_set():
                break
            fase = "estabilizar" if agora - inicio < self.estabilizar_s else "medir"
            m = {"throttle_pct": percent}
            for ler in LEITORES:
                m.update(ler(n))
            _derivar(m)
            with self._lock:
                ponto = {"n": len(self.pontos) + 1, "t_s": round(time.monotonic() - t0, 3), "fase": fase, **m}
                self.pontos.append(ponto)
            if fase == "medir":
                for nome in medidos:
                    medidos[nome].append(m[nome])
        if not medidos[MEDIDAS[0]["nome"]]:
            return                                             # parado antes de medir: o degrau não conta
        bruto = {"throttle_pct": percent, "n": len(medidos[MEDIDAS[0]["nome"]])}
        for nome, valores in medidos.items():
            bruto[nome] = statistics.mean(valores)
            bruto[nome + "_desvio"] = statistics.pstdev(valores)
        for ler in POR_DEGRAU:
            bruto.update(ler(n))
        with self._lock:
            self.brutos.append(bruto)
            self.estado["resumo"] = self._resumo()

    def _resumo(self):
        """Os degraus corrigidos pelo 0 % inicial (só as MEDIDAS com "corrigir"), mais as DERIVADAS."""
        if not self.brutos:
            return []
        inicial = self.brutos[0] if self.brutos[0]["throttle_pct"] == 0 else None
        linhas = []
        for b in self.brutos:
            r = dict(b)
            for m in MEDIDAS:
                if m["corrigir"]:
                    r[m["nome"] + "_bruto"] = b[m["nome"]]
                    r[m["nome"]] = b[m["nome"]] - (inicial[m["nome"]] if inicial else 0.0)
            _derivar(r)
            linhas.append({k: (round(v, 4) if isinstance(v, float) else v) for k, v in r.items()})
        return linhas

    def _fechar(self):
        """O fim (normal, parado ou com erro): as derivas, os ficheiros e o estado final."""
        resumo = self._resumo()
        if len(resumo) >= 2 and resumo[0]["throttle_pct"] == 0 and resumo[-1]["throttle_pct"] == 0 \
                and len(resumo) == len(self.degraus):
            fim = resumo[-1]
            self._verificar("thrust zero drift", abs(fim["forca"]) < 10, f"{fim['forca']:+.1f} gf")
            self._verificar("current zero drift", abs(fim["corrente"]) < 0.05, f"{fim['corrente']:+.3f} A")
        ficheiros = []
        try:
            if self.pontos:
                ficheiros = self._gravar(resumo)
        except Exception as e:
            self._set(mensagem=f"{self.estado['mensagem']}  (could not save the files: {e!r})")
        with self._lock:
            self.estado.update(a_correr=False, resumo=resumo, ficheiros=ficheiros,
                               fase=self.estado["fase"] if self.estado["fase"] in ("parado", "erro") else "terminado")

    def _gravar(self, resumo):
        os.makedirs(PASTA, exist_ok=True)
        nomes = []
        for sufixo, linhas in (("resumo", resumo), ("leituras", self.pontos)):
            if not linhas:
                continue
            colunas = list(dict.fromkeys(k for l in linhas for k in l))     # todas as colunas, pela ordem
            nome = f"{self.id}_{sufixo}.csv"
            with open(os.path.join(PASTA, nome), "w", newline="") as f:
                w = csv.DictWriter(f, fieldnames=colunas)
                w.writeheader()
                w.writerows(linhas)
            nomes.append(nome)
        nomes.append(self._grafico(resumo))
        return nomes

    def _grafico(self, resumo):
        """O PNG: um painel no tempo por cada série com "tempo" (com o throttle por trás), e um por cada CURVA."""
        import matplotlib
        matplotlib.use("Agg")                                  # só ficheiros, nunca janelas
        import matplotlib.pyplot as plt

        series = [s for s in MEDIDAS + DERIVADAS if s["tempo"]]
        curvas = [s for s in MEDIDAS + DERIVADAS if s["nome"] in CURVAS]
        fig, eixos = plt.subplots(len(series) + len(curvas), 1, figsize=(10, 3.2 * (len(series) + len(curvas))))
        fig.suptitle(f"Ensaio {self.id}", fontweight="bold")
        t = [p["t_s"] for p in self.pontos]
        for ax, s in zip(eixos, series):
            for fase, alpha in (("estabilizar", 0.35), ("medir", 1.0)):
                pts = [p for p in self.pontos if p["fase"] == fase and p[s["nome"]] is not None]
                ax.plot([p["t_s"] for p in pts], [p[s["nome"]] for p in pts], ".", markersize=3, alpha=alpha,
                        label=f"{s['rotulo']} ({'settling' if fase == 'estabilizar' else 'measured'})")
            ax.set_ylabel(f"{s['rotulo']} ({s['unidade']})")
            ax.set_xlabel("time (s)")
            ax.grid(True, alpha=0.3)
            thr = ax.twinx()
            thr.step(t, [p["throttle_pct"] for p in self.pontos], where="post", color="#e6550d", alpha=0.4)
            thr.set_ylabel("throttle (%)", color="#e6550d")
            thr.set_ylim(0, 105)
            ax.legend(loc="upper left", fontsize=8)
        rodar = [r for r in resumo if r["throttle_pct"] > 0]
        for ax, s in zip(eixos[len(series):], curvas):
            pts = [r for r in rodar if r.get(s["nome"]) is not None]
            ax.plot([r["throttle_pct"] for r in pts], [r[s["nome"]] for r in pts], "o-")
            for r in pts:
                ax.annotate(f"{r[s['nome']]:.1f}", (r["throttle_pct"], r[s["nome"]]),
                            textcoords="offset points", xytext=(0, 7), ha="center", fontsize=8)
            ax.set_xlabel("throttle (%)")
            ax.set_ylabel(f"{s['rotulo']} ({s['unidade']})")
            ax.set_xlim(-2, 102)
            ax.grid(True, alpha=0.3)
        fig.tight_layout(rect=(0, 0, 1, 0.98))                # deixa espaço para o título
        nome = f"{self.id}.png"
        fig.savefig(os.path.join(PASTA, nome), dpi=110)
        plt.close(fig)
        return nome
