# -*- coding: utf-8 -*-
"""Checkpoint — inventário auditável dos parâmetros usados no cálculo.

Cada parâmetro que o Risk Data aplica é listado com o seu valor, a resolução e
o artigo que o originaram, para conferência linha a linha contra a parametrização
vigente na instituição. O que não estiver aqui não é usado pelo motor.

As seções seguem a ordem em que os parâmetros entram no cálculo: primeiro os
globais de requerimento de capital, depois a abertura do fundo por
transparência, em seguida os fatores de ponderação de cada cenário e, por fim,
a parcela RWACVA e os dados que precisam vir de fora da CDA.
"""

from dataclasses import dataclass, field
from typing import List, Optional

from . import cva as mod_cva
from . import regulation as reg
from .lookthrough import PROFUNDIDADE_PADRAO, TOLERANCIA_COBERTURA

FORMATO_PERCENTUAL = "percentual"
FORMATO_FATOR = "fator"
FORMATO_NUMERO = "numero"
FORMATO_DIAS = "dias"
FORMATO_TEXTO = "texto"
FORMATO_MOEDA = "moeda"


@dataclass
class Parametro:
    """Um parâmetro do motor, com valor e fundamento normativo."""

    secao: str
    nome: str
    valor: object
    formato: str = FORMATO_TEXTO
    resolucao: str = ""
    artigo: str = ""
    observacao: str = ""
    #: True quando o valor foi escolhido na consulta, não fixado pelo normativo
    configuravel: bool = False
    #: campos que o motor exige para aplicar a regra e que a CDA não fornece
    requer: tuple = ()

    @property
    def base_legal(self) -> str:
        if not self.resolucao:
            return "—"
        return f"{self.resolucao}, {self.artigo}" if self.artigo else self.resolucao

    @property
    def valor_exibicao(self) -> str:
        v = self.valor
        if v is None:
            return "—"
        if self.formato == FORMATO_PERCENTUAL:
            return f"{float(v) * 100:.6g}%"
        if self.formato == FORMATO_FATOR:
            return f"{float(v):.6g}"
        if self.formato == FORMATO_DIAS:
            return f"{int(v)} dias corridos"
        if self.formato == FORMATO_MOEDA:
            return f"R$ {float(v):,.2f}"
        if self.formato == FORMATO_NUMERO:
            return f"{v}"
        return str(v)

    def to_dict(self) -> dict:
        return {
            "secao": self.secao, "nome": self.nome, "valor": self.valor,
            "valor_exibicao": self.valor_exibicao, "formato": self.formato,
            "resolucao": self.resolucao, "artigo": self.artigo,
            "base_legal": self.base_legal, "observacao": self.observacao,
            "configuravel": self.configuravel,
            "requer": [reg.descrever_campo(c) for c in self.requer],
        }


SECAO_PERIMETRO = "0. Perímetro: parcelas do RWA e o que o sistema cobre"
SECAO_GLOBAL = "1. Requerimento de capital"
SECAO_LOOKTHROUGH = "2. Abertura do fundo por transparência"
SECAO_FPR = "3. Fatores de ponderação — carteira bancária (RWACPAD)"
SECAO_DRC = "4. Ponderadores e fatores de perda — carteira de negociação (RWADRC)"
SECAO_CVA = "5. Parcela RWACVA"
SECAO_EXECUCAO = "6. Escolhas desta execução"
SECAO_DADOS = "7. Dados exigidos que a CDA/CVM não fornece"


def _perimetro() -> List[Parametro]:
    """As parcelas do montante RWA e a cobertura do Risk Data.

    Declara explicitamente o que o sistema não calcula: sem essa fronteira, um
    total parcial pode ser lido como o RWA da instituição.
    """
    saida = []
    for sigla, nome, resolucao, artigo, situacao, observacao in reg.MAPA_PARCELAS:
        saida.append(Parametro(
            SECAO_PERIMETRO, f"{sigla} — {nome}",
            "Calculado pelo Risk Data" if situacao == "calculado"
            else "NÃO calculado pelo Risk Data",
            FORMATO_TEXTO, resolucao, artigo, observacao))
    for resolucao, artigo, observacao in reg.NORMAS_DE_APOIO:
        saida.append(Parametro(
            SECAO_PERIMETRO, f"Norma de apoio — {resolucao}",
            "Condiciona o cálculo, não é parcela do RWA",
            FORMATO_TEXTO, resolucao, artigo, observacao))
    return saida


def _globais() -> List[Parametro]:
    return [
        Parametro(SECAO_GLOBAL, "Fator F de requerimento mínimo de PR",
                  reg.FATOR_F, FORMATO_PERCENTUAL, reg.RES_313, "Art. 3º, inciso I",
                  "Vigente desde 1º/1/2025 pela Resolução BCB nº 447/2024. Também "
                  "referenciado no art. 4º da Resolução CMN nº 4.958/2021."),
        Parametro(SECAO_GLOBAL, "Multiplicador 1/F aplicado ao DRC e ao CVA",
                  reg.MULTIPLICADOR_DRC, FORMATO_FATOR, reg.RES_313, "Art. 3º",
                  "Decorre de F = 8%: 1 ÷ 0,08 = 12,5."),
        Parametro(SECAO_GLOBAL, "Adicional de Capital Principal de conservação",
                  0.025, FORMATO_PERCENTUAL, "Resolução CMN nº 4.958/2021",
                  "Art. 8º", "Valor padrão do sistema; ajustável na consulta.",
                  configuravel=True),
    ]


def _lookthrough() -> List[Parametro]:
    return [
        Parametro(SECAO_LOOKTHROUGH, "Base da exposição a cota de fundo",
                  "Total das exposições do fundo na proporção da participação da "
                  "instituição no patrimônio líquido", FORMATO_TEXTO,
                  reg.RES_229, "Art. 16"),
        Parametro(SECAO_LOOKTHROUGH, "Defasagem máxima das informações de carteira",
                  reg.DEFASAGEM_MAX_DIAS, FORMATO_DIAS, reg.RES_229, "Art. 17, § 2º",
                  "Contados da data-base de apuração da parcela RWACPAD."),
        Parametro(SECAO_LOOKTHROUGH, "Defasagem estendida para carteira com sigilo",
                  reg.DEFASAGEM_MAX_DIAS_SIGILO, FORMATO_DIAS, reg.RES_229,
                  "Art. 17, § 3º",
                  "Só se aplica a fundo cuja divulgação possa ser prejudicada, na "
                  "forma definida pela CVM."),
        Parametro(SECAO_LOOKTHROUGH, "Defasagem de informação de domínio público",
                  reg.DEFASAGEM_MAX_DIAS_PUBLICA, FORMATO_DIAS, reg.RES_229,
                  "Art. 22, § 4º"),
        Parametro(SECAO_LOOKTHROUGH, "Majoração por informação não pública",
                  reg.MAJORACAO_INFO_NAO_PUBLICA, FORMATO_FATOR, reg.RES_229,
                  "Art. 17, § 7º",
                  "Aplicada quando a informação não é de domínio público nem "
                  "disponibilizada pelo administrador e mantida à disposição do BCB.",
                  configuravel=True),
        Parametro(SECAO_LOOKTHROUGH, "Tratamento da fração não identificada",
                  reg.REGRAS_FPR["FUNDO_NAO_IDENTIFICADO"].fpr, FORMATO_PERCENTUAL,
                  reg.RES_229, "Art. 17, § 8º c/c art. 59, inciso II"),
        Parametro(SECAO_LOOKTHROUGH, "Vedação de inferência em terceiro nível",
                  "Vedado inferir a exposição de fundo cuja cota foi adquirida por "
                  "meio de outro fundo igualmente adquirido via fundo",
                  FORMATO_TEXTO, reg.RES_229, "Art. 18, § 5º"),
        Parametro(SECAO_LOOKTHROUGH, "Fórmula da exposição inferida",
                  "E = PL × alavancagem × i", FORMATO_TEXTO, reg.RES_229,
                  "Art. 18, § 1º",
                  "Aplicável quando a carteira não é identificável; exige o "
                  "regulamento do fundo.",
                  requer=("patrimonio_liquido_fundo", "limite_alavancagem")),
        Parametro(SECAO_LOOKTHROUGH, "Teto do valor ponderado da exposição ao fundo",
                  reg.FPR_TETO_FUNDO, FORMATO_PERCENTUAL, reg.RES_229, "Art. 59, § 3º",
                  "Limite de 1.250% sobre o valor contábil das cotas adquiridas."),
        Parametro(SECAO_LOOKTHROUGH, "FPR das demais exposições a fundos",
                  reg.REGRAS_FPR["FUNDO_DEMAIS"].fpr, FORMATO_PERCENTUAL,
                  reg.RES_229, "Art. 60",
                  "Aplica-se ainda que o fundo integre conglomerado prudencial."),
        Parametro(SECAO_LOOKTHROUGH, "Tolerância na conciliação entre PL e carteira",
                  TOLERANCIA_COBERTURA, FORMATO_PERCENTUAL, "", "",
                  "Parâmetro operacional do Risk Data, sem origem normativa: abaixo "
                  "dessa diferença a carteira é considerada integralmente "
                  "identificada. Confira contra o critério adotado na instituição.",
                  configuravel=True),
        Parametro(SECAO_LOOKTHROUGH, "Profundidade padrão de abertura",
                  PROFUNDIDADE_PADRAO, FORMATO_NUMERO, "", "",
                  "Parâmetro operacional do Risk Data, sem origem normativa.",
                  configuravel=True),
    ]


def _fpr() -> List[Parametro]:
    saida = []
    for regra in sorted(reg.REGRAS_FPR.values(), key=lambda r: (r.fpr, r.id)):
        observacao = regra.descricao
        if regra.conservadora:
            observacao += (" Tratamento conservador aplicado quando o dado "
                           "discriminante não está disponível.")
        saida.append(Parametro(
            SECAO_FPR, regra.descricao.split(".")[0][:120], regra.fpr,
            FORMATO_PERCENTUAL, regra.resolucao, regra.artigo, observacao,
            requer=regra.requer))
    return saida


def _drc() -> List[Parametro]:
    saida = []
    for regra in sorted(reg.REGRAS_DRC.values(), key=lambda r: (r.rw, r.id)):
        saida.append(Parametro(
            SECAO_DRC, regra.descricao.split(".")[0][:120], regra.rw,
            FORMATO_PERCENTUAL, regra.resolucao, regra.artigo,
            f"Fator de perda de {regra.fp * 100:.0f}% ({regra.artigo_fp}). "
            f"Categoria: {regra.categoria}. {regra.descricao}",
            requer=regra.requer))
    saida.append(Parametro(
        SECAO_DRC, "Fator de perda — ações e dívida subordinada",
        reg.FP_ACAO, FORMATO_PERCENTUAL, reg.RES_313, "Art. 6º, inciso I"))
    saida.append(Parametro(
        SECAO_DRC, "Fator de perda — dívida não subordinada",
        reg.FP_DIVIDA_NAO_SUBORDINADA, FORMATO_PERCENTUAL, reg.RES_313,
        "Art. 6º, inciso II"))
    saida.append(Parametro(
        SECAO_DRC, "Fator de perda — covered bonds", reg.FP_COVERED_BOND,
        FORMATO_PERCENTUAL, reg.RES_313, "Art. 6º, inciso III"))
    saida.append(Parametro(
        SECAO_DRC, "Fórmula do requerimento por categoria",
        "DRC = máx( Σ RW×JTDL comprada − HBR × Σ RW×|JTDL vendida| ; 0 )",
        FORMATO_TEXTO, reg.RES_313, "Art. 15"))
    saida.append(Parametro(
        SECAO_DRC, "Compensação entre posições (hedge ratio)",
        "Não aplicada: o Risk Data trata a carteira do fundo como posições "
        "compradas, sem compensação com posições vendidas",
        FORMATO_TEXTO, reg.RES_313, "Arts. 7º e 9º",
        "Divergência conhecida frente a uma apuração que reconheça JTDL vendidas. "
        "Confira se a instituição reconhece compensação nesse ponto."))
    return saida


def _cva() -> List[Parametro]:
    return [
        Parametro(SECAO_CVA, "Fórmula — abordagem alternativa",
                  "RWA_CVA = 0,1 × (1/F) × √( 0,25 × (Σ EXPᵢ)² + 0,75 × Σ EXPᵢ² )",
                  FORMATO_TEXTO, reg.RES_291, "Art. 2º, § 2º"),
        Parametro(SECAO_CVA, "Fator de escala — abordagem alternativa",
                  mod_cva.FATOR_ESCALA_ALTERNATIVA, FORMATO_FATOR, reg.RES_291,
                  "Art. 2º, § 2º"),
        Parametro(SECAO_CVA, "Fórmula — abordagem completa",
                  "RWA_CVA = 2,33 × 0,01 × (1/F) × √( (Σᵢ 0,5 × (dᵢ·EXPᵢ − Σₕ dᵢʰ·Bᵢʰ) "
                  "− Σ dᵢₙd·Bᵢₙd)² + Σᵢ 0,75 × (dᵢ·EXPᵢ − Σₕ dᵢʰ·Bᵢʰ)² )",
                  FORMATO_TEXTO, reg.RES_291, "Art. 2º, caput"),
        Parametro(SECAO_CVA, "Fator de escala — abordagem completa",
                  mod_cva.FATOR_ESCALA_COMPLETA, FORMATO_FATOR, reg.RES_291,
                  "Art. 2º, caput", "Corresponde a 2,33 × 0,01."),
        Parametro(SECAO_CVA, "Correlação supervisória embutida",
                  mod_cva.RHO, FORMATO_FATOR, reg.RES_291, "Art. 2º",
                  "Aparece como 0,5 no termo somado e 0,25 = 0,5² na abordagem "
                  "alternativa; o complemento 0,75 pondera a soma dos quadrados."),
        Parametro(SECAO_CVA, "Taxa de decaimento do fator de desconto",
                  mod_cva.DECAIMENTO, FORMATO_FATOR, reg.RES_291,
                  "Art. 2º, incisos II, IV e VI",
                  "d = (1 − e^(−0,05 × M)) / 0,05."),
        Parametro(SECAO_CVA, "Prazo médio ponderado por contraparte",
                  "Mᵢ = Σ(M₀ × R₀) / Σ R₀", FORMATO_TEXTO, reg.RES_291,
                  "Art. 2º, inciso II, alínea 'a'",
                  requer=("prazo_derivativo", "valor_nocional")),
        Parametro(SECAO_CVA, "Alfa da Abordagem SA-CCR",
                  mod_cva.ALFA_SACCR, FORMATO_FATOR, reg.RES_229,
                  "Anexo I", "Usado na apuração de EXPᵢ (art. 2º, inciso III, da "
                  "Resolução BCB nº 291/2023).", configuravel=True),
        Parametro(SECAO_CVA, "Fator de ganho potencial futuro de derivativo de fundo",
                  mod_cva.FEPF_FUNDO, FORMATO_PERCENTUAL, reg.RES_229,
                  "Art. 17, § 6º",
                  "Aplicado quando o ganho potencial futuro do derivativo do fundo "
                  "não pode ser determinado."),
        Parametro(SECAO_CVA, "Valor de reposição na impossibilidade de apuração",
                  "Somatório dos valores nocionais do conjunto de compensação",
                  FORMATO_TEXTO, reg.RES_229, "Art. 17, § 5º"),
        Parametro(SECAO_CVA, "Exclusão — contraparte central",
                  "Operações liquidadas em câmara com interposição de contraparte "
                  "central não entram na parcela", FORMATO_TEXTO, reg.RES_291,
                  "Art. 2º, § 1º, inciso I"),
        Parametro(SECAO_CVA, "Exclusão — soberano e multilateral",
                  "Operações com a União, o Banco Central e organismos "
                  "multilaterais / EMD não entram na parcela", FORMATO_TEXTO,
                  reg.RES_291, "Art. 2º, § 1º, inciso II",
                  "Remete ao art. 23, I, e ao art. 27 da Resolução BCB nº 229/2022."),
        Parametro(SECAO_CVA, "Exclusão — swap de crédito receptor de risco",
                  "Swaps de crédito em que a instituição figura como contraparte "
                  "receptora do risco não entram na parcela", FORMATO_TEXTO,
                  reg.RES_291, "Art. 2º, § 1º, inciso III"),
        Parametro(SECAO_CVA, "Alcance da parcela",
                  "Carteira bancária e carteira de negociação", FORMATO_TEXTO,
                  reg.RES_291, "Art. 3º"),
        Parametro(SECAO_CVA, "Conjunto de compensação (netting set)",
                  "Não aplicado: a exposição é somada por contraparte, sem "
                  "compensação entre operações", FORMATO_TEXTO, "", "",
                  "Divergência conhecida frente a uma apuração SA-CCR completa. "
                  "Confira contra o tratamento adotado na instituição."),
    ]


def _execucao(contexto: Optional[dict]) -> List[Parametro]:
    if not contexto:
        return []
    return [
        Parametro(SECAO_EXECUCAO, "Cenário de enquadramento",
                  contexto.get("rotulo", ""), FORMATO_TEXTO,
                  reg.RES_229 if contexto.get("cenario") == "bancaria" else reg.RES_313,
                  "Art. 2º" if contexto.get("cenario") == "bancaria" else "Art. 3º",
                  configuravel=True),
        Parametro(SECAO_EXECUCAO, "Competência da carteira",
                  contexto.get("competencia", ""), FORMATO_TEXTO,
                  reg.RES_229, "Art. 17, § 2º", configuravel=True),
        Parametro(SECAO_EXECUCAO, "Profundidade de abertura utilizada",
                  contexto.get("profundidade"), FORMATO_NUMERO, "", "",
                  "Limite operacional de níveis percorridos nesta execução, sem "
                  "origem normativa. A cota não aberta por esse limite recebe o "
                  "FPR de 1.250% do art. 59, II, da Resolução BCB nº 229/2022.",
                  configuravel=True),
        Parametro(SECAO_EXECUCAO, "Majoração do art. 17, § 7º aplicada",
                  contexto.get("majoracao_art_17_7", 1.0), FORMATO_FATOR,
                  reg.RES_229, "Art. 17, § 7º", configuravel=True),
        Parametro(SECAO_EXECUCAO, "ACP de conservação utilizado",
                  contexto.get("acp"), FORMATO_PERCENTUAL,
                  "Resolução CMN nº 4.958/2021", "Art. 8º", configuravel=True),
        Parametro(SECAO_EXECUCAO, "Abordagem do RWACVA",
                  contexto.get("metodo_cva", ""), FORMATO_TEXTO, reg.RES_291,
                  "Art. 2º, § 2º" if contexto.get("metodo_cva") == "alternativa"
                  else "Art. 2º, caput", configuravel=True),
        Parametro(SECAO_EXECUCAO, "Método de apuração da exposição do derivativo",
                  contexto.get("metodo_ccr", ""), FORMATO_TEXTO, reg.RES_229,
                  "Anexo I (SA-CCR)" if contexto.get("metodo_ccr") == "sa-ccr"
                  else "Anexo II (CEM)", configuravel=True),
    ]


def _dados_externos() -> List[Parametro]:
    """Campos que o motor precisa e que não vêm da CDA: origem da divergência."""
    usados = set()
    for regra in list(reg.REGRAS_FPR.values()) + list(reg.REGRAS_DRC.values()):
        usados.update(regra.requer)
    usados.update(("valor_nocional", "valor_reposicao", "prazo_derivativo",
                   "liquidacao_ccp", "patrimonio_liquido_fundo",
                   "limite_alavancagem"))

    saida = []
    for campo in sorted(usados):
        saida.append(Parametro(
            SECAO_DADOS, reg.descrever_campo(campo), campo, FORMATO_TEXTO, "", "",
            "Alimentado pela planilha de enriquecimento. Enquanto ausente, o motor "
            "aplica o tratamento conservador do normativo e marca a linha."))
    return saida


def montar(contexto: Optional[dict] = None) -> List[Parametro]:
    """Inventário completo, na ordem em que os parâmetros entram no cálculo."""
    return (_perimetro() + _globais() + _lookthrough() + _fpr() + _drc()
            + _cva() + _execucao(contexto) + _dados_externos())


def como_dicionario(contexto: Optional[dict] = None) -> dict:
    parametros = montar(contexto)
    secoes: List[dict] = []
    indice = {}
    for p in parametros:
        bloco = indice.get(p.secao)
        if bloco is None:
            bloco = {"secao": p.secao, "parametros": []}
            indice[p.secao] = bloco
            secoes.append(bloco)
        bloco["parametros"].append(p.to_dict())
    return {
        "secoes": secoes,
        "total": len(parametros),
        "com_base_legal": sum(1 for p in parametros if p.resolucao),
        "sem_base_legal": sum(1 for p in parametros if not p.resolucao),
        "configuraveis": sum(1 for p in parametros if p.configuravel),
        "normativos": [
            {"resolucao": r, "objeto": f"{sigla} — {nome}"
             + ("" if sit == "calculado" else " (não calculado pelo sistema)")}
            for sigla, nome, r, _a, sit, _o in reg.MAPA_PARCELAS
        ] + [
            {"resolucao": r, "objeto": obs.split(".")[0]}
            for r, _a, obs in reg.NORMAS_DE_APOIO
        ],
        "parcelas_calculadas": [p[0] for p in reg.MAPA_PARCELAS
                                if p[4] == "calculado"],
        "parcelas_nao_calculadas": [p[0] for p in reg.MAPA_PARCELAS
                                    if p[4] != "calculado"],
    }
