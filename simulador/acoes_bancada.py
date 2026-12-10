"""Ações customizadas e dinâmica sintética para pymodbus.simulator (PyModbus 3.11.1).

Compatível tanto com `ModbusSimulatorContext` quanto com `pymodbus.simulator`
(`--custom_actions_module simulador.acoes_bancada`).
"""
from __future__ import annotations

import math
import random
import struct
import threading
import time
from collections import deque
from dataclasses import dataclass, field


@dataclass
class EstadoSimuladorBancada:
    modo: str = "dinamico"          # "dinamico" | "sequencia" | "manual"
    falha_sobretemp: bool = False
    falha_retorno: bool = False
    falha_nivel_alto: bool = False
    falha_nivel_baixo_inf: bool = False

    # Estados físicos contínuos
    freq_atual_hz: float = 0.0
    rotacao_rpm: float = 0.0
    torque_nm: float = 0.0
    vazao_m3h: float = 0.0
    pressao_kgf: float = 0.25
    nivel_sup_pct: float = 45.0
    nivel_inf_pct: float = 65.0
    demanda_consumo_m3h: float = 5.2
    temp_amb_c: float = 26.0
    temp_r: float = 26.5
    temp_s: float = 26.8
    temp_t: float = 26.2
    temp_carc: float = 25.5
    potencia_w: float = 0.0
    demanda_atual_kw: float = 0.0
    demanda_ant_kw: float = 0.0
    demanda_pico_kw: float = 0.0
    demanda_hist: deque = field(default_factory=lambda: deque(maxlen=30))

    ultimo_tick: float = field(default_factory=time.monotonic)
    t_inicio: float = field(default_factory=time.monotonic)


_ESTADO = EstadoSimuladorBancada()
_LOCK = threading.Lock()


def _set_u16(registers, addr: int, valor: int) -> None:
    registers[addr].value = max(0, min(65535, int(round(valor))))


def _set_f32(registers, addr: int, valor: float) -> None:
    packed = struct.pack(">f", float(valor))
    hi, lo = struct.unpack(">HH", packed)
    registers[addr].value = hi
    registers[addr + 1].value = lo


def obter_estado() -> EstadoSimuladorBancada:
    return _ESTADO


def definir_modo(modo: str) -> None:
    with _LOCK:
        if modo in ("dinamico", "sequencia", "manual"):
            _ESTADO.modo = modo


def definir_falha(nome: str, ativo: bool) -> None:
    with _LOCK:
        if nome == "sobretemp":
            _ESTADO.falha_sobretemp = ativo
        elif nome == "retorno":
            _ESTADO.falha_retorno = ativo
        elif nome == "nivel_alto":
            _ESTADO.falha_nivel_alto = ativo
        elif nome == "nivel_baixo_inf":
            _ESTADO.falha_nivel_baixo_inf = ativo
        elif nome == "limpar":
            _ESTADO.falha_sobretemp = False
            _ESTADO.falha_retorno = False
            _ESTADO.falha_nivel_alto = False
            _ESTADO.falha_nivel_baixo_inf = False


def definir_demanda_consumo(m3h: float) -> None:
    with _LOCK:
        _ESTADO.demanda_consumo_m3h = max(0.0, min(15.0, float(m3h)))


def passo_simulacao(registers, forcar_dt: float | None = None) -> None:
    """Atualiza registradores Modbus com a resposta dinâmica ou sinais sintéticos."""
    with _LOCK:
        agora = time.monotonic()
        if forcar_dt is None:
            dt = agora - _ESTADO.ultimo_tick
            if dt < 0.08:
                return
            dt = min(dt, 1.0)
        else:
            dt = float(forcar_dt)
        _ESTADO.ultimo_tick = agora
        e = _ESTADO

        if e.modo == "manual":
            # Modo manual: mantém valores ajustados e apenas reflete seleção básica
            sel = int(registers[1324].value)
            _set_u16(registers, 1216, sel if not e.falha_retorno else 0)
            return

        # 1. Leitura dos comandos escritos pelo supervisório
        sel_driver = int(registers[1324].value)
        atv31_cmd = int(registers[1312].value)
        atv31_vel_sp = max(0.0, min(60.0, registers[1313].value / 10.0))
        atv31_acc = max(10, min(60, int(registers[1314].value) or 15))
        atv31_dcc = max(10, min(60, int(registers[1315].value) or 15))
        ats48_cmd = int(registers[1316].value)
        tesys_cmd = int(registers[1319].value)

        # Reset (2) limpa comandos após reconhecimento
        if atv31_cmd == 2:
            _set_u16(registers, 1312, 0)
            atv31_cmd = 0
        if ats48_cmd == 2:
            _set_u16(registers, 1316, 0)
            ats48_cmd = 0
        if tesys_cmd == 2:
            _set_u16(registers, 1319, 0)
            tesys_cmd = 0

        # 2. Modo sequência predefinida (gera sinais sintéticos cíclicos para tendências)
        t_rel = agora - e.t_inicio
        if e.modo == "sequencia":
            sel_driver = 2
            _set_u16(registers, 1324, 2)
            _set_u16(registers, 1312, 1)
            atv31_cmd = 1
            atv31_vel_sp = 35.0 + 20.0 * math.sin(t_rel * 0.35)

        # 3. Lógica de partida e intertravamento
        cmd_map = {1: ats48_cmd, 2: atv31_cmd, 3: tesys_cmd}
        cmd_ativo = cmd_map.get(sel_driver, 0) == 1

        # Retorno de driver e status de partida (com suporte a falha de retorno injetada)
        if e.falha_retorno:
            _set_u16(registers, 1216, 0)
            _set_u16(registers, 886, 0)
            _set_u16(registers, 888, 0)
            _set_u16(registers, 890, 0)
            ligada = False
            freq_alvo = 0.0
        else:
            _set_u16(registers, 1216, sel_driver)
            ligada = cmd_ativo and (not e.falha_nivel_baixo_inf) and (not e.falha_nivel_alto)
            _set_u16(registers, 886, 1 if (ligada and sel_driver == 1) else 0)
            _set_u16(registers, 888, 1 if (ligada and sel_driver == 2) else 0)
            _set_u16(registers, 890, 1 if (ligada and sel_driver == 3) else 0)
            if not ligada:
                freq_alvo = 0.0
            elif sel_driver == 2:
                freq_alvo = atv31_vel_sp
            else:
                freq_alvo = 60.0

        # Motor status bit 6 em 1328: 0 = rodando, 1 = parado (planilha)
        reg_1328 = int(registers[1328].value)
        if ligada and e.freq_atual_hz > 1.0:
            reg_1328 &= ~(1 << 6)
        else:
            reg_1328 |= (1 << 6)
        _set_u16(registers, 1328, reg_1328)

        # 4. Rampa de frequência do conjunto
        if sel_driver == 2:
            taxa_subida = 60.0 / atv31_acc
            taxa_descida = 60.0 / atv31_dcc
        elif sel_driver == 1:
            taxa_subida = 15.0
            taxa_descida = 15.0
        else:
            taxa_subida = 120.0
            taxa_descida = 60.0

        if e.freq_atual_hz < freq_alvo:
            e.freq_atual_hz = min(freq_alvo, e.freq_atual_hz + taxa_subida * dt)
        elif e.freq_atual_hz > freq_alvo:
            e.freq_atual_hz = max(freq_alvo, e.freq_atual_hz - taxa_descida * dt)

        razao = e.freq_atual_hz / 60.0

        # 5. Grandezas mecânicas e hidráulicas
        e.rotacao_rpm = max(0.0, 1750.0 * razao + (random.uniform(-4.0, 4.0) if razao > 0.02 else 0.0))
        if razao > 0.02:
            vazao_alvo = max(0.0, 12.2 * razao - 0.5)
            pressao_alvo = 0.25 + 3.4 * (razao ** 1.7)
            e.torque_nm = max(0.0, 2.5 + 14.5 * (razao ** 1.3) + random.uniform(-0.15, 0.15))
        else:
            vazao_alvo = 0.0
            pressao_alvo = 0.25
            e.torque_nm = 0.0

        e.vazao_m3h += (vazao_alvo - e.vazao_m3h) * min(1.0, 2.5 * dt)
        if e.vazao_m3h > 0.01:
            e.vazao_m3h = max(0.0, e.vazao_m3h + random.uniform(-0.04, 0.04))
        e.pressao_kgf += (pressao_alvo - e.pressao_kgf) * min(1.0, 2.5 * dt)

        # Dinâmica de nível (%): tanque superior recebe fit01 e perde demanda_consumo_m3h
        # Constante de escala: 1 m³/h líquido altera ~0.35 %/s para tornar os ensaios observáveis
        if e.falha_nivel_alto:
            e.nivel_sup_pct = 96.5
        else:
            balanco_m3h = e.vazao_m3h - e.demanda_consumo_m3h
            e.nivel_sup_pct = max(2.0, min(98.0, e.nivel_sup_pct + balanco_m3h * 0.35 * dt))

        if e.falha_nivel_baixo_inf:
            e.nivel_inf_pct = 10.0
        else:
            e.nivel_inf_pct = max(12.0, min(95.0, e.nivel_inf_pct - balanco_m3h * 0.25 * dt))

        # Bits do registrador 716 (bit 1 e 3 são ativos em 0 / NF)
        bits_716 = 0
        if e.nivel_sup_pct >= 80.0:
            bits_716 |= (1 << 0)     # sup_alto
        if e.nivel_sup_pct > 15.0:
            bits_716 |= (1 << 1)     # normal (0 = sup_baixo ativo)
        if e.nivel_inf_pct >= 80.0:
            bits_716 |= (1 << 2)     # inf_alto
        if e.nivel_inf_pct > 15.0:
            bits_716 |= (1 << 3)     # normal (0 = inf_baixo ativo)
        if e.nivel_sup_pct >= 95.0:
            bits_716 |= (1 << 4)     # sup_muito_alto (NAA)

        # 6. Grandezas elétricas
        v_rs = 220.0 + random.uniform(-0.6, 0.6)
        v_st = 220.4 + random.uniform(-0.6, 0.6)
        v_tr = 219.7 + random.uniform(-0.6, 0.6)
        v_med = (v_rs + v_st + v_tr) / 3.0

        if razao > 0.02:
            i_base = 1.8 + 9.2 * (razao ** 1.5)
            i_r = max(0.0, i_base + random.uniform(-0.1, 0.1))
            i_s = max(0.0, i_base * 1.01 + random.uniform(-0.1, 0.1))
            i_t = max(0.0, i_base * 0.99 + random.uniform(-0.1, 0.1))
            i_n = round(abs(i_r - i_s) + 0.1, 1)
            i_med = (i_r + i_s + i_t) / 3.0
            fp_base = 0.84 + 0.10 * min(1.0, razao)
            fp_r = min(0.99, fp_base + random.uniform(-0.005, 0.005))
            fp_s = min(0.99, fp_base + random.uniform(-0.005, 0.005))
            fp_t = min(0.99, fp_base + random.uniform(-0.005, 0.005))
            fp_tot = (fp_r + fp_s + fp_t) / 3.0
        else:
            i_r = i_s = i_t = i_n = i_med = 0.0
            fp_r = fp_s = fp_t = fp_tot = 0.0

        e.potencia_w = math.sqrt(3.0) * v_med * i_med * fp_tot
        e.demanda_ant_kw = e.demanda_atual_kw
        e.demanda_atual_kw = e.potencia_w / 1000.0
        e.demanda_hist.append(e.demanda_atual_kw)
        dem_media = sum(e.demanda_hist) / len(e.demanda_hist)
        e.demanda_pico_kw = max(e.demanda_pico_kw, e.demanda_atual_kw)
        dem_prev = e.demanda_atual_kw * 1.03

        # 7. Temperaturas (°C; armazenadas com Div 10 em float32)
        alvo_enrol = 93.0 if e.falha_sobretemp else (e.temp_amb_c + i_med * 3.6)
        alvo_carc = e.temp_amb_c + max(0.0, (alvo_enrol - e.temp_amb_c) * 0.65)
        tau = min(1.0, 0.15 * dt)
        e.temp_r += (alvo_enrol - e.temp_r) * tau
        e.temp_s += (alvo_enrol + 0.5 - e.temp_s) * tau
        e.temp_t += (alvo_enrol - 0.3 - e.temp_t) * tau
        e.temp_carc += (alvo_carc - e.temp_carc) * tau

        # 8. Atualiza todos os Holding Registers no datastore
        _set_f32(registers, 700, e.temp_r * 10.0)
        _set_f32(registers, 702, e.temp_s * 10.0)
        _set_f32(registers, 704, e.temp_t * 10.0)
        _set_f32(registers, 706, e.temp_carc * 10.0)
        _set_f32(registers, 710, e.pressao_kgf)
        _set_f32(registers, 712, e.vazao_m3h)
        _set_f32(registers, 714, e.nivel_sup_pct)
        _set_u16(registers, 716, bits_716)
        _set_f32(registers, 727, e.rotacao_rpm)
        _set_f32(registers, 1334, e.torque_nm)

        _set_u16(registers, 830, 6000)
        _set_u16(registers, 840, i_r * 10.0)
        _set_u16(registers, 841, i_s * 10.0)
        _set_u16(registers, 842, i_t * 10.0)
        _set_u16(registers, 843, i_n * 10.0)
        _set_u16(registers, 845, i_med * 10.0)
        _set_u16(registers, 847, v_rs * 10.0)
        _set_u16(registers, 848, v_st * 10.0)
        _set_u16(registers, 849, v_tr * 10.0)
        _set_u16(registers, 855, e.potencia_w)
        _set_u16(registers, 868, fp_r * 1000.0)
        _set_u16(registers, 869, fp_s * 1000.0)
        _set_u16(registers, 870, fp_t * 1000.0)
        _set_u16(registers, 871, fp_tot * 1000.0)

        _set_u16(registers, 1204, e.demanda_ant_kw * 10.0)
        _set_u16(registers, 1205, e.demanda_atual_kw * 10.0)
        _set_u16(registers, 1206, dem_media * 10.0)
        _set_u16(registers, 1207, e.demanda_pico_kw * 10.0)
        _set_u16(registers, 1208, dem_prev * 10.0)


def acao_simular_planta(registers, _inx, _cell, **_parameters) -> None:
    """Hook chamado pelo pymodbus.simulator ao ler o registrador 700."""
    passo_simulacao(registers)


custom_actions_dict = {
    "simular_planta": acao_simular_planta,
}
