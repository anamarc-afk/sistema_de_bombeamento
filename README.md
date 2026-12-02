# Trabalho Supervisório Sistema de bombeamento

- Integrante 1: Ana Marcia Cruz Moreira - 201865132I
- Integrante 2: Lucas Aredes Cruz

## Processo simulado
Bancada de bombeamento industrial.

Quando o bit 6 do registrador 1328 está em 1, a vazão medida se aproxima
gradualmente do setpoint escrito no par de registradores 1302–1303.
Quando o bit está em 0, a vazão permanece constante.


# Interface gráfica Modbus TCP com Python e KivyMD

Aplicação gráfica desenvolvida para realizar leitura e escrita de dados em um servidor Modbus TCP, utilizando Python e KivyMD.

## Execução

Instalação:

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

Terminal 1 — servidor:

```bash
python main.py
```

## Terminal 2 — interface gráfica

A partir da pasta principal:

```bash
python -m interface.main
```

## Conexão

Na interface, informe:
- IP: endereço do computador que executa o servidor.
- Porta: a mesma configurada em `servidor/main.py`.

Para simulação
IP: `localhost`  
Porta: `502`

Para acionamento direto da planta
IP: `10.15.30.181`  
Porta: `502`


## Observações

- O servidor deve estar em execução antes de conectar a interface.
- O IP e a porta devem corresponder à configuração do servidor.
- As medições do simulador são sobrescritas a cada ciclo. Para demonstrar escrita persistente, utilize o setpoint ou um registrador de teste não atualizado pelo processo.

## Convenções

- Float32 ocupa dois Holding Registers consecutivos.
- Ordem de palavras: **big-endian**; o primeiro registrador contém a palavra alta.
- Leitura: `valor_engenharia = valor_numerico / Div`.
- Escrita: `valor_numerico = valor_engenharia * Div`.
- Para inteiros, o valor é arredondado com `round()` e limitado ao intervalo de 16 bits.
- Bits usam valores 0 ou 1, sem escala.

## Documentação

- Kivy: https://kivy.org/doc/stable/
- KivyMD: https://kivymd.readthedocs.io/en/latest/
- PyModbus: https://pymodbus.readthedocs.io/
- pyModbusTCP: https://pymodbustcp.readthedocs.io/

- Uszmos IA nesse trabalahho para ela comentar o código, separando o que cada parte faz, e também auxiliar a escrever o README.