"""
Motor do Simulador Modbus TCP - Bancada de Bombeamento (ENE118 / UFJF)
Compatível com Python 3.10+ e PyModbus 3.x (incluindo pymodbus.simulator).
Implementa o mapa completo de tags da bancada:
  - Hidráulica: pit01 (710), fit01 (712), lit01 (714), nivel_bits (716)
  - Térmica:    temp_enrol_r/s/t (700..704), temp_carcaca (706) — FLOAT32 (div 10)
  - Elétrica:   freq_rede (830), correntes (840..845), tensões (847..849), FP (868..871), demanda (1204..1208)
  - Comandos:   sel_driver (1324), indica_driver (1216), ATS48/ATV31/TESYS
"""

from __future__ import annotations

import asyncio
import datetime
import json
import math
import os
import random
import struct
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any

import pymodbus
from pymodbus.datastore import (
    ModbusDeviceContext,
    ModbusSequentialDataBlock,
    ModbusServerContext,
)
from pymodbus.server import ModbusTcpServer

# Mapa de endereços Holding Registers (4X) consolidado de todos os módulos
TAGS_MAP = [
    # (endereco, nome, tipo, escala, unidade, acesso, categoria)
    (700, "temp_enrol_r", "FLOAT32", 10.0, "°C", "R", "Temperatura"),
    (702, "temp_enrol_s", "FLOAT32", 10.0, "°C", "R", "Temperatura"),
    (704, "temp_enrol_t", "FLOAT32", 10.0, "°C", "R", "Temperatura"),
    (706, "temp_carcaca", "FLOAT32", 10.0, "°C", "R", "Temperatura"),
    (710, "pit01", "FLOAT32", 1.0, "kgf/cm²", "R", "Hidráulica"),
    (712, "fit01", "FLOAT32", 1.0, "m³/h", "R", "Hidráulica"),
    (714, "lit01", "FLOAT32", 1.0, "%", "R", "Hidráulica"),
    (716, "nivel_bits", "BITMASK", 1.0, "bits", "R", "Hidráulica"),
    (830, "freq_rede", "UINT16", 100.0, "Hz", "R", "Elétrica"),
    (840, "corrente_r", "UINT16", 10.0, "A", "R", "Elétrica"),
    (841, "corrente_s", "UINT16", 10.0, "A", "R", "Elétrica"),
    (842, "corrente_t", "UINT16", 10.0, "A", "R", "Elétrica"),
    (843, "corrente_n", "UINT16", 10.0, "A", "R", "Elétrica"),
    (845, "corrente_media", "UINT16", 10.0, "A", "R", "Elétrica"),
    (847, "tensao_rs", "UINT16", 10.0, "V", "R", "Elétrica"),
    (848, "tensao_st", "UINT16", 10.0, "V", "R", "Elétrica"),
    (849, "tensao_tr", "UINT16", 10.0, "V", "R", "Elétrica"),
    (868, "fp_r", "UINT16", 1000.0, "FP", "R", "Potência"),
    (869, "fp_s", "UINT16", 1000.0, "FP", "R", "Potência"),
    (870, "fp_t", "UINT16", 1000.0, "FP", "R", "Potência"),
    (871, "fp_total", "UINT16", 1000.0, "FP", "R", "Potência"),
    (886, "ats48_status", "UINT16", 1.0, "bool", "R", "Acionamento"),
    (888, "atv31_status", "UINT16", 1.0, "bool", "R", "Acionamento"),
    (890, "tesys_status", "UINT16", 1.0, "bool", "R", "Acionamento"),
    (1204, "demanda_anterior", "UINT16", 10.0, "kW", "R", "Demanda"),
    (1205, "demanda_atual", "UINT16", 10.0, "kW", "R", "Demanda"),
    (1206, "demanda_media", "UINT16", 10.0, "kW", "R", "Demanda"),
    (1207, "demanda_pico", "UINT16", 10.0, "kW", "R", "Demanda"),
    (1208, "demanda_prevista", "UINT16", 10.0, "kW", "R", "Demanda"),
    (1216, "indica_driver", "UINT16", 1.0, "cod", "R", "Acionamento"),
    (1312, "atv31_cmd", "UINT16", 1.0, "cmd", "R/W", "Comando"),
    (1313, "atv31_vel", "UINT16", 10.0, "Hz", "R/W", "Comando"),
    (1314, "atv31_acc", "UINT16", 1.0, "s", "R/W", "Comando"),
    (1315, "atv31_dcc", "UINT16", 1.0, "s", "R/W", "Comando"),
    (1316, "ats48_cmd", "UINT16", 1.0, "cmd", "R/W", "Comando"),
    (1319, "tesys_cmd", "UINT16", 1.0, "cmd", "R/W", "Comando"),
    (1324, "sel_driver", "UINT16", 1.0, "cod", "R/W", "Comando"),
]

DRIVER_NOMES = {
    0: "NENHUM",
    1: "SOFT-START (ATS48)",
    2: "INVERSOR (ATV31)",
    3: "PARTIDA DIRETA (TESYS)",
}


@dataclass
class AlarmeISA101:
    codigo: str
    prioridade: int  # 1 = Crítico (Vermelho), 2 = Alerta (Âmbar)
    mensagem: str
    ativo: bool = False
    reconhecido: bool = False


@dataclass
class EstadoPlanta:
    # Conexão do servidor
    servidor_ativo: bool = False
    host: str = "127.0.0.1"
    porta: int = 5020
    pymodbus_versao: str = pymodbus.__version__

    # Modo de geração: "DINAMICO", "MANUAL", "SEQUENCIA"
    modo_simulacao: str = "DINAMICO"

    # Comandos solicitados (lidos dos registradores escritos pelo supervisório)
    sel_driver: int = 1
    ats48_cmd: int = 0
    atv31_cmd: int = 0
    tesys_cmd: int = 0
    atv31_vel_sp: float = 30.0
    atv31_acc: int = 15
    atv31_dcc: int = 15

    # Retornos confirmados pelo CLP simulado
    indica_driver: int = 1
    ats48_status: int = 0
    atv31_status: int = 0
    tesys_status: int = 0
    bomba_ligada: bool = False
    freq_atual_hz: float = 0.0
    freq_rede_hz: float = 60.0

    # Grandezas hidráulicas (Reg 710..716)
    pressao_pit01: float = 0.42       # kgf/cm²
    vazao_fit01: float = 0.0          # m³/h
    nivel_tanque: float = 45.0        # % (Tanque Superior - LIT01)
    nivel_inferior: float = 60.0      # % (Reservatório Inferior)
    nivel_bits: int = 10              # Reg 716 (0b00001010 = estado normal)
    sup_muito_alto: bool = False
    sup_alto: bool = False
    sup_baixo: bool = False
    inf_alto: bool = False
    inf_baixo: bool = False

    # Grandezas elétricas e térmicas
    tensao_rs: float = 220.0
    tensao_st: float = 220.5
    tensao_tr: float = 219.8
    tensao_media: float = 220.1

    corrente_r: float = 0.0
    corrente_s: float = 0.0
    corrente_t: float = 0.0
    corrente_n: float = 0.0
    corrente_media: float = 0.0

    fp_r: float = 0.0
    fp_s: float = 0.0
    fp_t: float = 0.0
    fp_total: float = 0.0

    demanda_anterior: float = 0.0
    demanda_atual: float = 0.0
    demanda_media: float = 0.0
    demanda_pico: float = 0.0
    demanda_prevista: float = 0.0

    temp_r: float = 28.0
    temp_s: float = 28.5
    temp_t: float = 27.8
    temp_carcaca: float = 26.5

    # Ajustes manuais / perturbações (Nível 2)
    manual_tensao_v: float = 220.0
    manual_carga_pct: float = 65.0
    manual_temp_amb_c: float = 26.0
    manual_consumo_m3h: float = 5.0

    # Injeção de falhas (Validação)
    falha_sobretemperatura: bool = False
    falha_sobrecorrente: bool = False
    falha_subtensao: bool = False
    falha_retorno_clp: bool = False
    falha_nivel_alto: bool = False

    # Alarmes ISA-101
    alarmes: dict[str, AlarmeISA101] = field(default_factory=dict)


def int32_to_regs(valor: int) -> list[int]:
    """Converte inteiro signed 32-bit em 2 registradores 16-bit Big-Endian."""
    packed = struct.pack(">i", int(valor))
    hi, lo = struct.unpack(">HH", packed)
    return [hi, lo]


def float32_to_regs(valor: float) -> list[int]:
    """Converte float IEEE 754 (32-bit) em 2 registradores 16-bit Big-Endian."""
    packed = struct.pack(">f", float(valor))
    hi, lo = struct.unpack(">HH", packed)
    return [hi, lo]


def regs_to_float32(regs: list[int]) -> float:
    """Converte 2 registradores 16-bit Big-Endian em float IEEE 754 (32-bit)."""
    packed = struct.pack(">HH", int(regs[0]) & 0xFFFF, int(regs[1]) & 0xFFFF)
    val = struct.unpack(">f", packed)[0]
    return val if math.isfinite(val) else 0.0


class SimuladorBombeamentoEngine:
    """Gerencia o servidor Modbus TCP e o loop físico/sintético em background."""

    def __init__(self, json_path: str | None = None):
        self.json_path = json_path or os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "simulador_setup.json"
        )
        self.estado = EstadoPlanta()
        self._init_alarmes()

        self._lock = threading.RLock()
        self.logs: deque[str] = deque(maxlen=60)
        self._demanda_hist: deque[float] = deque(maxlen=30)
        self._ultimo_cmd_snapshot: dict[str, int] = {}
        self._t0 = time.monotonic()
        self._last_step = time.monotonic()
        self._pico_partida_timer = 0.0

        # Datastore Modbus (Holding Registers 0..1499)
        self._hr_block = ModbusSequentialDataBlock(1, [0] * 1500)
        self._store = ModbusDeviceContext(
            hr=self._hr_block,
            ir=ModbusSequentialDataBlock(1, [0] * 100),
            co=ModbusSequentialDataBlock(1, [0] * 100),
            di=ModbusSequentialDataBlock(1, [0] * 100),
        )
        self._context = ModbusServerContext(devices=self._store, single=True)
        self._carregar_json_inicial()

        # Controle do servidor asyncio em thread dedicada
        self._server_thread: threading.Thread | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._server: ModbusTcpServer | None = None

        # Loop de simulação física/CLP
        self._sim_running = True
        self._sim_thread = threading.Thread(
            target=self._loop_simulacao, daemon=True)
        self._sim_thread.start()

    def _init_alarmes(self):
        self.estado.alarmes = {
            "COMM_OFF": AlarmeISA101("COMM_OFF", 1, "Servidor Modbus TCP Parado (Sem Comunicação)"),
            "OVER_TEMP": AlarmeISA101("OVER_TEMP", 1, "Sobretemperatura Enrolamento (> 85 °C)"),
            "OVER_CURR": AlarmeISA101("OVER_CURR", 1, "Sobrecorrente no Motor (> 14.0 A)"),
            "VOLT_DEV": AlarmeISA101("VOLT_DEV", 2, "Desvio de Tensão da Rede (Fora 205-235 V)"),
            "CMD_MISMATCH": AlarmeISA101("CMD_MISMATCH", 1, "Divergência Comando vs. Retorno do CLP"),
            "HIGH_LEVEL": AlarmeISA101("HIGH_LEVEL", 1, "Nível Muito Alto Tanque Superior (NAA >= 95%)"),
            "LOW_LEVEL_INF": AlarmeISA101("LOW_LEVEL_INF", 1, "Nível Crítico Reservatório Inferior (NB <= 15%)"),
        }

    def _carregar_json_inicial(self):
        if not os.path.exists(self.json_path):
            self.registrar_log(
                "Aviso: simulador_setup.json não encontrado; usando defaults.")
            return
        try:
            with open(self.json_path, "r", encoding="utf-8") as f:
                cfg = json.load(f)

            srv = cfg.get("server_list", {}).get("server", {})
            self.estado.host = srv.get("host", "127.0.0.1")
            self.estado.porta = int(srv.get("port", 5020))

            dev = cfg.get("device_list", {}).get("device", {})
            for item in dev.get("uint16", []):
                self._write_hr(int(item["addr"]), [int(item["value"])])
            for item in dev.get("uint32", []):
                addr = item["addr"][0] if isinstance(
                    item["addr"], list) else int(item["addr"])
                self._write_hr(addr, int32_to_regs(int(item["value"])))
            for item in dev.get("float32", []):
                addr = item["addr"][0] if isinstance(
                    item["addr"], list) else int(item["addr"])
                self._write_hr(addr, float32_to_regs(float(item["value"])))

            self.registrar_log(
                f"Configuração carregada: {os.path.basename(self.json_path)}")
        except Exception as e:
            self.registrar_log(f"Erro ao ler JSON: {e}")

    def _get_active_simcore(self):
        try:
            from pymodbus.server.base import ModbusBaseServer
            srv = getattr(ModbusBaseServer, "active_server", None)
            if srv is not None and getattr(srv, "loop", None) and srv.loop.is_running():
                ctx = getattr(srv, "context", None)
                if ctx is not None and hasattr(ctx, "async_getValues"):
                    raw_ids = getattr(ctx, "device_ids", None)
                    ids = list(raw_ids() if callable(
                        raw_ids) else (raw_ids or ()))
                    if not ids and isinstance(getattr(ctx, "devices", None), dict):
                        ids = list(ctx.devices.keys())
                    dev_id = ids[0] if ids else 0
                    return srv.loop, ctx, dev_id
        except Exception:
            pass
        return None, None, 0

    def _get_simdata_values(self):
        sd = getattr(self._hr_block, "simdata", None)
        if isinstance(sd, (list, tuple)) and sd:
            sd = sd[0]
        vals = getattr(sd, "values", None) if sd is not None else None
        if vals is None:
            vals = getattr(self._hr_block, "values", None)
        return vals if isinstance(vals, list) else None

    def _read_hr(self, addr: int, count: int = 1) -> list[int]:
        addr = int(addr)
        count = int(count)
        loop, ctx, dev_id = self._get_active_simcore()
        if loop is not None:
            try:
                fut = asyncio.run_coroutine_threadsafe(
                    ctx.async_getValues(dev_id, 3, addr, count), loop
                )
                res = fut.result(timeout=1.0)
                if isinstance(res, (list, tuple)):
                    out = [int(v) for v in res]
                    if len(out) < count:
                        out.extend([0] * (count - len(out)))
                    return out[:count]
            except Exception:
                pass
        vals = self._get_simdata_values()
        if vals is not None:
            start = max(0, addr)
            end = min(len(vals), start + count)
            out = [int(v) for v in vals[start:end]]
            if len(out) < count:
                out.extend([0] * (count - len(out)))
            return out
        return [0] * count

    def _write_hr(self, addr: int, values: list[int]):
        addr = int(addr)
        vals = [int(v) & 0xFFFF for v in values]
        loop, ctx, dev_id = self._get_active_simcore()
        if loop is not None:
            async def _do_write():
                for fc in (16, 3, 6):
                    try:
                        res = await ctx.async_setValues(dev_id, fc, addr, vals)
                        if res is None:
                            return True
                    except Exception:
                        continue
                return False
            try:
                fut = asyncio.run_coroutine_threadsafe(_do_write(), loop)
                if fut.result(timeout=1.0):
                    return
            except Exception:
                pass
        buf = self._get_simdata_values()
        if buf is not None:
            start = max(0, addr)
            for i, v in enumerate(vals):
                idx = start + i
                if idx < len(buf):
                    buf[idx] = v

    def registrar_log(self, msg: str):
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        with self._lock:
            self.logs.appendleft(f"[{ts}] {msg}")

    # --- Controle do Servidor Modbus TCP ---

    def iniciar_servidor(self, host: str | None = None, porta: int | None = None) -> tuple[bool, str]:
        if self.estado.servidor_ativo:
            return True, "Servidor já está ativo."

        if host:
            self.estado.host = host.strip()
        if porta is not None:
            self.estado.porta = int(porta)

        pronto = threading.Event()
        erro_box: list[str] = []

        def _runner():
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            self._loop = loop

            async def _start():
                try:
                    self._server = ModbusTcpServer(
                        context=self._context,
                        address=(self.estado.host, self.estado.porta),
                    )
                    self.estado.servidor_ativo = True
                    pronto.set()
                    await self._server.serve_forever()
                except Exception as exc:
                    erro_box.append(str(exc))
                    self.estado.servidor_ativo = False
                    pronto.set()

            try:
                loop.run_until_complete(_start())
            finally:
                self.estado.servidor_ativo = False
                loop.close()

        self._server_thread = threading.Thread(target=_runner, daemon=True)
        self._server_thread.start()
        pronto.wait(timeout=3.0)

        if erro_box:
            self.registrar_log(f"Falha ao iniciar servidor: {erro_box[0]}")
            return False, f"Erro: {erro_box[0]}"

        self.registrar_log(
            f"Servidor Modbus TCP iniciado em {self.estado.host}:{self.estado.porta}"
        )
        return True, f"ONLINE ({self.estado.host}:{self.estado.porta})"

    def parar_servidor(self):
        if not self.estado.servidor_ativo:
            return
        if self._loop and self._server:
            try:
                fut = asyncio.run_coroutine_threadsafe(
                    self._server.shutdown(), self._loop)
                fut.result(timeout=2.0)
            except Exception:
                pass
        self.estado.servidor_ativo = False
        self.registrar_log(
            "Servidor Modbus TCP PARADO (simulação de perda de comunicação)")

    def encerrar(self):
        self._sim_running = False
        self.parar_servidor()

    # --- Gestão de Alarmes ISA-101 ---

    def reconhecer_alarmes(self):
        with self._lock:
            for alarme in self.estado.alarmes.values():
                if alarme.ativo:
                    alarme.reconhecido = True
        self.registrar_log("Alarmes ativos reconhecidos pelo operador.")

    def resetar_falhas(self):
        with self._lock:
            self.estado.falha_sobretemperatura = False
            self.estado.falha_sobrecorrente = False
            self.estado.falha_subtensao = False
            self.estado.falha_retorno_clp = False
            self.estado.falha_nivel_alto = False
            if self.estado.nivel_tanque >= 95.0:
                self.estado.nivel_tanque = 75.0
                self.estado.nivel_inferior = 30.0
        self.registrar_log("Todas as falhas injetadas foram removidas.")

    def _atualizar_alarme(self, codigo: str, condicao: bool):
        al = self.estado.alarmes[codigo]
        if condicao and not al.ativo:
            al.ativo = True
            al.reconhecido = False
            self.registrar_log(
                f"ALARME [P{al.prioridade}] ATIVO: {al.mensagem}")
        elif not condicao and al.ativo:
            al.ativo = False
            al.reconhecido = False

    # --- Loop de Simulação Física + Lógica CLP (5 Hz) ---

    def _loop_simulacao(self):
        while self._sim_running:
            agora = time.monotonic()
            dt = max(0.05, min(1.0, agora - self._last_step))
            self._last_step = agora

            try:
                with self._lock:
                    self._passo_clp_e_fisica(dt, agora - self._t0)
            except Exception as exc:
                self.registrar_log(f"Erro no ciclo de simulação: {exc}")

            time.sleep(0.2)

    def _passo_clp_e_fisica(self, dt: float, elapsed: float):
        e = self.estado

        # 1. Ler comandos escritos pelos supervisórios nos registradores 4X
        e.sel_driver = self._read_hr(1324, 1)[0]
        e.atv31_cmd = self._read_hr(1312, 1)[0]
        e.atv31_vel_sp = max(0.0, min(60.0, self._read_hr(1313, 1)[0] / 10.0))
        e.atv31_acc = max(10, min(60, self._read_hr(1314, 1)[0] or 15))
        e.atv31_dcc = max(10, min(60, self._read_hr(1315, 1)[0] or 15))
        e.ats48_cmd = self._read_hr(1316, 1)[0]
        e.tesys_cmd = self._read_hr(1319, 1)[0]

        snapshot = {
            "sel_driver": e.sel_driver,
            "ats48_cmd": e.ats48_cmd,
            "atv31_cmd": e.atv31_cmd,
            "tesys_cmd": e.tesys_cmd,
            "vel_hz": int(round(e.atv31_vel_sp * 10)),
            "acc": e.atv31_acc,
            "dcc": e.atv31_dcc,
        }
        if self._ultimo_cmd_snapshot and snapshot != self._ultimo_cmd_snapshot:
            mudancas = [
                f"{k}={v}"
                for k, v in snapshot.items()
                if self._ultimo_cmd_snapshot.get(k) != v
            ]
            ts = datetime.datetime.now().strftime("%H:%M:%S")
            self.logs.appendleft(f"[{ts}] Cmd recebido: {', '.join(mudancas)}")
        self._ultimo_cmd_snapshot = snapshot

        # Reset (acao=2) limpa falha de retorno e zera o registrador (pulso)
        if e.ats48_cmd == 2:
            e.falha_retorno_clp = False
            e.ats48_cmd = 0
            self._write_hr(1316, [0])
        if e.atv31_cmd == 2:
            e.falha_retorno_clp = False
            e.atv31_cmd = 0
            self._write_hr(1312, [0])
        if e.tesys_cmd == 2:
            e.falha_retorno_clp = False
            e.tesys_cmd = 0
            self._write_hr(1319, [0])

        # 2. Lógica de retorno de estado do CLP (respeitando falha de retorno injetada)
        cmd_solicitado_ligar = (
            (e.sel_driver == 1 and e.ats48_cmd == 1)
            or (e.sel_driver == 2 and e.atv31_cmd == 1)
            or (e.sel_driver == 3 and e.tesys_cmd == 1)
        )

        if e.falha_retorno_clp:
            e.indica_driver = e.sel_driver
            e.ats48_status = 0
            e.atv31_status = 0
            e.tesys_status = 0
        else:
            e.indica_driver = e.sel_driver
            e.ats48_status = 1 if (
                e.sel_driver == 1 and e.ats48_cmd == 1) else 0
            e.atv31_status = 1 if (
                e.sel_driver == 2 and e.atv31_cmd == 1) else 0
            e.tesys_status = 1 if (
                e.sel_driver == 3 and e.tesys_cmd == 1) else 0

        ligada_antes = e.bomba_ligada
        e.bomba_ligada = bool(
            e.ats48_status or e.atv31_status or e.tesys_status)

        if e.bomba_ligada and not ligada_antes:
            self._pico_partida_timer = 2.5 if e.sel_driver == 3 else (
                1.5 if e.sel_driver == 1 else 0.0)

        if self._pico_partida_timer > 0:
            self._pico_partida_timer = max(0.0, self._pico_partida_timer - dt)

        # 3. Frequência atual (com rampa real ACC/DCC no Inversor)
        if e.bomba_ligada:
            alvo_hz = e.atv31_vel_sp if e.sel_driver == 2 else 60.0
        else:
            alvo_hz = 0.0

        if e.sel_driver == 2:
            taxa_subida = 60.0 / float(e.atv31_acc)
            taxa_descida = 60.0 / float(e.atv31_dcc)
        else:
            taxa_subida = 30.0 if e.sel_driver == 1 else 120.0
            taxa_descida = 40.0

        if e.freq_atual_hz < alvo_hz:
            e.freq_atual_hz = min(alvo_hz, e.freq_atual_hz + taxa_subida * dt)
        elif e.freq_atual_hz > alvo_hz:
            e.freq_atual_hz = max(alvo_hz, e.freq_atual_hz - taxa_descida * dt)

        # 4. Perfil de carga e consumo conforme modo de simulação
        if e.modo_simulacao == "SEQUENCIA":
            fator_carga = 0.55 + 0.35 * math.sin(elapsed * 0.25)
            v_base = 220.0 + 3.5 * math.sin(elapsed * 0.15)
            consumo_m3h = max(0.0, 5.0 + 3.0 * math.sin(elapsed * 0.18))
        elif e.modo_simulacao == "MANUAL":
            fator_carga = e.manual_carga_pct / 100.0
            v_base = e.manual_tensao_v
            consumo_m3h = e.manual_consumo_m3h
        else:  # DINAMICO (sliders como base + flutuação natural do processo)
            fator_carga = max(
                0.10, min(1.0, (e.manual_carga_pct / 100.0) +
                          0.05 * math.sin(elapsed * 0.20))
            )
            v_base = e.manual_tensao_v + 1.2 * math.sin(elapsed * 0.12)
            consumo_m3h = max(0.0, e.manual_consumo_m3h +
                              0.6 * math.sin(elapsed * 0.15))

        if e.falha_subtensao:
            v_base = 188.0

        e.freq_rede_hz = round(60.0 + random.uniform(-0.04, 0.04), 2)

        # 5. Dinâmica Hidráulica (FIT01, PIT01, LIT01 e Bits de Nível Reg 716)
        razao_f = max(0.0, e.freq_atual_hz / 60.0)
        if razao_f > 0.02 and not e.inf_baixo:
            q_max = 12.0  # m³/h a 60 Hz
            vazao_calc = q_max * razao_f * \
                (1.15 - 0.35 * fator_carga) + random.uniform(-0.08, 0.08)
            e.vazao_fit01 = round(max(0.0, vazao_calc), 2)
        else:
            e.vazao_fit01 = 0.0

        # Balanço de massa do tanque superior (escala acelerada para ensaios em aula)
        if e.falha_nivel_alto:
            e.nivel_tanque = 96.5
        else:
            # 10 m³/h líquidos variam ~0.45 %/s no tanque superior simulado
            delta_nivel = (e.vazao_fit01 - consumo_m3h) * 0.045 * dt
            e.nivel_tanque = round(
                max(0.0, min(100.0, e.nivel_tanque + delta_nivel)), 2)

        e.nivel_inferior = round(
            max(5.0, min(95.0, 105.0 - e.nivel_tanque)), 2)

        # Pressão PIT01 (kgf/cm²): coluna estática + carga dinâmica da bomba
        p_estatica = 0.25 + 0.35 * (e.nivel_tanque / 100.0)
        if razao_f > 0.02 and not e.inf_baixo:
            p_dinamica = 2.80 * (razao_f ** 2) * (0.60 + 0.60 * fator_carga)
        else:
            p_dinamica = 0.0
        e.pressao_pit01 = round(
            max(0.0, p_estatica + p_dinamica + random.uniform(-0.02, 0.02)), 2)

        # Bits de nível no Registrador 716 (coerentes com supervisorio.py):
        # Bit 0: sup_alto (Ativo=1) | Bit 1: sup_baixo (Ativo=0)
        # Bit 2: inf_alto (Ativo=1) | Bit 3: inf_baixo (Ativo=0)
        # Bits 4 e 7: sup_muito_alto (Ativo=1)
        e.sup_alto = e.nivel_tanque >= 80.0
        e.sup_baixo = e.nivel_tanque <= 15.0
        e.inf_alto = e.nivel_inferior >= 80.0
        e.inf_baixo = e.nivel_inferior <= 15.0
        e.sup_muito_alto = e.nivel_tanque >= 95.0

        palavra_nivel = 0
        if e.sup_alto:
            palavra_nivel |= (1 << 0)
        if not e.sup_baixo:
            palavra_nivel |= (1 << 1)
        if e.inf_alto:
            palavra_nivel |= (1 << 2)
        if not e.inf_baixo:
            palavra_nivel |= (1 << 3)
        if e.sup_muito_alto:
            palavra_nivel |= (1 << 4) | (1 << 7)
        e.nivel_bits = palavra_nivel

        # 6. Grandezas Elétricas (Tensões, Correntes, FP e Demanda)
        e.tensao_rs = round(v_base + random.uniform(-0.8, 0.8), 1)
        e.tensao_st = round(v_base + 0.4 + random.uniform(-0.8, 0.8), 1)
        e.tensao_tr = round(v_base - 0.3 + random.uniform(-0.8, 0.8), 1)
        e.tensao_media = round(
            (e.tensao_rs + e.tensao_st + e.tensao_tr) / 3.0, 1)

        if e.freq_atual_hz > 0.5:
            i_nom = 10.5 * (0.25 + 0.75 * (razao_f ** 1.6)) * \
                (0.4 + 0.6 * fator_carga)
            if self._pico_partida_timer > 0:
                fator_pico = 1.9 if e.sel_driver == 3 else 1.35
                i_nom *= fator_pico
        else:
            i_nom = 0.0

        if e.falha_sobrecorrente:
            i_nom = max(i_nom, 15.8)

        if i_nom > 0.05:
            e.corrente_r = round(
                max(0.0, i_nom + random.uniform(-0.15, 0.15)), 1)
            e.corrente_s = round(
                max(0.0, i_nom * 1.01 + random.uniform(-0.15, 0.15)), 1)
            e.corrente_t = round(
                max(0.0, i_nom * 0.99 + random.uniform(-0.15, 0.15)), 1)
            e.corrente_n = round(abs(e.corrente_r - e.corrente_s) + 0.1, 1)
            e.corrente_media = round(
                (e.corrente_r + e.corrente_s + e.corrente_t) / 3.0, 1)
            fp_base = 0.86 + 0.06 * min(1.0, razao_f)
            e.fp_r = round(
                min(0.99, fp_base + random.uniform(-0.008, 0.008)), 3)
            e.fp_s = round(
                min(0.99, fp_base + random.uniform(-0.008, 0.008)), 3)
            e.fp_t = round(
                min(0.99, fp_base + random.uniform(-0.008, 0.008)), 3)
            e.fp_total = round((e.fp_r + e.fp_s + e.fp_t) / 3.0, 3)
        else:
            e.corrente_r = e.corrente_s = e.corrente_t = e.corrente_n = e.corrente_media = 0.0
            e.fp_r = e.fp_s = e.fp_t = e.fp_total = 0.0

        p_kw = (math.sqrt(3.0) * e.tensao_media *
                e.corrente_media * e.fp_total) / 1000.0
        e.demanda_anterior = e.demanda_atual
        e.demanda_atual = round(p_kw, 1)
        self._demanda_hist.append(e.demanda_atual)
        e.demanda_media = round(
            sum(self._demanda_hist) / len(self._demanda_hist), 1)
        e.demanda_pico = round(max(e.demanda_pico, e.demanda_atual), 1)
        e.demanda_prevista = round(e.demanda_atual * 1.03, 1)

        # 7. Dinâmica Térmica (°C)
        t_amb = e.manual_temp_amb_c
        if e.falha_sobretemperatura:
            alvo_enrol = 94.0
        else:
            alvo_enrol = t_amb + (e.corrente_media * 3.8)
        alvo_carc = t_amb + max(0.0, (alvo_enrol - t_amb) * 0.65)

        tau = 0.08 * dt
        e.temp_r = round(e.temp_r + (alvo_enrol - e.temp_r)
                         * tau + random.uniform(-0.05, 0.05), 1)
        e.temp_s = round(e.temp_s + (alvo_enrol + 0.6 - e.temp_s)
                         * tau + random.uniform(-0.05, 0.05), 1)
        e.temp_t = round(e.temp_t + (alvo_enrol - 0.4 - e.temp_t)
                         * tau + random.uniform(-0.05, 0.05), 1)
        e.temp_carcaca = round(
            e.temp_carcaca + (alvo_carc - e.temp_carcaca) * tau, 1)

        # 8. Avaliar alarmes ISA-101
        self._atualizar_alarme("COMM_OFF", not e.servidor_ativo)
        self._atualizar_alarme("OVER_TEMP", max(
            e.temp_r, e.temp_s, e.temp_t) > 85.0)
        self._atualizar_alarme("OVER_CURR", e.corrente_media > 14.0)
        self._atualizar_alarme("VOLT_DEV", e.tensao_media <
                               205.0 or e.tensao_media > 235.0)
        self._atualizar_alarme(
            "CMD_MISMATCH", cmd_solicitado_ligar and not e.bomba_ligada)
        self._atualizar_alarme("HIGH_LEVEL", e.sup_muito_alto)
        self._atualizar_alarme("LOW_LEVEL_INF", e.inf_baixo)

        # 9. Escrever valores nos Holding Registers Modbus (32-bit padronizados em FLOAT32)
        self._write_hr(700, float32_to_regs(e.temp_r * 10.0))
        self._write_hr(702, float32_to_regs(e.temp_s * 10.0))
        self._write_hr(704, float32_to_regs(e.temp_t * 10.0))
        self._write_hr(706, float32_to_regs(e.temp_carcaca * 10.0))

        self._write_hr(710, float32_to_regs(e.pressao_pit01))
        self._write_hr(712, float32_to_regs(e.vazao_fit01))
        self._write_hr(714, float32_to_regs(e.nivel_tanque))
        self._write_hr(716, [e.nivel_bits])

        self._write_hr(830, [int(round(e.freq_rede_hz * 100.0))])

        self._write_hr(
            840,
            [
                int(round(e.corrente_r * 10)),
                int(round(e.corrente_s * 10)),
                int(round(e.corrente_t * 10)),
                int(round(e.corrente_n * 10)),
                0,
                int(round(e.corrente_media * 10)),
                0,
                int(round(e.tensao_rs * 10)),
                int(round(e.tensao_st * 10)),
                int(round(e.tensao_tr * 10)),
            ],
        )

        self._write_hr(
            868,
            [
                int(round(e.fp_r * 1000)),
                int(round(e.fp_s * 1000)),
                int(round(e.fp_t * 1000)),
                int(round(e.fp_total * 1000)),
            ],
        )

        self._write_hr(886, [e.ats48_status])
        self._write_hr(888, [e.atv31_status])
        self._write_hr(890, [e.tesys_status])

        self._write_hr(
            1204,
            [
                int(round(e.demanda_anterior * 10)),
                int(round(e.demanda_atual * 10)),
                int(round(e.demanda_media * 10)),
                int(round(e.demanda_pico * 10)),
                int(round(e.demanda_prevista * 10)),
            ],
        )
        self._write_hr(1216, [e.indica_driver])

    def obter_tabela_tags(self) -> list[dict[str, Any]]:
        """Retorna lista formatada de todas as tags para a tela Nível 3 (ISA-101)."""
        linhas = []
        with self._lock:
            for addr, nome, tipo, escala, unid, acesso, cat in TAGS_MAP:
                if tipo == "FLOAT32":
                    regs = self._read_hr(addr, 2)
                    val_raw = regs_to_float32(regs)
                    val_eng = val_raw / escala
                    bruto = f"{val_raw:.1f}"
                    eng = f"{val_eng:.2f}" if escala == 1.0 else f"{val_eng:.1f}"
                elif tipo == "BITMASK":
                    bruto_int = self._read_hr(addr, 1)[0]
                    val_eng = float(bruto_int)
                    bruto = f"0b{bruto_int:08b}"
                    eng = str(bruto_int)
                else:
                    bruto_int = self._read_hr(addr, 1)[0]
                    val_eng = bruto_int / escala
                    bruto = str(bruto_int)
                    if escala == 1000.0:
                        eng = f"{val_eng:.3f}"
                    elif escala in (10.0, 100.0):
                        eng = f"{val_eng:.1f}"
                    else:
                        eng = str(bruto_int)

                status = "OK"
                if nome.startswith("temp_enrol") and val_eng > 85.0:
                    status = "ALARME P1"
                elif nome == "corrente_media" and val_eng > 14.0:
                    status = "ALARME P1"
                elif nome == "lit01" and val_eng >= 95.0:
                    status = "ALARME NAA"
                elif nome.startswith("tensao_") and not (205.0 <= val_eng <= 235.0):
                    status = "ALARME P2"

                linhas.append(
                    {
                        "addr": addr,
                        "nome": nome,
                        "tipo": tipo,
                        "bruto": bruto,
                        "eng": eng,
                        "unidade": unid,
                        "acesso": acesso,
                        "status": status,
                    }
                )
        return linhas
