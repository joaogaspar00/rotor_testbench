# Instalação

Esta página explica como instalar tudo, do zero, e como pôr a bancada a funcionar: enviar o firmware para o
Arduino, arrancar o servidor e abrir a dashboard. Cada passo pode ser feito de duas formas: pelas **tasks do
VS Code** (um clique) ou pelos **comandos** no terminal.

A ligação dos componentes está descrita na página [Montagem](../hardware/montagem.md).

## O que é preciso

- a bancada montada, com o Arduino Nano ligado ao Raspberry Pi por **USB**;
- um **Raspberry Pi** com Raspberry Pi OS (ou Debian 13), ligado à rede local e com o **SSH** ativo;
- um **PC** na mesma rede, para abrir a dashboard no browser e, se quiser, o VS Code.

Todos os comandos desta página correm **no Raspberry Pi** (por SSH, ou num terminal do VS Code ligado a ele).

## 1. Obter o código

```bash
cd ~/Documents
git clone https://github.com/joaogaspar00/rotor_testbench.git
cd rotor_testbench
```

## 2. Instalar as ferramentas

### Arduino CLI (para compilar e enviar o firmware)

```bash
curl -fsSL https://raw.githubusercontent.com/arduino/arduino-cli/master/install.sh | BINDIR=~/.local/bin sh
arduino-cli core update-index
arduino-cli core install arduino:avr
arduino-cli lib install "Servo" "Adafruit BMP280 Library" "Adafruit Unified Sensor" "Adafruit BusIO"
```

O `~/.local/bin` tem de estar no `PATH`. No Raspberry Pi OS já está; se o comando `arduino-cli` não for
encontrado, feche e volte a abrir o terminal.

### Python (para o servidor e os testes)

O servidor usa o Python do sistema, com os pacotes do próprio Raspberry Pi OS:

```bash
sudo apt update
sudo apt install python3-fastapi python3-uvicorn python3-serial python3-jinja2 python3-matplotlib
```

### Permissão para usar a porta série

O utilizador tem de pertencer ao grupo `dialout`, para poder abrir a porta USB do Arduino:

```bash
sudo usermod -aG dialout $USER
```

Depois disto, **saia e volte a entrar** (ou reinicie o Raspberry Pi), para a alteração ter efeito.

### Documentação (opcional)

Só é preciso para ver ou editar esta documentação no Raspberry Pi. Fica num ambiente virtual próprio, para não
misturar com o Python do servidor:

```bash
python3 -m venv .venv-docs
.venv-docs/bin/pip install mkdocs mkdocs-git-revision-date-localized-plugin mkdocs-git-authors-plugin
```

### VS Code (opcional)

Para usar as tasks, abra a pasta do projeto no VS Code a partir do PC, com a extensão **Remote - SSH** ligada ao
Raspberry Pi. As tasks correm-se em `Ctrl+Shift+P` → **Tasks: Run Task**.

## 3. Enviar o firmware para o Arduino

!!! warning "sem hélice"
    Nos primeiros testes, retire a hélice do motor.

Com a **bateria desligada** (o zero do sensor de corrente é medido no arranque do Arduino):

- **task:** `Upload firmware`
- **comando:**

```bash
arduino-cli compile --fqbn arduino:avr:nano:cpu=atmega328old \
    --upload -p /dev/serial/by-id/usb-1a86_USB2.0-Serial-if00-port0 benchcode
```

A placa é um Nano com o bootloader antigo (`cpu=atmega328old`). A porta é indicada pelo nome fixo do chip USB
(`/dev/serial/by-id/...`), que não muda se o cabo sair e voltar a entrar. Para ver as portas disponíveis:
`ls -l /dev/serial/by-id/`.

A task `Upload firmware` fecha antes o monitor série e o servidor, se estiverem a correr: a porta só pode ser
usada por um programa de cada vez.

## 4. Confirmar que o Arduino responde

Abra o monitor série:

- **task:** `Monitor`
- **comando:**

```bash
arduino-cli monitor -p /dev/serial/by-id/usb-1a86_USB2.0-Serial-if00-port0 -c baudrate=115200
```

Deve aparecer `READY`. Escreva `HELP` e Enter: o Arduino responde com a lista dos comandos. Feche o monitor
(`Ctrl+C`) antes do passo seguinte.

Para um teste completo de todos os comandos (o motor não roda):

```bash
/usr/bin/python3 tests/test_commands.py
```

## 5. Arrancar o servidor

- **task:** `Run Server`
- **comando:**

```bash
/usr/bin/python3 -m uvicorn api:app --app-dir servidor --host 0.0.0.0 --port 8000
```

No browser do PC, abra **`http://<ip-do-raspberry>:8000`** (o IP vê-se com `hostname -I`). Se o Arduino não
aparecer ligado, escolha a porta no menu e carregue no botão **CONNECT**.

O servidor fica a correr até carregar em `Ctrl+C`. Quando se altera o código Python do servidor, é preciso
pará-lo e voltar a arrancá-lo; as alterações ao HTML, ao CSS e ao JavaScript bastam recarregar a página.

## 6. Ver a documentação no Raspberry Pi (opcional)

- **task:** `Run Docs`
- **comando:**

```bash
.venv-docs/bin/mkdocs serve -f docs/mkdocs.yml -a 0.0.0.0:8080
```

Abra **`http://<ip-do-raspberry>:8080`**. A página atualiza-se sozinha sempre que grava um ficheiro em
`docs/`. O site público (`bench.joaopsgaspar.pt`) é publicado automaticamente pelo GitHub a cada `git push`.

## Resumo: tasks e comandos

| task | o que faz | porta |
|---|---|---|
| `Upload firmware` | compila e envia o firmware para o Arduino | — |
| `Monitor` | abre o monitor série, para enviar comandos à mão | — |
| `Run Server` | arranca o servidor e a dashboard | 8000 |
| `Run Docs` | mostra esta documentação, com atualização automática | 8080 |

## Problemas frequentes

| sintoma | causa | solução |
|---|---|---|
| `could not open port ... Device or resource busy` | outro programa está a usar a porta (o monitor, o servidor ou um teste) | feche-o; só um programa de cada vez |
| `could not open port ... No such file or directory` | o Arduino não está ligado, ou o cabo USB só dá energia | verifique o cabo e `ls -l /dev/serial/by-id/` |
| `Permission denied` na porta | o utilizador não está no grupo `dialout` | passo 2, e voltar a entrar |
| `No module named uvicorn` | o `python3` é o de um ambiente virtual (o VS Code ativa-o sozinho) | use `/usr/bin/python3` |
| a dashboard mostra `503` / *not connected* | o servidor arrancou sem o Arduino | ligue o Arduino e carregue em **CONNECT** |
| a página não muda depois de uma alteração | o browser está a usar a versão antiga (cache) | `Ctrl+Shift+R` |
| a corrente não dá 0 A com o motor parado | o zero foi medido com a bateria ligada, ou mudou | `POWER_ZERO` com o banco bloqueado (o ensaio fá-lo sozinho) |
