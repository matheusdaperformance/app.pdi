"""
Motor de decisão do PDI — Performance Máxima / As 5 Gestões.

Módulo isolado e testável, sem dependência de banco de dados ou de API de IA.
Implementa a especificação de `especificacao_completa_app_pdi.md`, seção 4.

Uso básico:

    from motor_decisao import gerar_pdi, ContextoVendedor

    contexto = ContextoVendedor(
        vendedor_id="rafael-001",
        fase_gap="sondagem",
        causa_raiz="imperícia",
        perfil="grupo_desenvolvimento",
        historico_ferramentas=[],
        gap_e_coletivo=False,
    )
    plano = gerar_pdi(contexto)
    for acao in plano:
        print(acao)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional


# ---------------------------------------------------------------------------
# Enums e tipos base
# ---------------------------------------------------------------------------

class Fase(str, Enum):
    ABORDAGEM = "abordagem"
    SONDAGEM = "sondagem"
    OFERTA = "oferta"
    NEGOCIACAO = "negociação"
    FECHAMENTO = "fechamento"
    POSVENDA = "pós-venda"


class CausaRaiz(str, Enum):
    IMPERICIA = "imperícia"
    IMPRUDENCIA = "imprudência"
    NEGLIGENCIA = "negligência"


class Perfil(str, Enum):
    CAMPEAO = "campeão"
    INCONSTANTE = "inconstante"
    ESTAVEL_ABAIXO_META = "estável_abaixo_meta"
    GRUPO_DESENVOLVIMENTO = "grupo_desenvolvimento"


class TipoAcao(str, Enum):
    TREINAMENTO = "treinamento"
    MONITORAMENTO = "monitoramento"
    ACOMPANHAMENTO = "acompanhamento"
    PRATICA = "prática"
    CORRECAO_DIRETA = "correção_direta"  # usado quando a causa não tem ferramenta de "conteúdo" (ex: negligência)
    REFORCO_COLETIVO = "reforço_coletivo"


# ---------------------------------------------------------------------------
# Camada 1 — causa raiz -> catálogo de ferramentas elegíveis
# ---------------------------------------------------------------------------

TABELA_CAUSA: dict[CausaRaiz, list[str]] = {
    CausaRaiz.IMPERICIA: [
        "Cumbuca",
        "Sabatina",
        "Caderno HCBV",
        "COTAÍ",
        "Caderno de Objeções",
    ],
    CausaRaiz.IMPRUDENCIA: [
        "Teatro de Vendas",
        "Revisão Pontual",
        "Raio-X focado",
    ],
    CausaRaiz.NEGLIGENCIA: [
        "Teatro de Vendas",     # simulação — reforço de habilidade
        "Revisão Pontual",      # reforço de habilidade
        "Papo Amigo",           # vínculo
        "Gestão-Minuto",        # vínculo / acompanhamento frequente
    ],
}

# Ferramentas consideradas "de treinamento/prática" (elegíveis para a ação 1)
FERRAMENTAS_TREINAMENTO = {
    "Cumbuca", "Sabatina", "Caderno HCBV", "COTAÍ", "Caderno de Objeções",
    "Teatro de Vendas", "Revisão Pontual",
}
# Ferramentas de vínculo/engajamento — usadas quando a causa é negligência
FERRAMENTAS_ENGAJAMENTO = {"Papo Amigo", "Gestão-Minuto"}
# Ferramentas estruturais de monitoramento/acompanhamento (fora do catálogo por causa)
FERRAMENTAS_ESTRUTURAIS = {"Raio-X focado", "Checkpoint"}


# ---------------------------------------------------------------------------
# Camada 2 — contextualização por fase (texto "como fazer" por ferramenta)
# ---------------------------------------------------------------------------

def _como_fazer(ferramenta: str, fase: Fase) -> str:
    """Gera o texto de 'como fazer' contextualizado à fase com GAP."""
    textos = {
        "Cumbuca": f"Ler e debater em grupo o capítulo do método sobre {fase.value}",
        "Sabatina": f"Vendedor com melhor nota em {fase.value} apresenta o tema para o grupo",
        "Caderno HCBV": f"Estudo de produto focado em benefícios e vantagens para {fase.value}",
        "COTAÍ": f"Estrutura de cotação com incentivo, aplicada em {fase.value} via canal remoto",
        "Caderno de Objeções": f"Coletar objeções reais de {fase.value} e registrar as neutralizações",
        "Teatro de Vendas": f"Simulação com troca de papéis focada em {fase.value}",
        "Revisão Pontual": f"Reunião de 15 min tratando só do critério de {fase.value}",
        "Raio-X focado": f"Observar atendimentos pontuando somente os itens de {fase.value}",
        "Método BORA": f"Buscar fato, orientar padrão, retratar e acompanhar o desvio em {fase.value}",
        "Checkpoint": f"Conexão, revisão, diagnóstico e plano, com foco em {fase.value}",
        "Papo Amigo": f"Conversa individual de vínculo, conectando o porquê de {fase.value} importar para ele",
        "Gestão-Minuto": f"Check-in rápido e frequente sobre a execução de {fase.value} no dia a dia",
    }
    return textos.get(ferramenta, f"Aplicar {ferramenta} com foco em {fase.value}")


# ---------------------------------------------------------------------------
# Camada 3 — perfil do vendedor -> frequência de acompanhamento
# ---------------------------------------------------------------------------

TABELA_PERFIL: dict[Perfil, str] = {
    Perfil.CAMPEAO: "quinzenal",
    Perfil.INCONSTANTE: "semanal",
    Perfil.ESTAVEL_ABAIXO_META: "semanal",
    Perfil.GRUPO_DESENVOLVIMENTO: "2x/semana",
}

FREQUENCIAS_ORDEM = ["quinzenal", "semanal", "2x/semana", "diária"]


def escalonar_frequencia(frequencia_atual: str) -> str:
    """Sobe um nível de intensidade (usado na regra de escalonamento, seção 4.8)."""
    if frequencia_atual not in FREQUENCIAS_ORDEM:
        return frequencia_atual
    idx = FREQUENCIAS_ORDEM.index(frequencia_atual)
    return FREQUENCIAS_ORDEM[min(idx + 1, len(FREQUENCIAS_ORDEM) - 1)]


# ---------------------------------------------------------------------------
# Fase -> indicador impactado (seção 4.6)
# ---------------------------------------------------------------------------

FASE_INDICADOR: dict[Fase, str] = {
    Fase.ABORDAGEM: "quantidade_atendimentos",
    Fase.SONDAGEM: "ticket_medio",
    Fase.OFERTA: "ticket_medio",
    Fase.NEGOCIACAO: "margem",
    Fase.FECHAMENTO: "taxa_conversao",
    Fase.POSVENDA: "recompra",
}


# ---------------------------------------------------------------------------
# Estruturas de dados
# ---------------------------------------------------------------------------

@dataclass
class Acao:
    ordem: int
    ferramenta: str
    tipo: TipoAcao
    o_que: str
    como: str
    quando: str
    indicador_impactado: str

    def __str__(self) -> str:  # pragma: no cover - conveniência de debug
        return (
            f"[{self.ordem}] {self.o_que} ({self.tipo.value})\n"
            f"    Como: {self.como}\n"
            f"    Quando: {self.quando}\n"
            f"    Impacta: {self.indicador_impactado}"
        )


@dataclass
class ContextoVendedor:
    vendedor_id: str
    fase_gap: Fase
    causa_raiz: CausaRaiz
    perfil: Perfil
    historico_ferramentas: list[str] = field(default_factory=list)  # últimos 2 ciclos
    gap_e_coletivo: bool = False


# ---------------------------------------------------------------------------
# Algoritmo principal (seção 4.5)
# ---------------------------------------------------------------------------

class MotorDecisaoError(Exception):
    """Erro de configuração ou input inválido para o motor de decisão."""


def _escolher_nao_repetida(universo: list[str], historico: list[str]) -> str:
    if not universo:
        raise MotorDecisaoError("Universo de ferramentas vazio para escolha.")
    nao_usadas = [f for f in universo if f not in historico]
    return nao_usadas[0] if nao_usadas else universo[0]


def _criar_acao(ordem: int, ferramenta: str, tipo: TipoAcao, fase: Fase, frequencia: str, indicador: str) -> Acao:
    return Acao(
        ordem=ordem,
        ferramenta=ferramenta,
        tipo=tipo,
        o_que=f"{ferramenta} — foco em {fase.value}",
        como=_como_fazer(ferramenta, fase),
        quando=frequencia,
        indicador_impactado=indicador,
    )


def gerar_pdi(contexto: ContextoVendedor) -> list[Acao]:
    """
    Gera o plano de ação (3 a 5 ações) para um vendedor, seguindo as
    3 camadas de decisão da especificação (causa -> ferramentas,
    fase -> contextualização, perfil -> frequência).
    """
    catalogo = TABELA_CAUSA[contexto.causa_raiz]
    frequencia_acompanhamento = TABELA_PERFIL[contexto.perfil]
    indicador = FASE_INDICADOR[contexto.fase_gap]

    acoes: list[Acao] = []
    ordem = 1

    # 3 (calculada antes por dependência) — ferramenta de acompanhamento individual
    ferramenta_acompanhamento = (
        "Gestão-Minuto" if contexto.causa_raiz == CausaRaiz.NEGLIGENCIA else "Checkpoint"
    )

    # 1 — ação primária: treinamento/prática de habilidade do catálogo da causa;
    # fallback de segurança para causas futuras sem ferramenta de habilidade no catálogo.
    candidatos_treino = [f for f in catalogo if f in FERRAMENTAS_TREINAMENTO]
    if candidatos_treino:
        ferramenta_primaria = _escolher_nao_repetida(candidatos_treino, contexto.historico_ferramentas)
        tipo_primaria = TipoAcao.TREINAMENTO
    else:
        candidatos_correcao = [f for f in catalogo if f not in {"Raio-X focado", ferramenta_acompanhamento}]
        ferramenta_primaria = _escolher_nao_repetida(candidatos_correcao or catalogo, contexto.historico_ferramentas)
        tipo_primaria = TipoAcao.CORRECAO_DIRETA

    acoes.append(_criar_acao(ordem, ferramenta_primaria, tipo_primaria,
                              contexto.fase_gap, "semanal", indicador))
    ordem += 1

    # 2 — monitoramento via Raio-X focado
    acoes.append(_criar_acao(ordem, "Raio-X focado", TipoAcao.MONITORAMENTO,
                              contexto.fase_gap, "2x/semana", indicador))
    ordem += 1

    # 3 — acompanhamento individual, na frequência do perfil
    acoes.append(_criar_acao(ordem, ferramenta_acompanhamento, TipoAcao.ACOMPANHAMENTO,
                              contexto.fase_gap, frequencia_acompanhamento, indicador))
    ordem += 1

    # 4 (opcional) — prática/simulação extra, se Imperícia ou Imprudência
    if contexto.causa_raiz in (CausaRaiz.IMPERICIA, CausaRaiz.IMPRUDENCIA) and len(acoes) < 5:
        if "Teatro de Vendas" != ferramenta_primaria:  # evita duplicar a ação 1
            acoes.append(_criar_acao(ordem, "Teatro de Vendas", TipoAcao.PRATICA,
                                      contexto.fase_gap, "semanal", indicador))
            ordem += 1

    # 4b (opcional) — reforço de vínculo, se Negligência
    if contexto.causa_raiz == CausaRaiz.NEGLIGENCIA and len(acoes) < 5:
        ferramenta_vinculo = next((f for f in FERRAMENTAS_ENGAJAMENTO if f != ferramenta_acompanhamento), None)
        if ferramenta_vinculo:
            acoes.append(_criar_acao(ordem, ferramenta_vinculo, TipoAcao.ACOMPANHAMENTO,
                                      contexto.fase_gap, "semanal", indicador))
            ordem += 1

    # 5 (opcional) — reforço coletivo, se o GAP for compartilhado pelo time
    if contexto.gap_e_coletivo and len(acoes) < 5:
        acoes.append(_criar_acao(ordem, "Revisão Pontual (coletiva)", TipoAcao.REFORCO_COLETIVO,
                                  contexto.fase_gap, "semanal", indicador))
        ordem += 1

    acoes = acoes[:5]

    if len(acoes) < 3:
        # salvaguarda: nunca deve acontecer com a lógica acima, mas protege o contrato da função
        raise MotorDecisaoError(f"Plano gerado com menos de 3 ações ({len(acoes)}).")

    return acoes


# ---------------------------------------------------------------------------
# Regra de escalonamento entre ciclos (seção 4.8)
# ---------------------------------------------------------------------------

class ResultadoCiclo(str, Enum):
    EVOLUIU = "evoluiu"
    MANTEVE = "manteve"
    PIOROU = "piorou"


def proximo_contexto(
    contexto_anterior: ContextoVendedor,
    resultado: ResultadoCiclo,
    acoes_executadas: bool,
    novo_fase_gap: Optional[Fase] = None,
) -> Optional[ContextoVendedor]:
    """
    Decide o contexto do próximo ciclo com base no resultado do ciclo anterior.
    Retorna None quando o motor não deve gerar novo PDI técnico
    (caso de ações não executadas — sinal de adesão do gestor, não do vendedor).
    """
    if not acoes_executadas:
        return None

    if resultado == ResultadoCiclo.EVOLUIU:
        if novo_fase_gap is None:
            raise MotorDecisaoError("É necessário informar o novo maior gap quando o ciclo evoluiu.")
        return ContextoVendedor(
            vendedor_id=contexto_anterior.vendedor_id,
            fase_gap=novo_fase_gap,
            causa_raiz=contexto_anterior.causa_raiz,  # deve ser reavaliada pelo Matheus
            perfil=contexto_anterior.perfil,
            historico_ferramentas=[],
            gap_e_coletivo=False,
        )

    # manteve ou piorou: mesmo gap, escalona frequência e evita repetir ferramenta
    nova_frequencia_perfil = escalonar_frequencia(TABELA_PERFIL[contexto_anterior.perfil])
    perfil_escalado = next(
        (p for p, f in TABELA_PERFIL.items() if f == nova_frequencia_perfil),
        contexto_anterior.perfil,
    )
    return ContextoVendedor(
        vendedor_id=contexto_anterior.vendedor_id,
        fase_gap=contexto_anterior.fase_gap,
        causa_raiz=contexto_anterior.causa_raiz,  # Matheus é acionado de novo para reconfirmar
        perfil=perfil_escalado,
        historico_ferramentas=contexto_anterior.historico_ferramentas,
        gap_e_coletivo=contexto_anterior.gap_e_coletivo,
    )


# ---------------------------------------------------------------------------
# Consolidação coletiva de ações (seção 6.1)
# ---------------------------------------------------------------------------

@dataclass
class SugestaoColetiva:
    ferramenta: str
    fase_gap: Fase
    vendedores: list[str]


def detectar_sobreposicoes(
    planos_por_vendedor: dict[str, list[Acao]],
    limiar_minimo: int = 2,
) -> list[SugestaoColetiva]:
    """
    Agrupa ações ativas de vários vendedores por (ferramenta, fase) e
    retorna sugestões de consolidação coletiva quando o limiar é atingido.
    Só considera ferramentas de treinamento/prática (faz sentido em grupo);
    ações estruturais (Checkpoint, BORA) permanecem individuais.
    """
    grupos: dict[tuple[str, str], list[str]] = {}

    for vendedor_id, acoes in planos_por_vendedor.items():
        for acao in acoes:
            if acao.ferramenta not in FERRAMENTAS_TREINAMENTO:
                continue
            fase = acao.o_que.split("foco em ")[-1]
            chave = (acao.ferramenta, fase)
            grupos.setdefault(chave, []).append(vendedor_id)

    sugestoes = [
        SugestaoColetiva(ferramenta=ferramenta, fase_gap=Fase(fase), vendedores=vendedores)
        for (ferramenta, fase), vendedores in grupos.items()
        if len(vendedores) >= limiar_minimo
    ]
    return sugestoes
