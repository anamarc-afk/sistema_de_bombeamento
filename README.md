# Supervisório e Simulador Modbus TCP — Bancada de Bombeamento

Trabalho final de ENE118 — Informática Industrial (UFJF).
Supervisório em Kivy/KivyMD segundo a ISA-101 e simulador Modbus TCP baseado em
`pymodbus.simulator` (PyModbus 3.11.1) para a bancada hidráulica de bombeamento.

**Equipe:** Ana Márcia C. Moreira e Lucas Aredes Cruz

## 1. Estrutura do repositório

```text
sistema_de_bombeamento/
├── cliente/
│   ├── cliente.py         # Camada Modbus TCP (leitura/escrita, float32, bits)
│   ├── tags.py            # Catálogo de tags (endereço, tipo, Div, unidade, faixas)
│   ├── aquisicao.py       # Thread de aquisição, filas e gravação no histórico
│   ├── controle_nivel.py  # Estratégia A (PI), volume bombeado e intertravamentos
│   ├── db.py              # Engine e sessão SQLAlchemy
│   ├── modelos.py         # Modelo ORM (Medicao)
│   └── historico.py       # Gravação em lote e consultas por tag e intervalo
├── interface/
│   ├── main.py            # Ponto de entrada do supervisório
│   ├── supervisorio.py    # Aplicação KivyMD (telas e filas)
│   ├── supervisorio.kv    # Layout ISA-101
│   ├── componentes.py     # Sinótico, cartões analógicos, LEDs
│   ├── graficos_isa101.py # Tendências, controle e histórico (Matplotlib)
│   └── ...                # Telas anteriores, sem alteração
├── simulador/
│   ├── bancada_setup.json     # Configuração do servidor (pymodbus.simulator)
│   ├── acoes_bancada.py       # Dinâmica da planta, sinais sintéticos e retorno de comandos
│   └── iniciar_simulador.py   # Inicializa o servidor em 127.0.0.1:5020
├── data/                  # Banco SQLite gerado na execução (ignorado pelo Git)
└── requirements.txt
```

## 2. Versões

| Item | Versão |
| :--- | :--- |
| Python | 3.10 |
| PyModbus | 3.11.1 |
| Kivy | 2.3.1 |
| KivyMD | 2.0.1.dev0 |
| SQLAlchemy | 2.0.58 |

## 3. Instalação

Windows:
```bash
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

## 4. Como executar

Use dois terminais, na raiz do projeto, com o ambiente virtual ativo.

**Terminal 1 — simulador (PyModbus 3.11.1):**
```bash
python -m simulador.iniciar_simulador
```

Opções:
- `--modo dinamico` (padrão): responde aos comandos do supervisório.
- `--modo sequencia`: sinais senoidais contínuos para ensaio de tendências.
- `--modo manual`: valores mantidos para ajuste manual.
- `--web`: abre também a interface HTTP (precisa de `aiohttp`).
- `--host` e `--port`: trocam o endereço (padrão `127.0.0.1:5020`).

Comandos no console do simulador:
- `modo dinamico|sequencia|manual`
- `demanda <m3/h>`
- `falha sobretemp|retorno|nivel_alto|nivel_baixo_inf|limpar`
- `status`
- `sair`

**Terminal 2 — supervisório:**
```bash
python -m interface.main
```

Na tela Conexão, configure IP, porta e scan time e escolha o ambiente:

| Ambiente | IP | Porta |
| :--- | :--- | :--- |
| Simulador | 127.0.0.1 | 5020 |
| CLP da bancada | 10.15.30.181 | 502 |

O ambiente ativo e o estado da comunicação aparecem no supervisório.

## 5. Arquitetura

- A leitura Modbus roda em uma thread de aquisição, com scan time configurável.
- A thread envia os dados à interface e ao histórico por filas. A interface nunca chama o Modbus diretamente.
- Na perda de comunicação, o supervisório indica a falha, marca as leituras como desatualizadas e bloqueia novos comandos.
- O histórico é gravado em `data/historico.db` via SQLAlchemy. A pasta `data/` é criada na primeira execução.

## 6. Mapa de tags

Leitura: `valor = bruto / Div`. Escrita: `bruto = valor * Div`.
Tipos: `FP` = float32 em 2 registradores, `4X` = uint16, `bit` = bit de um registrador 4X.

Tags com defeito, fora da interface e do controle: `bc.sol_inf` (XV-01 queimada) e `bc.sp_pid` (1302).

| Tag | Descrição | Endereço | Acesso | Tipo | Div | Unidade |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: |
| `bc.temp_r` | Temperatura enrolamento R | 700 | R | FP | 10 | °C |
| `bc.temp_s` | Temperatura enrolamento S | 702 | R | FP | 10 | °C |
| `bc.temp_t` | Temperatura enrolamento T | 704 | R | FP | 10 | °C |
| `bc.temp_carc` | Temperatura da carcaça | 706 | R | FP | 10 | °C |
| `bc.pit01` | Pressão de recalque (PIT-01) | 710 | R | FP | 1 | kgf/cm² |
| `bc.fit01` | Vazão de bombeamento (FIT-01) | 712 | R | FP | 1 | m³/h |
| `bc.lit01` | Nível tanque superior (LIT-01) | 714 | R | FP | 1 | % |
| `bc.nivel_sup_alto` | Sensor NA tanque superior | 716 (bit 0) | R | bit | 1 | - |
| `bc.nivel_sup_baixo` | Sensor NB tanque superior (NF: 0=ativo) | 716 (bit 1) | R | bit | 1 | - |
| `bc.nivel_inf_alto` | Sensor NA reservatório inferior | 716 (bit 2) | R | bit | 1 | - |
| `bc.nivel_inf_baixo` | Sensor NB reservatório inferior (NF: 0=ativo) | 716 (bit 3) | R | bit | 1 | - |
| `bc.nivel_sup_muito_alto` | Sensor NAA tanque superior | 716 (bit 4) | R | bit | 1 | - |
| `bc.encoder` | Rotação do conjunto (Encoder) | 727 | R | FP | 1 | RPM |
| `bc.frequencia` | Frequência da rede | 830 | R | 4X | 100 | Hz |
| `bc.corrente_r` | Corrente fase R | 840 | R | 4X | 10 | A |
| `bc.corrente_s` | Corrente fase S | 841 | R | 4X | 10 | A |
| `bc.corrente_t` | Corrente fase T | 842 | R | 4X | 10 | A |
| `bc.corrente_n` | Corrente neutro | 843 | R | 4X | 10 | A |
| `bc.corrente_media` | Corrente média | 845 | R | 4X | 10 | A |
| `bc.tensao_rs` | Tensão R-S | 847 | R | 4X | 10 | V |
| `bc.tensao_st` | Tensão S-T | 848 | R | 4X | 10 | V |
| `bc.tensao_tr` | Tensão T-R | 849 | R | 4X | 10 | V |
| `bc.potencia_ativa` | Potência ativa total | 855 | R | 4X | 1 | W |
| `bc.fp_r` | Fator de potência R | 868 | R | 4X | 1000 | - |
| `bc.fp_s` | Fator de potência S | 869 | R | 4X | 1000 | - |
| `bc.fp_t` | Fator de potência T | 870 | R | 4X | 1000 | - |
| `bc.fp_total` | Fator de potência total | 871 | R | 4X | 1000 | - |
| `bc.ats48_status` | Retorno Soft-Start (ATS48) | 886 | R | 4X | 1 | - |
| `bc.atv31_status` | Retorno Inversor (ATV31) | 888 | R | 4X | 1 | - |
| `bc.tesys_status` | Retorno Partida Direta (TESYS) | 890 | R | 4X | 1 | - |
| `bc.demanda_ant` | Demanda anterior | 1204 | R | 4X | 10 | kW |
| `bc.demanda_atual` | Demanda atual | 1205 | R | 4X | 10 | kW |
| `bc.demanda_media` | Demanda média | 1206 | R | 4X | 10 | kW |
| `bc.demanda_pico` | Demanda de pico | 1207 | R | 4X | 10 | kW |
| `bc.demanda_prev` | Demanda prevista | 1208 | R | 4X | 10 | kW |
| `bc.indica_driver` | Retorno seleção de partida | 1216 | R | 4X | 1 | - |
| `bc.atv31_cmd` | Comando Inversor (0=Desl, 1=Liga, 2=Reset) | 1312 | RW | 4X | 1 | - |
| `bc.atv31_velocidade` | Frequência Inversor (0 a 60 Hz) | 1313 | RW | 4X | 10 | Hz |
| `bc.atv31_acc` | Rampa aceleração Inversor (10 a 60 s) | 1314 | RW | 4X | 1 | s |
| `bc.atv31_dcc` | Rampa desaceleração Inversor (10 a 60 s) | 1315 | RW | 4X | 1 | s |
| `bc.ats48_cmd` | Comando Soft-Start (0=Desl, 1=Liga, 2=Reset) | 1316 | RW | 4X | 1 | - |
| `bc.tesys_cmd` | Comando Partida Direta (0=Desl, 1=Liga, 2=Reset) | 1319 | RW | 4X | 1 | - |
| `bc.sel_driver` | Seleção partida (1=Soft, 2=Inv, 3=Direta) | 1324 | RW | 4X | 1 | - |
| `bc.motor_status` | Estado motor (0=rodando, 1=parado, configurável) | 1328 (bit 6) | R | bit | 1 | - |
| `bc.torque` | Torque no eixo | 1334 | R | FP | 1 | N·m |

## 7. Estratégia de controle: A + volume bombeado

- **Estratégia A:** controle de nível em malha fechada, configurado na tela **Controle (PI)**. O PI discreto com anti-windup atua em `bc.atv31_velocidade` (0 a 60 Hz) para manter `bc.lit01` na referência (15 % a 85 %).
- **Permissões:** exige comunicação ativa, dados atualizados, partida pelo inversor (`1216 == 2`), reservatório inferior fora do nível baixo e tanque superior abaixo do NAA. Em violação, a saída vai a 0 Hz e a malha é desarmada.
- **Volume bombeado:** integração trapezoidal da vazão `bc.fit01`, mostrada em m³ e L, com as curvas de nível, referência, vazão e comando.

## 8. Simulador

- Configuração: `simulador/bancada_setup.json`, com os mesmos endereços, tipos e escalas do supervisório.
- Sinais sintéticos: dinâmica física (nível, vazão, pressão, rotação, torque, temperaturas, grandezas elétricas), modo sequência e ajuste manual.
- Retorno de comando: ao ligar o inversor, o status e o bit do motor mudam.
- Falhas injetáveis: sobretemperatura, retorno, nível alto e nível baixo do reservatório.

## 9. Tabela de evidências Simulação

| Função | Ambiente | Condição | Esperado | Observado |
| :--- | :--- | :--- | :--- | :--- |
| Leitura das tags | Simulador | Scan 0,3 s | Todas as tags lidas e escaladas | 45 tags decodificadas |
| Partida pelo inversor | Simulador | `sel_driver=2`, 48 Hz, ACC/DCC 10 s, `atv31_cmd=1` | Status e motor mudam; vazão, pressão e RPM sobem | FIT01 = 3,05 m³/h; PIT01 = 0,67 kgf/cm²; 544 RPM |
| Controle PI com degrau | Simulador | Ref 60 % para 40 % | Saída reage e volume acumula | Saída PI de 55,7 Hz para 29,1 Hz |
| Histórico via ORM | Simulador | Gravação e consulta | Registros com data e hora | 28 amostras de `bc.fit01` |
| Falha de comunicação | Simulador | Encerrar o simulador | Dados desatualizados e comandos bloqueados | `comandos_permitidos = False` |


## 10. Ensaio na planta real (CLP 10.15.30.181:502)

Ensaio de 09/12/2026, das 15:13 às 16:43 (cerca de 1 h 30 min), no laboratório. Foram gravadas 55.594 amostras via ORM (`ambiente = CLP`), de 19 variáveis, uma gravação a cada ~1,8 s. Dados em `evidencias/ensaio_clp.csv`.

| Variável | Tag | Unidade | Mínimo | Média | Máximo |
| :--- | :--- | :---: | ---: | ---: | ---: |
| Nível | bc.lit01 | % | 7,9 | 18,05 | 67,1 |
| Vazão | bc.fit01 | m³/h | 0,3 | 1,01 | 3,5 |
| Pressão | bc.pit01 | kgf/cm² | 0,0 | 0,50 | 2,4 |
| Rotação | bc.encoder | RPM | 0 | 809,6 | 3596 |
| Torque | bc.torque | N·m | 0,0 | 0,44 | 3,29 |
| Frequência do inversor (comando) | bc.atv31_velocidade | Hz | 0,0 | 32,96 | 60,0 |
| Frequência da rede | bc.frequencia | Hz | 59,93 | 60,01 | 60,08 |
| Corrente média | bc.corrente_media | A | 0,0 | 0,83 | 6,3 |
| Corrente R / S / T | bc.corrente_r/s/t | A | 0,0 | 0,85 / 0,84 / 0,80 | 6,3 / 6,3 / 6,2 |
| Tensão RS | bc.tensao_rs | V | 218,2 | 222,6 | 225,2 |
| Temperatura R / S / T | bc.temp_r/s/t | °C | 26,0 / 26,8 / 26,5 | 36,2 / 35,6 / 35,9 | 43,3 / 41,2 / 42,2 |
| Temperatura da carcaça | bc.temp_carc | °C | 27,5 | 34,6 | 39,0 |

**Resultado:** a aquisição periódica via Modbus TCP funcionou na planta, com leitura, escala e gravação com data e hora. O inversor foi comandado de 0 a 60 Hz. O motor chegou a 3596 RPM, com 6,3 A de corrente máxima e temperaturas abaixo de 45 °C.

### Teste da Estratégia A (controle de nível) no CLP

- **Janela do teste:** 09/12/2026, das 16:37 às 16:43.
- **Condição:** partida pelo inversor com o controle PI ativado na tela 
- **Resposta esperada:** frequência do inversor sobe com o nível abaixo da referência e cai quando ele se aproxima ou passa dela.
- **Resposta observada:** o nível subiu de 8,6 % para 44,6 % em cerca de 4 min, com frequência entre 40 e 48 Hz e vazão de até 2,8 m³/h. Após a mudança de referência, o comando caiu de 40,0 Hz para 23,5 Hz e o nível desceu para 18,4 %.
- **Volume bombeado no teste:** cerca de 0,14 m³ (≈ 140 L), estimado pelas médias por minuto da vazão (descontado o offset de 0,4 m³/h do sensor).
- **Resultado:** a malha seguiu a nova referência.

## 11. Contribuições

| Integrante | Contribuição |
| :--- | :--- |
| Ana Márcia Moreira | Tags, Controle, Histórico ORM e Versionamento Git |
| Lucas Aredes Cruz | Simulador, Interface Gráfica, Gráficos e Acionamento|