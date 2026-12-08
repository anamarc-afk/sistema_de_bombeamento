"""Gravação e consulta do histórico via ORM (SQLAlchemy)."""
from datetime import datetime
from typing import Optional

from sqlalchemy import func, select

from servidor.db import Session
from servidor.modelos import Medicao


class Historico:
    def gravar_lote(self, instante: datetime, valores: dict, tags_por_nome: dict, ambiente: str = ""):
        """Grava só tags com historico=True e valor válido. Retorna nº de linhas."""
        linhas = [
            Medicao(instante=instante, tag=n, valor=float(v),
                    unidade=tags_por_nome[n].unidade, ambiente=ambiente)
            for n, v in valores.items()
            if v is not None and n in tags_por_nome and tags_por_nome[n].historico
        ]
        if linhas:
            with Session() as s:
                s.add_all(linhas)
                s.commit()
        return len(linhas)

    def consultar(self, tag: str, inicio: Optional[datetime] = None,
                  fim: Optional[datetime] = None, limite: int = 20000):
        """[(instante, valor)] da tag no intervalo, em ordem crescente."""
        q = select(Medicao.instante, Medicao.valor).where(Medicao.tag == tag)
        if inicio:
            q = q.where(Medicao.instante >= inicio)
        if fim:
            q = q.where(Medicao.instante <= fim)
        with Session() as s:
            return [(i, v) for i, v in s.execute(q.order_by(Medicao.instante).limit(limite)).all()]

    def indicadores(self, tag: str, inicio=None, fim=None):
        """Mínimo, média, máximo e nº de amostras no intervalo."""
        q = select(func.min(Medicao.valor), func.avg(Medicao.valor),
                   func.max(Medicao.valor), func.count()).where(Medicao.tag == tag)
        if inicio:
            q = q.where(Medicao.instante >= inicio)
        if fim:
            q = q.where(Medicao.instante <= fim)
        with Session() as s:
            mn, med, mx, n = s.execute(q).one()
        return {"min": mn, "media": med, "max": mx, "amostras": n}

    def tags_disponiveis(self):
        with Session() as s:
            return [r[0] for r in s.execute(select(Medicao.tag).distinct()).all()]
