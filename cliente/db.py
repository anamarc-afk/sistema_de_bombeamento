"""Objetos SQLAlchemy para conexão com o banco SQLite (data/historico.db, multiplataforma)."""
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

PASTA_DADOS = Path(__file__).resolve().parent.parent / "data"
PASTA_DADOS.mkdir(exist_ok=True)

DB_CONNECTION = f"sqlite:///{(PASTA_DADOS / 'historico.db').as_posix()}?check_same_thread=False"
engine = create_engine(DB_CONNECTION, echo=False)
Base = declarative_base()
Session = sessionmaker(bind=engine)
