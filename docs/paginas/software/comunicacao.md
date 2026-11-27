# Comunicação série

O Raspberry Pi e o Arduino falam por **USB**, através de uma porta série. Tudo o que passa entre os dois é
**texto**, uma linha de cada vez: pode ler-se e escrever-se à mão, num monitor série, exatamente como o servidor
o faz.

## A ligação física

| | |
|---|---|
| ligação | USB (o Nano tem um conversor USB–série CH340) |
| velocidade | 115 200 bit/s, 8 bits, sem paridade, 1 stop bit |
| porta no Raspberry Pi | `/dev/serial/by-id/usb-1a86_USB2.0-Serial-if00-port0` |
| fim de linha | `\n` (o `\r` que alguns programas enviam antes é ignorado) |

A porta é sempre indicada pelo seu **nome fixo** (`/dev/serial/by-id/...`), e não por `/dev/ttyUSB0`: se o cabo
sair e voltar a entrar, o Linux pode chamar-lhe `ttyUSB1`, mas o nome fixo, que vem do chip USB, não muda.

!!! note "abrir é reiniciar"
    Abrir a porta série faz reset ao Nano. Cada vez que o servidor se liga, o Nano arranca do zero.

## As três regras do protocolo

**1. Uma linha por comando, e exatamente uma linha de resposta.** A resposta começa sempre por `OK` ou por
`ERROR`, seguida do nome do comando:

```
→ BAT
← OK BAT GOOD 11.74V
→ MOTOR 20
← ERROR MOTOR bench LOCKED STOP
```

Assim, quem envia sabe sempre quando a resposta acabou, e se o pedido foi aceite. Uma linha inesperada nunca é
ignorada em silêncio: recebe sempre um `ERROR`.

**2. Os eventos chegam sozinhos, e começam por `EVT`.** São linhas que o Nano envia sem ninguém perguntar,
quando alguma coisa muda. Nunca começam por `OK` nem `ERROR`, para não se confundirem com as respostas:

```
← EVT ESC ARMED
← EVT BENCH UNLOCKED
← EVT POT 312
```

**3. O servidor tem de dar sinal de vida.** Se o Nano não receber **nenhuma linha durante 1 s**, considera que o
servidor desapareceu e bloqueia o banco (`SERVER_LOST`). Quando não há mais nada para dizer, o servidor envia
`PING` (a resposta é `OK PING`). Qualquer linha conta, mesmo um comando desconhecido.

## Uma sessão completa

O que se vê no monitor série, desde que a porta é aberta até o motor rodar:

```
← ==================================================        (o arranque: pode ser ignorado)
←                Starting BENCHCODE
← ==================================================
← READY                                                      o Nano já aceita comandos
← EVT POT 0                                                  os eventos do arranque: o estado inicial
← EVT ESC ARMING
← EVT BENCH LOCKED STARTUP
← EVT ESC ARMED                                              3 s depois: o ESC armou
→ BAT
← OK BAT GOOD 11.86V
→ UNLOCK
← OK UNLOCK UNLOCKING                                        apito curto: segure o botão
← EVT BENCH UNLOCKING
← EVT BENCH UNLOCKED                                         o botão foi segurado 2 s
→ MOTOR 20
← OK MOTOR 20
→ THRUST
← OK THRUST 61gf 0.60N
→ STOP
← OK STOP
← EVT BENCH LOCKED STOP
```

Escrito à mão, o banco bloqueia ao fim de 1 s sem nada ser enviado (o heartbeat). No monitor série não há
ninguém a enviar o `PING`, por isso, para pôr o motor a rodar, é preciso o servidor ou um script.

## Como o Nano lê uma linha

**1. Juntar os bytes** (`readInput`, no `inputReader.cpp`). Os bytes chegam um a um. Cada um é guardado num
*buffer* de 200 caracteres, até chegar o `\n`. Uma linha mais comprida do que isso é cortada (o resto é
ignorado). Só **uma linha** é tratada por cada volta do ciclo: se chegarem duas de seguida, a segunda espera pela
volta seguinte, e cada uma recebe a sua resposta, pela ordem.

**2. Partir a linha** (`parseInput`). A linha é dividida pelos espaços (com o `strtok`): a primeira palavra é o
**nome** do comando, e as seguintes (até 10) são os **valores**. Os espaços a mais não contam. Por exemplo:

```
"TONE 2000 200"   →   nome = "TONE",  valores = ["2000", "200"]
"   TONE   0   "  →   nome = "TONE",  valores = ["0"]
```

**3. Procurar o comando** (`processInput`, no `commands.cpp`). O nome é procurado na tabela `COMMANDS[]`. Cada
linha da tabela diz quantos valores o comando aceita (o mínimo e o máximo); se o número não bater certo, o
comando nem chega a correr:

```
→ TONE 1000 200 5
← ERROR TONE expects 1 to 2 values: TONE <freq> [ms]
```

**4. Converter os valores.** Os valores numéricos são convertidos com o `paramToLong`, que só aceita **inteiros
completos**: `12x`, `10.5` ou `abc` são recusados com `ERROR <NOME> invalid value: <valor>`.

### Os erros gerais

| resposta | quando |
|---|---|
| `ERROR unknown command: <nome>` | o nome não está na tabela (os nomes são em maiúsculas) |
| `ERROR empty command: <NAME> [values...]` | a linha está vazia |
| `ERROR more than 10 values` | a linha tem mais de 10 valores |
| `ERROR <NOME> expects N values: <formato>` | o número de valores não bate certo |
| `ERROR <NOME> invalid value: <valor>` | um valor não é aceite (não é um número, ou está fora dos limites) |

## Os eventos

| evento | quando é enviado |
|---|---|
| `EVT BENCH <estado> [motivo] [problemas]` | sempre que o estado do banco (ou o motivo do bloqueio) muda. O texto é igual ao da resposta do `BENCH` |
| `EVT ESC <NONE\|ARMING\|ARMED>` | quando a bateria é ligada ou desligada, e quando o ESC acaba de armar |
| `EVT POT <valor>` | quando o potenciómetro mexe pelo menos 5 unidades, no máximo uma vez a cada 100 ms |

Os três são enviados **uma vez logo a seguir ao arranque**, para o servidor ficar a saber o estado inicial sem
ter de perguntar.

**Porquê eventos, e não perguntar sempre?** Para o servidor saber logo de uma mudança sem estar sempre a
perguntar. Por exemplo, para desbloquear, o servidor envia `UNLOCK` e depois fica à espera do
`EVT BENCH UNLOCKED`, sem enviar nada, até alguém segurar o botão.

## Do lado do servidor

No servidor, quem fala com a porta é a classe `Nano` (`servidor/communication.py`): uma thread lê a porta o tempo
todo e separa as respostas dos eventos, e outra envia o `PING` quando é preciso. Ver a página
[Servidor](servidor.md).
