# Software

O software da bancada de ensaios está repartido por várias plataformas, cada uma com responsabilidades
próprias. Como se vê na [](#fig-arquitetura), divide-se em duas partes fundamentais:

- **o firmware**, que corre num Arduino Nano: controla o motor, lê os sensores e garante a segurança em
  tempo real. É ele que faz o trabalho essencial da bancada, em qualquer tipo de ensaio;
- **o servidor**, que corre num Raspberry Pi: um servidor web feito com [FastAPI](https://fastapi.tiangolo.com/),
  que fala com o Nano e permite controlar a bancada **à distância**, a partir de um browser na rede local (LAN).
  Com hélices a rodar a alta velocidade, poder operar a bancada sem estar ao lado dela é uma questão de segurança.

<figure markdown="span" id="fig-arquitetura">
  ![Arquitetura](../img/hardware_architecture.svg){ width="600" }
  <figcaption>A arquitetura da bancada.</figcaption>
</figure>

## Estrutura do repositório

O [repositório](https://github.com/joaogaspar00/rotor_testbench/) está organizado em pastas, uma por componente:

| pasta | o que contém |
|---|---|
| `benchcode/` | o firmware do Arduino Nano |
| `servidor/` | o servidor (FastAPI), a comunicação com o Nano e as páginas da dashboard |
| `tests/` | os testes: dos comandos, do motor em vazio e do ensaio com a hélice |
| `docs/` | esta documentação (MkDocs) |
| `diagramas/` | os diagramas, editáveis no Excalidraw |
| `.vscode/` | as tarefas do VS Code: enviar o firmware, abrir o monitor série, correr o servidor e as docs |

## Como operar a bancada

A bancada pode ser operada de três formas, da mais simples à mais completa:

1. **pela ligação série:** os comandos escrevem-se à mão num monitor série (por exemplo, `BAT`, `UNLOCK`,
   `MOTOR 20`). É a forma mais direta, útil para testar e para perceber o protocolo;
2. **por scripts:** programas em Python (na pasta `tests/`) que usam a classe `Nano` para correr uma sequência
   de comandos, por exemplo um ensaio completo;
3. **pelo servidor:** a dashboard no browser, com o estado da bancada, os controlos, os gráficos em tempo real
   e os ensaios. É a forma recomendada.

Para facilitar o dia a dia, mesmo durante o desenvolvimento, as tarefas mais comuns (enviar o firmware, abrir
o monitor série, arrancar o servidor e as docs) estão definidas como *tasks* do VS Code, na pasta `.vscode/`.

## O Raspberry Pi

O Raspberry Pi permite operar a bancada **à distância**, a partir de um PC na rede local. Há duas formas de o
fazer:

- **por SSH:** liga-se ao Raspberry Pi e usa-se a ligação série ao Nano, ou os scripts;
- **pelo servidor:** a dashboard, desenvolvida especificamente para a bancada, que corre no Raspberry Pi e se
  abre no browser.

O Raspberry Pi não é obrigatório: o Nano pode ser ligado diretamente por USB a um PC, e a bancada pode ser
operada pela ligação série. Não é a forma recomendada, porque obriga a estar junto da bancada.

## O Arduino

O Arduino Nano é a peça fundamental da bancada. É o único componente que comanda diretamente o motor (através
do ESC) e que lê os sensores, e é também quem garante a segurança: bloqueia o motor quando a bancada não está
desbloqueada, quando a bateria está fraca, quando se carrega no botão, ou quando deixa de ouvir o servidor.
