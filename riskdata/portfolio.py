# -*- coding: utf-8 -*-
"""Portfólio de Cotas — várias posições em fundos processadas de uma vez.

Recebe uma planilha (CSV ou XLSX) com as cotas detidas pela instituição, abre
cada fundo por transparência até os ativos finais e consolida o resultado em um
único cenário de enquadramento — carteira bancária (RWACPAD) ou carteira de
negociação (RWADRC) —, acrescido da parcela RWACVA, comum aos dois livros.
"""

import re
from dataclasses import dataclass, field
from datetime import date
from typing import Dict, List, Optional, Tuple

from . import cva as mod_cva
from . import engine
from . import regulation as reg
from .lookthrough import PROFUNDIDADE_PADRAO
from .taxonomy import formatar_cnpj, normalizar, so_digitos

#: Sinônimos aceitos no cabeçalho da planilha importada.
COLUNAS_ACEITAS = {
    "nome": ("nome", "nome do fundo", "nome fundo", "fundo", "denominacao",
             "denominacao social", "razao social", "descricao", "produto",
             "nome do ativo", "classe"),
    "cnpj": ("cnpj", "cnpj do fundo", "cnpj fundo", "cnpj classe",
             "cnpj da classe", "documento", "cpf cnpj", "cpf/cnpj", "id",
             "identificador"),
    "valor": ("valor", "valor da posicao", "valor posicao", "posicao", "saldo",
              "valor aplicado", "aplicacao", "montante", "valor contabil",
              "valor de mercado", "exposicao", "financeiro", "valor bruto",
              "saldo bruto", "pl aplicado"),
    "quantidade": ("quantidade", "qtd", "qtde", "cotas", "quantidade de cotas",
                   "num cotas"),
    "carteira": ("carteira", "book", "livro", "trading book", "banking book"),
}

#: Colunas mínimas para que a importação seja aceita.
OBRIGATORIAS = ("cnpj",)


class ErroImportacao(ValueError):
    """A planilha não pôde ser interpretada."""


# ---------------------------------------------------------------------------
# Leitura da planilha
# ---------------------------------------------------------------------------

@dataclass
class PosicaoCota:
    """Uma linha da planilha: a cota de um fundo detida pela instituição."""

    nome: str = ""
    cnpj: str = ""
    valor: Optional[float] = None
    quantidade: Optional[float] = None
    carteira: str = ""
    linha_origem: int = 0
    avisos: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "nome": self.nome, "cnpj": self.cnpj,
            "cnpj_formatado": formatar_cnpj(self.cnpj) if self.cnpj else "",
            "valor": self.valor, "quantidade": self.quantidade,
            "carteira": self.carteira, "linha_origem": self.linha_origem,
            "avisos": self.avisos,
        }


def _numero(texto) -> Optional[float]:
    """Interpreta número em formato brasileiro ou americano."""
    if texto is None:
        return None
    if isinstance(texto, (int, float)):
        return float(texto)
    bruto = str(texto).strip()
    if not bruto:
        return None
    bruto = re.sub(r"[R$\s ]", "", bruto)
    negativo = bruto.startswith("(") and bruto.endswith(")")
    if negativo:
        bruto = bruto[1:-1]
    if "," in bruto and "." in bruto:
        # o separador decimal é o que aparece por último
        if bruto.rfind(",") > bruto.rfind("."):
            bruto = bruto.replace(".", "").replace(",", ".")
        else:
            bruto = bruto.replace(",", "")
    elif "," in bruto:
        bruto = bruto.replace(",", ".")
    try:
        valor = float(bruto)
    except ValueError:
        return None
    return -valor if negativo else valor


def _mapear_cabecalho(linha: List[str]) -> Dict[str, int]:
    """Casa os títulos da linha com as colunas conhecidas."""
    mapa: Dict[str, int] = {}
    for indice, bruto in enumerate(linha):
        titulo = normalizar(bruto).replace(".", "").replace("_", " ").strip()
        if not titulo:
            continue
        for campo, sinonimos in COLUNAS_ACEITAS.items():
            if campo in mapa:
                continue
            if titulo in sinonimos:
                mapa[campo] = indice
                break
    return mapa


def _parece_cnpj(texto: str) -> bool:
    digitos = so_digitos(texto)
    return len(digitos) in (11, 14) and len(digitos) >= 11


def interpretar(linhas: List[List[str]]) -> Tuple[List[PosicaoCota], dict]:
    """Converte as linhas da planilha em posições, com diagnóstico da leitura."""
    if not linhas:
        raise ErroImportacao("O arquivo está vazio.")

    # O cabeçalho pode não ser a primeira linha (planilhas com título no topo).
    indice_cabecalho, mapa = None, {}
    for indice, linha in enumerate(linhas[:15]):
        candidato = _mapear_cabecalho(linha)
        if all(c in candidato for c in OBRIGATORIAS) and len(candidato) >= 2:
            indice_cabecalho, mapa = indice, candidato
            break

    if indice_cabecalho is None:
        esperado = ", ".join(sorted(COLUNAS_ACEITAS))
        raise ErroImportacao(
            "Não foi possível localizar o cabeçalho da planilha. Inclua uma linha "
            f"de títulos com, no mínimo, as colunas de CNPJ e valor. Colunas "
            f"reconhecidas: {esperado}. Sinônimos aceitos para CNPJ: "
            + ", ".join(COLUNAS_ACEITAS["cnpj"]) + ".")

    posicoes: List[PosicaoCota] = []
    descartadas = 0
    for numero, linha in enumerate(linhas[indice_cabecalho + 1:],
                                   start=indice_cabecalho + 2):
        def pegar(campo):
            indice = mapa.get(campo)
            if indice is None or indice >= len(linha):
                return ""
            return (linha[indice] or "").strip()

        bruto_cnpj = pegar("cnpj")
        nome = pegar("nome")
        if not bruto_cnpj and not nome:
            continue
        cnpj = so_digitos(bruto_cnpj)

        posicao = PosicaoCota(nome=nome, cnpj=cnpj, linha_origem=numero,
                              carteira=normalizar(pegar("carteira")))
        posicao.valor = _numero(pegar("valor"))
        posicao.quantidade = _numero(pegar("quantidade"))

        if not cnpj:
            posicao.avisos.append(
                "Linha sem CNPJ; o fundo será localizado pelo nome, se possível.")
        elif len(cnpj) != 14:
            posicao.avisos.append(
                f"CNPJ com {len(cnpj)} dígitos, fora do padrão de 14.")
        if posicao.valor is None:
            posicao.avisos.append(
                "Valor da posição não informado: a carteira do fundo será "
                "analisada integralmente, sem a proporção do art. 16.")
        elif posicao.valor <= 0:
            posicao.avisos.append("Valor da posição não é positivo.")
            descartadas += 1
            continue

        posicoes.append(posicao)

    if not posicoes:
        raise ErroImportacao(
            "O cabeçalho foi reconhecido, mas nenhuma linha de posição válida foi "
            "encontrada abaixo dele.")

    diagnostico = {
        "linha_cabecalho": indice_cabecalho + 1,
        "colunas_reconhecidas": {k: linhas[indice_cabecalho][v]
                                 for k, v in sorted(mapa.items())
                                 if v < len(linhas[indice_cabecalho])},
        "colunas_ausentes": [c for c in ("nome", "valor", "quantidade", "carteira")
                             if c not in mapa],
        "posicoes_lidas": len(posicoes),
        "linhas_descartadas": descartadas,
        "total_informado": sum(p.valor or 0.0 for p in posicoes),
    }
    return posicoes, diagnostico


# ---------------------------------------------------------------------------
# Consolidação
# ---------------------------------------------------------------------------

@dataclass
class ItemPortfolio:
    """Resultado do look-through de uma posição do portfólio."""

    posicao: PosicaoCota
    encontrado: bool = False
    fundo_nome: str = ""
    fundo_cnpj: str = ""
    categoria: str = ""
    gestor: str = ""
    administrador: str = ""
    patrimonio_liquido: Optional[float] = None
    participacao: float = 1.0
    exposicao: float = 0.0
    rwa: float = 0.0
    capital: float = 0.0
    fpr_medio: float = 0.0
    qtd_ativos: int = 0
    qtd_fundos_abertos: int = 0
    profundidade: int = 0
    qtd_pendencias: int = 0
    valor_pendente: float = 0.0
    erro: str = ""
    linhas: List[dict] = field(default_factory=list)     # hierarquia
    avisos: List[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        dados = {k: v for k, v in self.__dict__.items() if k != "posicao"}
        dados["posicao"] = self.posicao.to_dict()
        dados["cnpj_formatado"] = formatar_cnpj(self.fundo_cnpj) if self.fundo_cnpj else ""
        return dados


def _prefixo(nivel: int, ultimo: bool = False) -> str:
    """Indentação em árvore para leitura em planilha."""
    if nivel <= 0:
        return ""
    return "    " * (nivel - 1) + ("└─ " if ultimo else "├─ ")


def _hierarquia(raiz, linhas_calculadas, capital_por_rwa: float) -> List[dict]:
    """Ordena fundos e ativos em profundidade, preservando a hierarquia."""
    por_caminho: Dict[tuple, List] = {}
    for linha in linhas_calculadas:
        por_caminho.setdefault(tuple(linha.caminho), []).append(linha)

    saida: List[dict] = []

    def percorrer(no):
        saida.append({
            "tipo": "FUNDO",
            "nivel": no.nivel,
            "estrutura": _prefixo(no.nivel) + no.nome,
            "nome": no.nome,
            "cnpj": no.cnpj,
            "cnpj_formatado": formatar_cnpj(no.cnpj),
            "categoria": no.categoria,
            "gestor": no.gestor,
            "administrador": no.administrador,
            "valor": None,
            "patrimonio_liquido": no.patrimonio_liquido,
            "participacao": no.fator,
            "fator": None, "fator_pct": "", "artigo": "", "resolucao": "",
            "descricao_regra": "", "rwa": 0.0, "capital": 0.0,
            "pendencias": [], "observacoes": list(no.avisos),
            "tipo_aplicacao": "", "emissor": "",
        })
        indice_fundo = len(saida) - 1

        filhas = por_caminho.get(tuple(no.caminho), [])
        total_rwa, total_valor = 0.0, 0.0
        for indice, linha in enumerate(filhas):
            total_rwa += linha.rwa
            total_valor += linha.valor
            saida.append({
                "tipo": "ATIVO",
                "nivel": no.nivel + 1,
                "estrutura": _prefixo(no.nivel + 1, indice == len(filhas) - 1) + linha.ativo,
                "nome": linha.ativo,
                "cnpj": linha.fundo_cnpj,
                "cnpj_formatado": formatar_cnpj(linha.fundo_cnpj),
                "categoria": "", "gestor": "", "administrador": "",
                "valor": linha.valor,
                "patrimonio_liquido": None,
                "participacao": linha.participacao,
                "fator": linha.fator, "fator_pct": linha.fator_pct,
                "artigo": linha.artigo, "resolucao": linha.resolucao,
                "descricao_regra": linha.descricao_regra,
                "rwa": linha.rwa, "capital": linha.rwa * capital_por_rwa,
                "pendencias": [reg.descrever_campo(c) for c in linha.faltantes]
                              + (["Fração não identificada"] if linha.residual else []),
                "observacoes": list(linha.observacoes),
                "tipo_aplicacao": linha.tipo_aplicacao,
                "emissor": linha.emissor,
            })

        for filho in no.filhos:
            sub_valor, sub_rwa = percorrer(filho)
            total_valor += sub_valor
            total_rwa += sub_rwa

        saida[indice_fundo]["valor"] = total_valor
        saida[indice_fundo]["rwa"] = total_rwa
        saida[indice_fundo]["capital"] = total_rwa * capital_por_rwa
        saida[indice_fundo]["fator"] = (total_rwa / total_valor) if total_valor else 0.0
        saida[indice_fundo]["fator_pct"] = (
            f"{(total_rwa / total_valor * 100):.2f}%" if total_valor else "")
        return total_valor, total_rwa

    if raiz is not None:
        percorrer(raiz)
    return saida


def processar(motor, posicoes: List[PosicaoCota], competencia: str,
              cenario: str = engine.CENARIO_BANCARIA,
              profundidade: int = PROFUNDIDADE_PADRAO,
              info_publica: bool = True,
              acp: float = engine.ACP_CONSERVACAO,
              metodo_cva: str = mod_cva.METODO_ALTERNATIVO,
              metodo_ccr: str = mod_cva.CCR_SACCR,
              repositorio=None) -> dict:
    """Abre cada posição, calcula o cenário escolhido e consolida o portfólio."""
    if cenario not in (engine.CENARIO_BANCARIA, engine.CENARIO_NEGOCIACAO):
        raise ValueError("Cenário inválido.")

    capital_por_rwa = reg.FATOR_F
    itens: List[ItemPortfolio] = []
    derivativos_portfolio: List[mod_cva.Derivativo] = []

    for posicao in posicoes:
        item = ItemPortfolio(posicao=posicao)
        cnpj = posicao.cnpj

        # Sem CNPJ utilizável, tenta localizar pelo nome no cadastro da CVM.
        if len(so_digitos(cnpj)) != 14 and posicao.nome and repositorio is not None:
            candidatos = repositorio.buscar_fundos(posicao.nome, limite=1)
            if candidatos:
                cnpj = candidatos[0]["cnpj"]
                item.avisos.append(
                    f"Fundo localizado pelo nome: {candidatos[0]['denominacao']} "
                    f"({formatar_cnpj(cnpj)}).")

        if len(so_digitos(cnpj)) != 14:
            item.erro = ("CNPJ ausente ou inválido e o nome não foi localizado na "
                         "base cadastral da CVM.")
            itens.append(item)
            continue

        if repositorio is not None and repositorio.obter_fundo(cnpj) is None:
            item.erro = (f"CNPJ {formatar_cnpj(cnpj)} não encontrado na base "
                         f"cadastral da CVM para a competência {competencia}.")
            itens.append(item)
            continue

        resultado = motor.resolver(cnpj, competencia, valor_posicao=posicao.valor,
                                   profundidade_max=profundidade,
                                   info_publica=info_publica)
        if resultado.raiz is None:
            item.erro = f"Fundo {formatar_cnpj(cnpj)} não pôde ser aberto."
            itens.append(item)
            continue

        linhas = (engine.calcular_bancaria(resultado.folhas)
                  if cenario == engine.CENARIO_BANCARIA
                  else engine.calcular_negociacao(resultado.folhas))
        resumo = engine.consolidar(
            linhas, cenario,
            valor_contabil_cotas=posicao.valor if cenario == engine.CENARIO_BANCARIA
            else None,
            acp=acp)

        raiz = resultado.raiz
        item.encontrado = True
        item.fundo_nome = raiz.nome
        item.fundo_cnpj = raiz.cnpj
        item.categoria = raiz.categoria
        item.gestor = raiz.gestor
        item.administrador = raiz.administrador
        item.patrimonio_liquido = raiz.patrimonio_liquido
        item.participacao = raiz.fator
        item.exposicao = resumo.exposicao_total
        item.rwa = resumo.rwa_total
        item.capital = resumo.capital_minimo
        item.fpr_medio = resumo.fpr_medio
        item.qtd_ativos = len(linhas)
        item.qtd_fundos_abertos = len(resultado.fundos_visitados)
        item.profundidade = resultado.profundidade_maxima
        item.qtd_pendencias = resumo.qtd_com_pendencia
        item.valor_pendente = resumo.valor_com_pendencia
        item.avisos.extend(resultado.avisos)
        item.avisos.extend(resumo.observacoes)
        item.linhas = _hierarquia(raiz, linhas, capital_por_rwa)
        derivativos_portfolio.extend(engine.extrair_derivativos(resultado.folhas))
        itens.append(item)

    # A parcela RWACVA é apurada uma única vez, sobre todos os derivativos do
    # portfólio, porque a agregação do art. 2º é por contraparte e atravessa os
    # fundos (Resolução BCB nº 291/2023).
    cva = mod_cva.calcular(derivativos_portfolio, metodo=metodo_cva,
                           metodo_ccr=metodo_ccr, fator_f=reg.FATOR_F)

    return _consolidar(itens, cva, cenario, competencia, acp, info_publica,
                       metodo_cva, metodo_ccr, profundidade)


def _consolidar(itens, cva, cenario, competencia, acp, info_publica,
                metodo_cva, metodo_ccr, profundidade) -> dict:
    processados = [i for i in itens if i.encontrado]
    exposicao = sum(i.exposicao for i in processados)
    rwa = sum(i.rwa for i in processados)

    # RWA por tipo de ativo e por dispositivo normativo.
    por_tipo: Dict[str, dict] = {}
    por_artigo: Dict[str, dict] = {}
    pendencias: Dict[str, dict] = {}

    for item in processados:
        for linha in item.linhas:
            if linha["tipo"] != "ATIVO":
                continue
            tipo = linha["tipo_aplicacao"] or "Não informado"
            grupo = por_tipo.setdefault(tipo, {
                "chave": tipo, "exposicao": 0.0, "rwa": 0.0, "qtd": 0})
            grupo["exposicao"] += linha["valor"] or 0.0
            grupo["rwa"] += linha["rwa"]
            grupo["qtd"] += 1

            chave = f"{linha['resolucao']} — {linha['artigo']}"
            artigo = por_artigo.setdefault(chave, {
                "chave": chave, "resolucao": linha["resolucao"],
                "artigo": linha["artigo"], "fator_pct": linha["fator_pct"],
                "exposicao": 0.0, "rwa": 0.0, "qtd": 0})
            artigo["exposicao"] += linha["valor"] or 0.0
            artigo["rwa"] += linha["rwa"]
            artigo["qtd"] += 1

            for p in linha["pendencias"]:
                registro = pendencias.setdefault(p, {
                    "descricao": p, "ocorrencias": 0, "valor_afetado": 0.0})
                registro["ocorrencias"] += 1
                registro["valor_afetado"] += linha["valor"] or 0.0

    def ordenar(mapa):
        itens_ordenados = sorted(mapa.values(), key=lambda g: g["rwa"], reverse=True)
        for g in itens_ordenados:
            g["participacao_rwa"] = (g["rwa"] / rwa) if rwa else 0.0
            g["fpr_medio"] = (g["rwa"] / g["exposicao"]) if g["exposicao"] else 0.0
        return itens_ordenados

    rwa_com_cva = rwa + cva.rwa
    rotulo = ("Carteira de negociação (RWADRC)"
              if cenario == engine.CENARIO_NEGOCIACAO else
              "Carteira bancária (RWACPAD)")

    resumo = {
        "cenario": cenario,
        "rotulo": rotulo,
        "competencia": competencia,
        "gerado_em": date.today().isoformat(),
        "qtd_posicoes": len(itens),
        "qtd_fundos": len({i.fundo_cnpj for i in processados}),
        "qtd_nao_processadas": len(itens) - len(processados),
        "qtd_fundos_abertos": sum(i.qtd_fundos_abertos for i in processados),
        "qtd_ativos_finais": sum(i.qtd_ativos for i in processados),
        "profundidade_maxima": max([i.profundidade for i in processados] or [0]),
        "exposicao_total": exposicao,
        "rwa_total": rwa,
        "rwa_cva": cva.rwa,
        "rwa_com_cva": rwa_com_cva,
        "capital_minimo": rwa_com_cva * reg.FATOR_F,
        "capital_com_acp": rwa_com_cva * (reg.FATOR_F + acp),
        "fpr_medio": (rwa / exposicao) if exposicao else 0.0,
        "qtd_pendencias": sum(i.qtd_pendencias for i in processados),
        "valor_pendente": sum(i.valor_pendente for i in processados),
        "acp": acp,
        "fator_f": reg.FATOR_F,
        "info_publica": info_publica,
        "majoracao_art_17_7": 1.0 if info_publica else reg.MAJORACAO_INFO_NAO_PUBLICA,
        "metodo_cva": metodo_cva,
        "metodo_ccr": metodo_ccr,
        "profundidade": profundidade,
    }

    top_fundos = sorted(processados, key=lambda i: i.exposicao, reverse=True)[:5]
    top_rwa = sorted(processados, key=lambda i: i.rwa, reverse=True)[:5]

    def resumir(item: ItemPortfolio) -> dict:
        return {
            "nome": item.fundo_nome, "cnpj": item.fundo_cnpj,
            "cnpj_formatado": formatar_cnpj(item.fundo_cnpj),
            "categoria": item.categoria, "gestor": item.gestor,
            "administrador": item.administrador,
            "exposicao": item.exposicao, "rwa": item.rwa,
            "capital": item.capital, "fpr_medio": item.fpr_medio,
            "qtd_ativos": item.qtd_ativos,
            "participacao_exposicao": (item.exposicao / exposicao) if exposicao else 0.0,
            "participacao_rwa": (item.rwa / rwa) if rwa else 0.0,
        }

    return {
        "resumo": resumo,
        "itens": [i.to_dict() for i in itens],
        "rwa_por_tipo": ordenar(por_tipo),
        "rwa_por_artigo": ordenar(por_artigo),
        "top_fundos_exposicao": [resumir(i) for i in top_fundos],
        "top_fundos_rwa": [resumir(i) for i in top_rwa],
        "pendencias": sorted(pendencias.values(),
                             key=lambda p: p["valor_afetado"], reverse=True),
        "cva": cva.to_dict(),
        "nao_processadas": [
            {"linha": i.posicao.linha_origem, "nome": i.posicao.nome,
             "cnpj": i.posicao.cnpj, "motivo": i.erro}
            for i in itens if not i.encontrado],
    }
