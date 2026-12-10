"""Modelo ORM do histórico: uma linha por tag e instante de leitura."""
from datetime import datetime

from sqlalchemy import Column, DateTime, Float, Index, Integer, String

from cliente.db import Base, engine


class Medicao(Base):
    __tablename__ = "medicao"

    id = Column(Integer, primary_key=True)
    instante = Column(DateTime, nullable=False, default=datetime.now, index=True)
    tag = Column(String(48), nullable=False)
    valor = Column(Float, nullable=False)        # unidade de engenharia
    unidade = Column(String(16), default="")
    ambiente = Column(String(32), default="")    # "CLP" ou "SIMULADOR"

    __table_args__ = (Index("ix_medicao_tag_instante", "tag", "instante"),)


Base.metadata.create_all(engine)
