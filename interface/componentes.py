"""Componentes visuais reutilizáveis segundo ISA-101 / High-Performance HMI (KivyMD 2.0.1)."""
from __future__ import annotations

from kivy.graphics import Color, Ellipse, Line, Rectangle, Triangle
from kivy.metrics import dp
from kivy.properties import BooleanProperty, ListProperty, NumericProperty, StringProperty
from kivy.uix.widget import Widget
from kivymd.uix.boxlayout import MDBoxLayout
from kivymd.uix.card import MDCard


class CartaoAnalogicoISA101(MDCard):
    """Indicador analógico ISA-101 com faixa normal, escala, unidade e ponteiro móvel."""

    titulo = StringProperty("")
    valor_txt = StringProperty("--")
    escala_txt = StringProperty("0 - 100")
    valor_frac = NumericProperty(0.0)
    norm_min_frac = NumericProperty(0.15)
    norm_max_frac = NumericProperty(0.80)
    em_alarme = BooleanProperty(False)
    desatualizado = BooleanProperty(True)


class CartaoTagISA101(MDCard):
    """Cartão neutro para exibição de grandeza com faixa/unidade e estado de alarme."""

    titulo = StringProperty("")
    valor_txt = StringProperty("--")
    faixa_txt = StringProperty("")
    em_alarme = BooleanProperty(False)
    desatualizado = BooleanProperty(True)


class LedEstadoISA101(MDBoxLayout):
    """Indicador discreto redundante (símbolo circular + texto explícito)."""

    texto = StringProperty("")
    ativo = BooleanProperty(False)
    critico = BooleanProperty(False)


class SinoticoBombeamento(Widget):
    """Representação esquemática ISA-101 da bancada de bombeamento hidráulica.

    Exibe reservatório inferior, bomba centrífuga, tubulação de recalque/retorno
    com fluxo direcional e tanque superior com visor de nível e marcas NB/NA/NAA.
    A válvula defeituosa XV-01 (bc.sol_inf) é omitida conforme diretriz do projeto.
    """

    bomba_ligada = BooleanProperty(False)
    em_fluxo = BooleanProperty(False)
    divergencia = BooleanProperty(False)
    desatualizado = BooleanProperty(True)
    nivel_sup_pct = NumericProperty(45.0)
    nivel_inf_alto = BooleanProperty(False)
    nivel_inf_baixo = BooleanProperty(False)
    cor_fundo = ListProperty([0.91, 0.92, 0.93, 1.0])

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.bind(
            pos=self._redesenhar,
            size=self._redesenhar,
            bomba_ligada=self._redesenhar,
            em_fluxo=self._redesenhar,
            divergencia=self._redesenhar,
            desatualizado=self._redesenhar,
            nivel_sup_pct=self._redesenhar,
            nivel_inf_alto=self._redesenhar,
            nivel_inf_baixo=self._redesenhar,
        )

    def _redesenhar(self, *_args):
        self.canvas.clear()
        x, y = self.pos
        w, h = self.size
        if w <= 10 or h <= 10:
            return

        # Cores ISA-101 neutras; destaque apenas para fluxo ativo ou condição anormal
        cor_tubo = (0.20, 0.45, 0.65, 1.0) if (self.em_fluxo and not self.desatualizado) else (0.52, 0.55, 0.58, 1.0)
        cor_retorno = (0.58, 0.60, 0.63, 1.0)
        cor_tanque_fill = (0.83, 0.85, 0.87, 1.0)
        cor_tanque_borda = (0.38, 0.41, 0.44, 1.0)
        cor_agua = (0.65, 0.56, 0.40, 0.7) if self.desatualizado else (0.24, 0.48, 0.66, 0.90)

        if self.divergencia:
            cor_bomba_borda = (0.82, 0.16, 0.16, 1.0)
            cor_bomba_fill = (0.97, 0.84, 0.84, 1.0)
        elif self.desatualizado:
            cor_bomba_borda = (0.78, 0.50, 0.10, 1.0)
            cor_bomba_fill = (0.74, 0.72, 0.68, 1.0)
        elif self.bomba_ligada:
            # ISA-101: equipamento ligado em tom claro/ativo
            cor_bomba_borda = (0.16, 0.28, 0.38, 1.0)
            cor_bomba_fill = (0.97, 0.98, 0.99, 1.0)
        else:
            # ISA-101: equipamento parado em cinza escuro neutro (estado normal)
            cor_bomba_borda = (0.22, 0.24, 0.27, 1.0)
            cor_bomba_fill = (0.42, 0.45, 0.48, 1.0)

        with self.canvas:
            # Fundo neutro do sinótico
            Color(*self.cor_fundo)
            Rectangle(pos=(x, y), size=(w, h))

            # Tubulação sucção -> bomba -> recalque -> tanque superior
            Color(*cor_tubo)
            Line(
                points=[
                    x + w * 0.25, y + h * 0.28,
                    x + w * 0.46, y + h * 0.28,
                    x + w * 0.46, y + h * 0.78,
                    x + w * 0.68, y + h * 0.78,
                ],
                width=dp(3.2),
            )

            # Setas de direção do fluxo no recalque (visíveis quando há vazão)
            if self.em_fluxo and not self.desatualizado:
                Color(0.14, 0.36, 0.56, 1.0)
                # Seta subindo na tubulação vertical
                ax1, ay1 = x + w * 0.46, y + h * 0.56
                Triangle(points=[ax1, ay1 + dp(8), ax1 - dp(6), ay1 - dp(4), ax1 + dp(6), ay1 - dp(4)])
                # Seta entrando no tanque superior
                ax2, ay2 = x + w * 0.59, y + h * 0.78
                Triangle(points=[ax2 + dp(8), ay2, ax2 - dp(4), ay2 + dp(6), ax2 - dp(4), ay2 - dp(6)])

            # Tubulação de retorno (tanque superior -> reservatório inferior)
            Color(*cor_retorno)
            Line(
                points=[
                    x + w * 0.77, y + h * 0.36,
                    x + w * 0.77, y + h * 0.14,
                    x + w * 0.25, y + h * 0.14,
                ],
                width=dp(2.4),
            )

            # Reservatório Inferior
            rx, ry, rw, rh = x + w * 0.08, y + h * 0.10, w * 0.17, h * 0.34
            Color(*cor_tanque_fill)
            Rectangle(pos=(rx, ry), size=(rw, rh))
            Color(*cor_tanque_borda)
            Line(rectangle=(rx, ry, rw, rh), width=dp(1.4))

            # Visor de nível do reservatório inferior (discreto NB/NA)
            inf_frac = 0.85 if self.nivel_inf_alto else (0.15 if self.nivel_inf_baixo else 0.55)
            vx_i, vy_i, vw_i, vh_i = rx + rw * 0.76, ry + rh * 0.05, rw * 0.16, rh * 0.90
            Color(0.70, 0.72, 0.75, 1.0)
            Rectangle(pos=(vx_i, vy_i), size=(vw_i, vh_i))
            Color(*( (0.82, 0.16, 0.16, 0.9) if self.nivel_inf_baixo else cor_agua ))
            Rectangle(pos=(vx_i, vy_i), size=(vw_i, vh_i * inf_frac))

            # Tanque Superior
            tx, ty, tw, th = x + w * 0.68, y + h * 0.36, w * 0.18, h * 0.50
            Color(*cor_tanque_fill)
            Rectangle(pos=(tx, ty), size=(tw, th))
            Color(*cor_tanque_borda)
            Line(rectangle=(tx, ty, tw, th), width=dp(1.4))

            # Visor lateral do Tanque Superior (LIT-01 0..100%)
            vx_s, vy_s, vw_s, vh_s = tx + tw * 0.76, ty + th * 0.04, tw * 0.16, th * 0.92
            Color(0.70, 0.72, 0.75, 1.0)
            Rectangle(pos=(vx_s, vy_s), size=(vw_s, vh_s))
            sup_frac = max(0.0, min(1.0, self.nivel_sup_pct / 100.0))
            cor_nivel_sup = (0.82, 0.16, 0.16, 0.92) if (self.nivel_sup_pct >= 95.0 or self.nivel_sup_pct <= 15.0) else cor_agua
            Color(*cor_nivel_sup)
            Rectangle(pos=(vx_s, vy_s), size=(vw_s, vh_s * sup_frac))

            # Marcas NB (15%), NA (80%) e NAA (95%) no visor
            Color(0.25, 0.27, 0.30, 1.0)
            for frac in (0.15, 0.80):
                ym = vy_s + vh_s * frac
                Line(points=[vx_s - dp(4), ym, vx_s + vw_s + dp(4), ym], width=dp(1.1))
            Color(0.82, 0.16, 0.16, 1.0)
            y_naa = vy_s + vh_s * 0.95
            Line(points=[vx_s - dp(5), y_naa, vx_s + vw_s + dp(5), y_naa], width=dp(1.6))

            # Bomba centrífuga (círculo + rotor interno)
            d = min(dp(64), w * 0.09, h * 0.18)
            bx = x + w * 0.46 - d / 2.0
            by = y + h * 0.28 - d / 2.0
            Color(*cor_bomba_fill)
            Ellipse(pos=(bx, by), size=(d, d))
            Color(*cor_bomba_borda)
            Line(circle=(bx + d / 2.0, by + d / 2.0, d / 2.0), width=dp(2.0))
            # Triângulo interno indicando direção de bombeamento (para cima)
            cx, cy = bx + d / 2.0, by + d / 2.0
            r_in = d * 0.26
            Color(*cor_bomba_borda)
            Triangle(points=[cx, cy + r_in, cx - r_in * 0.86, cy - r_in * 0.6, cx + r_in * 0.86, cy - r_in * 0.6])
