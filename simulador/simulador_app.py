"""
Aplicação Gráfica do Simulador — Bancada de Bombeamento (ENE118 / UFJF)
Python 3.10+ | KivyMD 1.2.0 | PyModbus 3.x
Projetada segundo as diretrizes da ISA-101 / High Performance HMI.
"""

from __future__ import annotations
import asyncio
import os
import threading
import traceback

from kivy.clock import Clock
from kivy.core.window import Window
from kivy.lang import Builder
from kivy.properties import (
    BooleanProperty,
    ListProperty,
    NumericProperty,
    StringProperty,
)
from kivymd.app import MDApp
from kivymd.uix.boxlayout import MDBoxLayout

from simulador_modbus_engine import DRIVER_NOMES, SimuladorBombeamentoEngine

Window.size = (1180, 740)
Window.minimum_width = 960
Window.minimum_height = 640


class IndicadorAnalogicoISA101(MDBoxLayout):
    """Indicador analógico contextual com faixa normal e ponteiro móvel (HP-HMI Fig. 7 e 14)."""

    titulo = StringProperty("VARIÁVEL")
    unidade = StringProperty("")
    escala_min = NumericProperty(0.0)
    escala_max = NumericProperty(100.0)
    norm_min = NumericProperty(20.0)
    norm_max = NumericProperty(80.0)

    valor_texto = StringProperty("--")
    valor_frac = NumericProperty(0.0)
    norm_min_frac = NumericProperty(0.2)
    norm_max_frac = NumericProperty(0.8)

    em_alarme = BooleanProperty(False)
    badge_alarme = StringProperty("")
    alarme_opacidade = NumericProperty(1.0)
    cor_borda = ListProperty([0.55, 0.58, 0.60, 1])
    cor_ponteiro = ListProperty([0.16, 0.22, 0.28, 1])
    cor_alarme_fundo = ListProperty([0.80, 0.16, 0.16, 1])
    cor_alarme_texto = ListProperty([1, 1, 1, 1])

    def atualizar(
        self,
        valor: float,
        formato: str = "{:.1f}",
        prioridade_alarme: int = 0,
        piscar_visivel: bool = True,
    ):
        span = max(1e-6, self.escala_max - self.escala_min)
        self.norm_min_frac = max(
            0.0, min(1.0, (self.norm_min - self.escala_min) / span))
        self.norm_max_frac = max(
            0.0, min(1.0, (self.norm_max - self.escala_min) / span))
        self.valor_frac = max(0.0, min(1.0, (valor - self.escala_min) / span))
        self.valor_texto = f"{formato.format(valor)} {self.unidade}".strip()

        if prioridade_alarme == 1:
            self.em_alarme = True
            self.badge_alarme = " ! [P1] CRÍTICO "
            self.cor_borda = [0.80, 0.16, 0.16, 1]
            self.cor_ponteiro = [0.80, 0.16, 0.16, 1]
            self.cor_alarme_fundo = [0.80, 0.16, 0.16, 1]
            self.cor_alarme_texto = [1, 1, 1, 1]
            self.alarme_opacidade = 1.0 if piscar_visivel else 0.25
        elif prioridade_alarme == 2:
            self.em_alarme = True
            self.badge_alarme = " ! [P2] ALERTA "
            self.cor_borda = [0.82, 0.58, 0.05, 1]
            self.cor_ponteiro = [0.82, 0.58, 0.05, 1]
            self.cor_alarme_fundo = [0.92, 0.72, 0.10, 1]
            self.cor_alarme_texto = [0.10, 0.10, 0.10, 1]
            self.alarme_opacidade = 1.0 if piscar_visivel else 0.25
        else:
            self.em_alarme = False
            self.badge_alarme = ""
            self.cor_borda = [0.55, 0.58, 0.60, 1]
            self.cor_ponteiro = [0.16, 0.22, 0.28, 1]
            self.alarme_opacidade = 1.0


class SimboloBombaISA101(MDBoxLayout):
    """Representação 2D da motobomba com codificação redundante (luminância + texto)."""

    ligada = BooleanProperty(False)
    detalhe_texto = StringProperty("Acionamento: Aguardando...")


class SimuladorISA101Root(MDBoxLayout):
    tela_atual = StringProperty("L1")
    ambiente_header = StringProperty(
        "Ambiente: Simulador Local (127.0.0.1:5020)")
    servidor_ativo = BooleanProperty(False)
    modo_simulacao = StringProperty("DINAMICO")

    # Barra de alarmes ISA-101
    cor_barra_alarme = ListProperty([0.76, 0.78, 0.80, 1])
    cor_texto_alarme = ListProperty([0.16, 0.18, 0.20, 1])
    icone_alarme = StringProperty("check-circle-outline")
    texto_barra_alarme = StringProperty("SISTEMA NORMAL — SEM ALARMES ATIVOS")
    tem_alarme_nao_reconhecido = BooleanProperty(False)

    # Textos Nível 1
    cmd_solicitado_txt = StringProperty("Solicitado: --")
    retorno_confirmado_txt = StringProperty("Confirmado CLP: --")
    resumo_hidraulico_txt = StringProperty("")
    resumo_eletrico_txt = StringProperty("")
    resumo_termico_txt = StringProperty("")

    # Flags de falhas injetadas (Nível 2)
    falha_sobretemp = BooleanProperty(False)
    falha_sobrecorr = BooleanProperty(False)
    falha_subtensao = BooleanProperty(False)
    falha_retorno = BooleanProperty(False)
    falha_nivel_alto = BooleanProperty(False)

    # Textos Nível 3
    tabela_tags_txt = StringProperty("")
    log_txt = StringProperty("")

    def __init__(self, engine: SimuladorBombeamentoEngine, **kwargs):
        super().__init__(**kwargs)
        self.engine = engine
        self._blink_state = True
        Clock.schedule_interval(self._tick_ui, 0.5)

    def mudar_tela(self, nome: str):
        self.tela_atual = nome
        self.ids.sm.current = nome

    def alternar_servidor(self, host: str, porta_str: str):
        if self.engine.estado.servidor_ativo:
            self.engine.parar_servidor()
        else:
            try:
                porta = int(porta_str.strip())
            except ValueError:
                self.engine.registrar_log(
                    "Porta inválida informada na interface.")
                return
            threading.Thread(
                target=_iniciar_servidor_seguro,
                args=(self.engine, host.strip(), porta),
                daemon=True,
            ).start()

    def definir_modo(self, modo: str):
        self.engine.estado.modo_simulacao = modo
        self.modo_simulacao = modo
        self.engine.registrar_log(
            f"Modo de sinais sintéticos alterado para: {modo}")

    def ajustar_tensao(self, valor: float):
        self.engine.estado.manual_tensao_v = round(valor, 1)

    def ajustar_carga(self, valor: float):
        self.engine.estado.manual_carga_pct = round(valor, 1)

    def ajustar_temp_amb(self, valor: float):
        self.engine.estado.manual_temp_amb_c = round(valor, 1)

    def ajustar_consumo(self, valor: float):
        self.engine.estado.manual_consumo_m3h = round(valor, 2)

    def alternar_falha(self, tipo: str):
        e = self.engine.estado
        if tipo == "sobretemp":
            e.falha_sobretemperatura = not e.falha_sobretemperatura
        elif tipo == "sobrecorr":
            e.falha_sobrecorrente = not e.falha_sobrecorrente
        elif tipo == "subtensao":
            e.falha_subtensao = not e.falha_subtensao
        elif tipo == "retorno":
            e.falha_retorno_clp = not e.falha_retorno_clp
        elif tipo == "nivel_alto":
            e.falha_nivel_alto = not e.falha_nivel_alto
            if not e.falha_nivel_alto and e.nivel_tanque >= 95.0:
                e.nivel_tanque = 75.0
                e.nivel_inferior = 30.0
        self.engine.registrar_log(
            f"Injeção de falha alternada: {tipo.upper()}")

    def resetar_falhas(self):
        self.engine.resetar_falhas()

    def reconhecer_alarmes(self):
        self.engine.reconhecer_alarmes()

    def _tick_ui(self, _dt: float):
        self._blink_state = not self._blink_state
        e = self.engine.estado

        self.servidor_ativo = e.servidor_ativo
        self.modo_simulacao = e.modo_simulacao
        status_srv = "ONLINE" if e.servidor_ativo else "PARADO"
        self.ambiente_header = (
            f"Simulador Local ({e.host}:{e.porta}) [{status_srv}] | PyModbus {e.pymodbus_versao}"
        )

        # Falhas injetadas
        self.falha_sobretemp = e.falha_sobretemperatura
        self.falha_sobrecorr = e.falha_sobrecorrente
        self.falha_subtensao = e.falha_subtensao
        self.falha_retorno = e.falha_retorno_clp
        self.falha_nivel_alto = e.falha_nivel_alto

        # Avaliação da barra de alarmes (ISA-101)
        ativos = [a for a in e.alarmes.values() if a.ativo]
        nao_rec = [a for a in ativos if not a.reconhecido]
        self.tem_alarme_nao_reconhecido = len(nao_rec) > 0

        if ativos:
            ativos.sort(key=lambda a: a.prioridade)
            principal = ativos[0]
            piscar = (not principal.reconhecido) and (not self._blink_state)
            if principal.prioridade == 1:
                self.cor_barra_alarme = [
                    0.55, 0.12, 0.12, 1] if piscar else [0.80, 0.16, 0.16, 1]
                self.cor_texto_alarme = [1, 1, 1, 1]
                self.icone_alarme = "alert-octagon"
            else:
                self.cor_barra_alarme = [
                    0.72, 0.52, 0.08, 1] if piscar else [0.92, 0.72, 0.10, 1]
                self.cor_texto_alarme = [0.10, 0.10, 0.10, 1]
                self.icone_alarme = "alert"
            extra = f" (+{len(ativos) - 1} outros)" if len(ativos) > 1 else ""
            rec_tag = " [NÃO RECONHECIDO]" if not principal.reconhecido else " [RECONHECIDO]"
            self.texto_barra_alarme = f"[P{principal.prioridade}] {principal.mensagem}{rec_tag}{extra}"
        else:
            self.cor_barra_alarme = [0.76, 0.78, 0.80, 1]
            self.cor_texto_alarme = [0.18, 0.20, 0.22, 1]
            self.icone_alarme = "check-circle-outline"
            self.texto_barra_alarme = "CONDIÇÃO NORMAL — SEM ALARMES ATIVOS"

        # Nível 1: Bomba + Comando vs Retorno
        drv_sol = DRIVER_NOMES.get(e.sel_driver, f"DESC ({e.sel_driver})")
        drv_conf = DRIVER_NOMES.get(
            e.indica_driver, f"DESC ({e.indica_driver})")
        cmd_map = {1: e.ats48_cmd, 2: e.atv31_cmd, 3: e.tesys_cmd}
        cmd_val = cmd_map.get(e.sel_driver, 0)
        cmd_txt = {0: "DESLIGAR", 1: "LIGAR",
                   2: "RESET"}.get(cmd_val, str(cmd_val))

        self.ids.simbolo_bomba.ligada = e.bomba_ligada
        self.ids.simbolo_bomba.detalhe_texto = (
            f"Partida: {drv_conf} | Freq. Atual: {e.freq_atual_hz:.1f} Hz (SP: {e.atv31_vel_sp:.1f} Hz)"
        )
        self.cmd_solicitado_txt = (
            f"Solicitado: {drv_sol} | Ação: {cmd_txt} | ACC={e.atv31_acc}s DCC={e.atv31_dcc}s"
        )
        self.retorno_confirmado_txt = (
            f"Confirmado CLP: {drv_conf} | Bomba: {'LIGADA' if e.bomba_ligada else 'PARADA'}"
        )

        # Indicadores Analógicos (Nível 1)
        al_volt = e.alarmes["VOLT_DEV"]
        al_curr = e.alarmes["OVER_CURR"]
        al_temp = e.alarmes["OVER_TEMP"]
        al_nivel = e.alarmes["HIGH_LEVEL"]

        self.ids.ind_nivel.atualizar(
            e.nivel_tanque,
            "{:.1f}",
            prioridade_alarme=1 if al_nivel.ativo else 0,
            piscar_visivel=al_nivel.reconhecido or self._blink_state,
        )
        self.ids.ind_vazao.atualizar(e.vazao_fit01, "{:.2f}")
        self.ids.ind_pressao.atualizar(e.pressao_pit01, "{:.2f}")

        self.ids.ind_tensao.atualizar(
            e.tensao_media,
            "{:.1f}",
            prioridade_alarme=2 if al_volt.ativo else 0,
            piscar_visivel=al_volt.reconhecido or self._blink_state,
        )
        self.ids.ind_corrente.atualizar(
            e.corrente_media,
            "{:.1f}",
            prioridade_alarme=1 if al_curr.ativo else 0,
            piscar_visivel=al_curr.reconhecido or self._blink_state,
        )
        temp_max = max(e.temp_r, e.temp_s, e.temp_t)
        self.ids.ind_temp.atualizar(
            temp_max,
            "{:.1f}",
            prioridade_alarme=1 if al_temp.ativo else 0,
            piscar_visivel=al_temp.reconhecido or self._blink_state,
        )

        self.resumo_hidraulico_txt = (
            f"Hidráulica: Tanque Sup. (LIT01)={e.nivel_tanque:.1f}% | Reserv. Inf.={e.nivel_inferior:.1f}% | "
            f"Vazão (FIT01)={e.vazao_fit01:.2f} m³/h | Consumo={e.manual_consumo_m3h:.1f} m³/h | "
            f"Pressão (PIT01)={e.pressao_pit01:.2f} kgf/cm² | Reg 716=0b{e.nivel_bits:08b} ({e.nivel_bits})"
        )
        self.resumo_eletrico_txt = (
            f"Tensões (V): RS={e.tensao_rs:.1f} | ST={e.tensao_st:.1f} | TR={e.tensao_tr:.1f} | Rede={e.freq_rede_hz:.2f} Hz\n"
            f"Correntes (A): R={e.corrente_r:.1f} | S={e.corrente_s:.1f} | T={e.corrente_t:.1f} | N={e.corrente_n:.1f}"
        )
        self.resumo_termico_txt = (
            f"Temperaturas (°C): Enrol. R={e.temp_r:.1f} | S={e.temp_s:.1f} | T={e.temp_t:.1f} | Carcaça={e.temp_carcaca:.1f}\n"
            f"Demanda (kW): Atual={e.demanda_atual:.1f} | Média={e.demanda_media:.1f} | Pico={e.demanda_pico:.1f} | FP={e.fp_total:.3f}"
        )

        # Nível 3: Atualiza tabela e log apenas se visível
        if self.tela_atual == "L3":
            linhas = self.engine.obter_tabela_tags()
            cab = f"{'REG':<6} {'TAG':<18} {'TIPO':<8} {'BRUTO':>10} {'ENGENHARIA':>14} {'ACESSO':<6} {'ESTADO'}"
            sep = "-" * 78
            corpo = [
                f"{l['addr']:<6} {l['nome']:<18} {l['tipo']:<8} {l['bruto']:>10} "
                f"{l['eng'] + ' ' + l['unidade']:>14} {l['acesso']:<6} {l['status']}"
                for l in linhas
            ]
            self.tabela_tags_txt = "\n".join([cab, sep] + corpo)
            self.log_txt = "\n".join(list(self.engine.logs)[-80:])


def _iniciar_servidor_seguro(engine, host=None, porta=None):
    try:
        if host is not None and porta is not None:
            engine.iniciar_servidor(host, porta)
        else:
            engine.iniciar_servidor()
    except Exception:
        print("=== ERRO NO SERVIDOR MODBUS ===")
        traceback.print_exc()


class SimuladorBombeamentoISA101App(MDApp):
    def build(self):
        self.title = "Simulador Bancada de Bombeamento — ISA-101 (ENE118)"
        self.theme_cls.theme_style = "Light"
        self.theme_cls.primary_palette = "BlueGray"

        kv_path = os.path.join(os.path.dirname(
            os.path.abspath(__file__)), "simulador_isa101.kv")
        Builder.load_file(kv_path)

        self.engine = SimuladorBombeamentoEngine()
        threading.Thread(
            target=_iniciar_servidor_seguro,
            args=(self.engine,),
            daemon=True,
        ).start()
        return SimuladorISA101Root(engine=self.engine)

    def on_stop(self):
        if hasattr(self, "engine"):
            self.engine.encerrar()


if __name__ == "__main__":
    SimuladorBombeamentoISA101App().run()
