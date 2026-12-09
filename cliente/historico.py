"""Gravação e consulta do histórico via ORM (SQLAlchemy)."""
from datetime import datetime
from typing import Optional

from sqlalchemy import func, select

from cliente.db import Session
from cliente.modelos import Medicao


class Historico:
    """Persistência e consultas históricas por tag e intervalo temporal."""

    def gravar_lote(
        self,
        instante: datetime,
        valores: dict[str, Optional[float]],
        tags_por_nome: dict,
        ambiente: str = "",
    ) -> int:
        """Grava apenas tags com historico=True e valor numérico válido."""
        linhas = [
            Medicao(
                instante=instante,
                tag=nome,
                valor=float(valor),
                unidade=tags_por_nome[nome].unidade,
                ambiente=ambiente,
            )
            for nome, valor in valores.items()
            if valor is not None and nome in tags_por_nome and tags_por_nome[nome].historico
        ]
        if linhas:
            with Session() as s:
                s.add_all(linhas)
                s.commit()
        return len(linhas)

    def consultar(
        self,
        tag: str,
        inicio: Optional[datetime] = None,
        fim: Optional[datetime] = None,
        limite: int = 20000,
    ) -> list[tuple[datetime, float]]:
        """Retorna [(instante, valor)] da tag no intervalo, em ordem crescente."""
        q = select(Medicao.instante, Medicao.valor).where(Medicao.tag == tag)
        if inicio is not None:
            q = q.where(Medicao.instante >= inicio)
        if fim is not None:
            q = q.where(Medicao.instante <= fim)
        with Session() as s:
            rows = s.execute(q.order_by(Medicao.instante).limit(limite)).all()
        return [(inst, val) for inst, val in rows]

    def indicadores(
        self,
        tag: str,
        inicio: Optional[datetime] = None,
        fim: Optional[datetime] = None,
    ) -> dict:
        """Retorna mínimo, média, máximo e número de amostras no intervalo."""
        q = select(
            func.min(Medicao.valor),
            func.avg(Medicao.valor),
            func.max(Medicao.valor),
            func.count(),
        ).where(Medicao.tag == tag)
        if inicio is not None:
            q = q.where(Medicao.instante >= inicio)
        if fim is not None:
            q = q.where(Medicao.instante <= fim)
        with Session() as s:
            mn, med, mx, n = s.execute(q).one()
        return {"min": mn, "media": med, "max": mx, "amostras": int(n or 0)}

    def tags_disponiveis(self) -> list[str]:
        with Session() as s:
            return [r[0] for r in s.execute(select(Medicao.tag).distinct()).all()]
