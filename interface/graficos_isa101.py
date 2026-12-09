"""Painéis gráficos Matplotlib integrados ao Kivy (Tendências, Controle e Histórico)."""
from __future__ import annotations

from datetime import datetime
from typing import Sequence

import matplotlib
matplotlib.use("Agg")
import matplotlib.dates as mdates
import matplotlib.pyplot as plt
from kivy_garden.matplotlib.backend_kivyagg import FigureCanvasKivyAgg


# Definição das curvas disponíveis na tela de Tendências (com faixa normal e limites ISA-101)
SERIES_TENDENCIA = {
    "nivel": {
        "titulo": "Tendência em Tempo Real — Nível Tanque Superior (LIT-01)",
        "unidade": "%",
        "ylim": (0, 105),
        "normal": (15.0, 80.0),
        "limites": [(15.0, "NB (15%)", "#D97706"), (80.0, "NA (80%)", "#475569"), (95.0, "NAA (95%)", "#DC2626")],
        "linhas": [("bc.lit01", "Nível LIT-01 (%)", "#1E5B88")],
    },
    "vazao": {
        "titulo": "Tendência em Tempo Real — Vazão de Bombeamento (FIT-01)",
        "unidade": "m³/h",
        "ylim": (0, 15.5),
        "normal": (0.0, 12.0),
        "limites": [(12.5, "Limite Alto (12.5 m³/h)", "#DC2626")],
        "linhas": [("bc.fit01", "Vazão FIT-01 (m³/h)", "#1E5B88")],
    },
    "pressao": {
        "titulo": "Tendência em Tempo Real — Pressão de Recalque (PIT-01)",
        "unidade": "kgf/cm²",
        "ylim": (0, 5.2),
        "normal": (0.3, 3.8),
        "limites": [(3.8, "Limite Alto (3.8 kgf/cm²)", "#DC2626")],
        "linhas": [("bc.pit01", "Pressão PIT-01 (kgf/cm²)", "#1E5B88")],
    },
    "rotacao_torque": {
        "titulo": "Tendência em Tempo Real — Rotação (RPM) e Torque (N·m)",
        "unidade": "RPM / N·m",
        "ylim": (0, 2000),
        "normal": (0.0, 1800.0),
        "limites": [(1850.0, "Rotação Máx (1850 RPM)", "#DC2626")],
        "linhas": [("bc.encoder", "Rotação (RPM)", "#1E5B88"), ("bc.torque", "Torque (N·m) x50", "#4B5563")],
        "escala_extra": {"bc.torque": 50.0},
    },
    "temperaturas": {
        "titulo": "Tendência em Tempo Real — Temperaturas do Motor (°C)",
        "unidade": "°C",
        "ylim": (15, 110),
        "normal": (20.0, 75.0),
        "limites": [(80.0, "Alarme Carcaça (80 °C)", "#D97706"), (85.0, "Alarme Enrol. (85 °C)", "#DC2626")],
        "linhas": [
            ("bc.temp_r", "Temp R (°C)", "#1E5B88"),
            ("bc.temp_s", "Temp S (°C)", "#0F766E"),
            ("bc.temp_t", "Temp T (°C)", "#6D28D9"),
            ("bc.temp_carc", "Carcaça (°C)", "#374151"),
        ],
    },
    "frequencia": {
        "titulo": "Tendência em Tempo Real — Frequência do Inversor e Rede (Hz)",
        "unidade": "Hz",
        "ylim": (0, 68),
        "normal": (0.0, 60.0),
        "limites": [(60.0, "Nominal (60 Hz)", "#475569")],
        "linhas": [
            ("bc.atv31_velocidade", "Comando Inversor (Hz)", "#1E5B88"),
            ("bc.frequencia", "Frequência Rede (Hz)", "#64748B"),
        ],
    },
    "eletrica": {
        "titulo": "Tendência em Tempo Real — Correntes (A) e Potência (kW)",
        "unidade": "A / kW",
        "ylim": (0, 18),
        "normal": (0.0, 12.0),
        "limites": [(14.0, "Sobrecorrente (14 A)", "#DC2626")],
        "linhas": [
            ("bc.corrente_r", "Corrente R (A)", "#1E5B88"),
            ("bc.corrente_s", "Corrente S (A)", "#0F766E"),
            ("bc.corrente_t", "Corrente T (A)", "#6D28D9"),
            ("bc.demanda_atual", "Demanda (kW)", "#B45309"),
        ],
    },
    "tensoes": {
        "titulo": "Tendência em Tempo Real — Tensões de Linha (V)",
        "unidade": "V",
        "ylim": (180, 260),
        "normal": (205.0, 235.0),
        "limites": [(205.0, "Mín Normal (205 V)", "#D97706"), (235.0, "Máx Normal (235 V)", "#D97706")],
        "linhas": [
            ("bc.tensao_rs", "Tensão RS (V)", "#1E5B88"),
            ("bc.tensao_st", "Tensão ST (V)", "#0F766E"),
            ("bc.tensao_tr", "Tensão TR (V)", "#6D28D9"),
        ],
    },
}


def _configurar_eixo_tempo(ax):
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M:%S"))
    ax.tick_params(axis="x", labelsize=8)
    ax.tick_params(axis="y", labelsize=8)
    ax.grid(True, linestyle="--", alpha=0.45, color="#9CA3AF")


class PainelTendencias:
    """Gráfico contínuo ISA-101 de tendências em tempo real com faixa e limites."""

    def __init__(self):
        self.fig, self.ax = plt.subplots(figsize=(8.2, 4.3), dpi=100)
        self.fig.patch.set_facecolor("#EAECEF")
        self.widget = FigureCanvasKivyAgg(self.fig)

    def atualizar(self, buffer_pontos: Sequence[dict], chave: str) -> None:
        spec = SERIES_TENDENCIA.get(chave, SERIES_TENDENCIA["nivel"])
        self.ax.clear()
        self.ax.set_facecolor("#F7F8FA")

        # Faixa normal ISA-101
        n_min, n_max = spec["normal"]
        self.ax.axhspan(n_min, n_max, color="#CBD5E1", alpha=0.45, label=f"Faixa normal ({n_min:g}–{n_max:g})")

        # Limites operacionais e de alarme
        for lim_val, lim_lbl, lim_cor in spec["limites"]:
            self.ax.axhline(lim_val, color=lim_cor, linestyle="--", linewidth=1.2, label=lim_lbl)

        escala_extra = spec.get("escala_extra", {})
        tempos = [p["ts"] for p in buffer_pontos]

        if tempos:
            for tag_nome, rotulo, cor in spec["linhas"]:
                fator = escala_extra.get(tag_nome, 1.0)
                xs, ys = [], []
                for p in buffer_pontos:
                    val = p["dados"].get(tag_nome)
                    if val is not None:
                        xs.append(p["ts"])
                        ys.append(val * fator)
                if xs:
                    self.ax.plot(xs, ys, label=rotulo, color=cor, linewidth=1.9)

        self.ax.set_title(spec["titulo"], fontsize=10, fontweight="bold", color="#1F2937")
        self.ax.set_xlabel("Tempo (HH:MM:SS)", fontsize=9, color="#374151")
        self.ax.set_ylabel(f"Unidade ({spec['unidade']})", fontsize=9, color="#374151")
        if not tempos:
            self.ax.set_ylim(*spec["ylim"])
        else:
            ymin, ymax = spec["ylim"]
            self.ax.set_ylim(ymin, ymax)
            if len(tempos) > 1:
                self.ax.set_xlim(tempos[0], tempos[-1])
        _configurar_eixo_tempo(self.ax)
        self.ax.legend(loc="upper left", fontsize=7.5, ncol=2, framealpha=0.88)
        self.fig.tight_layout()
        self.widget.draw_idle()


class PainelControleGrafico:
    """Curvas da Estratégia A: Nível/Referência, Vazão e Comando de Frequência."""

    def __init__(self):
        self.fig, (self.ax1, self.ax2, self.ax3) = plt.subplots(3, 1, sharex=True, figsize=(7.5, 4.8), dpi=100)
        self.fig.patch.set_facecolor("#EAECEF")
        self.widget = FigureCanvasKivyAgg(self.fig)

    def atualizar(self, historico_controle: Sequence[dict]) -> None:
        for ax in (self.ax1, self.ax2, self.ax3):
            ax.clear()
            ax.set_facecolor("#F7F8FA")

        tempos = [p["ts"] for p in historico_controle]
        if tempos:
            niveis = [p["nivel"] for p in historico_controle]
            refs = [p["ref"] for p in historico_controle]
            vazoes = [p["vazao"] for p in historico_controle]
            cmds = [p["freq_cmd"] for p in historico_controle]

            self.ax1.axhspan(15, 80, color="#CBD5E1", alpha=0.4)
            self.ax1.plot(tempos, niveis, color="#1E5B88", linewidth=1.8, label="Nível LIT-01 (%)")
            self.ax1.plot(tempos, refs, color="#B45309", linestyle="--", linewidth=1.4, label="Referência (%)")

            self.ax2.plot(tempos, vazoes, color="#0F766E", linewidth=1.8, label="Vazão FIT-01 (m³/h)")
            self.ax3.plot(tempos, cmds, color="#374151", linewidth=1.8, label="Comando Inversor (Hz)")
            self.ax1.legend(loc="upper left", fontsize=7.5)
            self.ax2.legend(loc="upper left", fontsize=7.5)
            self.ax3.legend(loc="upper left", fontsize=7.5)
            if len(tempos) > 1:
                self.ax3.set_xlim(tempos[0], tempos[-1])

        self.ax1.set_ylabel("Nível (%)", fontsize=8)
        self.ax1.set_ylim(0, 102)
        self.ax1.grid(True, linestyle="--", alpha=0.45)

        self.ax2.set_ylabel("Vazão (m³/h)", fontsize=8)
        self.ax2.set_ylim(0, 15)
        self.ax2.grid(True, linestyle="--", alpha=0.45)

        self.ax3.set_ylabel("Freq (Hz)", fontsize=8)
        self.ax3.set_xlabel("Tempo (HH:MM:SS)", fontsize=8)
        self.ax3.set_ylim(0, 64)
        _configurar_eixo_tempo(self.ax3)

        self.fig.tight_layout()
        self.widget.draw_idle()


class PainelHistoricoGrafico:
    """Gráfico histórico consultado via ORM com identificação de grandeza, unidade e tempo."""

    def __init__(self):
        self.fig, self.ax = plt.subplots(figsize=(8.2, 4.0), dpi=100)
        self.fig.patch.set_facecolor("#EAECEF")
        self.widget = FigureCanvasKivyAgg(self.fig)

    def atualizar(
        self,
        amostras: list[tuple[datetime, float]],
        titulo_tag: str,
        unidade: str,
    ) -> None:
        self.ax.clear()
        self.ax.set_facecolor("#F7F8FA")

        if amostras:
            xs = [a[0] for a in amostras]
            ys = [a[1] for a in amostras]
            self.ax.plot(xs, ys, color="#1E5B88", linewidth=1.8, marker="o", markersize=2.5, label=titulo_tag)
            self.ax.legend(loc="upper left", fontsize=8)
        else:
            self.ax.text(
                0.5, 0.5, "Sem registros no intervalo consultado",
                ha="center", va="center", transform=self.ax.transAxes,
                fontsize=10, color="#6B7280",
            )

        self.ax.set_title(f"Histórico SQLite (ORM) — {titulo_tag}", fontsize=10, fontweight="bold", color="#1F2937")
        self.ax.set_xlabel("Data / Hora", fontsize=9, color="#374151")
        unid_txt = unidade if unidade else "-"
        self.ax.set_ylabel(f"{titulo_tag} ({unid_txt})", fontsize=9, color="#374151")
        self.ax.xaxis.set_major_formatter(mdates.DateFormatter("%d/%m %H:%M:%S"))
        self.ax.tick_params(axis="x", labelsize=8)
        self.ax.tick_params(axis="y", labelsize=8)
        self.ax.grid(True, linestyle="--", alpha=0.45, color="#9CA3AF")
        self.fig.tight_layout()
        self.widget.draw_idle()
