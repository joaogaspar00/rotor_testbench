# Firmware

O firmware é o programa que corre no Arduino Nano (pasta `benchcode/`). É a única parte do sistema que mexe
diretamente no hardware: gera o sinal do ESC, lê os sensores, o botão e o potenciómetro, acende os LEDs e toca
o buzzer. É também quem **garante a segurança**: o motor só roda se o Nano o permitir, aconteça o que acontecer
ao servidor, à rede ou ao computador.

!!! warning "a regra de ouro"
    Nenhuma decisão de segurança depende do servidor. Se o Raspberry Pi desaparecer, o Nano para o motor sozinho.

## Os ficheiros

| ficheiro | responsabilidade |
|---|---|
| `benchcode.ino` | o arranque (`setup()`), o ciclo principal (`loop()`) e o watchdog |
| `pins.h` | **todas** as constantes: os pinos, os tempos, os limites e as calibrações |
| `bench.cpp` | o bloqueio do banco: a máquina de estados, o botão, as verificações e os LEDs de estado |
| `motor.cpp` | o sinal do ESC e os dois modos de controlo (POT e SERVER) |
| `pot.cpp` | o potenciómetro, com filtro contra o ruído elétrico |
| `battery.cpp` | a bateria: se está ligada, se o ESC já armou, e a tensão |
| `sensors.cpp` | a célula de carga (HX711), o sensor de corrente (ACS712) e o sensor do ar (BMP280) |
| `inputReader.cpp` | lê os bytes da porta série e parte cada linha em nome + valores |
| `commands.cpp` | a tabela dos comandos, as respostas e os eventos |
| `safety.cpp` | o "relógio" do servidor: quando chegou a última linha |

Cada módulo guarda o seu estado em variáveis `static` (só esse ficheiro lhes mexe) e expõe funções no `.h`.
Assim, por exemplo, só o `motor.cpp` pode mudar o sinal do ESC, e qualquer outro módulo tem de lhe pedir.

## O arranque

O `setup()` corre uma vez, sempre que o Nano arranca. **Abrir a porta série faz reset ao Nano**, por isso isto
acontece sempre que o servidor se liga. A ordem é importante:

1. **o motor a 0 %, antes de tudo.** O `initialMotorSetup()` liga o sinal do ESC já com o pulso mínimo
   (1000 µs). É a primeira linha do `setup()`, antes de qualquer espera, para o ESC nunca receber um sinal
   indefinido;
2. a porta série a 115 200 bit/s, e 1 s de espera para o USB se ligar;
3. os pinos dos LEDs, do buzzer, do botão e da deteção da bateria;
4. os sensores: o BMP280, a **tara** da célula de carga (~1 s) e o **zero** do sensor de corrente (~100 ms).
   Durante este segundo, a bancada não deve ser tocada;
5. **`READY`**: a linha que diz ao servidor que o Nano já aceita comandos. É sempre o último passo;
6. o **watchdog** (ver em baixo).

O banco arranca **sempre bloqueado** (`LOCKED STARTUP`) e em modo `SERVER`.

## O ciclo principal

```cpp
void loop() {
    wdt_reset();      // "estou vivo" para o watchdog
    updateBench();    // bateria, potenciómetro, botão, bloqueio e LEDs
    updateMotor();    // o sinal do ESC
    processInput();   // um comando da porta série, se chegou uma linha completa
    sendEvents();     // os eventos (EVT ...), se alguma coisa mudou
}
```

O `loop()` **nunca espera**: cada função faz um bocadinho e devolve logo. Nada de `delay()`. Quem precisa de
esperar guarda o instante de partida (`millis()`) e, nas voltas seguintes, compara com o relógio:

```cpp
static unsigned long lastCheck = 0;
if (millis() - lastCheck < BAT_CHECK_MS) return;   // ainda não passaram 100 ms: volta depois
lastCheck = millis();
// ... mede a tensão ...
```

Assim, o ciclo dá milhares de voltas por segundo, e o botão, a bateria e o servidor são vigiados todo o tempo.
As únicas esperas são curtas e limitadas: a média do sensor de corrente (20 ms), a leitura da célula de carga
(até ~100 ms, à espera da leitura seguinte da HX711) e a tara (~1 s, só com o banco bloqueado).

## O watchdog

O watchdog é um temporizador do próprio chip. O `loop()` "dá-lhe um toque" (`wdt_reset()`) em cada volta; se
passarem **~250 ms** sem toque, o programa encravou em algum lado, e o chip corre sozinho uma função de emergência:

```cpp
ISR(WDT_vect) {
    motorStop();                    // ESC a 0 %
    noTone(PIN_BUZZER);
    digitalWrite(PIN_GREEN, LOW);
    digitalWrite(PIN_RED, HIGH);    // vermelho fixo
}
```

Está em modo **interrupção**, e não em modo reset: o bootloader antigo deste Nano entra num ciclo de resets
infinito depois de um reset do watchdog. O programa continua encravado, mas o motor fica **parado**. Para
recuperar, basta reabrir a porta série (que faz reset ao Nano).

## O bloqueio do banco

O Nano é o único dono do estado do banco, uma máquina de três estados:

```
           UNLOCK (comando) + verificações OK                botão segurado 2 s
  LOCKED  ───────────────────────────────────►  UNLOCKING  ─────────────────────►  UNLOCKED
     ▲                                              │                                  │
     │   falha uma verificação · 30 s sem botão     │                                  │
     ├──────────────────────────────────────────────┘                                  │
     │   um toque no botão · STOP · sem servidor 1 s · bateria desligada · bateria baixa│
     └──────────────────────────────────────────────────────────────────────────────────┘
```

- **qualquer um pode bloquear** (o botão, o comando `STOP`, as verificações automáticas);
- **só o botão físico pode acabar o desbloqueio.** O comando `UNLOCK` apenas *começa* o procedimento; é
  preciso alguém junto da bancada a segurar o botão 2 s. Ninguém consegue pôr o motor a rodar só pela rede;
- **o motor só pode passar de 0 % com o banco `UNLOCKED`.** Em qualquer outro estado, o `updateMotor()` força
  0 % em cada volta do ciclo.

### As verificações para desbloquear

O `UNLOCK` só é aceite, e o `UNLOCKING` só continua, se nenhuma destas falhar:

| problema | quando |
|---|---|
| `NO_BATTERY` | a bateria não está ligada ao ESC (o BEC não dá 5 V no D6) |
| `ESC_ARMING` | a bateria foi ligada há menos de 3 s (o ESC ainda está a armar) |
| `LOW_VOLTAGE` | a tensão está abaixo de 10,2 V (3,4 V por célula), ou o cabo de balanceamento saiu |
| `POT_NOT_ZERO` | o potenciómetro não está no zero |
| `BATTERY_CUT` | já se viu uma bateria realmente baixa desde o arranque: é preciso carregá-la e fazer reset |
| `SERVER_LOST` | não chega nenhuma linha do servidor há mais de 1 s |

### Os motivos de bloqueio

Com o banco `LOCKED`, o Nano diz sempre **porquê** (no comando `BENCH` e no evento `EVT BENCH`):

| motivo | o que aconteceu |
|---|---|
| `STARTUP` | o Nano acabou de arrancar |
| `STOP` | chegou o comando `STOP` |
| `BUTTON` | um toque no botão, com o banco desbloqueado |
| `TIMEOUT` | o `UNLOCK` foi pedido, mas ninguém segurou o botão em 30 s |
| `CHECK <problemas>` | falhou uma verificação durante o `UNLOCKING` (p. ex. `CHECK POT_NOT_ZERO`) |
| `SERVER_LOST` | o servidor deixou de dar sinal (o heartbeat) |
| `NO_BATTERY` | a bateria foi desligada com o banco desbloqueado |
| `LOW_VOLTAGE` | a tensão ficou abaixo de 10,2 V durante 2 s seguidos |

## As camadas de segurança

| camada | o que apanha | reação |
|---|---|---|
| o botão físico | qualquer situação que a pessoa junto da bancada veja | um toque bloqueia |
| o heartbeat | o servidor encravado, a rede caída, o cabo USB solto | 1 s sem nenhuma linha: bloqueia (`SERVER_LOST`) |
| a vigia do cliente (no servidor) | a página do browser fechada, o PC sem rede | 2 s sem a página perguntar nada: `STOP` |
| o watchdog | o próprio firmware encravado | 250 ms sem volta do ciclo: motor a 0 |
| a bateria | o cabo desligado, a tensão a cair | bloqueia (`NO_BATTERY`, `LOW_VOLTAGE`) |
| o limite do motor | um pedido exagerado | o `MOTOR` acima de `MOTOR_MAX_PERCENT` é recusado |

## Os LEDs e o buzzer

| LED | apagado | aceso | a piscar |
|---|---|---|---|
| vermelho (D2) | — | `LOCKED` | `UNLOCKING` (mais depressa enquanto se segura o botão) |
| verde (D3) | — | `UNLOCKED` | — |
| amarelo (D4) | sem bateria | bateria pronta | bateria fraca ou baixa |
| os três | | | **à roda**, 100 ms cada: o ESC está a armar |

| apito | significado |
|---|---|
| curto, 2000 Hz | o `UNLOCK` foi aceite: segure o botão |
| longo, 2000 Hz | desbloqueado |
| curto, 1000 Hz | bloqueado pelo botão, ou a bateria foi desligada |
| longo, 1000 Hz | bloqueado por tensão baixa |
| longo e agudo, 3000 Hz | bloqueado porque o servidor deixou de dar sinal |

## Como acrescentar um comando

1. escrever a função no `commands.cpp`, que responde com **uma** linha (`OK ...` ou `ERROR ...`):

    ```cpp
    // HELLO -> "OK HELLO"
    static void cmdHello(const Command&) {
        Serial.println(F("OK HELLO"));
    }
    ```

2. acrescentar **uma linha** à tabela `COMMANDS[]`, com o nome, o número mínimo e máximo de valores, a função
   e o formato (usado nas mensagens de erro):

    ```cpp
    { "HELLO",  0,  0,   cmdHello,   "HELLO" },
    ```

O `processInput()` trata do resto: procura o nome, verifica o número de valores, e o `HELP` passa a mostrá-lo.
