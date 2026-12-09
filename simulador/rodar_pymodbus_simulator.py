"""
Inicia o servidor oficial pymodbus.simulator usando simulador_setup.json (Pág. 13).
Use este script caso queira demonstrar o servidor puro via CLI/web do PyModbus.
"""

import asyncio
import os
import pymodbus
from pymodbus.simulator import ModbusSimulatorServer


async def main():
    json_file = os.path.join(os.path.dirname(
        os.path.abspath(__file__)), "simulador_setup.json")
    print(f"PyModbus versão: {pymodbus.__version__}")
    print(f"Carregando configuração: {json_file}")
    print("Servidor Modbus TCP: 127.0.0.1:5020 | Interface Web do PyModbus: http://127.0.0.1:8080")

    simulator = ModbusSimulatorServer(
        modbus_server="server",
        modbus_device="device",
        http_host="127.0.0.1",
        http_port=8080,
        json_file=json_file,
    )
    await simulator.run_forever()


if __name__ == "__main__":
    asyncio.run(main())
