"""Estratégia A: controle de nível em malha fechada e volume bombeado.

bc.sp_pid está com defeito na bancada; por isso o PI do supervisório atua na
frequência do inversor (bc.atv31_velocidade, 0 a 60 Hz).
"""


class ControladorNivel:
    """PI com anti-windup. Entrada: nível (%). Saída: frequência (Hz). Ação direta."""

    def __init__(self, kp=0.8, ki=0.05, saida_min=0.0, saida_max=60.0):
        self.kp, self.ki = kp, ki
        self.saida_min, self.saida_max = saida_min, saida_max
        self.referencia = 50.0
        self.integral = 0.0

    def reset(self):
        self.integral = 0.0

    def calcular(self, nivel, dt):
        erro = self.referencia - nivel
        integral = self.integral + erro * dt
        u = self.kp * erro + self.ki * integral
        if self.saida_min < u < self.saida_max:   # congela a integral na saturação
            self.integral = integral
        return min(self.saida_max, max(self.saida_min, u))


class Integrador:
    """Integração trapezoidal: total += média(valor) * dt * fator."""

    def __init__(self, fator=1.0):
        self.fator = fator
        self.total = 0.0
        self._ant = None

    def reset(self):
        self.total, self._ant = 0.0, None

    def atualizar(self, t, valor):
        if valor is None:                 # perda de dado: não integra a lacuna
            self._ant = None
            return self.total
        if self._ant is not None:
            dt = t - self._ant[0]
            if 0 < dt < 30:
                self.total += 0.5 * (valor + self._ant[1]) * dt * self.fator
        self._ant = (t, valor)
        return self.total


class VolumeBombeado(Integrador):
    """Vazão em m³/h -> volume em m³ (fator 1/3600 s)."""

    def __init__(self):
        super().__init__(fator=1.0 / 3600.0)

    @property
    def litros(self):
        return self.total * 1000.0


class EnergiaAtiva(Integrador):
    """Potência em W -> energia em kWh."""

    def __init__(self):
        super().__init__(fator=1.0 / 3.6e6)
