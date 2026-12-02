import threading
import time
import os
from kivy.clock import Clock
from kivy.lang import Builder
from kivy.properties import BooleanProperty, NumericProperty, StringProperty
from kivymd.app import MDApp
from kivymd.uix.screen import MDScreen
from pymodbus.client import ModbusTcpClient


# Mapa de endereços Modbus (Holding Registers - 4X)
TAGS = {
    "sel_driver": 1324,        # 1=Soft, 2=Inversor, 3=Direta
    "indica_driver": 1216,     # Retorno do tipo de partida
    "ats48_cmd": 1316,         # 0=Desliga, 1=Liga, 2=Reset
    "ats48_status": 886,       # 0=Desligada, 1=Ligada
    "atv31_cmd": 1312,         # 0=Desliga, 1=Liga, 2=Reset
    "atv31_status": 888,       # 0=Desligada, 1=Ligada
    "atv31_vel": 1313,         # Div 10 (0 a 600 -> 0.0 a 60.0 Hz)
    "atv31_acc": 1314,         # 10 a 60 s
    "atv31_dcc": 1315,         # 10 a 60 s
    "tesys_cmd": 1319,         # 0=Desliga, 1=Liga, 2=Reset
    "tesys_status": 890,       # 0=Desligada, 1=Ligada
}

DRIVER_NOMES = {
    0: "NENHUM",
    1: "SOFT-START (ATS48)",
    2: "INVERSOR (ATV31)",
    3: "PARTIDA DIRETA (TESYS)",
}


class TelaPartida(MDScreen):
    # Propriedades reativas ligadas ao base.kv
    conectado = BooleanProperty(False)
    status_conexao = StringProperty("DESCONECTADO")

    driver_solicitado = NumericProperty(1)     # 1=Soft, 2=Inversor, 3=Direta
    driver_confirmado = NumericProperty(0)
    driver_confirmado_txt = StringProperty("AGUARDANDO CLP")

    bomba_ligada = BooleanProperty(False)
    estado_bomba_txt = StringProperty("PARADA")

    frequencia_hz = NumericProperty(30.0)
    acc_tempo = NumericProperty(15)
    dcc_tempo = NumericProperty(15)

    ultimo_comando_txt = StringProperty("Nenhum comando enviado")

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.client = None
        self._lock = threading.Lock()
        self._running = False
        self._thread = None

    def alternar_conexao(self, ip: str, porta: str):
        if self.conectado:
            self._desconectar()
        else:
            try:
                port_int = int(porta)
            except ValueError:
                self.status_conexao = "PORTA INVÁLIDA"
                return
            self._conectar(ip.strip(), port_int)

    def _conectar(self, ip: str, porta: int):
        self.status_conexao = f"CONECTANDO {ip}:{porta}..."
        threading.Thread(
            target=self._iniciar_cliente, args=(ip, porta), daemon=True
        ).start()

    def _iniciar_cliente(self, ip: str, porta: int):
        client = ModbusTcpClient(host=ip, port=porta, timeout=1.5)
        if client.connect():
            with self._lock:
                self.client = client
                self._running = True
            Clock.schedule_once(lambda dt: self._set_status_conexao(
                True, f"CONECTADO ({ip}:{porta})"))
            self._thread = threading.Thread(
                target=self._loop_leitura, daemon=True)
            self._thread.start()
        else:
            Clock.schedule_once(lambda dt: self._set_status_conexao(
                False, "FALHA NA CONEXÃO"))

    def _desconectar(self):
        self._running = False
        with self._lock:
            if self.client:
                self.client.close()
                self.client = None
        self._set_status_conexao(False, "DESCONECTADO")

    def _set_status_conexao(self, status: bool, texto: str):
        self.conectado = status
        self.status_conexao = texto
        if not status:
            self.driver_confirmado_txt = "DADOS DESATUALIZADOS"
            self.estado_bomba_txt = "SEM COMUNICAÇÃO"

    def _loop_leitura(self):
        """Aquisição periódica em segundo plano (scan time = 0.5s)."""
        while self._running:
            try:
                with self._lock:
                    if not self.client or not self.client.connected:
                        raise ConnectionError("Cliente desconectado")

                    r_drv = self.client.read_holding_registers(
                        TAGS["indica_driver"], count=1)
                    r_soft = self.client.read_holding_registers(
                        TAGS["ats48_status"], count=1)
                    r_inv = self.client.read_holding_registers(
                        TAGS["atv31_status"], count=1)
                    r_dir = self.client.read_holding_registers(
                        TAGS["tesys_status"], count=1)

                if any(r.isError() for r in (r_drv, r_soft, r_inv, r_dir)):
                    raise ConnectionError("Erro de leitura Modbus")

                drv = r_drv.registers[0]
                soft_on = bool(r_soft.registers[0])
                inv_on = bool(r_inv.registers[0])
                dir_on = bool(r_dir.registers[0])

                ligada = (
                    (drv == 1 and soft_on)
                    or (drv == 2 and inv_on)
                    or (drv == 3 and dir_on)
                )

                Clock.schedule_once(
                    lambda dt, d=drv, l=ligada: self._atualizar_ui(d, l)
                )
            except Exception:
                self._running = False
                Clock.schedule_once(
                    lambda dt: self._set_status_conexao(
                        False, "PERDA DE COMUNICAÇÃO")
                )
                break

            time.sleep(0.5)

    def _atualizar_ui(self, drv: int, ligada: bool):
        self.driver_confirmado = drv
        self.driver_confirmado_txt = DRIVER_NOMES.get(
            drv, f"DESCONHECIDO ({drv})")
        self.bomba_ligada = ligada
        self.estado_bomba_txt = "EM OPERAÇÃO (LIGADA)" if ligada else "PARADA (NORMAL)"

    def _escrever_registrador(self, endereco: int, valor: int, descricao: str):
        if not self.conectado:
            self.ultimo_comando_txt = "Bloqueado: CLP desconectado"
            return

        def worker():
            try:
                with self._lock:
                    res = self.client.write_register(endereco, int(valor))
                if res.isError():
                    msg = f"Erro ao enviar: {descricao}"
                else:
                    msg = f"Enviado: {descricao} (Reg {endereco} = {valor})"
            except Exception as e:
                msg = f"Falha de escrita: {e}"
            Clock.schedule_once(lambda dt: setattr(
                self, "ultimo_comando_txt", msg))

        threading.Thread(target=worker, daemon=True).start()

    # --- AÇÕES DA INTERFACE ---

    def selecionar_partida(self, tipo: int):
        """tipo: 1=Soft-Start, 2=Inversor, 3=Direta"""
        self.driver_solicitado = tipo
        self._escrever_registrador(
            TAGS["sel_driver"], tipo, f"Seleção {DRIVER_NOMES[tipo]}"
        )

    def comandar_bomba(self, acao: int):
        """acao: 1=Ligar, 0=Desligar, 2=Reset"""
        mapa_cmd = {
            1: TAGS["ats48_cmd"],
            2: TAGS["atv31_cmd"],
            3: TAGS["tesys_cmd"],
        }
        nomes_acao = {0: "DESLIGAR", 1: "LIGAR", 2: "RESET"}
        reg = mapa_cmd.get(self.driver_solicitado)
        if reg is not None:
            self._escrever_registrador(
                reg, acao, f"{nomes_acao[acao]} ({DRIVER_NOMES[self.driver_solicitado]})"
            )

    def atualizar_frequencia(self, valor_hz: float):
        """Atualiza o valor visual do slider (0 a 60 Hz)."""
        self.frequencia_hz = round(valor_hz, 1)

    def enviar_frequencia(self):
        """Envia frequência ao inversor aplicando escala Div=10 (ex: 45.5 Hz -> 455)."""
        valor_reg = int(round(self.frequencia_hz * 10))
        self._escrever_registrador(
            TAGS["atv31_vel"], valor_reg, f"Frequência {self.frequencia_hz:.1f} Hz"
        )

    def enviar_rampas(self, acc_str: str, dcc_str: str):
        """Envia rampas de aceleração e desaceleração (10s a 60s) para o Inversor."""
        try:
            acc = max(
                10, min(60, int(round(float(acc_str.replace(",", ".").strip())))))
            dcc = max(
                10, min(60, int(round(float(dcc_str.replace(",", ".").strip())))))
        except ValueError:
            self.ultimo_comando_txt = "Rampas inválidas (use valores de 10 a 60)"
            return

        self.acc_tempo = acc
        self.dcc_tempo = dcc
        self._escrever_registrador(TAGS["atv31_acc"], acc, f"Rampa ACC {acc}s")
        self._escrever_registrador(TAGS["atv31_dcc"], dcc, f"Rampa DCC {dcc}s")


class SupervisorioBombaApp(MDApp):
    def build(self):
        self.title = "Supervisório Bancada de Bombeamento - Seleção de Partida"
        self.theme_cls.theme_style = "Light"
        self.theme_cls.primary_palette = "BlueGray"
        kv_path = os.path.join(os.path.dirname(
            os.path.abspath(__file__)), "base.kv")
        Builder.load_file(kv_path)
        return TelaPartida()

    def on_stop(self):
        if self.root:
            self.root._desconectar()


if __name__ == "__main__":
    SupervisorioBombaApp().run()
