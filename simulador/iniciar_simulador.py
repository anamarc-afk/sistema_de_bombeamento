"""Inicializador do Simulador Modbus TCP da Bancada de Bombeamento (pymodbus.simulator).

Executa `simulador/bancada_setup.json` usando `ModbusSimulatorContext` do PyModbus 3.11.1,
com simulação física contínua, sinais sintéticos e comandos interativos de ensaio/falha.

Uso:
    python -m simulador.iniciar_simulador
    python -m simulador.iniciar_simulador --modo sequencia
    python -m simulador.iniciar_simulador --web   (requer aiohttp instalado)
"""
from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
import sys
import threading
import time
from pathlib import Path


def _garantir_venv() -> None:
    root = Path(__file__).resolve().parent.parent
    venv_py = root / "venv" / "Scripts" / "python.exe"
    if not venv_py.exists():
        return
    try:
        if Path(sys.executable).resolve() == venv_py.resolve():
            return
    except OSError:
        pass
    try:
        import pymodbus  # noqa: F401
        if tuple(int(p) for p in pymodbus.__version__.split(".")[:2]) >= (3, 11):
            return
    except Exception:
        pass
    res = subprocess.run([str(venv_py), "-m", "simulador.iniciar_simulador", *sys.argv[1:]], cwd=str(root))
    sys.exit(res.returncode)


if __name__ == "__main__":
    _garantir_venv()

import pymodbus
from pymodbus.datastore import ModbusServerContext
from pymodbus.datastore.simulator import ModbusSimulatorContext
from pymodbus.server import ModbusTcpServer

from simulador.acoes_bancada import (
    custom_actions_dict,
    definir_demanda_consumo,
    definir_falha,
    definir_modo,
    obter_estado,
    passo_simulacao,
)

JSON_PADRAO = Path(__file__).with_name("bancada_setup.json")


def carregar_config(caminho: Path) -> dict:
    with caminho.open("r", encoding="utf-8") as f:
        return json.load(f)


async def executar_servidor_tcp(json_path: Path, host: str, port: int, parar_evt: threading.Event):
    cfg = carregar_config(json_path)
    device_cfg = cfg["device_list"]["device"]
    sim_ctx = ModbusSimulatorContext(device_cfg, custom_actions_dict)
    server_ctx = ModbusServerContext(devices=sim_ctx, single=True)
    server = ModbusTcpServer(context=server_ctx, address=(host, port))

    def loop_fisica():
        while not parar_evt.is_set():
            passo_simulacao(sim_ctx.registers)
            time.sleep(0.2)

    t_fis = threading.Thread(target=loop_fisica, daemon=True)
    t_fis.start()

    print("=" * 64)
    print("Simulador Modbus TCP — Bancada de Bombeamento (ENE118 / UFJF)")
    print(f"PyModbus versão : {pymodbus.__version__}")
    print(f"Configuração    : {json_path.name}")
    print(f"Escutando em    : {host}:{port}")
    print("Comandos de console:")
    print("  modo dinamico | sequencia | manual")
    print("  falha sobretemp | retorno | nivel_alto | nivel_baixo_inf | limpar")
    print("  demanda <m3/h>   (ex: demanda 7.5 para perturbação de vazão)")
    print("  status           (exibe estado atual da planta)")
    print("  sair             (encerra o simulador)")
    print("=" * 64)

    await server.serve_forever(background=True)
    try:
        while not parar_evt.is_set():
            await asyncio.sleep(0.25)
    finally:
        await server.shutdown()


def loop_console(parar_evt: threading.Event) -> None:
    while not parar_evt.is_set():
        try:
            linha = input().strip()
        except EOFError:
            break
        if not linha:
            continue
        partes = linha.split()
        cmd = partes[0].lower()
        if cmd in ("sair", "exit", "quit"):
            parar_evt.set()
            break
        if cmd == "modo" and len(partes) >= 2:
            definir_modo(partes[1].lower())
            print(f"[Simulador] Modo alterado para: {obter_estado().modo}")
        elif cmd == "falha" and len(partes) >= 2:
            alvo = partes[1].lower()
            if alvo == "limpar":
                definir_falha("limpar", False)
                print("[Simulador] Todas as falhas removidas.")
            else:
                atual = getattr(obter_estado(), f"falha_{alvo}", None)
                if atual is None:
                    print("[Simulador] Falha desconhecida. Use: sobretemp, retorno, nivel_alto, nivel_baixo_inf, limpar")
                else:
                    definir_falha(alvo, not atual)
                    print(f"[Simulador] Falha '{alvo}' = {not atual}")
        elif cmd == "demanda" and len(partes) >= 2:
            try:
                val = float(partes[1].replace(",", "."))
                definir_demanda_consumo(val)
                print(f"[Simulador] Demanda de consumo ajustada para {val:.2f} m³/h")
            except ValueError:
                print("[Simulador] Valor inválido para demanda.")
        elif cmd == "status":
            e = obter_estado()
            print(
                f"[Status] modo={e.modo} | freq={e.freq_atual_hz:.1f}Hz | "
                f"LIT01={e.nivel_sup_pct:.1f}% | FIT01={e.vazao_m3h:.2f}m³/h | "
                f"PIT01={e.pressao_kgf:.2f}kgf/cm² | RPM={e.rotacao_rpm:.0f} | "
                f"TempR={e.temp_r:.1f}°C | P={e.potencia_w:.0f}W"
            )
        else:
            print("[Simulador] Comando não reconhecido.")


def main():
    parser = argparse.ArgumentParser(description="Simulador Modbus TCP (PyModbus 3.11.1)")
    parser.add_argument("--json", type=Path, default=JSON_PADRAO, help="Caminho do JSON de configuração")
    parser.add_argument("--host", default=None, help="IP de escuta (padrão do JSON)")
    parser.add_argument("--port", type=int, default=None, help="Porta TCP (padrão do JSON)")
    parser.add_argument("--modo", choices=["dinamico", "sequencia", "manual"], default="dinamico")
    parser.add_argument("--web", action="store_true", help="Inicia também interface web (requer aiohttp)")
    args = parser.parse_args()

    definir_modo(args.modo)
    cfg = carregar_config(args.json)
    srv_cfg = cfg["server_list"]["server"]
    host = args.host or srv_cfg.get("host", "127.0.0.1")
    port = args.port or int(srv_cfg.get("port", 5020))

    if args.web:
        from pymodbus.server import ModbusSimulatorServer

        async def run_web():
            sim = ModbusSimulatorServer(
                modbus_server="server",
                modbus_device="device",
                http_host="127.0.0.1",
                http_port=8080,
                json_file=str(args.json),
                custom_actions_module="simulador.acoes_bancada",
            )
            await sim.run_forever()

        asyncio.run(run_web())
        return

    parar_evt = threading.Event()
    if sys.stdin and sys.stdin.isatty():
        threading.Thread(target=loop_console, args=(parar_evt,), daemon=True).start()

    try:
        asyncio.run(executar_servidor_tcp(args.json, host, port, parar_evt))
    except KeyboardInterrupt:
        parar_evt.set()


if __name__ == "__main__":
    main()
