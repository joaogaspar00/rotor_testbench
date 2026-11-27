# Servidor

O servidor corre no Raspberry Pi (pasta `servidor/`). Liga-se ao Nano pela porta série, e mostra a bancada num
browser, em qualquer computador da rede local. É feito em Python, com o [FastAPI](https://fastapi.tiangolo.com/).

| ficheiro | o que faz |
|---|---|
| `communication.py` | a classe `Nano`: a **única** parte que fala com a porta série |
| `api.py` | o servidor web: as páginas e as rotas que a dashboard chama |
| `ensaio.py` | o ensaio por degraus, a correr numa thread |
| `templates/` | as páginas (HTML com Jinja2): a base comum, a Dashboard, a Ensaio e a Serial |
| `static/` | o CSS e o JavaScript das páginas |

```
browser  ──HTTP──►  api.py  ──►  communication.py (Nano)  ──USB série──►  Arduino Nano
                       │
                       └──►  ensaio.py (thread)  ──►  Nano
```

## A classe `Nano` (`communication.py`)

Representa o Nano do lado do Python. Esconde a porta série: quem a usa chama métodos como `battery_status()` ou
`set_motor(20)`, e recebe valores Python, sem nunca ver o texto do protocolo.

### Um exemplo

```python
from communication import Nano

nano = Nano()                       # abre a porta (o Nano faz reset) e espera pelo READY
try:
    print(nano.battery_status())    # {'state': 'GOOD', 'voltage': 11.74}
    nano.bench_unlock()             # começa o desbloqueio...
    if nano.wait_unlocked():        # ...e espera que alguém segure o botão 2 s
        nano.set_motor(20)
        print(nano.thrust_readings())   # {'gf': 61.0, 'newtons': 0.6}
finally:
    nano.close()                    # STOP e fecha a porta, aconteça o que acontecer
```

O `close()` no `finally` é importante: mesmo com um erro, ou com `Ctrl+C`, o motor para e o banco bloqueia.

### Ao abrir

O construtor (`Nano(porta)`):

1. abre a porta em modo **exclusivo**: se outro programa já a estiver a usar, falha logo com "porta ocupada",
   em vez de os dois se baralharem;
2. espera pelo `READY` (até 5 s). Abrir a porta faz reset ao Nano, que demora ~2 s a arrancar;
3. arranca duas threads: a **de leitura** e a **do heartbeat**.

### A thread de leitura

Corre o tempo todo, e é a **única** que lê a porta. Separa o que chega:

- as linhas `EVT ...` vão para o `_handle_event()`, que atualiza o estado (`nano.esc`, `nano.bench`) e acorda quem
  estiver à espera delas;
- as respostas (`OK ...`, `ERROR ...`) vão para uma **fila**, onde o `send()` as vai buscar.

Porquê uma thread só para ler? Os eventos podem chegar a qualquer momento, até a meio de um comando. Com um só
leitor, nenhuma linha se perde, e cada uma vai para o sítio certo.

### Enviar um comando

```python
resposta = nano.send("BAT")        # "OK BAT GOOD 11.74V"  (o texto, tal como chega)
```

O `send()` escreve a linha, e espera pela resposta na fila (até 1 s; o `TARE` espera 3 s). Tem um **cadeado**:
só um comando de cada vez, porque o servidor, o heartbeat e o ensaio podem querer enviar ao mesmo tempo, e as
respostas tinham de chegar pela ordem certa. Antes de enviar, deita fora as respostas atrasadas de um comando
anterior que tenha dado tempo limite.

Os métodos (`battery_status()`, `set_motor()`...) usam o `_command()`, que acrescenta a verificação:

- a resposta é `OK ...` → devolve-a, e o método converte-a em valores Python;
- a resposta é `ERROR ...` → levanta **`NanoError`** (o Nano recusou, por exemplo `MOTOR` com o banco bloqueado);
- não chega resposta → levanta **`TimeoutError`** (o Nano não respondeu).

Os sensores que podem não existir (`thrust_readings()`, `air_readings()`, `thrust_offset()`) devolvem **`None`**
quando o Nano diz `no sensor`, em vez de levantarem um erro: o banco pode funcionar sem eles.

### O heartbeat

A segunda thread envia `PING` sempre que nada foi enviado há 250 ms. O Nano bloqueia o banco se não ouvir nada
durante 1 s, por isso o servidor tem de dar sinal de vida, mesmo quando está parado à espera (por exemplo, do
botão). Enquanto se enviam outros comandos, não sai nenhum `PING`: qualquer linha conta.

### O registo da porta série

Tudo o que é enviado (`TX`) e recebido (`RX`) fica num registo com as últimas 500 linhas, que a página Serial
mostra. O tráfego "de fundo" (o `PING`, os pedidos periódicos da dashboard) é marcado com `with nano.quiet():`, e
fica escondido por omissão.

### Os métodos

| método | comando | devolve |
|---|---|---|
| `bench_state()` | `BENCH` | `{"state", "reason", "problems"}` |
| `bench_unlock()` | `UNLOCK` | `"UNLOCKING"` (espera antes que o ESC esteja armado) |
| `wait_unlocked(timeout=30)` | — | `True` quando o botão foi segurado (espera pelo `EVT BENCH`) |
| `stop()` | `STOP` | `True` |
| `motor()`, `set_motor(p)` | `MOTOR` | o throttle, em % |
| `mode()`, `set_mode(m)` | `MODE` | `"POT"` ou `"SERVER"` |
| `esc_state()` | `ESC` | `"NONE"`, `"ARMING"` ou `"ARMED"` |
| `battery_status()` | `BAT` | `{"state", "voltage"}` |
| `pot_reading()` | `POT` | 0..1023 |
| `thrust_readings()` | `THRUST` | `{"gf", "newtons"}`, ou `None` |
| `tare_thrust_sensor()` | `TARE` | o zero novo, em contagens |
| `thrust_offset()` | `THRUST_OFFSET` | o zero atual, ou `None` |
| `power_readings()` | `POWER` | `{"current", "voltage", "power"}` |
| `power_zero()` | `POWER_ZERO` | o zero novo, em contagens |
| `air_readings()` | `AIR` | `{"temperature", "pressure", "density"}`, ou `None` |
| `tone(f, ms)` | `TONE` | — |

## O servidor web (`api.py`)

### Arrancar sem o Nano

O servidor arranca mesmo que o Nano não esteja ligado: a página abre, e mostra "not connected". Para ligar
depois, escolhe-se a porta no menu da Dashboard e carrega-se em **CONNECT**. Se o cabo USB cair a meio, o
servidor larga a ligação e continua a funcionar, à espera de um novo CONNECT.

### Dos erros do Nano aos erros HTTP

Todas as rotas chamam o Nano através de uma função, `call()`, que traduz os erros para o browser:

| situação | resposta HTTP |
|---|---|
| sem Nano ligado | **503** (Service Unavailable) |
| o Nano recusou (`NanoError`) | **400**, com a mensagem do Nano |
| o Nano não respondeu (`TimeoutError`) | **504** |
| a porta morreu (o USB caiu) | **503**, e larga a ligação |

### As rotas

**As páginas:**

| rota | página |
|---|---|
| `GET /` | Dashboard: o estado, os controlos e o gráfico da força |
| `GET /ensaio` | Ensaio: o ensaio por degraus, com o gráfico em tempo real |
| `GET /serial` | Serial: o registo da porta série |

**Ler:**

| rota | devolve |
|---|---|
| `GET /status` | o estado completo: o banco, o ESC, o modo, o motor, a bateria, o pot, o ar e o zero da célula |
| `GET /hardware` | só o banco, o ESC e a bateria (para os LEDs e o USB por cima do menu) |
| `GET /serial-log?after=N&all=true` | as linhas do registo depois da N |
| `GET /ports` | as portas USB disponíveis, e a que está ligada |

**Agir:**

| rota | corpo | faz |
|---|---|---|
| `POST /connect` | `{"port": "..."}` | liga ao Nano nessa porta |
| `POST /unlock` | — | `UNLOCK` |
| `POST /stop` | — | `STOP` |
| `POST /mode` | `{"mode": "POT"}` | `MODE` |
| `POST /motor` | `{"percent": 20}` | `MOTOR` |
| `POST /tare` | — | `TARE` |

**O gráfico da força (Dashboard):**

| rota | faz |
|---|---|
| `POST /thrust/start`, `POST /thrust/stop` | liga e desliga a gravação |
| `GET /thrust?after=N` | os pontos gravados depois do N |
| `GET /thrust/now` | a força deste momento |

**O ensaio:** ver em baixo.

### Os pedidos periódicos e o `after=N`

As páginas perguntam ao servidor de 300 a 500 ms em 500 ms (com o `fetch` do JavaScript). Para não receberem
sempre tudo outra vez, as listas que crescem (o registo, os pontos do gráfico, os pontos do ensaio) têm um número
em cada elemento, e a página pede só **os que vêm depois** do último que já tem:

```
GET /thrust?after=0     →  pontos 1, 2, 3
GET /thrust?after=3     →  pontos 4, 5
GET /thrust?after=5     →  (nada de novo)
```

### A vigia do cliente

É o heartbeat outra vez, um andar acima. O servidor envia `PING` ao Nano, por isso o Nano nunca saberia se o
**browser** desapareceu (a página fechada, o PC sem rede). Por isso, o servidor vigia as páginas: se, com o banco
desbloqueado, **nenhuma página perguntar nada durante 2 s**, envia `STOP`. Todas as páginas contam como sinal de
vida.

### A gravação da força

Para o gráfico da Dashboard, uma thread pede `THRUST` e `MOTOR` em contínuo, enquanto a gravação estiver ligada,
e junta cada ponto a uma lista. O ritmo é o da célula de carga (~10 pontos por segundo). Se a célula falhar, ou
o USB cair, a gravação para sozinha.

## O ensaio (`ensaio.py`)

O ensaio por degraus corre numa **thread do servidor**: continua mesmo que a página feche (e, nesse caso, a
vigia do cliente faz `STOP`). A página Ensaio só o arranca, o para, e o mostra.

### O que faz, passo a passo

1. **verifica** a bancada: o modo `SERVER`, a bateria, o ESC armado e a célula de carga;
2. **os zeros**, com tudo quieto: espera 2 s, faz `TARE` e `POWER_ZERO`, e confirma que a corrente parada está
   perto de 0;
3. **o desbloqueio:** `UNLOCK`, e a página pede para segurar o botão 2 s;
4. **os degraus:** para cada throttle, `MOTOR`, espera o tempo de estabilizar, e mede durante o tempo de medir
   (a força, a corrente e a tensão, em contínuo);
5. no fim, ou ao carregar em Stop, ou com qualquer erro: **motor a 0 e `STOP`**;
6. **o resumo** e os **ficheiros**.

### As correções

O primeiro degrau deve ser **0 %**. A força e a corrente desse degrau (já com o banco desbloqueado) são
descontadas a todos os outros. Para a corrente, isto é importante: ao desbloquear, os LEDs trocam, e a referência
do sensor de corrente mexe ~0,1 A, o que o `POWER_ZERO` (feito com o banco bloqueado) não apanha. A potência e a
eficiência são calculadas a partir dos valores corrigidos.

O último degrau também deve ser 0 %: a diferença para o primeiro é a **deriva** durante o ensaio, verificada no
fim.

### Os ficheiros

Ficam na pasta `ensaios/`, com a data e a hora no nome, e descarregam-se na página:

| ficheiro | conteúdo |
|---|---|
| `<data>_resumo.csv` | uma linha por degrau: o throttle, as médias e os desvios, os valores corrigidos, a potência, a eficiência e o ar |
| `<data>_leituras.csv` | todas as leituras, também as da estabilização (para ver os transitórios) |
| `<data>.png` | os gráficos: cada medida no tempo, e as curvas em função do throttle |

### Acrescentar uma medida

O ensaio gira à volta de **listas**, no topo do `ensaio.py`:

| lista | o que é |
|---|---|
| `LEITORES` | as funções que leem o Nano em cada leitura |
| `MEDIDAS` | o que essas leituras dão: o nome, a unidade, se se corrige pelo 0 %, se tem gráfico no tempo |
| `DERIVADAS` | o que se calcula a partir das medidas (a potência, a eficiência) |
| `POR_DEGRAU` | o que se lê só uma vez por degrau (o ar) |
| `CURVAS` | o que se desenha em função do throttle |

Para juntar, por exemplo, as RPM: um leitor e uma linha em `MEDIDAS`.

```python
def ler_rpm(nano):
    return {"rpm": nano.rpm()}

LEITORES = [ler_forca, ler_potencia, ler_rpm]
MEDIDAS = [
    ...,
    {"nome": "rpm", "unidade": "rpm", "rotulo": "Speed", "corrigir": False, "tempo": True},
]
```

Os CSV, o resumo, o PNG e o gráfico em tempo real da página passam a ter as RPM, sem mais código: a página
pergunta ao servidor que medidas existem (`GET /ensaio/config`) e constrói os gráficos a partir da resposta.

### As rotas do ensaio

| rota | faz |
|---|---|
| `GET /ensaio/config` | as medidas e os valores por omissão (os degraus e os tempos) |
| `POST /ensaio/start` | arranca: `{"degraus": [0, 10, 20, 0], "estabilizar_s": 2, "medir_s": 3}` |
| `POST /ensaio/stop` | pede para parar |
| `GET /ensaio/dados?after=N` | os pontos novos e o estado (a fase, o degrau, o resumo, os ficheiros) |
| `GET /ensaio/ficheiro/<nome>` | descarrega um CSV ou o PNG |

## As páginas

Todas estendem um modelo comum (`templates/base.html`), com o título, o **semáforo dos LEDs e a ligação USB**
por cima do menu, e o menu. Cada página tem o seu JavaScript em `static/`:

| página | JavaScript | o que faz |
|---|---|---|
| todas | `hardware.js` | os LEDs e o USB, a partir do `/hardware` (500 ms) |
| Dashboard | `dashboard.js`, `plots.js` | o estado (`/status`), os botões, e o gráfico da força (Chart.js) |
| Ensaio | `ensaio.js` | os parâmetros, o gráfico em tempo real, o resumo e os ficheiros |
| Serial | `serial.js` | o registo da porta série (`/serial-log`) |

Quando se altera o CSS ou o JavaScript, o número `?v=` no fim do endereço (no `base.html`) deve subir, para o
browser ir buscar a versão nova em vez da que guardou em cache.
