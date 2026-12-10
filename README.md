# Supervisório e Simulador Modbus TCP — Bancada de Bombeamento (ENE118 / UFJF)

Sistema supervisório industrial segundo as diretrizes **ISA-101 / High-Performance HMI** e simulador Modbus TCP baseado em `pymodbus.simulator` (**PyModbus 3.11.1**) para a bancada hidráulica de bombeamento da disciplina **ENE118 — Informática Industrial (UFJF)**.

---

## 1. Estrutura do Repositório

```text
trabalhofinal/
├── cliente/
│   ├── cliente.py          # Camada Modbus TCP (PyModbus 3.11.1)
│   ├── tags.py             # Catálogo das 45 tags válidas (tipo, Div, unidade, faixas)
│   ├── aquisicao.py        # Thread de aquisição periódica + filas + gravação ORM assíncrona
│   ├── controle_nivel.py   # Estratégia A (PI anti-windup no inversor), Volume Bombeado e intertravamentos
│   ├── db.py               # Engine e Session SQLAlchemy (data/historico.db)
│   ├── modelos.py          # Modelo ORM Medicao
│   ├── historico.py        # Gravação em lote e consultas estatísticas/temporais via ORM
│   └── main.py             # Script CLI de demonstração Modbus
├── interface/
│   ├── main.py             # Ponto de entrada do supervisório (python -m interface.main)
│   ├── supervisorio.py     # Aplicação KivyMD 2.0.1 orientada a filas (sem Modbus na thread de UI)
│   ├── supervisorio.kv     # Layout ISA-101 com 7 telas dedicadas
│   ├── componentes.py      # Sinótico hidráulico, cartões analógicos com faixa normal e LEDs
│   ├── graficos_isa101.py  # Painéis Matplotlib de tendências, controle PI e histórico ORM
│   └── ...                 # Telas anteriores preservadas sem alteração
├── simulador/
│   ├── bancada_setup.json  # Configuração JSON para pymodbus.simulator (shared blocks, 45 tags)
│   ├── acoes_bancada.py    # Dinâmica física, sinais sintéticos e retorno de comandos (custom_actions)
│   ├── iniciar_simulador.py# Inicializador do simulador Modbus TCP (127.0.0.1:5020)
│   └── ...                 # Arquivos anteriores do simulador preservados
└── requirements.txt
```

---

## 2. Versões e Execução

- **Python**: `3.10.0` (ambiente `venv/`)
- **PyModbus**: `3.11.1`
- **Kivy**: `2.3.1` | **KivyMD**: `2.0.1.dev0` | **SQLAlchemy**: `2.0.58` | **Matplotlib**

### Instalação (se necessário criar um novo ambiente)
```bash
python -m venv venv
# Windows:
venv\Scripts\activate
pip install -r requirements.txt
```

### Terminal 1 — Iniciar o Simulador (`pymodbus.simulator` / PyModbus 3.11.1)
```bash
venv\Scripts\python.exe -m simulador.iniciar_simulador
```
Opções disponíveis:
- `--modo dinamico` (padrão): responde aos comandos do supervisório (`sel_driver`, `ligar/desligar`, frequência e rampas do inversor) e integra nível/vazão/pressão/rotação/torque/temperaturas/elétricas.
- `--modo sequencia`: gera sinais sintéticos senoidais contínuos para ensaios de tendência.
- `--web`: inicia também a interface HTTP do `ModbusSimulatorServer` (requer `aiohttp`).
- Comandos no console do simulador: `modo dinamico|sequencia|manual`, `demanda <m3/h>`, `falha sobretemp|retorno|nivel_alto|nivel_baixo_inf|limpar`, `status`, `sair`.

### Terminal 2 — Iniciar o Supervisório ISA-101
```bash
venv\Scripts\python.exe -m interface.main
```
Na aba **CONEXÃO**:
- **Simulador Local**: `127.0.0.1`, porta `5020`, `Base Endereço: 0`, `Float32: BIG`.
- **CLP da Bancada (Laboratório)**: `10.15.30.181`, porta `502`, `Base Endereço: 0` (alternável para `1`), `Float32: LITTLE` (alternável para `BIG` após verificação no laboratório).

---

## 3. Mapa de Tags Documentado (45 Grandezas)

> **Itens com defeito omitidos da interface e do controle**: válvula `bc.sol_inf` (XV-01 queimada) e `bc.sp_pid` (endereço 1302 marcado como "Não funciona"). O controle de nível atua diretamente em `bc.atv31_velocidade` (1313).
>
> **Convenção de escala**: Leitura `valor = bruto / Div` | Escrita `bruto = valor * Div`.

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

---

## 4. Estratégia de Controle Escolhida (Opção A + Volume Bombeado)

- **Estratégia A — Controle de Nível em Malha Fechada**:
  - Configurada na tela dedicada **CONTROLE (PI)** (`cliente/controle_nivel.py`).
  - Controlador PI discreto com anti-windup atuando na frequência do inversor (`bc.atv31_velocidade`, 0 a 60 Hz) para manter `bc.lit01` na referência configurada (15% a 85%).
  - **Permissões e intertravamentos**: exige comunicação ativa e dados atualizados, acionamento confirmado como Inversor (`1216 == 2`), reservatório inferior fora do nível baixo (`bc.nivel_inf_baixo`) e tanque superior abaixo de NAA (`95%`). Em violação de nível, força 0 Hz e desarma a malha.
- **Volume Bombeado**:
  - Integração trapezoidal contínua da vazão medida `bc.fit01` (`m³/h` -> `m³` e `L`), exibida na tela de Operação e na tela de Controle junto às curvas em tempo real de **Nível (%)**, **Referência (%)**, **Vazão (m³/h)** e **Comando do Inversor (Hz)**.

---

## 5. Tabela de Evidências de Ensaio

| Função | Ambiente | Condição do Ensaio | Resultado Esperado | Resultado Observado |
| :--- | :--- | :--- | :--- | :--- |
| Leitura das 45 tags e tipos (`FP`, `4X`, `bit`) | Simulador (`127.0.0.1:5020`) | Conexão via `Aquisicao` com scan `0.3s` | Todas as 45 tags lidas e escaladas corretamente (`Div`) | 45 tags decodificadas; motor parado com `1328.6 = 1`, `LIT01 = 45.0%` |
| Seleção de partida e acionamento pelo Inversor | Simulador (`127.0.0.1:5020`) | `bc.sel_driver = 2`, `bc.atv31_velocidade = 48.0 Hz`, `ACC/DCC = 10s`, `bc.atv31_cmd = 1` | `indica_driver = 2`, `atv31_status = 1`, `1328.6 = 0`, vazão/pressão/rotação/torque/potência sobem | `indica_driver = 2`, `atv31_status = 1`, `1328.6 = 0`, `FIT01 = 3.05 m³/h`, `PIT01 = 0.67 kgf/cm²`, `RPM = 544`, `Torque = 5.8 N·m`, `P = 1152 W` |
| Controle de nível em malha fechada (PI) + degrau | Simulador (`127.0.0.1:5020`) | Ativar malha fechada com `Ref = 60%` (`Kp=1.5, Ki=0.10`) e alterar para `40%` | Saída PI modula frequência e reage à redução de referência; volume acumulado aumenta | Com `Ref 60%`: `LIT01 = 29.5%`, `Saída PI = 55.7 Hz`, `Volume = 0.0005 m³ (0.5 L)`; após `Ref 40%`: `Saída PI = 29.1 Hz` |
| Persistência e consulta histórica via ORM | Simulador (`127.0.0.1:5020`) | Aquisição gravando em `data/historico.db` e consulta na tela Histórico | Registros gravados com timestamp e consultáveis com min/média/máx/amostras e gráfico | 28 amostras gravadas para `bc.fit01` no ensaio (máx `3.95 m³/h`), gráfico histórico renderizado |
| Falha de comunicação / servidor indisponível | Simulador (`127.0.0.1:5020`) | Encerramento abrupto do processo do simulador durante varredura ativa | UI responsiva, marca dados desatualizados, desarma malha fechada e bloqueia novos comandos | `status = 'SERVIDOR INDISPONÍVEL · SIMULADOR'`, `dados_desatualizados = True`, `comandos_permitidos = False`, `controle_ativo = False`, `Aquisicao.comandar()` retornou `False` |
| Ensaio na planta real (CLP) | CLP (`10.15.30.181:502`) | Verificação em laboratório (ordem float `little`/`big`, base `0`/`1`, unidade torque/potência, polaridade XV-02) | Confirmar mapa físico da bancada | *(A validar presencialmente no laboratório da UFJF)* |
