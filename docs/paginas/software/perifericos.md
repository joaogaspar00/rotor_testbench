# Periféricos

Como o firmware lê e controla cada peça da bancada. Todas as constantes referidas (os pinos, os tempos, os
limites) estão no `benchcode/pins.h`.

!!! note "um só conversor"
    O Nano tem um único conversor analógico, partilhado pelo potenciómetro, pela bateria e pelo sensor de
    corrente. Antes de ler um pino, faz-se uma leitura que se deita fora (`settleAnalog`), porque a primeira
    depois de mudar de pino ainda "se lembra" do anterior.

## Botão

**Ligação:** D8, para o GND, com o *pull-up* interno (solto = `HIGH`, carregado = `LOW`).

**Debounce.** Um botão, ao ser carregado, "salta" durante uns milissegundos entre ligado e desligado. Para não
contar esses saltos como cliques, a leitura só muda quando o pino fica **igual durante 20 ms** (`DEBOUNCE_MS`):

```
leitura bruta:   ‾‾‾‾|_|‾|_______________________|‾|_|‾‾‾‾
leitura estável: ‾‾‾‾‾‾‾‾‾‾‾|____________________________|‾‾‾‾
                            ↑ 20 ms sem mudar
```

Em cada volta do ciclo, compara-se a leitura com a anterior. Se mudou, guarda-se o instante; se não mudou há
20 ms, essa passa a ser a leitura "estável".

**Segurar e tocar.** O botão tem dois usos, conforme o estado do banco:

- em `UNLOCKING`, **segurá-lo 2 s** (`UNLOCK_HOLD_MS`) desbloqueia. Ao largar antes do tempo, a contagem
  recomeça;
- em `UNLOCKED`, **um toque** bloqueia.

**O botão encravado.** Um clique só conta se começar **depois** de o botão ter sido visto solto (a variável
`seenReleased`). Assim, um botão encravado, ou alguém que já o estava a segurar quando chegou o `UNLOCK`, nunca
desbloqueia o banco. E o dedo que acabou de desbloquear (e ainda está no botão) não volta a bloqueá-lo.

## Potenciómetro

**Ligação:** A6. Dá 0 a 1023. Em modo `POT`, é o acelerador; em qualquer modo, tem de estar no zero para se
poder desbloquear o banco.

**O problema:** o buzzer, os LEDs e sobretudo a corrente do ESC a passar pelos fios de GND fazem a leitura
saltar dezenas de unidades, sem ninguém tocar no potenciómetro. A leitura é limpa em três passos:

**1. Rajadas.** A cada 5 ms (`POT_SAMPLE_MS`), faz-se uma rajada de 8 leituras seguidas (`POT_BURST`, ~1 ms) e
tira-se a média. A rajada dura períodos inteiros do apito do buzzer, que assim se anula.

**2. Filtro exponencial.** Cada rajada nova só faz andar o valor **1/4 do caminho** (`POT_FILTER`):

```
filtrado = filtrado + (rajada − filtrado) / 4
```

Um pico curto quase não mexe o valor; uma mudança real chega lá em ~20 ms. Para não usar números com casas
decimais (lentos no Nano), o valor é guardado multiplicado por 16 (`filteredX16`), e dividido por 16 só no fim.

**3. O zero com histerese.** "Estar no zero" não usa um só limite, porque o valor ia saltar à volta dele:

- **entra** no zero abaixo de 15 (`POT_ZERO`);
- **sai** do zero só acima de 30 (`POT_LEFT_ZERO`) **durante 200 ms** seguidos (`POT_LEAVE_MS`).

Entre 15 e 30, fica como estava.

**Os eventos.** O `EVT POT` só é enviado quando o valor mexe 5 ou mais unidades (`POT_EVENT_MIN_CHANGE`), e no
máximo uma vez a cada 100 ms (`POT_EVENT_MS`). Se o rodar depressa e parar, a verificação seguinte ainda envia a
posição final.

## Motor e ESC

**Ligação:** D9, o sinal para o ESC.

**O sinal.** O ESC recebe o mesmo sinal de um servomotor: um pulso **50 vezes por segundo**, cuja largura diz o
throttle. O firmware usa a biblioteca `Servo`, e converte a percentagem em microssegundos:

```
pulso (µs) = 1000 + throttle (%) × 10          0 % = 1000 µs (parado)   100 % = 2000 µs (máximo)
```

**O limite.** O `MOTOR_MAX_PERCENT` é o throttle máximo que o firmware aceita, em qualquer modo. Para ensaios
sem supervisão, pode-se baixar.

**Os dois modos:**

- `SERVER` (o modo do arranque): o throttle muda só com o comando `MOTOR`, e fica nesse valor;
- `POT`: em cada volta do ciclo, o throttle segue o potenciómetro:

```
pot ≤ 30        →  0 %                                   (zona morta: o ruído nunca mexe o motor)
pot 30 … 1023   →  8 % … MOTOR_MAX_PERCENT, em linha reta
```

Começa nos 8 % (`MOTOR_START_PERCENT`), e não no 0, porque abaixo disso o motor só treme sem rodar.

**A regra que nunca falha:** em cada volta, se o banco não estiver `UNLOCKED`, o `updateMotor()` põe o sinal a
0 %, nos dois modos.

## Bateria

A bateria (uma LiPo 3S) é vigiada de duas formas: **se está ligada ao ESC**, e **a tensão**.

### Ligação ao ESC (D6)

O ESC tem um **BEC**, que dá 5 V quando a bateria está ligada. O fio vermelho do BEC chega ao D6 por um
divisor (10 kΩ e 100 kΩ, para nunca ligar 5 V diretamente ao pino):

- D6 em `HIGH` → bateria **ligada**, de imediato;
- D6 em `LOW` durante **50 ms** (`BAT_DISCONNECT_MS`) → bateria **desligada**. Os 50 ms evitam falsos alarmes
  quando o BEC cai por um instante, por exemplo quando o motor acelera.

**O tempo de armar.** Depois de receber energia, o ESC demora ~3 s a armar (os apitos). Durante esses 3 s
(`BAT_ARM_MS`), o estado é `ARMING`: os três LEDs andam à roda, e o banco não pode ser desbloqueado.

### Tensão (A0)

O cabo de balanceamento leva a tensão total da bateria ao A0 por um divisor, que a reduz a menos de 5 V:

```
+bateria ── 10 kΩ ──┬── A0
                    └── 4,7 kΩ ── GND

tensão no A0 = tensão da bateria × 4,7 / (10 + 4,7)            (cerca de 1/3)
```

O firmware faz o caminho inverso: a média de 16 leituras (`BAT_SAMPLES`) passa a volts no pino, e daí à tensão
da bateria:

```
volts no pino   = média × VREF / 1023          (VREF = 4,64 V: a tensão real do 5 V do Nano)
volts bateria   = volts no pino × (10 000 + 4 700) / 4 700
```

A resolução é de ~14 mV. A tensão é medida **a cada 100 ms** (`BAT_CHECK_MS`): medir em todas as voltas do
ciclo seria lento demais (cada medição demora ~2 ms).

### Os limites (bateria 3S)

| limite | tensão | o que acontece |
|---|---|---|
| sem cabo | abaixo de 6 V | o cabo de balanceamento não está ligado (não é uma bateria vazia) |
| baixa | abaixo de 10,2 V (3,4 V/célula) | não desbloqueia; com o banco desbloqueado, **2 s** seguidos abaixo disto bloqueiam (`LOW_VOLTAGE`) |
| fraca | abaixo de 10,8 V (3,6 V/célula) | o LED amarelo pisca: acabar o ensaio e carregar |

**Histerese na bateria fraca.** A bateria passa a "fraca" abaixo de 10,8 V, mas só deixa de o ser **acima de
11,0 V** (`BAT_WEAK_HYST_V` = 0,2 V). Sem isto, perto do limite, o LED piscava a toda a hora.

**Os 2 s da bateria baixa.** Quando o motor acelera, a tensão cai por instantes. O bloqueio só acontece se ficar
abaixo de 10,2 V **2 s seguidos** (`BAT_LOW_CUT_MS`), para não cortar a meio de um ensaio por uma queda curta.

**O corte memorizado.** Se se vir uma bateria **realmente** baixa (abaixo de 10,2 V durante 2 s, com a bateria
ligada e o cabo de balanceamento presente), fica memorizado até ao reset (`BATTERY_CUT`): a bateria tem de ser
carregada. Abaixo de 6 V não conta, porque aí é o cabo que saiu, e não a bateria que está vazia.

## Célula de carga (força)

**Ligação:** uma célula de carga de barra (10 kg) a uma placa **HX711**: DT no A1, SCK no A2.

**A HX711** é um conversor de 24 bits, feito para células de carga. Nesta placa faz **10 leituras por segundo**.
Quando tem uma leitura pronta, põe o DT em `LOW`.

**Ler uma leitura** (`readThrustSensorRaw`). O Nano dá **25 pulsos** no SCK: em cada um dos primeiros 24, lê um
bit no DT (do mais significativo para o menos); o 25.º diz à HX711 que a próxima leitura é do canal A, com ganho
128.

```
SCK:  _|‾|_|‾|_|‾|_ ... _|‾|_|‾|_
DT :   b23 b22 b21  ...  b0   (25.º)
```

Durante cada pulso, as interrupções são desligadas: se o SCK ficar em `HIGH` mais de 60 µs, a HX711 desliga-se.

**O sinal.** Os 24 bits estão em complemento para dois: se o bit 23 for 1, o número é negativo, e "estende-se o
sinal" para os 32 bits do `long`:

```cpp
if (value & 0x800000) value |= 0xFF000000;
```

**De contagens a gramas.** A tara guarda o zero (`offset`), e a calibração dá os gramas por contagem:

```
força (gf) = (leitura − offset) × 0,004862
força (N)  = força (gf) × 0,00980665
```

A calibração foi feita com uma massa de 1350 g suspensa, com a célula presa só pelos parafusos das pontas. A
força é positiva no sentido da seta da célula. Se mudar a célula, a HX711 ou a montagem, é preciso calibrar
outra vez.

**A tara** (`thrustSensorTare`). A média de 10 leituras (~1 s). Cada leitura espera no máximo 500 ms pelo DT;
se não chegar, não há célula. É a tara que decide se a célula existe: no arranque, e em cada `TARE`.

**Esperar pela leitura seguinte.** O `THRUST` espera até 150 ms (`THRUST_SENSOR_TIMEOUT_MS`) que o DT vá a
`LOW`: chega para a leitura de 100 ms, e fica abaixo dos 250 ms do watchdog. Assim, cada pedido devolve uma
leitura nova. Para a célula desligada não enganar, o DT tem o *pull-up* interno ligado: sem a HX711, fica em
`HIGH`, e a espera acaba no tempo limite.

**Cuidados.** O zero desloca-se um pouco depois de uma carga grande (a **fluência** da célula e da montagem), e
com a temperatura. Por isso faz-se a tara antes de cada ensaio, e o ensaio verifica a **deriva** no fim.

## Sensor de corrente

**Ligação:** um módulo **ACS712 de 30 A** em série com o fio da bateria, entre adaptadores XT60 (sem cortar
cabos). A saída vai ao A3; o 5 V e o GND vêm diretos do Nano.

**Como funciona.** A corrente passa por um condutor dentro do chip, e um sensor de efeito de Hall mede o campo
magnético que ela cria. O chip é isolado: o lado da bateria e o lado do Nano não se tocam. A saída é uma tensão:

```
sem corrente   →  metade da alimentação (~2,32 V, ~512 contagens)
cada ampere    →  +66 mV  (0,066 V/A, o modelo de 30 A)
```

A saída é **ratiométrica**: acompanha a alimentação de 5 V. Como o conversor do Nano usa a mesma alimentação
como referência, as variações do 5 V anulam-se.

**A média de 20 ms** (`readCurrentSensorRaw`). Em vez de uma leitura, o firmware lê o A3 sem parar durante
**20 ms** (`CURRENT_WINDOW_US`, ~170 leituras) e faz a média. Os 20 ms são exatamente **um ciclo dos 50 Hz** da
rede elétrica: a interferência da rede, que fazia a leitura oscilar ±0,15 A, anula-se. O ruído desce para
±0,01 A.

**De contagens a amperes:**

```
corrente (A) = (média − zero) × VREF / 1023 / 0,066          (VREF = 4,64 V)
```

Cada contagem vale ~0,07 A, mas a média de 170 leituras dá uma resolução muito melhor.

**O zero.** É a parte delicada deste sensor. O zero do ACS712 **não é fixo**: muda com a temperatura, entre
arranques, e com o que está ligado. As correntes do ESC, dos LEDs e do buzzer passam pelos fios de GND e mexem
na referência do sensor uns milivolts. Por isso, o zero é **medido**, e nunca escrito à mão:

- no **arranque** (`currentSensorZeroing`, a média de 5 janelas de 20 ms = 100 ms). Fica com um pequeno erro,
  porque no arranque os LEDs ainda estão apagados;
- com o comando **`POWER_ZERO`**, depois de o banco estar a funcionar, com a bateria ligada e o motor parado, nas
  mesmas condições das medições. É o zero bom. O ensaio fá-lo sozinho antes de começar.

**A potência.** O `POWER` junta a tensão da bateria (A0): `potência = tensão × corrente`. É a **potência
elétrica** que entra no ESC, e não a mecânica do motor.

!!! warning "a cablagem conta"
    O 5 V, o GND e a saída do sensor devem ir ao Nano por fios próprios, sem partilhar as pistas da breadboard
    do ESC e dos LEDs. Com a saída e o GND torcidos juntos e afastados dos fios de potência, o desvio do zero
    desce muito.

## Sensor do ar (BMP280)

**Ligação:** I2C (SDA no A4, SCL no A5), no endereço `0x76`. O BMP280 funciona a 3,3 V, por isso liga-se através
de um conversor de níveis.

**O que mede.** A temperatura e a pressão. A biblioteca da Adafruit (`Adafruit_BMP280`) trata da comunicação e das
correções de fábrica de cada sensor.

**A densidade do ar**, pela lei dos gases perfeitos, para o ar seco:

```
ρ = p / (R × T)          R = 287,05 J/(kg·K),  T em kelvin = °C + 273,15
```

A densidade entra diretamente na força de uma hélice: com o ar menos denso (calor, altitude), a mesma hélice
empurra menos. Guardá-la em cada ensaio permite comparar ensaios feitos em dias diferentes.

**Sem sensor.** Se o BMP280 não responder no arranque, o banco funciona na mesma, e o `AIR` responde
`ERROR AIR no sensor`. O I2C tem um tempo limite de 25 ms (`Wire.setWireTimeout`): um fio solto nunca encrava o
Nano.

## LEDs e buzzer

**LEDs:** vermelho no D2, verde no D3, amarelo no D4, cada um com uma resistência de 330 Ω. O vermelho e o verde
mostram o estado do banco; o amarelo, a bateria. O significado de cada cor está na página
[Firmware](firmware.md#os-leds-e-o-buzzer).

**Buzzer:** D7, tocado com o `tone()`. A frequência está limitada entre 31 e 10 000 Hz, e um toque com duração
nunca passa de 5 s. O `STOP` e qualquer bloqueio calam-no.
