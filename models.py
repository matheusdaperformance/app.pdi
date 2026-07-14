"""Modelos SQLAlchemy — versão MVP (sem multi-empresa/auth ainda) do schema
descrito em `especificacao_completa_app_pdi.md`, seção 8.1."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta

from sqlalchemy import (
    Boolean, Column, Date, DateTime, Float, ForeignKey, Integer, JSON, String,
)
from sqlalchemy.orm import declarative_base, relationship

Base = declarative_base()


def novo_id() -> str:
    return str(uuid.uuid4())


class Loja(Base):
    __tablename__ = "lojas"
    id = Column(String, primary_key=True, default=novo_id)
    nome = Column(String, nullable=False)
    vendedores = relationship("Vendedor", back_populates="loja")


class Vendedor(Base):
    __tablename__ = "vendedores"
    id = Column(String, primary_key=True, default=novo_id)
    loja_id = Column(String, ForeignKey("lojas.id"), nullable=False)
    nome = Column(String, nullable=False)
    data_admissao = Column(Date, default=date.today)
    ativo = Column(Boolean, default=True)

    loja = relationship("Loja", back_populates="vendedores")
    raiox = relationship("RaioXAvaliacao", back_populates="vendedor")
    ciclos = relationship("CicloPDI", back_populates="vendedor")


class RaioXAvaliacao(Base):
    __tablename__ = "raiox_avaliacoes"
    id = Column(String, primary_key=True, default=novo_id)
    vendedor_id = Column(String, ForeignKey("vendedores.id"), nullable=False)
    data_avaliacao = Column(Date, default=date.today)
    score_abordagem = Column(Float)
    score_sondagem = Column(Float)
    score_oferta = Column(Float)
    score_negociacao = Column(Float)
    score_fechamento = Column(Float)
    score_posvenda = Column(Float)

    vendedor = relationship("Vendedor", back_populates="raiox")

    def fase_com_menor_nota(self) -> str:
        scores = {
            "abordagem": self.score_abordagem,
            "sondagem": self.score_sondagem,
            "oferta": self.score_oferta,
            "negociação": self.score_negociacao,
            "fechamento": self.score_fechamento,
            "pós-venda": self.score_posvenda,
        }
        return min(scores, key=lambda fase: scores[fase])


class CicloPDI(Base):
    __tablename__ = "ciclos_pdi"
    id = Column(String, primary_key=True, default=novo_id)
    vendedor_id = Column(String, ForeignKey("vendedores.id"), nullable=False)
    numero_ciclo = Column(Integer, nullable=False)
    ciclo_anterior_id = Column(String, ForeignKey("ciclos_pdi.id"), nullable=True)
    data_inicio = Column(Date, default=date.today)
    data_fim = Column(Date)
    status = Column(String, default="ativo")  # ativo | em_revisao | encerrado
    fase_gap = Column(String, nullable=False)
    causa_raiz = Column(String, nullable=False)
    perfil_vendedor = Column(String, nullable=False)
    resultado_final = Column(String, nullable=True)  # evoluiu | manteve | piorou

    vendedor = relationship("Vendedor", back_populates="ciclos")
    acoes = relationship("PDIAcao", back_populates="ciclo")

    @staticmethod
    def calcular_data_fim(data_inicio: date) -> date:
        return data_inicio + timedelta(days=30)


class PDIAcao(Base):
    __tablename__ = "pdi_acoes"
    id = Column(String, primary_key=True, default=novo_id)
    ciclo_id = Column(String, ForeignKey("ciclos_pdi.id"), nullable=False)
    ordem = Column(Integer, nullable=False)
    ferramenta = Column(String, nullable=False)
    tipo = Column(String, nullable=False)
    o_que = Column(String, nullable=False)
    como = Column(String, nullable=False)
    quando = Column(String, nullable=False)
    indicador_impactado = Column(String, nullable=False)
    status = Column(String, default="pendente")  # pendente | em_andamento | concluida | nao_realizada
    acao_coletiva_id = Column(String, ForeignKey("acoes_coletivas.id"), nullable=True)

    ciclo = relationship("CicloPDI", back_populates="acoes")


class AcaoColetiva(Base):
    __tablename__ = "acoes_coletivas"
    id = Column(String, primary_key=True, default=novo_id)
    ferramenta = Column(String, nullable=False)
    fase_gap = Column(String, nullable=False)
    quando = Column(String, nullable=True)
    status = Column(String, default="sugerida")  # sugerida | aceita | concluida | recusada
    vendedores_envolvidos = Column(JSON, default=list)
    criado_em = Column(DateTime, default=datetime.utcnow)
