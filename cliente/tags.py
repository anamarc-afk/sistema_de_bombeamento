"""Catálogo completo de tags da bancada de bombeamento (45 grandezas do CLP).

Mapa alinhado à planilha "Tabelas CLP 2026.xlsx":
- Tipos: "FP" (float32 em 2 registradores), "4X" (uint16) e "bit" (bit de um 4X).
- Leitura: valor = bruto / Div. Escrita: bruto = valor * Div.
- Itens defeituosos na bancada (bc.sol_inf / XV-01 e bc.sp_pid / 1302) são
  omitidos intencionalmente da operação e controle do supervisório.
"""
from __future__ import annotations

import math
import struct
from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class Tag:
    nome: str
    descricao: str
    tipo: str                  # "FP" | "4X" | "bit"
    endereco: int              # endereço base-0 da planilha
    div: float = 1.0
    unidade: str = ""
    grupo: str = ""
    acesso: str = "R"          # "R" | "RW"
    bit: Optional[int] = None
    historico: bool = False
    alarme_alto: Optional[float] = None
    alarme_baixo: Optional[float] = None
    faixa_min: float = 0.0
    faixa_max: float = 100.0
    normal_min: Optional[float] = None
    normal_max: Optional[float] = None
    prioritaria: bool = False

    @property
    def n_regs(self) -> int:
        return 2 if self.tipo == "FP" else 1

    def endereco_modbus(self, base_endereco: int = 0) -> int:
        """Retorna endereço ajustado pela base configurada (0 ou 1)."""
        return max(0, self.endereco - int(base_endereco))


def _fp(n, d, e, div, u, g, **k):
    return Tag(n, d, "FP", e, div, u, g, **k)


def _r4x(n, d, e, div, u, g, **k):
    return Tag(n, d, "4X", e, div, u, g, **k)


def _bit(n, d, e, b, g, **k):
    return Tag(n, d, "bit", e, 1.0, "", g, bit=b, **k)


TAGS: list[Tag] = [
    # --- Temperaturas do motor (FP, Div 10) ---
    _fp(
        "bc.temp_r", "Temperatura enrolamento R", 700, 10.0, "°C", "Temperaturas",
        historico=True, alarme_alto=85.0, faixa_min=0.0, faixa_max=120.0,
        normal_min=20.0, normal_max=75.0, prioritaria=True,
    ),
    _fp(
        "bc.temp_s", "Temperatura enrolamento S", 702, 10.0, "°C", "Temperaturas",
        historico=True, alarme_alto=85.0, faixa_min=0.0, faixa_max=120.0,
        normal_min=20.0, normal_max=75.0, prioritaria=True,
    ),
    _fp(
        "bc.temp_t", "Temperatura enrolamento T", 704, 10.0, "°C", "Temperaturas",
        historico=True, alarme_alto=85.0, faixa_min=0.0, faixa_max=120.0,
        normal_min=20.0, normal_max=75.0, prioritaria=True,
    ),
    _fp(
        "bc.temp_carc", "Temperatura da carcaça", 706, 10.0, "°C", "Temperaturas",
        historico=True, alarme_alto=80.0, faixa_min=0.0, faixa_max=110.0,
        normal_min=20.0, normal_max=70.0, prioritaria=True,
    ),

    # --- Hidráulica e mecânica prioritárias (FP) ---
    _fp(
        "bc.pit01", "Pressão de recalque (PIT-01)", 710, 1.0, "kgf/cm²", "Processo",
        historico=True, alarme_alto=3.8, faixa_min=0.0, faixa_max=5.0,
        normal_min=0.3, normal_max=3.8, prioritaria=True,
    ),
    _fp(
        "bc.fit01", "Vazão de bombeamento (FIT-01)", 712, 1.0, "m³/h", "Processo",
        historico=True, alarme_alto=12.5, faixa_min=0.0, faixa_max=15.0,
        normal_min=0.0, normal_max=12.0, prioritaria=True,
    ),
    _fp(
        "bc.lit01", "Nível tanque superior (LIT-01)", 714, 1.0, "%", "Processo",
        historico=True, alarme_alto=95.0, alarme_baixo=15.0, faixa_min=0.0, faixa_max=100.0,
        normal_min=15.0, normal_max=80.0, prioritaria=True,
    ),
    _fp(
        "bc.encoder", "Rotação do conjunto (Encoder)", 727, 1.0, "RPM", "Processo",
        historico=True, alarme_alto=1850.0, faixa_min=0.0, faixa_max=2000.0,
        normal_min=0.0, normal_max=1800.0, prioritaria=True,
    ),
    _fp(
        "bc.torque", "Torque no eixo", 1334, 1.0, "N·m", "Processo",
        historico=True, alarme_alto=22.0, faixa_min=0.0, faixa_max=30.0,
        normal_min=0.0, normal_max=20.0, prioritaria=True,
    ),

    # --- Sensores digitais de nível (Registrador 716, bits 0..4) ---
    _bit("bc.nivel_sup_alto", "Nível alto tanque superior (NA)", 716, 0, "Sensores"),
    _bit("bc.nivel_sup_baixo", "Nível baixo tanque superior (NB)", 716, 1, "Sensores"),
    _bit("bc.nivel_inf_alto", "Nível alto reservatório inferior (NA)", 716, 2, "Sensores"),
    _bit("bc.nivel_inf_baixo", "Nível baixo reservatório inferior (NB)", 716, 3, "Sensores"),
    _bit("bc.nivel_sup_muito_alto", "Nível muito alto tanque superior (NAA)", 716, 4, "Sensores"),

    # --- Elétricas (4X) ---
    _r4x(
        "bc.frequencia", "Frequência da rede", 830, 100.0, "Hz", "Elétricas",
        historico=True, faixa_min=0.0, faixa_max=70.0, normal_min=58.0, normal_max=62.0,
    ),
    _r4x(
        "bc.corrente_r", "Corrente fase R", 840, 10.0, "A", "Elétricas",
        historico=True, alarme_alto=14.0, faixa_min=0.0, faixa_max=20.0,
        normal_min=0.0, normal_max=12.0,
    ),
    _r4x(
        "bc.corrente_s", "Corrente fase S", 841, 10.0, "A", "Elétricas",
        historico=True, alarme_alto=14.0, faixa_min=0.0, faixa_max=20.0,
        normal_min=0.0, normal_max=12.0,
    ),
    _r4x(
        "bc.corrente_t", "Corrente fase T", 842, 10.0, "A", "Elétricas",
        historico=True, alarme_alto=14.0, faixa_min=0.0, faixa_max=20.0,
        normal_min=0.0, normal_max=12.0,
    ),
    _r4x("bc.corrente_n", "Corrente neutro", 843, 10.0, "A", "Elétricas", faixa_max=10.0),
    _r4x(
        "bc.corrente_media", "Corrente média", 845, 10.0, "A", "Elétricas",
        historico=True, alarme_alto=14.0, faixa_min=0.0, faixa_max=20.0,
        normal_min=0.0, normal_max=12.0,
    ),
    _r4x(
        "bc.tensao_rs", "Tensão R-S", 847, 10.0, "V", "Elétricas",
        historico=True, alarme_alto=242.0, alarme_baixo=198.0,
        faixa_min=0.0, faixa_max=450.0, normal_min=205.0, normal_max=235.0,
    ),
    _r4x(
        "bc.tensao_st", "Tensão S-T", 848, 10.0, "V", "Elétricas",
        alarme_alto=242.0, alarme_baixo=198.0,
        faixa_min=0.0, faixa_max=450.0, normal_min=205.0, normal_max=235.0,
    ),
    _r4x(
        "bc.tensao_tr", "Tensão T-R", 849, 10.0, "V", "Elétricas",
        alarme_alto=242.0, alarme_baixo=198.0,
        faixa_min=0.0, faixa_max=450.0, normal_min=205.0, normal_max=235.0,
    ),
    _r4x(
        "bc.potencia_ativa", "Potência ativa total", 855, 1.0, "W", "Elétricas",
        historico=True, faixa_min=0.0, faixa_max=10000.0, normal_min=0.0, normal_max=6000.0,
    ),
    _r4x("bc.fp_r", "Fator de potência R", 868, 1000.0, "-", "Fator de potência", faixa_max=1.0),
    _r4x("bc.fp_s", "Fator de potência S", 869, 1000.0, "-", "Fator de potência", faixa_max=1.0),
    _r4x("bc.fp_t", "Fator de potência T", 870, 1000.0, "-", "Fator de potência", faixa_max=1.0),
    _r4x(
        "bc.fp_total", "Fator de potência total", 871, 1000.0, "-", "Fator de potência",
        historico=True, alarme_baixo=0.75, faixa_min=0.0, faixa_max=1.0,
        normal_min=0.80, normal_max=1.0,
    ),

    # --- Demanda (4X, Div 10, kW) ---
    _r4x("bc.demanda_ant", "Demanda anterior", 1204, 10.0, "kW", "Demanda", faixa_max=15.0),
    _r4x(
        "bc.demanda_atual", "Demanda atual", 1205, 10.0, "kW", "Demanda",
        historico=True, faixa_max=15.0, normal_min=0.0, normal_max=10.0,
    ),
    _r4x("bc.demanda_media", "Demanda média", 1206, 10.0, "kW", "Demanda", faixa_max=15.0),
    _r4x("bc.demanda_pico", "Demanda de pico", 1207, 10.0, "kW", "Demanda", faixa_max=15.0),
    _r4x("bc.demanda_prev", "Demanda prevista", 1208, 10.0, "kW", "Demanda", faixa_max=15.0),

    # --- Retornos e comandos de acionamento ---
    _r4x("bc.ats48_status", "Status Soft-Start (ATS48)", 886, 1.0, "-", "Acionamento", faixa_max=2.0),
    _r4x("bc.atv31_status", "Status Inversor (ATV31)", 888, 1.0, "-", "Acionamento", faixa_max=2.0),
    _r4x("bc.tesys_status", "Status Partida Direta (TESYS)", 890, 1.0, "-", "Acionamento", faixa_max=2.0),
    _r4x("bc.indica_driver", "Retorno seleção de partida", 1216, 1.0, "-", "Acionamento", faixa_max=3.0),

    _r4x(
        "bc.atv31_cmd", "Comando Inversor (ATV31)", 1312, 1.0, "-", "Comandos",
        acesso="RW", faixa_max=2.0,
    ),
    _r4x(
        "bc.atv31_velocidade", "Frequência Inversor (ATV31)", 1313, 10.0, "Hz", "Comandos",
        acesso="RW", historico=True, faixa_min=0.0, faixa_max=60.0,
        normal_min=0.0, normal_max=60.0,
    ),
    _r4x(
        "bc.atv31_acc", "Rampa aceleração Inversor", 1314, 1.0, "s", "Comandos",
        acesso="RW", faixa_min=10.0, faixa_max=60.0,
    ),
    _r4x(
        "bc.atv31_dcc", "Rampa desaceleração Inversor", 1315, 1.0, "s", "Comandos",
        acesso="RW", faixa_min=10.0, faixa_max=60.0,
    ),
    _r4x(
        "bc.ats48_cmd", "Comando Soft-Start (ATS48)", 1316, 1.0, "-", "Comandos",
        acesso="RW", faixa_max=2.0,
    ),
    _r4x(
        "bc.tesys_cmd", "Comando Partida Direta (TESYS)", 1319, 1.0, "-", "Comandos",
        acesso="RW", faixa_max=2.0,
    ),
    _r4x(
        "bc.sel_driver", "Seleção de partida", 1324, 1.0, "-", "Comandos",
        acesso="RW", faixa_min=1.0, faixa_max=3.0,
    ),
    _bit("bc.motor_status", "Estado motor (Reg 1328 bit 6)", 1328, 6, "Acionamento"),
]

TAGS_POR_NOME: dict[str, Tag] = {t.nome: t for t in TAGS}
TAGS_HISTORICO: list[Tag] = [t for t in TAGS if t.historico]


def agrupar_blocos(
    tags: list[Tag] = TAGS,
    base_endereco: int = 0,
    max_gap: int = 0,
    max_regs: int = 100,
) -> list[tuple[int, int]]:
    """Agrupa endereços próximos em blocos contíguos [(inicio_modbus, quantidade)]."""
    blocos: list[list[int]] = []
    for t in sorted(tags, key=lambda x: x.endereco_modbus(base_endereco)):
        ini = t.endereco_modbus(base_endereco)
        fim = ini + t.n_regs
        if blocos and ini <= blocos[-1][1] + max_gap and fim - blocos[-1][0] <= max_regs:
            blocos[-1][1] = max(blocos[-1][1], fim)
        else:
            blocos.append([ini, fim])
    return [(i, f - i) for i, f in blocos]


def decodificar(
    tag: Tag,
    mapa: dict[int, int],
    base_endereco: int = 0,
    ordem_float: str = "big",
) -> Optional[float]:
    """Decodifica valor em unidade de engenharia a partir de {addr_modbus: uint16}."""
    addr = tag.endereco_modbus(base_endereco)
    try:
        if tag.tipo == "FP":
            w0, w1 = mapa[addr], mapa[addr + 1]
            raw = ((w1 << 16) | w0) if ordem_float == "little" else ((w0 << 16) | w1)
            val = struct.unpack(">f", struct.pack(">I", raw))[0]
            if not math.isfinite(val) or abs(val) > 1e7:
                return None
            return val / tag.div
        palavra = mapa[addr]
        if tag.tipo == "bit":
            return float((palavra >> int(tag.bit or 0)) & 1)
        return palavra / tag.div
    except KeyError:
        return None


def codificar(tag: Tag, valor_engenharia: float, ordem_float: str = "big") -> list[int]:
    """Codifica valor de engenharia (bruto = valor * Div) em lista de uint16."""
    bruto = float(valor_engenharia) * tag.div
    if tag.tipo == "FP":
        raw = struct.unpack(">I", struct.pack(">f", bruto))[0]
        hi, lo = (raw >> 16) & 0xFFFF, raw & 0xFFFF
        return [lo, hi] if ordem_float == "little" else [hi, lo]
    return [max(0, min(65535, int(round(bruto))))]


def estado_alarme(tag: Tag, valor: Optional[float]) -> str:
    """Retorna '', 'ALTO' ou 'BAIXO'."""
    if valor is None:
        return ""
    if tag.alarme_alto is not None and valor >= tag.alarme_alto:
        return "ALTO"
    if tag.alarme_baixo is not None and valor <= tag.alarme_baixo:
        return "BAIXO"
    return ""
