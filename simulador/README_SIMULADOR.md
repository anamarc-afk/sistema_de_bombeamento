# Simulador Modbus TCP — Bancada de Bombeamento (ISA-101)

Projeto desenvolvido para **ENE118 / Informática Industrial (UFJF)** em **Python 3.14.5 (`.venv`)**, **KivyMD 1.2.0** e **PyModbus 3.x**, seguindo integralmente as diretrizes da **ISA-101 / High Performance HMI** e os requisitos das **páginas 13 e 14** do trabalho.

## 1. Requisitos e Instalação (`.venv` Python 3.14.5)

```bash
python -m venv .venv
# Windows:
.venv\Scripts\activate
# Linux/macOS:
source .venv/bin/activate

pip install kivymd==1.2.0 pymodbus aiohttp
```

Verifique a versão do PyModbus instalada (exigência da página 13):
```bash
python -c "import pymodbus; print('PyModbus:', pymodbus.__version__)"
```

## 2. Como Executar

### Opção A — Simulador Completo com Interface ISA-101 (Recomendado)
```bash
python simulador_app.py
```
Inicia automaticamente o servidor Modbus TCP em `127.0.0.1:5020` carregando `simulador_setup.json`, com modelo físico da motobomba, gerador de sinais sintéticos e injeção de falhas.

### Opção B — Servidor `pymodbus.simulator` Oficial (JSON puro — Pág. 13)
```bash
python rodar_pymodbus_simulator.py
```
Ou diretamente pela linha de comando do PyModbus:
```bash
pymodbus.simulator --json_file simulador_setup.json --modbus_server server --modbus_device device
```

## 3. Conexão dos Supervisórios Existentes
Aponte os arquivos do supervisório para `127.0.0.1` na porta `5020`:
- `acionamento.py`: altere no campo da tela para IP `127.0.0.1` e Porta `5020`.
- `valor_tensoes.py`: altere `TCP_HOST = "127.0.0.1"` e `TCP_PORT = 5020`.
- `tensão.py`: altere `IP_BANCADA = '127.0.0.1'` e `PORTA = 5020`.
- `temperatura.py`: altere `host='127.0.0.1', port=5020`.

## 4. Tabela de Evidências de Funcionamento (Modelo — Pág. 14)

| Função | Ambiente | Condição do Ensaio | Resultado Esperado | Resultado Observado |
| :--- | :--- | :--- | :--- | :--- |
| Seleção de partida e comando Ligar/Desligar | Simulador (`127.0.0.1:5020`) | Selecionar Inversor (`1324=2`), enviar Ligar (`1312=1`) e 45 Hz (`1313=450`) | `indica_driver=2`, `atv31_status=1`, frequência rampa até 45.0 Hz e corrente sobe proporcionalmente | *(Preencher após ensaio)* |
| Monitoramento elétrico e tendências | Simulador (`127.0.0.1:5020`) | Ativar Modo `SEQUÊNCIA PREDEFINIDA` no Nível 2 | Gráficos em `tensão.py` e janelas de `valor_tensoes.py` atualizam tensões, correntes, demanda e FP | *(Preencher após ensaio)* |
| Monitoramento térmico (INT32) | Simulador (`127.0.0.1:5020`) | Motor ligado sob carga de 65% + injeção de `SOBRETEMP.` | `temperatura.py` lê > 85 °C; alarme `[P1]` pisca até reconhecimento | *(Preencher após ensaio)* |
| Condição de falha — Perda de comunicação | Simulador (`127.0.0.1:5020`) | Clicar em `PARAR SERVIDOR` no Nível 2 com supervisório aberto | Supervisório mantém tela responsiva, sinaliza `FALHA DE COMUNICAÇÃO / DADOS DESATUALIZADOS` e bloqueia comandos | *(Preencher após ensaio)* |
| Condição de falha — Divergência Comando/Retorno | Simulador (`127.0.0.1:5020`) | Ativar `FALHA RETORNO CLP` e enviar comando LIGAR | Comando solicitado mostra `LIGAR`, retorno permanece `PARADA` e dispara alarme `[P1]` | *(Preencher após ensaio)* |
