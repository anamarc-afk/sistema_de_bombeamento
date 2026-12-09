"""Supervisório Industrial — Bancada de Bombeamento (ENE118 / UFJF).

Arquitetura orientada a eventos/filas:
- A comunicação Modbus TCP e a gravação ORM (SQLite) ocorrem em threads de
  segundo plano via `cliente.aquisicao.Aquisicao`.
- A interface gráfica KivyMD 2.0.1 consome `fila_dados`, `fila_ack` e
  `fila_estado` via `Clock.schedule_interval`, mantendo a UI responsiva em
  todas as condições (incluindo servidor indisponível ou queda de rede).
- Diretrizes ISA-101: base neutra, destaque apenas para desvios/alarmes,
  indicação redundante (texto + símbolo + cor), separação entre comando
  solicitado e retorno confirmado, e bloqueio de comandos sem comunicação.
"""
from __future__ import annotations

import os
import queue
import sys
import time
from collections import deque
from datetime import datetime, timedelta
from pathlib import Path

_ROOT_DIR = str(Path(__file__).resolve().parent.parent)
if _ROOT_DIR not in sys.path:
    sys.path.insert(0, _ROOT_DIR)

from kivy.clock import Clock
from kivy.core.window import Window
from kivy.lang import Builder
from kivy.properties import BooleanProperty, ListProperty, NumericProperty, StringProperty
from kivymd.app import MDApp
from kivymd.uix.menu import MDDropdownMenu
import matplotlib.pyplot as plt

from cliente.aquisicao import Aquisicao
from cliente.controle_nivel import (
    ControladorNivel,
    EnergiaAtiva,
    VolumeBombeado,
    avaliar_permissoes_controle,
)
from cliente.historico import Historico
from cliente.tags import TAGS, TAGS_HISTORICO, TAGS_POR_NOME, estado_alarme
from interface.componentes import (  # noqa: F401 (registrados no Factory do Kivy)
    CartaoAnalogicoISA101,
    CartaoTagISA101,
    LedEstadoISA101,
    SinoticoBombeamento,
)
from interface.graficos_isa101 import (
    PainelControleGrafico,
    PainelHistoricoGrafico,
    PainelTendencias,
)

DRIVER_NOMES = {
    0: "NENHUM",
    1: "SOFT-START (ATS48)",
    2: "INVERSOR (ATV31)",
    3: "DIRETA (TESYS)",
}


class SupervisorioApp(MDApp):
    # Navegação e ambiente
    tela_atual = StringProperty("operacao")
    ambiente_ativo = StringProperty("SIMULADOR")
    ip_atual = StringProperty("127.0.0.1")
    porta_atual = StringProperty("5020")
    scan_time = NumericProperty(1.0)
    base_endereco = NumericProperty(0)
    ordem_float = StringProperty("big")
    motor_bit6_invertido = BooleanProperty(True)  # Planilha: 0=rodando, 1=parado

    # Estado da comunicação
    conectado = BooleanProperty(False)
    dados_desatualizados = BooleanProperty(True)
    comandos_permitidos = BooleanProperty(False)
    status_texto = StringProperty("DESCONECTADO · DADOS DESATUALIZADOS")
    status_cor = ListProperty([0.72, 0.22, 0.22, 1])

    # Barra de alarme global ISA-101
    alarme_barra_txt = StringProperty("SISTEMA DESCONECTADO — DADOS DESATUALIZADOS")
    alarme_barra_cor = ListProperty([0.85, 0.72, 0.45, 1])
    alarme_barra_texto_cor = ListProperty([0.16, 0.14, 0.10, 1])

    # Variáveis prioritárias no sinótico
    lit_txt = StringProperty("--.- %")
    lit_frac = NumericProperty(0.45)
    lit_alarme = BooleanProperty(False)

    fit_txt = StringProperty("--.-- m³/h")
    fit_frac = NumericProperty(0.0)
    fit_alarme = BooleanProperty(False)

    pit_txt = StringProperty("--.-- kgf/cm²")
    pit_frac = NumericProperty(0.0)
    pit_alarme = BooleanProperty(False)

    rpm_txt = StringProperty("--- RPM")
    rpm_frac = NumericProperty(0.0)
    rpm_alarme = BooleanProperty(False)

    torque_txt = StringProperty("--.- N·m")
    torque_frac = NumericProperty(0.0)
    torque_alarme = BooleanProperty(False)

    temp_r_txt = StringProperty("--.- °C")
    temp_s_txt = StringProperty("--.- °C")
    temp_t_txt = StringProperty("--.- °C")
    temp_carc_txt = StringProperty("--.- °C")
    temp_r_alarme = BooleanProperty(False)
    temp_s_alarme = BooleanProperty(False)
    temp_t_alarme = BooleanProperty(False)
    temp_carc_alarme = BooleanProperty(False)

    freq_inv_txt = StringProperty("--.- Hz")
    potencia_txt = StringProperty("--- W")
    corr_med_txt = StringProperty("--.- A")
    corr_alarme = BooleanProperty(False)

    # Sensores de nível e estado da bomba
    nivel_tanque = NumericProperty(45.0)
    sup_muito_alto = BooleanProperty(False)
    sup_alto = BooleanProperty(False)
    sup_baixo = BooleanProperty(False)
    inf_alto = BooleanProperty(False)
    inf_baixo = BooleanProperty(False)

    bomba_ligada = BooleanProperty(False)
    em_fluxo = BooleanProperty(False)
    estado_bomba_txt = StringProperty("PARADA (NORMAL)")
    driver_solicitado_cod = NumericProperty(2)
    driver_confirmado_cod = NumericProperty(0)
    driver_confirmado_txt = StringProperty("AGUARDANDO CLP")
    comando_solicitado_txt = StringProperty("NENHUM")
    motor_bit6_txt = StringProperty("PARADO")
    divergencia_comando = BooleanProperty(False)
    ultimo_ack_txt = StringProperty("Nenhum comando enviado")

    # Parâmetros manuais do inversor
    freq_manual_hz = NumericProperty(30.0)
    acc_tempo = NumericProperty(15)
    dcc_tempo = NumericProperty(15)

    # Controle de nível em malha fechada (Estratégia A) e Volume Bombeado
    controle_ativo = BooleanProperty(False)
    controle_permitido = BooleanProperty(False)
    controle_permissao_txt = StringProperty("BLOQUEADO: Sem comunicação")
    controle_resumo_txt = StringProperty("MANUAL")
    controle_ref_pct = NumericProperty(55.0)
    controle_kp = NumericProperty(1.2)
    controle_ki = NumericProperty(0.08)
    controle_fmin = NumericProperty(0.0)
    controle_fmax = NumericProperty(60.0)
    controle_saida_hz = NumericProperty(0.0)
    volume_txt = StringProperty("0.0000 m³ (0.0 L)")
    energia_txt = StringProperty("0.0000 kWh")

    # Tendências e Histórico
    tendencia_ativa = StringProperty("nivel")
    hist_tag_nome = StringProperty("bc.lit01")
    hist_tag_label = StringProperty("Nível tanque superior (LIT-01) [%]")
    hist_min = StringProperty("--")
    hist_media = StringProperty("--")
    hist_max = StringProperty("--")
    hist_amostras = StringProperty("0")
    hist_status_txt = StringProperty("Selecione o intervalo e clique em CONSULTAR")

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.aquisicao: Aquisicao | None = None
        self.historico = Historico()
        self.controlador = ControladorNivel(
            kp=self.controle_kp, ki=self.controle_ki,
            saida_min=self.controle_fmin, saida_max=self.controle_fmax,
            referencia=self.controle_ref_pct,
        )
        self.integrador_volume = VolumeBombeado()
        self.integrador_energia = EnergiaAtiva()

        self.buffer_tendencias: deque[dict] = deque(maxlen=600)
        self.buffer_controle: deque[dict] = deque(maxlen=400)
        self._ultimos_dados: dict[str, float | None] = {}
        self._diag_cards: dict[str, CartaoTagISA101] = {}
        self._ultimo_passo_ctrl: float | None = None
        self._ultimo_cmd_auto_ts: float = 0.0
        self._menu_tags: MDDropdownMenu | None = None
        self._evento_filas = None
        self._painel_tendencias: PainelTendencias | None = None
        self._painel_controle: PainelControleGrafico | None = None
        self._painel_historico: PainelHistoricoGrafico | None = None

    def build(self):
        self.title = "Supervisório Industrial — Sistema de Bombeamento (UFJF)"
        self.theme_cls.theme_style = "Light"
        self.theme_cls.primary_palette = "Steelblue"
        Window.size = (1220, 760)
        Window.minimum_width = 1040
        Window.minimum_height = 680
        # App.load_kv() já carrega supervisorio.kv automaticamente em app.run();
        # evita carregar duas vezes (o que duplicaria regras de widgets no Builder).
        if self.root is not None:
            return self.root
        kv_path = Path(__file__).with_name("supervisorio.kv")
        return Builder.load_file(str(kv_path))

    def on_start(self):
        self._montar_paineis_graficos()
        self._montar_grid_diagnostico()
        self.aplicar_intervalo_historico(15)
        self._evento_filas = Clock.schedule_interval(self._processar_filas, 0.25)

    def _montar_paineis_graficos(self):
        self._painel_tendencias = PainelTendencias()
        self.root.ids.container_grafico_tendencias.add_widget(self._painel_tendencias.widget)
        self._painel_tendencias.atualizar(self.buffer_tendencias, self.tendencia_ativa)

        self._painel_controle = PainelControleGrafico()
        self.root.ids.container_grafico_controle.add_widget(self._painel_controle.widget)
        self._painel_controle.atualizar(self.buffer_controle)

        self._painel_historico = PainelHistoricoGrafico()
        self.root.ids.container_grafico_historico.add_widget(self._painel_historico.widget)
        self._painel_historico.atualizar([], self.hist_tag_label, "%")

    def _montar_grid_diagnostico(self):
        grid = self.root.ids.grid_diagnostico
        grid.clear_widgets()
        self._diag_cards.clear()
        for t in TAGS:
            unid = f" {t.unidade}" if t.unidade else ""
            card = CartaoTagISA101(
                titulo=t.nome,
                valor_txt=f"--{unid}",
                faixa_txt=f"Reg {t.endereco} | {t.tipo} /{t.div:g}",
                desatualizado=True,
            )
            self._diag_cards[t.nome] = card
            grid.add_widget(card)

    # ------------------------------------------------------------------
    # Navegação
    # ------------------------------------------------------------------

    def mudar_tela(self, nome: str):
        self.tela_atual = nome
        self.root.ids.sm.current = nome
        if nome == "tendencias" and self._painel_tendencias:
            self._painel_tendencias.atualizar(self.buffer_tendencias, self.tendencia_ativa)
        elif nome == "controle" and self._painel_controle:
            self._painel_controle.atualizar(self.buffer_controle)

    # ------------------------------------------------------------------
    # Conexão Modbus (em thread de segundo plano via Aquisicao)
    # ------------------------------------------------------------------

    def aplicar_preset_ambiente(self, ambiente: str):
        if self.conectado:
            return
        if ambiente == "SIMULADOR":
            self.ambiente_ativo = "SIMULADOR"
            self.ip_atual = "127.0.0.1"
            self.porta_atual = "5020"
            self.ordem_float = "big"
            self.base_endereco = 0
            self.motor_bit6_invertido = True
        else:
            self.ambiente_ativo = "CLP"
            self.ip_atual = "10.15.30.181"
            self.porta_atual = "502"
            self.ordem_float = "little"
            self.base_endereco = 0
            self.motor_bit6_invertido = True
        self.root.ids.input_ip.text = self.ip_atual
        self.root.ids.input_porta.text = self.porta_atual

    def alternar_ordem_float(self):
        if not self.conectado:
            self.ordem_float = "little" if self.ordem_float == "big" else "big"

    def alternar_base_endereco(self):
        if not self.conectado:
            self.base_endereco = 1 if self.base_endereco == 0 else 0

    def alternar_polaridade_motor(self):
        self.motor_bit6_invertido = not self.motor_bit6_invertido

    def alternar_conexao(self, ip_str: str, porta_str: str, scan_str: str):
        if self.aquisicao is not None:
            self._encerrar_aquisicao()
            return

        try:
            ip = ip_str.strip()
            porta = int(porta_str.strip())
            scan = max(0.2, min(10.0, float(scan_str.replace(",", ".").strip())))
            if not ip or not (1 <= porta <= 65535):
                raise ValueError
        except ValueError:
            self.status_texto = "PARÂMETROS INVÁLIDOS (IP/PORTA/SCAN)"
            self.status_cor = [0.76, 0.20, 0.20, 1]
            return

        self.ip_atual = ip
        self.porta_atual = str(porta)
        self.scan_time = scan
        self.ambiente_ativo = "SIMULADOR" if (ip.startswith("127.") or ip == "localhost") else "CLP"

        self.conectado = True
        self.dados_desatualizados = True
        self.comandos_permitidos = False
        self.status_texto = f"CONECTANDO · {self.ambiente_ativo} ({ip}:{porta})..."
        self.status_cor = [0.68, 0.48, 0.14, 1]

        self.aquisicao = Aquisicao(
            ip=ip,
            porta=porta,
            scan_time=scan,
            ambiente=self.ambiente_ativo,
            base_endereco=int(self.base_endereco),
            ordem_float=self.ordem_float,
            tags=TAGS,
            gravar_historico=True,
        )
        self.aquisicao.start()

    def _encerrar_aquisicao(self):
        if self.aquisicao is not None:
            self.aquisicao.parar()
            self.aquisicao = None
        self.controle_ativo = False
        self.controle_resumo_txt = "MANUAL"
        self.conectado = False
        self._marcar_desatualizado(f"DESCONECTADO · {self.ambiente_ativo}")

    def _marcar_desatualizado(self, motivo: str):
        self.dados_desatualizados = True
        self.comandos_permitidos = False
        self.controle_permitido = False
        if self.controle_ativo:
            self.controle_ativo = False
            self.controle_resumo_txt = "INTERROMPIDO"
        self.controle_permissao_txt = "BLOQUEADO: Sem comunicação ou dados desatualizados"
        self.status_texto = motivo
        self.status_cor = [0.76, 0.20, 0.20, 1]
        self.alarme_barra_txt = f"! FALHA DE COMUNICAÇÃO — DADOS DESATUALIZADOS ({self.ambiente_ativo}) — COMANDOS BLOQUEADOS"
        self.alarme_barra_cor = [0.82, 0.18, 0.18, 1]
        self.alarme_barra_texto_cor = [1, 1, 1, 1]
        self.estado_bomba_txt = "SEM COMUNICAÇÃO"
        for card in self._diag_cards.values():
            card.desatualizado = True

    # ------------------------------------------------------------------
    # Consumo das filas de dados, estado e confirmação (UI Thread)
    # ------------------------------------------------------------------

    def _processar_filas(self, _dt):
        aq = self.aquisicao
        if aq is None:
            return

        # 1. Eventos de estado da comunicação
        while True:
            try:
                conn, msg, stale = aq.fila_estado.get_nowait()
            except queue.Empty:
                break
            if conn and not stale:
                self.status_texto = msg
                self.status_cor = [0.18, 0.40, 0.56, 1]
            elif stale:
                self._marcar_desatualizado(msg)

        # 2. Confirmações de comandos
        while True:
            try:
                desc, ok, inst = aq.fila_ack.get_nowait()
            except queue.Empty:
                break
            tag_ok = "OK" if ok else "FALHA"
            self.ultimo_ack_txt = f"[{inst.strftime('%H:%M:%S')}] {desc} -> {tag_ok}"

        # 3. Leituras de processo
        ultimo_lote = None
        while True:
            try:
                ultimo_lote = aq.fila_dados.get_nowait()
            except queue.Empty:
                break

        if ultimo_lote is not None:
            ts, dados, _amb = ultimo_lote
            self._aplicar_leitura(ts, dados)
        elif aq.desatualizado():
            if not self.dados_desatualizados:
                self._marcar_desatualizado(f"FALHA DE COMUNICAÇÃO · {self.ambiente_ativo} (DADOS DESATUALIZADOS)")

    def _aplicar_leitura(self, ts: datetime, d: dict[str, float | None]):
        self._ultimos_dados = d
        self.dados_desatualizados = False
        self.comandos_permitidos = True
        self.status_texto = f"ONLINE · {self.ambiente_ativo} ({self.ip_atual}:{self.porta_atual})"
        self.status_cor = [0.18, 0.40, 0.56, 1]

        # Atualiza buffer contínuo de tendências
        self.buffer_tendencias.append({"ts": ts, "dados": dict(d)})

        # Integração de volume bombeado e energia ativa
        agora_mono = time.monotonic()
        fit = d.get("bc.fit01")
        pot = d.get("bc.potencia_ativa")
        vol_m3 = self.integrador_volume.atualizar(agora_mono, fit)
        eng_kwh = self.integrador_energia.atualizar(agora_mono, pot)
        self.volume_txt = f"{vol_m3:.4f} m³ ({self.integrador_volume.litros:.1f} L)"
        self.energia_txt = f"{eng_kwh:.4f} kWh"

        # Variáveis prioritárias no sinótico
        lit = d.get("bc.lit01")
        if lit is not None:
            self.nivel_tanque = max(0.0, min(100.0, float(lit)))
            self.lit_txt = f"{self.nivel_tanque:.1f} %"
            self.lit_frac = self.nivel_tanque / 100.0
            self.lit_alarme = (self.nivel_tanque >= 95.0) or (self.nivel_tanque <= 15.0)

        if fit is not None:
            self.fit_txt = f"{fit:.2f} m³/h"
            self.fit_frac = max(0.0, min(1.0, fit / 15.0))
            self.fit_alarme = fit > 12.5
            self.em_fluxo = fit > 0.25

        pit = d.get("bc.pit01")
        if pit is not None:
            self.pit_txt = f"{pit:.2f} kgf/cm²"
            self.pit_frac = max(0.0, min(1.0, pit / 5.0))
            self.pit_alarme = pit > 3.8

        rpm = d.get("bc.encoder")
        if rpm is not None:
            self.rpm_txt = f"{rpm:.0f} RPM"
            self.rpm_frac = max(0.0, min(1.0, rpm / 2000.0))
            self.rpm_alarme = rpm > 1850.0

        trq = d.get("bc.torque")
        if trq is not None:
            self.torque_txt = f"{trq:.1f} N·m"
            self.torque_frac = max(0.0, min(1.0, trq / 30.0))
            self.torque_alarme = trq > 22.0

        for attr_txt, attr_alm, tag_k, lim in (
            ("temp_r_txt", "temp_r_alarme", "bc.temp_r", 85.0),
            ("temp_s_txt", "temp_s_alarme", "bc.temp_s", 85.0),
            ("temp_t_txt", "temp_t_alarme", "bc.temp_t", 85.0),
            ("temp_carc_txt", "temp_carc_alarme", "bc.temp_carc", 80.0),
        ):
            val_t = d.get(tag_k)
            if val_t is not None:
                setattr(self, attr_txt, f"{val_t:.1f} °C")
                setattr(self, attr_alm, val_t >= lim)

        f_inv = d.get("bc.atv31_velocidade")
        if f_inv is not None:
            self.freq_inv_txt = f"{f_inv:.1f} Hz"

        if pot is not None:
            self.potencia_txt = f"{pot:.0f} W"

        c_med = d.get("bc.corrente_media")
        if c_med is not None:
            self.corr_med_txt = f"{c_med:.1f} A"
            self.corr_alarme = c_med >= 14.0

        # Sensores digitais de nível (Reg 716; bits 1 e 3 são ativos em 0)
        self.sup_alto = bool(d.get("bc.nivel_sup_alto", 0))
        self.sup_baixo = not bool(d.get("bc.nivel_sup_baixo", 1))
        self.inf_alto = bool(d.get("bc.nivel_inf_alto", 0))
        self.inf_baixo = not bool(d.get("bc.nivel_inf_baixo", 1))
        self.sup_muito_alto = bool(d.get("bc.nivel_sup_muito_alto", 0))

        # Retornos e comparação Solicitado vs Confirmado
        sel_drv = int(d.get("bc.sel_driver") or 0)
        if sel_drv in (1, 2, 3):
            self.driver_solicitado_cod = sel_drv
        mapa_cmd = {
            1: int(d.get("bc.ats48_cmd") or 0),
            2: int(d.get("bc.atv31_cmd") or 0),
            3: int(d.get("bc.tesys_cmd") or 0),
        }
        acao_sol = mapa_cmd.get(sel_drv, 0)
        acao_txt = {0: "DESLIGAR", 1: "LIGAR", 2: "RESET"}.get(acao_sol, str(acao_sol))
        extra = f" ({f_inv:.1f} Hz)" if (sel_drv == 2 and f_inv is not None) else ""
        self.comando_solicitado_txt = f"{DRIVER_NOMES.get(sel_drv, sel_drv)} | {acao_txt}{extra}"

        drv_conf = int(d.get("bc.indica_driver") or 0)
        self.driver_confirmado_cod = drv_conf
        self.driver_confirmado_txt = DRIVER_NOMES.get(drv_conf, f"CÓD ({drv_conf})")

        soft_on = bool(d.get("bc.ats48_status"))
        inv_on = bool(d.get("bc.atv31_status"))
        dir_on = bool(d.get("bc.tesys_status"))
        ligada_driver = (
            (drv_conf == 1 and soft_on)
            or (drv_conf == 2 and inv_on)
            or (drv_conf == 3 and dir_on)
        )

        bit6_raw = int(d.get("bc.motor_status") or 0)
        motor_rodando_bit6 = (bit6_raw == 0) if self.motor_bit6_invertido else (bit6_raw == 1)
        self.motor_bit6_txt = "RODANDO" if motor_rodando_bit6 else "PARADO"

        self.bomba_ligada = ligada_driver
        self.estado_bomba_txt = "EM OPERAÇÃO (LIGADA)" if ligada_driver else "PARADA (NORMAL)"
        self.divergencia_comando = (acao_sol == 1 and not ligada_driver) or (
            sel_drv in (1, 2, 3) and drv_conf != sel_drv
        )

        # Diagnóstico completo (45 tags)
        for t in TAGS:
            card = self._diag_cards.get(t.nome)
            if not card:
                continue
            val = d.get(t.nome)
            card.desatualizado = False
            if val is None:
                card.valor_txt = "--"
                card.em_alarme = False
            elif t.tipo == "bit":
                card.valor_txt = f"{int(val)}"
                card.em_alarme = False
            else:
                dec = 3 if t.div >= 1000 else (2 if t.div == 1 and t.tipo == "FP" else 1)
                unid = f" {t.unidade}" if t.unidade else ""
                card.valor_txt = f"{val:.{dec}f}{unid}"
                card.em_alarme = bool(estado_alarme(t, val))

        # Avalia barra global de alarmes
        alarmes_ativos = []
        if self.divergencia_comando:
            alarmes_ativos.append("DIVERGÊNCIA COMANDO/RETORNO")
        if self.sup_muito_alto or self.lit_alarme:
            alarmes_ativos.append("NÍVEL TANQUE SUPERIOR FORA DA FAIXA")
        if self.inf_baixo:
            alarmes_ativos.append("NÍVEL CRÍTICO RESERVATÓRIO INFERIOR")
        if self.temp_r_alarme or self.temp_s_alarme or self.temp_t_alarme or self.temp_carc_alarme:
            alarmes_ativos.append("SOBRETEMPERATURA MOTOR")
        if self.corr_alarme:
            alarmes_ativos.append("SOBRECORRENTE")
        if self.pit_alarme:
            alarmes_ativos.append("PRESSÃO ALTA (PIT-01)")

        if alarmes_ativos:
            self.alarme_barra_txt = "! ALARME(S): " + " | ".join(alarmes_ativos)
            self.alarme_barra_cor = [0.80, 0.16, 0.16, 1]
            self.alarme_barra_texto_cor = [1, 1, 1, 1]
        else:
            self.alarme_barra_txt = "SISTEMA NORMAL — SEM ALARMES ATIVOS"
            self.alarme_barra_cor = [0.76, 0.78, 0.80, 1]
            self.alarme_barra_texto_cor = [0.16, 0.18, 0.20, 1]

        # Estratégia A: Controle de Nível em Malha Fechada (PI)
        self._executar_malha_fechada(ts, lit, fit, f_inv)

        # Atualiza gráficos visíveis
        if self.tela_atual == "tendencias" and self._painel_tendencias:
            self._painel_tendencias.atualizar(self.buffer_tendencias, self.tendencia_ativa)
        elif self.tela_atual == "controle" and self._painel_controle:
            self._painel_controle.atualizar(self.buffer_controle)

    # ------------------------------------------------------------------
    # Comandos de acionamento (sempre via fila da thread de aquisição)
    # ------------------------------------------------------------------

    def selecionar_partida(self, tipo: int):
        if self.aquisicao is None or not self.comandos_permitidos:
            return
        self.driver_solicitado_cod = tipo
        self.aquisicao.comandar(
            f"Selecionar partida {DRIVER_NOMES[tipo]}",
            TAGS_POR_NOME["bc.sel_driver"],
            tipo,
        )

    def comandar_bomba(self, acao: int):
        if self.aquisicao is None or not self.comandos_permitidos:
            return
        mapa = {
            1: TAGS_POR_NOME["bc.ats48_cmd"],
            2: TAGS_POR_NOME["bc.atv31_cmd"],
            3: TAGS_POR_NOME["bc.tesys_cmd"],
        }
        nomes = {0: "DESLIGAR", 1: "LIGAR", 2: "RESET"}
        tag = mapa.get(self.driver_solicitado_cod)
        if tag is not None:
            self.aquisicao.comandar(
                f"{nomes[acao]} ({DRIVER_NOMES[self.driver_solicitado_cod]})",
                tag,
                acao,
            )

    def atualizar_slider_freq(self, valor: float):
        self.freq_manual_hz = round(float(valor), 1)
        if "input_freq_manual" in self.root.ids:
            self.root.ids.input_freq_manual.text = f"{self.freq_manual_hz:.1f}"

    def enviar_frequencia_manual(self, texto: str):
        if self.aquisicao is None or not self.comandos_permitidos or self.controle_ativo:
            return
        try:
            hz = max(0.0, min(60.0, round(float(texto.replace(",", ".").strip()), 1)))
        except ValueError:
            self.ultimo_ack_txt = "Frequência inválida (use 0.0 a 60.0 Hz)"
            return
        self.freq_manual_hz = hz
        self.root.ids.slider_freq_manual.value = hz
        self.aquisicao.comandar(
            f"Frequência manual {hz:.1f} Hz",
            TAGS_POR_NOME["bc.atv31_velocidade"],
            hz,
        )

    def enviar_rampas(self, acc_str: str, dcc_str: str):
        if self.aquisicao is None or not self.comandos_permitidos:
            return
        try:
            acc = max(10, min(60, int(round(float(acc_str.replace(",", ".").strip())))))
            dcc = max(10, min(60, int(round(float(dcc_str.replace(",", ".").strip())))))
        except ValueError:
            self.ultimo_ack_txt = "Rampas inválidas (use 10 a 60 s)"
            return
        self.acc_tempo = acc
        self.dcc_tempo = dcc
        self.aquisicao.comandar(f"Rampa ACC {acc}s", TAGS_POR_NOME["bc.atv31_acc"], acc)
        self.aquisicao.comandar(f"Rampa DCC {dcc}s", TAGS_POR_NOME["bc.atv31_dcc"], dcc)

    # ------------------------------------------------------------------
    # Estratégia A: Controle de Nível em Malha Fechada (PI)
    # ------------------------------------------------------------------

    def aplicar_parametros_controle(self, ref_s: str, kp_s: str, ki_s: str, fmin_s: str, fmax_s: str):
        try:
            ref = max(15.0, min(85.0, float(ref_s.replace(",", ".").strip())))
            kp = max(0.0, min(20.0, float(kp_s.replace(",", ".").strip())))
            ki = max(0.0, min(5.0, float(ki_s.replace(",", ".").strip())))
            fmin = max(0.0, min(55.0, float(fmin_s.replace(",", ".").strip())))
            fmax = max(fmin + 1.0, min(60.0, float(fmax_s.replace(",", ".").strip())))
        except ValueError:
            self.controle_permissao_txt = "ERRO: Parâmetros PI inválidos"
            return

        self.controle_ref_pct = ref
        self.controle_kp = kp
        self.controle_ki = ki
        self.controle_fmin = fmin
        self.controle_fmax = fmax

        self.controlador.referencia = ref
        self.controlador.kp = kp
        self.controlador.ki = ki
        self.controlador.saida_min = fmin
        self.controlador.saida_max = fmax

    def zerar_integral_controle(self):
        self.controlador.reset()
        self.controle_saida_hz = 0.0

    def zerar_volume(self):
        self.integrador_volume.reset()
        self.integrador_energia.reset()
        self.volume_txt = "0.0000 m³ (0.0 L)"
        self.energia_txt = "0.0000 kWh"

    def alternar_controle_automatico(self):
        if self.controle_ativo:
            self.controle_ativo = False
            self.controle_resumo_txt = "MANUAL"
            self._ultimo_passo_ctrl = None
            return
        if not self.controle_permitido:
            return
        self.controlador.reset()
        self._ultimo_passo_ctrl = time.monotonic()
        self.controle_ativo = True
        self.controle_resumo_txt = f"AUTO (Ref {self.controle_ref_pct:.0f}%)"

    def _executar_malha_fechada(
        self,
        ts: datetime,
        nivel: float | None,
        vazao: float | None,
        freq_atual: float | None,
    ):
        permitido, motivo, freq_intertrav = avaliar_permissoes_controle(
            conectado=self.conectado,
            dados_desatualizados=self.dados_desatualizados,
            driver_confirmado=self.driver_confirmado_cod,
            inf_baixo=self.inf_baixo,
            sup_muito_alto=self.sup_muito_alto,
            nivel_atual=nivel,
        )
        self.controle_permitido = permitido
        self.controle_permissao_txt = motivo

        freq_plot = freq_atual if freq_atual is not None else self.controle_saida_hz
        agora = time.monotonic()

        if self.controle_ativo:
            if not permitido:
                if freq_intertrav is not None and self.aquisicao:
                    self.aquisicao.comandar(
                        "Intertravamento malha fechada -> 0 Hz",
                        TAGS_POR_NOME["bc.atv31_velocidade"],
                        freq_intertrav,
                    )
                self.controle_ativo = False
                self.controle_resumo_txt = "INTERTRAVADO"
                self._ultimo_passo_ctrl = None
            elif nivel is not None and self.aquisicao:
                dt = 1.0 if self._ultimo_passo_ctrl is None else max(0.1, agora - self._ultimo_passo_ctrl)
                self._ultimo_passo_ctrl = agora
                freq_cmd = self.controlador.calcular(nivel, dt)
                self.controle_saida_hz = freq_cmd
                self.controle_resumo_txt = f"AUTO ({freq_cmd:.1f} Hz)"
                freq_plot = freq_cmd
                if (agora - self._ultimo_cmd_auto_ts) >= max(0.4, self.scan_time * 0.8):
                    self._ultimo_cmd_auto_ts = agora
                    if not self.bomba_ligada:
                        self.aquisicao.comandar(
                            "Auto PI: Ligar Inversor",
                            TAGS_POR_NOME["bc.atv31_cmd"],
                            1,
                        )
                    self.aquisicao.comandar(
                        f"Auto PI: Nível {nivel:.1f}% -> {freq_cmd:.1f} Hz",
                        TAGS_POR_NOME["bc.atv31_velocidade"],
                        freq_cmd,
                    )

        if nivel is not None and vazao is not None:
            self.buffer_controle.append(
                {
                    "ts": ts,
                    "nivel": float(nivel),
                    "ref": float(self.controle_ref_pct),
                    "vazao": float(vazao),
                    "freq_cmd": float(freq_plot or 0.0),
                }
            )

    # ------------------------------------------------------------------
    # Tendências em Tempo Real
    # ------------------------------------------------------------------

    def selecionar_tendencia(self, chave: str):
        self.tendencia_ativa = chave
        if self._painel_tendencias:
            self._painel_tendencias.atualizar(self.buffer_tendencias, chave)

    # ------------------------------------------------------------------
    # Histórico via ORM (SQLite)
    # ------------------------------------------------------------------

    def abrir_menu_tags_historico(self, caller):
        itens = []
        for t in TAGS_HISTORICO:
            unid = t.unidade if t.unidade else "-"
            rotulo = f"{t.descricao} [{unid}]"
            itens.append(
                {
                    "text": rotulo,
                    "on_release": lambda tg=t, lb=rotulo: self._selecionar_tag_historico(tg, lb),
                }
            )
        self._menu_tags = MDDropdownMenu(caller=caller, items=itens, width_mult=5)
        self._menu_tags.open()

    def _selecionar_tag_historico(self, tag, rotulo: str):
        self.hist_tag_nome = tag.nome
        self.hist_tag_label = rotulo
        if self._menu_tags:
            self._menu_tags.dismiss()
        self.consultar_historico(
            self.root.ids.hist_inicio.text,
            self.root.ids.hist_fim.text,
        )

    def aplicar_intervalo_historico(self, minutos: int):
        agora = datetime.now()
        if minutos <= 0:
            self.root.ids.hist_inicio.text = ""
            self.root.ids.hist_fim.text = ""
        else:
            ini = agora - timedelta(minutes=minutos)
            self.root.ids.hist_inicio.text = ini.strftime("%d/%m/%Y %H:%M:%S")
            self.root.ids.hist_fim.text = agora.strftime("%d/%m/%Y %H:%M:%S")
        self.consultar_historico(
            self.root.ids.hist_inicio.text,
            self.root.ids.hist_fim.text,
        )

    @staticmethod
    def _parse_data_hora(texto: str) -> datetime | None:
        txt = texto.strip()
        if not txt:
            return None
        for fmt in ("%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%Y-%m-%d %H:%M:%S"):
            try:
                return datetime.strptime(txt, fmt)
            except ValueError:
                continue
        raise ValueError(f"Data/hora inválida: {txt}")

    def consultar_historico(self, ini_str: str, fim_str: str):
        try:
            ini = self._parse_data_hora(ini_str)
            fim = self._parse_data_hora(fim_str)
        except ValueError as exc:
            self.hist_status_txt = str(exc)
            return

        tag = TAGS_POR_NOME.get(self.hist_tag_nome)
        unidade = tag.unidade if tag else ""
        amostras = self.historico.consultar(self.hist_tag_nome, inicio=ini, fim=fim)
        ind = self.historico.indicadores(self.hist_tag_nome, inicio=ini, fim=fim)

        if ind["amostras"] > 0:
            unid_s = f" {unidade}" if unidade else ""
            self.hist_min = f"{ind['min']:.2f}{unid_s}"
            self.hist_media = f"{ind['media']:.2f}{unid_s}"
            self.hist_max = f"{ind['max']:.2f}{unid_s}"
            self.hist_amostras = str(ind["amostras"])
            self.hist_status_txt = f"{ind['amostras']} registro(s) encontrado(s) no banco SQLite."
        else:
            self.hist_min = "--"
            self.hist_media = "--"
            self.hist_max = "--"
            self.hist_amostras = "0"
            self.hist_status_txt = "Nenhum registro encontrado no intervalo selecionado."

        if self._painel_historico:
            titulo = tag.descricao if tag else self.hist_tag_nome
            self._painel_historico.atualizar(amostras, titulo, unidade)

    def on_stop(self):
        if self._evento_filas:
            self._evento_filas.cancel()
        if self.aquisicao is not None:
            self.aquisicao.parar()
            self.aquisicao = None
        plt.close("all")


if __name__ == "__main__":
    SupervisorioApp().run()
