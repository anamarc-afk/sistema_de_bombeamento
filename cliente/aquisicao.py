"""Aquisição periódica Modbus TCP em segundo plano (thread dedicada).

A interface gráfica nunca chama o Modbus diretamente:
- recebe leituras por `fila_dados`
- recebe confirmações de escrita por `fila_ack`
- recebe transições de comunicação por `fila_estado`
- envia comandos de escrita por `comandar()` -> `fila_cmd`
- persiste medições no SQLite (ORM) em thread separada via `fila_db`
"""
from __future__ import annotations

import queue
import threading
import time
from datetime import datetime
from typing import Optional

from cliente.cliente import ClienteMODBUS
from cliente.historico import Historico
from cliente.tags import (
    TAGS,
    TAGS_POR_NOME,
    Tag,
    agrupar_blocos,
    codificar,
    decodificar,
)


class Aquisicao(threading.Thread):
    """Thread de comunicação Modbus TCP + fila de comandos + gravação ORM assíncrona."""

    def __init__(
        self,
        ip: str,
        porta: int,
        scan_time: float = 1.0,
        ambiente: str = "SIMULADOR",
        base_endereco: int = 0,
        ordem_float: str = "big",
        tags: list[Tag] = TAGS,
        gravar_historico: bool = True,
    ):
        super().__init__(daemon=True)
        self.ip = ip.strip()
        self.porta = int(porta)
        self.scan_time = max(0.2, min(10.0, float(scan_time)))
        self.ambiente = ambiente
        self.base_endereco = int(base_endereco)
        self.ordem_float = ordem_float
        self.tags = tags
        self.gravar_historico = gravar_historico

        self.fila_dados: queue.Queue = queue.Queue(maxsize=100)
        self.fila_cmd: queue.Queue = queue.Queue()
        self.fila_ack: queue.Queue = queue.Queue()
        self.fila_estado: queue.Queue = queue.Queue(maxsize=50)
        self._fila_db: queue.Queue = queue.Queue(maxsize=200)

        self.conectado = False
        self.ultimo_ok: Optional[float] = None
        self._parar = threading.Event()
        self._cli: Optional[ClienteMODBUS] = None
        self._historico = Historico() if gravar_historico else None
        self._db_thread: Optional[threading.Thread] = None

    def parar(self) -> None:
        self._parar.set()
        if self._db_thread and self._db_thread.is_alive():
            try:
                self._fila_db.put_nowait(None)
            except queue.Full:
                pass

    def desatualizado(self, limite: Optional[float] = None) -> bool:
        limite_efetivo = limite if limite is not None else max(2.5, 3.0 * self.scan_time)
        return (not self.conectado) or (
            self.ultimo_ok is None or (time.time() - self.ultimo_ok) > limite_efetivo
        )

    def comandar(self, descricao: str, tag: Tag, valor: float) -> bool:
        """Enfileira escrita na tag; bloqueia se desconectado, desatualizado ou RO."""
        if not self.conectado or self.desatualizado() or tag.acesso != "RW":
            motivo = "SEM COMUNICAÇÃO/DESATUALIZADO" if tag.acesso == "RW" else "SOMENTE LEITURA"
            self.fila_ack.put((f"{descricao} [BLOQUEADO: {motivo}]", False, datetime.now()))
            return False
        self.fila_cmd.put((descricao, tag, valor))
        return True

    def _publicar_estado(self, conectado: bool, mensagem: str, desatualizado: bool) -> None:
        if self.fila_estado.full():
            try:
                self.fila_estado.get_nowait()
            except queue.Empty:
                pass
        self.fila_estado.put((conectado, mensagem, desatualizado))

    def _conectar(self) -> bool:
        self._cli = ClienteMODBUS(self.ip, self.porta, timeout=1.5)
        self.conectado = self._cli.abrir_conexao()
        if self.conectado:
            self._publicar_estado(True, f"ONLINE · {self.ambiente} ({self.ip}:{self.porta})", False)
        else:
            self._cli.fechar_conexao()
            self._cli = None
            self._publicar_estado(False, f"SERVIDOR INDISPONÍVEL · {self.ambiente}", True)
        return self.conectado

    def _ler_tudo(self) -> Optional[dict[str, Optional[float]]]:
        if self._cli is None:
            return None
        mapa: dict[int, int] = {}
        for ini, qtd in agrupar_blocos(self.tags, base_endereco=self.base_endereco):
            regs = self._cli._ler_registradores(ini, qtd)
            if regs is None:
                return None
            for idx, val in enumerate(regs):
                mapa[ini + idx] = val
        return {
            t.nome: decodificar(
                t,
                mapa,
                base_endereco=self.base_endereco,
                ordem_float=self.ordem_float,
            )
            for t in self.tags
        }

    def _escrever(self, tag: Tag, valor: float) -> bool:
        if self._cli is None:
            return False
        palavras = codificar(tag, valor, ordem_float=self.ordem_float)
        addr = tag.endereco_modbus(self.base_endereco)
        if len(palavras) == 1:
            return self._cli.escrever_holding_register(addr, palavras[0])
        resp = self._cli._cliente.write_registers(
            address=addr, values=palavras, device_id=self._cli._device_id
        )
        return self._cli._resposta_ok(resp)

    def _executar_comandos(self) -> None:
        while not self.fila_cmd.empty():
            desc, tag, valor = self.fila_cmd.get()
            try:
                ok = self._escrever(tag, valor)
            except Exception:
                ok = False
            self.fila_ack.put((desc, ok, datetime.now()))

    def _loop_db(self) -> None:
        while not self._parar.is_set() or not self._fila_db.empty():
            try:
                item = self._fila_db.get(timeout=0.5)
            except queue.Empty:
                continue
            if item is None:
                break
            instante, dados, ambiente = item
            try:
                if self._historico is not None:
                    self._historico.gravar_lote(
                        instante=instante,
                        valores=dados,
                        tags_por_nome=TAGS_POR_NOME,
                        ambiente=ambiente,
                    )
            except Exception as exc:
                print(f"[Histórico ORM] Erro ao gravar lote: {exc}")

    def run(self) -> None:
        if self.gravar_historico:
            self._db_thread = threading.Thread(target=self._loop_db, daemon=True)
            self._db_thread.start()

        self._publicar_estado(False, f"CONECTANDO · {self.ambiente} ({self.ip}:{self.porta})...", True)

        while not self._parar.is_set():
            t0 = time.time()
            if not self.conectado and not self._conectar():
                self._parar.wait(min(2.0, self.scan_time))
                continue

            try:
                self._executar_comandos()
                dados = self._ler_tudo()
            except Exception:
                dados = None

            if dados is None:
                self.conectado = False
                if self._cli:
                    self._cli.fechar_conexao()
                    self._cli = None
                self._publicar_estado(
                    False,
                    f"FALHA DE COMUNICAÇÃO · {self.ambiente} (DADOS DESATUALIZADOS)",
                    True,
                )
                self._parar.wait(min(1.5, self.scan_time))
                continue

            agora = datetime.now()
            self.ultimo_ok = time.time()
            if self.fila_dados.full():
                try:
                    self.fila_dados.get_nowait()
                except queue.Empty:
                    pass
            self.fila_dados.put((agora, dados, self.ambiente))

            if self.gravar_historico:
                if self._fila_db.full():
                    try:
                        self._fila_db.get_nowait()
                    except queue.Empty:
                        pass
                self._fila_db.put((agora, dados, self.ambiente))

            self._parar.wait(max(0.05, self.scan_time - (time.time() - t0)))

        if self._cli:
            self._cli.fechar_conexao()
            self._cli = None
        self._publicar_estado(False, f"DESCONECTADO · {self.ambiente}", True)
