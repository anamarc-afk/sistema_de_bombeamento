"""Estratégia A: controle de nível em malha fechada (PI no inversor) e volume bombeado.

Como bc.sp_pid (1302) está marcado como defeituoso na bancada, o controlador PI do
supervisório atua diretamente na frequência do inversor (bc.atv31_velocidade,
endereço 1313, Div 10, faixa 0 a 60 Hz).
"""
from __future__ import annotations

from typing import Optional


class ControladorNivel:
    """PI discreto com anti-windup. Entrada: nível LIT-01 (%). Saída: frequência (Hz)."""

    def __init__(
        self,
        kp: float = 1.2,
        ki: float = 0.08,
        saida_min: float = 0.0,
        saida_max: float = 60.0,
        referencia: float = 55.0,
    ):
        self.kp = float(kp)
        self.ki = float(ki)
        self.saida_min = float(saida_min)
        self.saida_max = float(saida_max)
        self.referencia = float(referencia)
        self.integral = 0.0
        self.ultimo_erro = 0.0
        self.ultima_saida = 0.0

    def reset(self) -> None:
        self.integral = 0.0
        self.ultimo_erro = 0.0
        self.ultima_saida = 0.0

    def calcular(self, nivel: float, dt: float) -> float:
        """Calcula frequência desejada (Hz) com ação direta e anti-windup."""
        if dt <= 0:
            return self.ultima_saida
        erro = self.referencia - float(nivel)
        self.ultimo_erro = erro
        p = self.kp * erro
        integral_cand = self.integral + erro * dt
        u_unsat = p + self.ki * integral_cand
        u = min(self.saida_max, max(self.saida_min, u_unsat))
        # Anti-windup: só integra se não estiver saturado ou se o erro ajudar a dessaturar
        if (self.saida_min < u_unsat < self.saida_max) or (
            u_unsat >= self.saida_max and erro < 0
        ) or (u_unsat <= self.saida_min and erro > 0):
            self.integral = integral_cand
        self.ultima_saida = round(u, 1)
        return self.ultima_saida


class Integrador:
    """Integração trapezoidal no tempo: total += média(valor) * dt * fator."""

    def __init__(self, fator: float = 1.0):
        self.fator = float(fator)
        self.total = 0.0
        self._ant: Optional[tuple[float, float]] = None

    def reset(self) -> None:
        self.total = 0.0
        self._ant = None

    def atualizar(self, t: float, valor: Optional[float]) -> float:
        if valor is None:
            self._ant = None
            return self.total
        val = max(0.0, float(valor))
        if self._ant is not None:
            dt = float(t) - self._ant[0]
            if 0 < dt < 30.0:
                self.total += 0.5 * (val + self._ant[1]) * dt * self.fator
        self._ant = (float(t), val)
        return self.total


class VolumeBombeado(Integrador):
    """Integra vazão em m³/h no tempo -> volume acumulado em m³ (fator 1/3600)."""

    def __init__(self):
        super().__init__(fator=1.0 / 3600.0)

    @property
    def litros(self) -> float:
        return self.total * 1000.0


class EnergiaAtiva(Integrador):
    """Integra potência ativa em W no tempo -> energia acumulada em kWh."""

    def __init__(self):
        super().__init__(fator=1.0 / 3.6e6)


def avaliar_permissoes_controle(
    conectado: bool,
    dados_desatualizados: bool,
    driver_confirmado: int,
    inf_baixo: bool,
    sup_muito_alto: bool,
    nivel_atual: Optional[float],
) -> tuple[bool, str, Optional[float]]:
    """Avalia permissões e intertravamentos para atuação em malha fechada.

    Retorna (permitido, mensagem_motivo, freq_forcada_ou_None).
    """
    if not conectado or dados_desatualizados:
        return False, "BLOQUEADO: Sem comunicação ou dados desatualizados", None
    if inf_baixo:
        return False, "INTERTRAVAMENTO: Reservatório inferior em NB (proteção a seco)", 0.0
    if sup_muito_alto or (nivel_atual is not None and nivel_atual >= 95.0):
        return False, "INTERTRAVAMENTO: Tanque superior em NAA (>= 95%)", 0.0
    if int(driver_confirmado) != 2:
        return False, "BLOQUEADO: Confirme o acionamento por INVERSOR (ATV31)", None
    return True, "PERMITIDO: Inversor confirmado e intertravamentos normais", None
