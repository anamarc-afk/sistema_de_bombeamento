"""Gera simulador/setup_supervisorio.json (pymodbus.simulator) a partir de cliente/tags.py.

    python -m simulador.gerar_setup
    pymodbus.simulator --json_file simulador/setup_supervisorio.json --modbus_server server --modbus_device device

Todas as tags do supervisório existem no JSON, com o mesmo endereço, tipo e escala.
Escrita liberada nas tags de comando (acesso RW). Valores de partida são fixos;
altere-os pela interface web do simulador ou escrevendo pelo supervisório.
"""
import json
from pathlib import Path

from cliente.tags import TAGS

INICIAL = {
    "bc.encoder": 0.0, "bc.torque": 0.0, "bc.pit01": 0.1, "bc.fit01": 0.0, "bc.lit01": 50.0,
    "bc.temp_r": 28.0, "bc.temp_s": 28.5, "bc.temp_t": 27.8, "bc.temp_carc": 26.5,
    "bc.frequencia": 60.0, "bc.tensao_rs": 380.0, "bc.tensao_st": 380.0, "bc.tensao_tr": 380.0,
    "bc.fp_total": 0.9, "bc.indica_driver": 2, "bc.sel_driver": 2,
    "bc.atv31_velocidade": 30.0, "bc.atv31_acc": 15, "bc.atv31_dcc": 15, "bc.habilita": 1,
}


def gerar():
    f32, u16, bits_reg, escrita = [], [], {}, []
    for t in TAGS:
        e = t.endereco_modbus
        bruto = INICIAL.get(t.nome, 0) * t.div
        if t.tipo == "bit":
            bits_reg[e] = bits_reg.get(e, 0) | (
                (int(INICIAL.get(t.nome, 0)) & 1) << t.bit)
        elif t.tipo == "float32":
            f32.append({"addr": [e, e + 1], "value": float(bruto)})
        else:
            u16.append({"addr": e, "value": int(round(bruto))})
        if t.acesso == "RW":
            escrita.append(e if t.n_regs == 1 else [e, e + t.n_regs - 1])
    u16 += [{"addr": e, "value": v} for e, v in sorted(bits_reg.items())]
    return {
        "server_list": {"server": {"comm": "tcp", "framer": "socket", "host": "127.0.0.1", "port": 5020,
                                   "identity": {"VendorName": "UFJF-ENE118", "ProductCode": "BOMB-SUP",
                                                "ProductName": "Simulador do supervisorio de bombeamento",
                                                "ModelName": "Bancada-Bombeamento", "MajorMinorRevision": "1.0.0"}}},
        "device_list": {"device": {
            "setup": {"co size": 100, "di size": 100, "hr size": 1400, "ir size": 100,
                      "shared blocks": False, "type exception": False,
                      "defaults": {"value": {"bits": 0, "uint16": 0, "uint32": 0, "float32": 0.0, "string": " "},
                                   "action": {"bits": None, "uint16": None, "uint32": None,
                                              "float32": None, "string": None}}},
            "invalid": [], "write": escrita, "bits": [],
            "uint16": u16, "uint32": [], "float32": f32, "string": [], "repeat": []}},
    }


if __name__ == "__main__":
    destino = Path(__file__).with_name("setup_supervisorio.json")
    destino.write_text(json.dumps(gerar(), indent=2,
                       ensure_ascii=False), encoding="utf-8")
    print("Gerado:", destino)
