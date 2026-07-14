"""
API do app de PDI — MVP executável.

Rodar com:
    uvicorn main:app --reload

Documentação interativa em http://localhost:8000/docs
"""

from __future__ import annotations

from datetime import date
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy.orm import Session

import models
from database import get_db, init_db
from motor_decisao import (
    CausaRaiz, ContextoVendedor, Fase, MotorDecisaoError, Perfil,
    ResultadoCiclo, detectar_sobreposicoes, gerar_pdi, proximo_contexto,
)

app = FastAPI(title="App de PDI — Performance Máxima", version="0.1.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def on_startup():
    init_db()


# Frontend estático (servido em /ui) — evita problema de CORS, tudo na mesma origem.
app.mount("/ui", StaticFiles(directory="static", html=True), name="ui")


# ---------------------------------------------------------------------------
# Schemas (Pydantic) — request/response
# ---------------------------------------------------------------------------

class LojaCreate(BaseModel):
    nome: str


class VendedorCreate(BaseModel):
    loja_id: str
    nome: str


class RaioXCreate(BaseModel):
    score_abordagem: float
    score_sondagem: float
    score_oferta: float
    score_negociacao: float
    score_fechamento: float
    score_posvenda: float


class CicloCreate(BaseModel):
    causa_raiz: str          # "imperícia" | "imprudência" | "negligência"
    perfil_vendedor: str     # "campeão" | "inconstante" | "estável_abaixo_meta" | "grupo_desenvolvimento"
    fase_gap: Optional[str] = None  # se omitido, usa a última avaliação de Raio-X


class AcaoStatusUpdate(BaseModel):
    status: str  # pendente | em_andamento | concluida | nao_realizada


class RevisaoCicloRequest(BaseModel):
    raiox_depois: RaioXCreate
    novo_fase_gap: Optional[str] = None  # obrigatório se resultado = evoluiu


# ---------------------------------------------------------------------------
# Lojas e vendedores
# ---------------------------------------------------------------------------

@app.post("/lojas")
def criar_loja(payload: LojaCreate, db: Session = Depends(get_db)):
    loja = models.Loja(nome=payload.nome)
    db.add(loja)
    db.commit()
    db.refresh(loja)
    return loja


@app.get("/lojas")
def listar_lojas(db: Session = Depends(get_db)):
    return db.query(models.Loja).all()


@app.post("/vendedores")
def criar_vendedor(payload: VendedorCreate, db: Session = Depends(get_db)):
    loja = db.get(models.Loja, payload.loja_id)
    if not loja:
        raise HTTPException(404, "Loja não encontrada")
    vendedor = models.Vendedor(loja_id=payload.loja_id, nome=payload.nome)
    db.add(vendedor)
    db.commit()
    db.refresh(vendedor)
    return vendedor


@app.get("/lojas/{loja_id}/vendedores")
def listar_vendedores(loja_id: str, db: Session = Depends(get_db)):
    return db.query(models.Vendedor).filter(models.Vendedor.loja_id == loja_id).all()


# ---------------------------------------------------------------------------
# Raio-X
# ---------------------------------------------------------------------------

@app.post("/vendedores/{vendedor_id}/raiox")
def registrar_raiox(vendedor_id: str, payload: RaioXCreate, db: Session = Depends(get_db)):
    vendedor = db.get(models.Vendedor, vendedor_id)
    if not vendedor:
        raise HTTPException(404, "Vendedor não encontrado")

    avaliacao = models.RaioXAvaliacao(vendedor_id=vendedor_id, **payload.model_dump())
    db.add(avaliacao)
    db.commit()
    db.refresh(avaliacao)
    return {
        "id": avaliacao.id,
        "fase_com_menor_nota": avaliacao.fase_com_menor_nota(),
        "scores": payload.model_dump(),
    }


@app.get("/vendedores/{vendedor_id}/raiox")
def listar_raiox(vendedor_id: str, db: Session = Depends(get_db)):
    return (
        db.query(models.RaioXAvaliacao)
        .filter(models.RaioXAvaliacao.vendedor_id == vendedor_id)
        .order_by(models.RaioXAvaliacao.data_avaliacao.desc())
        .all()
    )


# ---------------------------------------------------------------------------
# Ciclos de PDI — aqui o motor de decisão é acionado de fato
# ---------------------------------------------------------------------------

def _acao_para_dict(acao) -> dict:
    return {
        "ordem": acao.ordem,
        "ferramenta": acao.ferramenta,
        "tipo": acao.tipo.value,
        "o_que": acao.o_que,
        "como": acao.como,
        "quando": acao.quando,
        "indicador_impactado": acao.indicador_impactado,
    }


@app.post("/vendedores/{vendedor_id}/ciclos")
def gerar_novo_ciclo(vendedor_id: str, payload: CicloCreate, db: Session = Depends(get_db)):
    vendedor = db.get(models.Vendedor, vendedor_id)
    if not vendedor:
        raise HTTPException(404, "Vendedor não encontrado")

    # 1. fase_gap: usa a informada, ou pega da última avaliação de Raio-X
    fase_gap_str = payload.fase_gap
    if fase_gap_str is None:
        ultima_raiox = (
            db.query(models.RaioXAvaliacao)
            .filter(models.RaioXAvaliacao.vendedor_id == vendedor_id)
            .order_by(models.RaioXAvaliacao.data_avaliacao.desc())
            .first()
        )
        if not ultima_raiox:
            raise HTTPException(400, "Vendedor não tem Raio-X registrado e fase_gap não foi informado")
        fase_gap_str = ultima_raiox.fase_com_menor_nota()

    # 2. histórico de ferramentas dos últimos 2 ciclos (regra de não repetição)
    ciclos_anteriores = (
        db.query(models.CicloPDI)
        .filter(models.CicloPDI.vendedor_id == vendedor_id)
        .order_by(models.CicloPDI.numero_ciclo.desc())
        .limit(2)
        .all()
    )
    historico_ferramentas = []
    for ciclo in ciclos_anteriores:
        historico_ferramentas.extend(a.ferramenta for a in ciclo.acoes if a.tipo == "treinamento")

    # 3. montar contexto e acionar o motor de decisão
    try:
        contexto = ContextoVendedor(
            vendedor_id=vendedor_id,
            fase_gap=Fase(fase_gap_str),
            causa_raiz=CausaRaiz(payload.causa_raiz),
            perfil=Perfil(payload.perfil_vendedor),
            historico_ferramentas=historico_ferramentas,
        )
        plano = gerar_pdi(contexto)
    except (ValueError, MotorDecisaoError) as e:
        raise HTTPException(400, f"Erro ao gerar PDI: {e}")

    # 4. persistir o ciclo e as ações
    numero_ciclo = (ciclos_anteriores[0].numero_ciclo + 1) if ciclos_anteriores else 1
    ciclo_anterior_id = ciclos_anteriores[0].id if ciclos_anteriores else None
    data_inicio = date.today()

    ciclo = models.CicloPDI(
        vendedor_id=vendedor_id,
        numero_ciclo=numero_ciclo,
        ciclo_anterior_id=ciclo_anterior_id,
        data_inicio=data_inicio,
        data_fim=models.CicloPDI.calcular_data_fim(data_inicio),
        fase_gap=fase_gap_str,
        causa_raiz=payload.causa_raiz,
        perfil_vendedor=payload.perfil_vendedor,
    )
    db.add(ciclo)
    db.flush()  # garante ciclo.id antes de criar as ações

    for acao in plano:
        db.add(models.PDIAcao(ciclo_id=ciclo.id, **_acao_para_dict(acao)))

    db.commit()
    db.refresh(ciclo)

    return {
        "ciclo_id": ciclo.id,
        "numero_ciclo": ciclo.numero_ciclo,
        "fase_gap": ciclo.fase_gap,
        "causa_raiz": ciclo.causa_raiz,
        "data_fim": ciclo.data_fim,
        "acoes": [_acao_para_dict(a) for a in plano],
    }


@app.get("/vendedores/{vendedor_id}/ciclos")
def listar_ciclos(vendedor_id: str, db: Session = Depends(get_db)):
    return (
        db.query(models.CicloPDI)
        .filter(models.CicloPDI.vendedor_id == vendedor_id)
        .order_by(models.CicloPDI.numero_ciclo.desc())
        .all()
    )


@app.get("/ciclos/{ciclo_id}")
def detalhar_ciclo(ciclo_id: str, db: Session = Depends(get_db)):
    ciclo = db.get(models.CicloPDI, ciclo_id)
    if not ciclo:
        raise HTTPException(404, "Ciclo não encontrado")
    return {
        "id": ciclo.id,
        "numero_ciclo": ciclo.numero_ciclo,
        "status": ciclo.status,
        "fase_gap": ciclo.fase_gap,
        "causa_raiz": ciclo.causa_raiz,
        "data_inicio": ciclo.data_inicio,
        "data_fim": ciclo.data_fim,
        "resultado_final": ciclo.resultado_final,
        "acoes": [
            {**_acao_dict_from_model(a)} for a in ciclo.acoes
        ],
    }


def _acao_dict_from_model(a: models.PDIAcao) -> dict:
    return {
        "id": a.id,
        "ordem": a.ordem,
        "ferramenta": a.ferramenta,
        "tipo": a.tipo,
        "o_que": a.o_que,
        "como": a.como,
        "quando": a.quando,
        "indicador_impactado": a.indicador_impactado,
        "status": a.status,
    }


@app.patch("/ciclos/{ciclo_id}/acoes/{acao_id}")
def atualizar_status_acao(ciclo_id: str, acao_id: str, payload: AcaoStatusUpdate, db: Session = Depends(get_db)):
    acao = db.get(models.PDIAcao, acao_id)
    if not acao or acao.ciclo_id != ciclo_id:
        raise HTTPException(404, "Ação não encontrada neste ciclo")
    acao.status = payload.status
    db.commit()
    db.refresh(acao)
    return _acao_dict_from_model(acao)


# ---------------------------------------------------------------------------
# Revisão de ciclo — fecha o loop de 30 dias
# ---------------------------------------------------------------------------

@app.post("/ciclos/{ciclo_id}/revisar")
def revisar_ciclo(ciclo_id: str, payload: RevisaoCicloRequest, db: Session = Depends(get_db)):
    ciclo = db.get(models.CicloPDI, ciclo_id)
    if not ciclo:
        raise HTTPException(404, "Ciclo não encontrado")

    # 1. registrar novo Raio-X (pós-ciclo)
    nova_avaliacao = models.RaioXAvaliacao(vendedor_id=ciclo.vendedor_id, **payload.raiox_depois.model_dump())
    db.add(nova_avaliacao)
    db.flush()

    # 2. calcular % de ações executadas
    total_acoes = len(ciclo.acoes)
    concluidas = sum(1 for a in ciclo.acoes if a.status == "concluida")
    pct_executadas = (concluidas / total_acoes) if total_acoes else 0
    acoes_executadas = pct_executadas >= 0.5  # regra simples de corte para o MVP

    # 3. decidir resultado comparando a nota da fase-gap antes/depois
    scores = payload.raiox_depois.model_dump()
    campo_score = {
        "abordagem": "score_abordagem", "sondagem": "score_sondagem", "oferta": "score_oferta",
        "negociação": "score_negociacao", "fechamento": "score_fechamento", "pós-venda": "score_posvenda",
    }[ciclo.fase_gap]
    score_depois = scores[campo_score]

    ultima_raiox_antes = (
        db.query(models.RaioXAvaliacao)
        .filter(models.RaioXAvaliacao.vendedor_id == ciclo.vendedor_id, models.RaioXAvaliacao.id != nova_avaliacao.id)
        .order_by(models.RaioXAvaliacao.data_avaliacao.desc())
        .first()
    )
    score_antes = getattr(ultima_raiox_antes, campo_score) if ultima_raiox_antes else None

    if score_antes is not None and score_depois > score_antes:
        resultado = ResultadoCiclo.EVOLUIU
    elif score_antes is not None and score_depois < score_antes:
        resultado = ResultadoCiclo.PIOROU
    else:
        resultado = ResultadoCiclo.MANTEVE

    ciclo.status = "encerrado"
    ciclo.resultado_final = resultado.value
    db.commit()

    # 4. calcular o contexto do próximo ciclo (não persiste — o gestor decide gerar ou não)
    contexto_anterior = ContextoVendedor(
        vendedor_id=ciclo.vendedor_id,
        fase_gap=Fase(ciclo.fase_gap),
        causa_raiz=CausaRaiz(ciclo.causa_raiz),
        perfil=Perfil(ciclo.perfil_vendedor),
        historico_ferramentas=[a.ferramenta for a in ciclo.acoes if a.tipo == "treinamento"],
    )
    novo_fase_gap = Fase(payload.novo_fase_gap) if payload.novo_fase_gap else None
    try:
        proximo = proximo_contexto(contexto_anterior, resultado, acoes_executadas, novo_fase_gap)
    except MotorDecisaoError as e:
        proximo = None

    return {
        "resultado": resultado.value,
        "acoes_executadas_pct": round(pct_executadas * 100, 1),
        "score_antes": score_antes,
        "score_depois": score_depois,
        "proximo_ciclo_sugerido": (
            {
                "fase_gap": proximo.fase_gap.value,
                "causa_raiz": proximo.causa_raiz.value,
                "perfil_vendedor": proximo.perfil.value,
            }
            if proximo else None
        ),
        "alerta_adesao_gestor": not acoes_executadas,
    }


# ---------------------------------------------------------------------------
# Consolidação coletiva
# ---------------------------------------------------------------------------

@app.get("/lojas/{loja_id}/acoes-coletivas/sugestoes")
def sugestoes_consolidacao(loja_id: str, db: Session = Depends(get_db)):
    vendedores = db.query(models.Vendedor).filter(models.Vendedor.loja_id == loja_id).all()

    planos_por_vendedor = {}
    for vendedor in vendedores:
        ciclo_ativo = (
            db.query(models.CicloPDI)
            .filter(models.CicloPDI.vendedor_id == vendedor.id, models.CicloPDI.status == "ativo")
            .order_by(models.CicloPDI.numero_ciclo.desc())
            .first()
        )
        if not ciclo_ativo:
            continue
        planos_por_vendedor[vendedor.nome] = [
            type("AcaoLike", (), {"ferramenta": a.ferramenta, "o_que": a.o_que})()
            for a in ciclo_ativo.acoes
        ]

    sugestoes = detectar_sobreposicoes(planos_por_vendedor, limiar_minimo=2)
    return [
        {"ferramenta": s.ferramenta, "fase_gap": s.fase_gap.value, "vendedores": s.vendedores}
        for s in sugestoes
    ]


# ---------------------------------------------------------------------------
# Dashboard simplificado
# ---------------------------------------------------------------------------

@app.get("/dashboard/loja/{loja_id}/raiox-medio")
def raiox_medio_loja(loja_id: str, db: Session = Depends(get_db)):
    vendedores = db.query(models.Vendedor).filter(models.Vendedor.loja_id == loja_id).all()
    campos = ["abordagem", "sondagem", "oferta", "negociacao", "fechamento", "posvenda"]
    somas = {c: 0.0 for c in campos}
    count = 0
    for v in vendedores:
        ultima = (
            db.query(models.RaioXAvaliacao)
            .filter(models.RaioXAvaliacao.vendedor_id == v.id)
            .order_by(models.RaioXAvaliacao.data_avaliacao.desc())
            .first()
        )
        if not ultima:
            continue
        count += 1
        for c in campos:
            somas[c] += getattr(ultima, f"score_{c}")
    if count == 0:
        return {c: 0 for c in campos}
    return {c: round(somas[c] / count, 2) for c in campos}


@app.get("/dashboard/loja/{loja_id}")
def dashboard_loja(loja_id: str, db: Session = Depends(get_db)):
    vendedores = db.query(models.Vendedor).filter(models.Vendedor.loja_id == loja_id).all()
    resultado = []
    for v in vendedores:
        ciclo_ativo = (
            db.query(models.CicloPDI)
            .filter(models.CicloPDI.vendedor_id == v.id, models.CicloPDI.status == "ativo")
            .order_by(models.CicloPDI.numero_ciclo.desc())
            .first()
        )
        resultado.append({
            "vendedor_id": v.id,
            "nome": v.nome,
            "tem_pdi_ativo": ciclo_ativo is not None,
            "ciclo_id": ciclo_ativo.id if ciclo_ativo else None,
            "fase_gap": ciclo_ativo.fase_gap if ciclo_ativo else None,
        })
    total = len(resultado)
    com_pdi = sum(1 for r in resultado if r["tem_pdi_ativo"])
    return {"total_vendedores": total, "com_pdi_ativo": com_pdi, "vendedores": resultado}
