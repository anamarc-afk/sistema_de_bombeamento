import struct

from pymodbus.client import ModbusTcpClient
from kivymd.app import MDApp
from kivy.uix.boxlayout import BoxLayout
from kivy.clock import Clock
from kivy.lang import Builder


def decode_ieee(raw):
    """Converte um inteiro de 32 bits em float IEEE 754."""
    return struct.unpack(">f", struct.pack(">I", raw))[0]


class LeitorTemperaturasModbus:
    """
    Classe responsável exclusiva pela comunicação Modbus com os sensores de temperatura.
    """

    def __init__(self, host='10.15.30.181', port=502):
        self.client = ModbusTcpClient(host, port=port)
        self.conectado = False

    def conectar(self):
        self.conectado = self.client.connect()
        return self.conectado

    def desconectar(self):
        self.client.close()
        self.conectado = False

    # def ler_temperaturas(self):

    #     if not self.conectado:
    #         return None

    #     try:
    #         resposta = self.client.read_holding_registers(
    #             address=700, count=8, device_id=1)
    #         if resposta.isError():
    #             print(f"Resposta Modbus com erro: {resposta}")
    #             return None

    #         regs = resposta.registers
    #         dt = self.client.DATATYPE.FLOAT32

    #         def conv(i):
    #             valor = self.client.convert_from_registers(
    #                 regs[i:i + 2], data_type=dt, word_order="little")
    #             return valor - 273.15  # Kelvin -> °C

    #         return {
    #             "temp_r": conv(0),
    #             "temp_s": conv(2),
    #             "temp_t": conv(4),
    #             "temp_carc": conv(6),
    #         }
    #     except Exception as e:
    #         print(f"Erro na leitura Modbus: {e}")
    #         return None

    def _ler_registradores(self, endereco, quantidade):
        """Retorna a lista de registradores ou None em caso de erro."""
        if not self.conectado:
            return None
        try:
            try:
                resp = self.client.read_holding_registers(
                    address=endereco, count=quantidade, device_id=1)
            except TypeError:
                resp = self.client.read_holding_registers(
                    address=endereco, count=quantidade, slave=1)
        except Exception as e:
            print(f"Erro Modbus: {e}")
            return None
        if resp.isError():
            return None
        return resp.registers

    def ler_temperaturas(self, endereco, div=1):
        """
        Lê um float32 armazenado em dois Holding Registers consecutivos
        e aplica a escala de engenharia.

        valor_engenharia = valor_numerico / Div

        Ordem de palavras: little (palavra baixa primeiro).
        """
        try:
            resposta = self._ler_registradores(endereco, 2)

            if resposta is None or len(resposta) != 2:
                print(f"Falha na leitura do float no endereço {endereco}.")
                return None

            palavra_baixa = resposta[0]
            palavra_alta = resposta[1]
            raw = (palavra_alta << 16) | palavra_baixa

            valor_numerico = decode_ieee(raw)
            return valor_numerico / div

        except Exception as e:
            print(f"Erro ao ler float no endereço {endereco}: {e.args}")
            return None


class PainelTemperaturas(BoxLayout):
    """
    Classe de Interface Gráfica Kivy para exibição das temperaturas.
    """

    def __init__(self, leitor_modbus, **kwargs):
        super(PainelTemperaturas, self).__init__(**kwargs)
        self.leitor = leitor_modbus

    def iniciar_atualizacao(self, intervalo=1.0):
        # Tenta conectar e agenda a atualização periódica
        if self.leitor.conectar():
            self.ids.lbl_status.text = "Status: Conectado"
            self.ids.lbl_status.color = (0, 1, 0, 1)
        else:
            self.ids.lbl_status.text = "Status: Falha na Conexão Modbus"
            self.ids.lbl_status.color = (1, 0, 0, 1)

        Clock.schedule_interval(self.atualizar_dados, intervalo)

    def atualizar_dados(self, dt):
        r = self.leitor.ler_temperaturas(700, div=10)
        s = self.leitor.ler_temperaturas(702, div=10)
        t = self.leitor.ler_temperaturas(704, div=10)
        carc = self.leitor.ler_temperaturas(706, div=10)

        if None not in (r, s, t, carc):

            self.ids.lbl_temp_r.text = f"Temp Enrolamento R: {r:.1f} °C"
            self.ids.lbl_temp_s.text = f"Temp Enrolamento S: {s:.1f} °C"
            self.ids.lbl_temp_t.text = f"Temp Enrolamento T: {t:.1f} °C"
            self.ids.lbl_temp_carc.text = f"Temp Carcaça: {carc:.1f} °C"
            self.ids.lbl_status.text = "Status: Conectado e Lendo"
            self.ids.lbl_status.color = (0, 1, 0, 1)
        else:
            self.ids.lbl_status.text = "Status: Falha na Leitura (Dados Desatualizados)"
            self.ids.lbl_status.color = (1, 0, 0, 1)


class SistemaSupervisorioApp(MDApp):
    """
    App principal.
    """

    def build(self):
        self.theme_cls.theme_style = "Dark"
        Builder.load_file('base.kv')
        leitor = LeitorTemperaturasModbus(host='10.15.30.181', port=502)
        painel = PainelTemperaturas(leitor_modbus=leitor)
        painel.iniciar_atualizacao(intervalo=1.0)
        return painel


if __name__ == '__main__':
    SistemaSupervisorioApp().run()
