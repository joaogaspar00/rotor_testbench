# Comandos

Todos os comandos que o Nano aceita. As regras gerais (uma linha, uma resposta, os erros comuns) estão na página
[Comunicação série](comunicacao.md). Em cada comando, a coluna **Python** é o método da classe `Nano`
(`servidor/communication.py`) que o envia.

| comando | o que faz | Python |
|---|---|---|
| [`BENCH`](#bench) | o estado do banco | `bench_state()` |
| [`UNLOCK`](#unlock) | começa o desbloqueio | `bench_unlock()`, `wait_unlocked()` |
| [`STOP`](#stop) | motor a 0 e banco bloqueado | `stop()` |
| [`MOTOR`](#motor) | lê ou define o throttle | `motor()`, `set_motor(p)` |
| [`MODE`](#mode) | quem controla o throttle (POT ou SERVER) | `mode()`, `set_mode(m)` |
| [`ESC`](#esc) | o estado do ESC | `esc_state()` |
| [`BAT`](#bat) | o estado e a tensão da bateria | `battery_status()` |
| [`POT`](#pot) | o potenciómetro | `pot_reading()` |
| [`THRUST`](#thrust) | a força da célula de carga | `thrust_readings()` |
| [`TARE`](#tare) | o zero da célula de carga | `tare_thrust_sensor()` |
| [`THRUST_OFFSET`](#thrust_offset) | o zero atual da célula | `thrust_offset()` |
| [`POWER`](#power) | a corrente, a tensão e a potência | `power_readings()` |
| [`POWER_ZERO`](#power_zero) | o zero do sensor de corrente | `power_zero()` |
| [`AIR`](#air) | a temperatura, a pressão e a densidade do ar | `air_readings()` |
| [`TONE`](#tone) | toca o buzzer | `tone(f, ms)` |
| [`PING`](#ping) | sinal de vida do servidor | (automático) |
| [`HELP`](#help) | a lista dos comandos | — |

## O banco e o motor

### BENCH

O estado do banco e, quando está bloqueado, o motivo.

```
→ BENCH
← OK BENCH LOCKED STARTUP
← OK BENCH LOCKED CHECK NO_BATTERY POT_NOT_ZERO
← OK BENCH UNLOCKING
← OK BENCH UNLOCKED
```

Os motivos e os problemas possíveis estão na página [Firmware](firmware.md#os-motivos-de-bloqueio). O mesmo
texto chega no evento `EVT BENCH`, sempre que muda.

### UNLOCK

**Começa** o desbloqueio. Verifica se está tudo pronto e, se estiver, passa a `UNLOCKING` e apita: a partir daí,
é preciso **segurar o botão da bancada 2 s** (em menos de 30 s). O comando sozinho nunca desbloqueia.

```
→ UNLOCK
← OK UNLOCK UNLOCKING                       pronto: agora o botão
← ERROR UNLOCK not ready: NO_BATTERY        o que falta (pode haver vários)
```

Se o banco já estiver desbloqueado, responde `OK UNLOCK UNLOCKED`. No Python, o `bench_unlock()` espera primeiro
que o ESC esteja armado, e o `wait_unlocked()` fica à espera do `EVT BENCH` que diz se o botão foi segurado.

### STOP

Põe o motor a 0 %, cala o buzzer e bloqueia o banco (motivo `STOP`). É **sempre aceite**, em qualquer estado.

```
→ STOP
← OK STOP
```

### MOTOR

Sem valor, lê o throttle atual (nos dois modos). Com um valor, define-o, em percentagem do sinal do ESC
(0 % = 1000 µs, 100 % = 2000 µs).

```
→ MOTOR
← OK MOTOR 0
→ MOTOR 35
← OK MOTOR 35
```

O `MOTOR <valor>` só é aceite:

- em modo `SERVER` (em modo `POT`: `ERROR MOTOR mode POT`);
- com um valor inteiro entre 0 e `MOTOR_MAX_PERCENT` (senão: `ERROR MOTOR invalid value: 101`);
- acima de 0, só com o banco `UNLOCKED` (senão: `ERROR MOTOR bench LOCKED STOP`). O `MOTOR 0` é sempre aceite.

### MODE

Quem controla o throttle: `SERVER` (o comando `MOTOR`, o modo do arranque) ou `POT` (o potenciómetro).

```
→ MODE
← OK MODE SERVER
→ MODE POT
← OK MODE POT
```

Só muda com o banco `LOCKED` (`ERROR MODE bench UNLOCKED`), e ao mudar põe o motor a 0: o throttle nunca dá
saltos. Os valores são em maiúsculas (`MODE pot` é recusado).

### ESC

O estado do ESC, deduzido da bateria (o Nano não fala com o ESC: só lhe envia o sinal).

```
→ ESC
← OK ESC ARMED
```

| estado | significado |
|---|---|
| `NONE` | a bateria não está ligada ao ESC |
| `ARMING` | a bateria foi ligada há menos de 3 s: o ESC está a armar (os apitos) |
| `ARMED` | o ESC está pronto |

O mesmo estado chega no evento `EVT ESC`, sempre que muda.

## A bateria

### BAT

O estado e a tensão da bateria, medida **agora** (média de 16 leituras).

```
→ BAT
← OK BAT GOOD 11.74V
```

| estado | tensão (3S) |
|---|---|
| `NONE` | abaixo de 6 V: o cabo de balanceamento não está ligado |
| `LOW` | abaixo de 10,2 V (3,4 V/célula): o motor não pode rodar |
| `WEAK` | abaixo de 10,8 V (3,6 V/célula): acabar o ensaio e carregar |
| `GOOD` | 10,8 V ou mais |

## O potenciómetro

### POT

O valor do potenciómetro (0 a 1023), já filtrado.

```
→ POT
← OK POT 512
```

Também chega no evento `EVT POT`, quando mexe.

## A força

### THRUST

A força medida pela célula de carga, em gramas-força e em newtons. O comando **espera pela leitura seguinte** da
HX711 (até ~100 ms, a 10 leituras por segundo), por isso cada `THRUST` devolve sempre uma leitura nova.

```
→ THRUST
← OK THRUST 118gf 1.16N
← ERROR THRUST no sensor            não há célula (a tara do arranque falhou)
← ERROR THRUST timeout              a célula deixou de responder agora
```

Depois de um `timeout`, os pedidos seguintes respondem `no sensor`, até a célula voltar a ser encontrada (por um
`TARE` ou por um reset).

### TARE

Refaz o zero da célula: a força deste momento passa a ser 0. Faz a média de 10 leituras (~1 s). Só com o banco
`LOCKED`, porque com o motor a rodar o zero ficaria errado.

```
→ TARE
← OK TARE -247724                   o zero novo, em contagens da HX711
← ERROR TARE bench UNLOCKED
← ERROR TARE no sensor
```

!!! warning "nada a tocar"
    Durante a tara, ninguém pode tocar na bancada nem na hélice.

### THRUST_OFFSET

O zero atual da célula (o da última tara), em contagens. Só lê: não mexe no zero.

```
→ THRUST_OFFSET
← OK THRUST_OFFSET -247724
```

## A corrente e a potência

### POWER

A corrente (média de 20 ms), a tensão da bateria e a potência elétrica (tensão × corrente). Demora ~22 ms.

```
→ POWER
← OK POWER 1.10A 11.73V 12.95W
```

### POWER_ZERO

Refaz o zero do sensor de corrente: a leitura deste momento passa a ser 0 A. Faz a média de 100 ms. Só com o
banco `LOCKED` e o motor parado.

```
→ POWER_ZERO
← OK POWER_ZERO 514.22              o zero novo, em contagens do conversor (~512)
← ERROR POWER_ZERO bench UNLOCKED
```

O zero do sensor de corrente muda com a temperatura e com o que está ligado (ver a página
[Periféricos](perifericos.md#sensor-de-corrente)). Deve ser refeito antes de cada ensaio, com a bateria já ligada.

## O ar

### AIR

A temperatura, a pressão e a densidade do ar (BMP280).

```
→ AIR
← OK AIR 19.10C 1005.70hPa 1.1989kg/m3
← ERROR AIR no sensor
```

## Outros

### TONE

Toca o buzzer: a frequência em Hz (31 a 10 000) e, opcionalmente, a duração em ms (até 5000). Sem duração, ou
com 0, toca até um `TONE 0` ou um `STOP`.

```
→ TONE 2000 200
← OK TONE 2000 200
→ TONE 1000
← OK TONE 1000 0
→ TONE 0
← OK TONE 0 0
```

### PING

O sinal de vida do servidor. O servidor envia-o sozinho quando não envia mais nada há 250 ms.

```
→ PING
← OK PING
```

### HELP

A lista de todos os comandos, construída a partir da tabela do firmware (nunca fica desatualizada).

```
→ HELP
← OK POT AIR POWER POWER_ZERO TONE BENCH UNLOCK MOTOR THRUST TARE THRUST_OFFSET MODE BAT ESC STOP PING HELP
```
