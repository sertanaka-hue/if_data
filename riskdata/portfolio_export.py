# -*- coding: utf-8 -*-
"""Exportação do Portfólio de Cotas em CSV e Excel."""

import csv
import io
from datetime import datetime
from typing import List

from . import checkpoint as mod_checkpoint
from . import planilha as pl
from . import regulation as reg
from .taxonomy import formatar_cnpj

APLICACAO = "Risk Data"

#: Colunas da explosão hierárquica, na ordem em que aparecem nas duas saídas.
COLUNAS_HIERARQUIA = [
    ("fundo_topo", "Fundo do portfólio", 34),
    ("cnpj_topo", "CNPJ do portfólio", 20),
    ("nivel", "Nível", 7),
    ("tipo", "Tipo", 9),
    ("estrutura", "Estrutura", 52),
    ("categoria", "Categoria", 22),
    ("gestor", "Gestor", 28),
    ("administrador", "Administrador", 28),
    ("emissor", "Emissor", 26),
    ("tipo_aplicacao", "Tipo de aplicação", 26),
    ("valor", "Valor", 17),
    ("fator_pct", "FPR / RW", 11),
    ("artigo", "Artigo", 26),
    ("resolucao", "Resolução", 26),
    ("rwa", "RWA", 17),
    ("capital", "Capital", 16),
    ("participacao", "Participação acumulada", 12),
    ("pendencias_txt", "Dados faltantes", 40),
    ("descricao_regra", "Fundamento do enquadramento", 60),
]


def _achatar(resultado: dict) -> List[dict]:
    """Sequência de linhas da explosão, já com o fundo do portfólio em cada uma."""
    linhas = []
    for item in resultado["itens"]:
        if not item["encontrado"]:
            continue
        for linha in item["linhas"]:
            registro = dict(linha)
            registro["fundo_topo"] = item["fundo_nome"]
            registro["cnpj_topo"] = formatar_cnpj(item["fundo_cnpj"])
            registro["pendencias_txt"] = "; ".join(linha.get("pendencias") or [])
            linhas.append(registro)
    return linhas


def _num(valor):
    return "" if valor is None else f"{float(valor):.2f}".replace(".", ",")


def _pct(valor, casas=2):
    if valor is None:
        return ""
    return f"{float(valor) * 100:.{casas}f}".replace(".", ",") + "%"


# ---------------------------------------------------------------------------
# CSV
# ---------------------------------------------------------------------------

def exportar_csv(resultado: dict) -> str:
    r = resultado["resumo"]
    cva = resultado.get("cva") or {}
    buffer = io.StringIO()
    w = csv.writer(buffer, delimiter=";", quoting=csv.QUOTE_MINIMAL,
                   lineterminator="\r\n")

    w.writerow([f"{APLICACAO} — Portfólio de Cotas"])
    w.writerow([r["rotulo"]])
    w.writerow([])

    w.writerow(["RESUMO DO PORTFÓLIO"])
    for rotulo, valor in [
        ("Cenário", r["rotulo"]),
        ("Competência da carteira", r["competencia"]),
        ("Gerado em", datetime.now().isoformat(timespec="seconds")),
        ("Posições informadas", r["qtd_posicoes"]),
        ("Fundos processados", r["qtd_fundos"]),
        ("Posições não processadas", r["qtd_nao_processadas"]),
        ("Fundos abertos no look-through", r["qtd_fundos_abertos"]),
        ("Ativos finais", r["qtd_ativos_finais"]),
        ("Profundidade máxima", r["profundidade_maxima"]),
        ("Exposição total", _num(r["exposicao_total"])),
        ("RWA da parcela principal", _num(r["rwa_total"])),
        ("RWA CVA", _num(r["rwa_cva"])),
        ("RWA total com CVA", _num(r["rwa_com_cva"])),
        ("FPR médio ponderado", _pct(r["fpr_medio"])),
        ("Capital requerido (F = 8%)", _num(r["capital_minimo"])),
        ("Capital com ACP", _num(r["capital_com_acp"])),
        ("Linhas com pendência de dados", r["qtd_pendencias"]),
        ("Exposição com pendência", _num(r["valor_pendente"])),
        ("Majoração art. 17, § 7º", f"{r['majoracao_art_17_7']:.2f}".replace(".", ",")),
        ("Abordagem do RWACVA", r["metodo_cva"]),
        ("Método de exposição do derivativo", r["metodo_ccr"]),
    ]:
        w.writerow([rotulo, valor])

    if resultado.get("nao_processadas"):
        w.writerow([])
        w.writerow(["POSIÇÕES NÃO PROCESSADAS"])
        w.writerow(["Linha do arquivo", "Nome informado", "CNPJ informado", "Motivo"])
        for n in resultado["nao_processadas"]:
            w.writerow([n["linha"], n["nome"], formatar_cnpj(n["cnpj"]) if n["cnpj"] else "",
                        n["motivo"]])

    w.writerow([])
    w.writerow(["RWA POR TIPO DE ATIVO"])
    w.writerow(["Tipo de aplicação", "Ativos", "Exposição", "RWA", "% do RWA", "FPR médio"])
    for g in resultado["rwa_por_tipo"]:
        w.writerow([g["chave"], g["qtd"], _num(g["exposicao"]), _num(g["rwa"]),
                    _pct(g["participacao_rwa"]), _pct(g["fpr_medio"])])

    w.writerow([])
    w.writerow(["RWA POR DISPOSITIVO NORMATIVO"])
    w.writerow(["Resolução", "Artigo", "Fator", "Ativos", "Exposição", "RWA", "% do RWA"])
    for g in resultado["rwa_por_artigo"]:
        w.writerow([g["resolucao"], g["artigo"], g["fator_pct"], g["qtd"],
                    _num(g["exposicao"]), _num(g["rwa"]), _pct(g["participacao_rwa"])])

    w.writerow([])
    w.writerow(["TOP 5 FUNDOS POR EXPOSIÇÃO"])
    w.writerow(["Fundo", "CNPJ", "Categoria", "Exposição", "% da exposição", "RWA"])
    for f in resultado["top_fundos_exposicao"]:
        w.writerow([f["nome"], f["cnpj_formatado"], f["categoria"],
                    _num(f["exposicao"]), _pct(f["participacao_exposicao"]),
                    _num(f["rwa"])])

    w.writerow([])
    w.writerow(["TOP 5 FUNDOS POR RWA"])
    w.writerow(["Fundo", "CNPJ", "Categoria", "RWA", "% do RWA", "FPR médio", "Exposição"])
    for f in resultado["top_fundos_rwa"]:
        w.writerow([f["nome"], f["cnpj_formatado"], f["categoria"], _num(f["rwa"]),
                    _pct(f["participacao_rwa"]), _pct(f["fpr_medio"]),
                    _num(f["exposicao"])])

    if resultado.get("pendencias"):
        w.writerow([])
        w.writerow(["DADOS FALTANTES"])
        w.writerow(["Dado faltante", "Ocorrências", "Exposição afetada"])
        for p in resultado["pendencias"]:
            w.writerow([p["descricao"], p["ocorrencias"], _num(p["valor_afetado"])])

    if cva:
        w.writerow([])
        w.writerow(["PARCELA RWA CVA"])
        w.writerow(["Base legal", cva.get("base_legal", "")])
        w.writerow(["Exposição total (EXP)", _num(cva.get("exposicao_total"))])
        w.writerow(["RWA CVA", _num(cva.get("rwa"))])
        w.writerow(["Derivativos considerados",
                    f"{cva.get('qtd_considerados', 0)} de {cva.get('qtd_derivativos', 0)}"])
        if cva.get("contrapartes"):
            w.writerow(["Contraparte", "Operações", "Exposição", "Prazo médio",
                        "Fator de desconto", "Termo agregado"])
            for c in cva["contrapartes"]:
                w.writerow([c["contraparte"], c["qtd_operacoes"], _num(c["exposicao"]),
                            _num(c.get("prazo_medio")), _num(c.get("fator_desconto")),
                            _num(c.get("termo"))])

    w.writerow([])
    w.writerow(["EXPLOSÃO HIERÁRQUICA DOS ATIVOS"])
    w.writerow([titulo for _, titulo, _ in COLUNAS_HIERARQUIA])
    for linha in _achatar(resultado):
        w.writerow([_celula_csv(linha, campo) for campo, _, _ in COLUNAS_HIERARQUIA])

    w.writerow([])
    w.writerow(["TOTAL", "", "", "", "", "", "", "", "", "",
                _num(r["exposicao_total"]), "", "", "",
                _num(r["rwa_total"]), _num(r["rwa_total"] * reg.FATOR_F)])
    return buffer.getvalue()


def _celula_csv(linha: dict, campo: str):
    valor = linha.get(campo)
    if campo in ("valor", "rwa", "capital"):
        return _num(valor)
    if campo == "participacao":
        return _pct(valor, 4)
    return "" if valor is None else str(valor)


# ---------------------------------------------------------------------------
# Excel
# ---------------------------------------------------------------------------

def exportar_xlsx(resultado: dict, contexto_checkpoint=None) -> bytes:
    r = resultado["resumo"]
    cva = resultado.get("cva") or {}
    abas = []

    # --- Resumo -----------------------------------------------------------
    resumo = pl.Aba("Resumo", larguras=[42, 24], congelar_cabecalho=False)
    resumo.escrever([pl.destaque(f"{APLICACAO} — Portfólio de Cotas")])
    resumo.escrever([pl.destaque(r["rotulo"])])
    resumo.escrever([])
    resumo.escrever([pl.cabecalho("Indicador"), pl.cabecalho("Valor")])
    for rotulo, valor, estilo in [
        ("Competência da carteira", r["competencia"], None),
        ("Gerado em", datetime.now().strftime("%d/%m/%Y %H:%M"), None),
        ("Posições informadas", r["qtd_posicoes"], None),
        ("Fundos processados", r["qtd_fundos"], None),
        ("Posições não processadas", r["qtd_nao_processadas"], None),
        ("Fundos abertos no look-through", r["qtd_fundos_abertos"], None),
        ("Ativos finais", r["qtd_ativos_finais"], None),
        ("Profundidade máxima", r["profundidade_maxima"], None),
        ("Exposição total", r["exposicao_total"], "moeda"),
        ("RWA da parcela principal", r["rwa_total"], "moeda"),
        ("RWA CVA", r["rwa_cva"], "moeda"),
        ("RWA total com CVA", r["rwa_com_cva"], "moeda"),
        ("FPR médio ponderado", r["fpr_medio"], "pct"),
        ("Capital requerido (F = 8%)", r["capital_minimo"], "moeda"),
        ("Capital com ACP", r["capital_com_acp"], "moeda"),
        ("Linhas com pendência de dados", r["qtd_pendencias"], None),
        ("Exposição com pendência", r["valor_pendente"], "moeda"),
        ("Majoração art. 17, § 7º", r["majoracao_art_17_7"], None),
        ("Abordagem do RWACVA", r["metodo_cva"], None),
        ("Método de exposição do derivativo", r["metodo_ccr"], None),
    ]:
        celula = (pl.moeda(valor) if estilo == "moeda"
                  else pl.percentual(valor) if estilo == "pct" else valor)
        resumo.escrever([rotulo, celula])
    abas.append(resumo)

    # --- RWA por tipo -----------------------------------------------------
    tipos = pl.Aba("RWA por tipo", larguras=[34, 10, 18, 18, 12, 12], autofiltro=True)
    tipos.escrever([pl.cabecalho(t) for t in
                    ["Tipo de aplicação", "Ativos", "Exposição", "RWA", "% do RWA",
                     "FPR médio"]])
    for g in resultado["rwa_por_tipo"]:
        tipos.escrever([g["chave"], g["qtd"], pl.moeda(g["exposicao"]),
                        pl.moeda(g["rwa"]), pl.percentual(g["participacao_rwa"]),
                        pl.percentual(g["fpr_medio"])])
    tipos.escrever([pl.total("TOTAL"), pl.total(sum(g["qtd"] for g in resultado["rwa_por_tipo"])),
                    pl.moeda(r["exposicao_total"], total=True),
                    pl.moeda(r["rwa_total"], total=True), "", ""])
    abas.append(tipos)

    # --- RWA por artigo ---------------------------------------------------
    artigos = pl.Aba("RWA por artigo", larguras=[26, 26, 11, 10, 18, 18, 12],
                     autofiltro=True)
    artigos.escrever([pl.cabecalho(t) for t in
                      ["Resolução", "Artigo", "Fator", "Ativos", "Exposição", "RWA",
                       "% do RWA"]])
    for g in resultado["rwa_por_artigo"]:
        artigos.escrever([g["resolucao"], g["artigo"], g["fator_pct"], g["qtd"],
                          pl.moeda(g["exposicao"]), pl.moeda(g["rwa"]),
                          pl.percentual(g["participacao_rwa"])])
    abas.append(artigos)

    # --- Fundos do portfólio ----------------------------------------------
    fundos = pl.Aba("Fundos", larguras=[38, 20, 22, 28, 28, 18, 18, 12, 12, 10],
                    autofiltro=True)
    fundos.escrever([pl.cabecalho(t) for t in
                     ["Fundo", "CNPJ", "Categoria", "Gestor", "Administrador",
                      "Exposição", "RWA", "FPR médio", "% do RWA", "Ativos"]])
    for item in resultado["itens"]:
        if not item["encontrado"]:
            continue
        participacao = (item["rwa"] / r["rwa_total"]) if r["rwa_total"] else 0.0
        fundos.escrever([
            item["fundo_nome"], formatar_cnpj(item["fundo_cnpj"]), item["categoria"],
            item["gestor"], item["administrador"], pl.moeda(item["exposicao"]),
            pl.moeda(item["rwa"]), pl.percentual(item["fpr_medio"]),
            pl.percentual(participacao), item["qtd_ativos"]])
    fundos.escrever([pl.total("TOTAL"), "", "", "", "",
                     pl.moeda(r["exposicao_total"], total=True),
                     pl.moeda(r["rwa_total"], total=True), "", "", ""])
    abas.append(fundos)

    # --- Top 5 ------------------------------------------------------------
    tops = pl.Aba("Top 5", larguras=[38, 20, 22, 18, 14, 18, 12],
                  congelar_cabecalho=False)
    tops.escrever([pl.destaque("Top 5 fundos por exposição")])
    tops.escrever([pl.cabecalho(t) for t in
                   ["Fundo", "CNPJ", "Categoria", "Exposição", "% da exposição",
                    "RWA", "FPR médio"]])
    for f in resultado["top_fundos_exposicao"]:
        tops.escrever([f["nome"], f["cnpj_formatado"], f["categoria"],
                       pl.moeda(f["exposicao"]),
                       pl.percentual(f["participacao_exposicao"]),
                       pl.moeda(f["rwa"]), pl.percentual(f["fpr_medio"])])
    tops.escrever([])
    tops.escrever([pl.destaque("Top 5 fundos por RWA")])
    tops.escrever([pl.cabecalho(t) for t in
                   ["Fundo", "CNPJ", "Categoria", "RWA", "% do RWA", "Exposição",
                    "FPR médio"]])
    for f in resultado["top_fundos_rwa"]:
        tops.escrever([f["nome"], f["cnpj_formatado"], f["categoria"],
                       pl.moeda(f["rwa"]), pl.percentual(f["participacao_rwa"]),
                       pl.moeda(f["exposicao"]), pl.percentual(f["fpr_medio"])])
    abas.append(tops)

    # --- Explosão hierárquica ---------------------------------------------
    explosao = pl.Aba("Explosão de ativos",
                      larguras=[l for _, _, l in COLUNAS_HIERARQUIA],
                      autofiltro=True)
    explosao.escrever([pl.cabecalho(t) for _, t, _ in COLUNAS_HIERARQUIA])
    for linha in _achatar(resultado):
        celulas = []
        for campo, _, _ in COLUNAS_HIERARQUIA:
            valor = linha.get(campo)
            if campo in ("valor", "rwa", "capital"):
                celulas.append(pl.moeda(valor) if valor is not None else "")
            elif campo == "participacao":
                celulas.append(pl.percentual(valor) if valor is not None else "")
            elif campo == "tipo" and linha.get("tipo") == "FUNDO":
                celulas.append(pl.total(valor))
            else:
                celulas.append("" if valor is None else str(valor))
        explosao.escrever(celulas)
    abas.append(explosao)

    # --- Pendências -------------------------------------------------------
    if resultado.get("pendencias"):
        pend = pl.Aba("Dados faltantes", larguras=[58, 14, 20], autofiltro=True)
        pend.escrever([pl.cabecalho(t) for t in
                       ["Dado faltante", "Ocorrências", "Exposição afetada"]])
        for p in resultado["pendencias"]:
            pend.escrever([p["descricao"], p["ocorrencias"],
                           pl.moeda(p["valor_afetado"])])
        abas.append(pend)

    # --- Posições não processadas ------------------------------------------
    if resultado.get("nao_processadas"):
        nao = pl.Aba("Não processadas", larguras=[12, 38, 20, 70])
        nao.escrever([pl.cabecalho(t) for t in
                      ["Linha do arquivo", "Nome informado", "CNPJ informado", "Motivo"]])
        for n in resultado["nao_processadas"]:
            nao.escrever([n["linha"], n["nome"],
                          formatar_cnpj(n["cnpj"]) if n["cnpj"] else "", n["motivo"]])
        abas.append(nao)

    # --- RWACVA ------------------------------------------------------------
    if cva and cva.get("qtd_derivativos"):
        aba_cva = pl.Aba("RWA CVA", larguras=[36, 12, 18, 14, 14, 16, 18],
                         congelar_cabecalho=False)
        aba_cva.escrever([pl.destaque("Parcela RWA CVA — Resolução BCB nº 291/2023")])
        aba_cva.escrever(["Base legal", cva.get("base_legal", "")])
        aba_cva.escrever(["Abordagem", cva.get("metodo", "")])
        aba_cva.escrever(["Método de exposição", cva.get("metodo_ccr", "")])
        aba_cva.escrever(["Exposição total (EXP)", pl.moeda(cva.get("exposicao_total"))])
        aba_cva.escrever(["RWA CVA", pl.moeda(cva.get("rwa"))])
        aba_cva.escrever(["Derivativos considerados",
                          f"{cva.get('qtd_considerados', 0)} de "
                          f"{cva.get('qtd_derivativos', 0)}"])
        aba_cva.escrever([])
        if cva.get("contrapartes"):
            aba_cva.escrever([pl.cabecalho(t) for t in
                              ["Contraparte", "Operações", "Exposição", "Prazo médio",
                               "Fator de desconto", "Hedge", "Termo agregado"]])
            for c in cva["contrapartes"]:
                aba_cva.escrever([c["contraparte"], c["qtd_operacoes"],
                                  pl.moeda(c["exposicao"]), c.get("prazo_medio"),
                                  c.get("fator_desconto"),
                                  pl.moeda(c.get("hedge_reconhecido")),
                                  pl.moeda(c.get("termo"))])
        if cva.get("excluidos"):
            aba_cva.escrever([])
            aba_cva.escrever([pl.destaque("Excluídos da parcela (art. 2º, § 1º)")])
            aba_cva.escrever([pl.cabecalho(t) for t in
                              ["Derivativo", "Fundo", "Valor", "Base legal", "Motivo"]])
            for e in cva["excluidos"]:
                aba_cva.escrever([e.get("descricao", ""), e.get("fundo", ""),
                                  pl.moeda(e.get("valor_mercado")),
                                  f"{e.get('resolucao', '')}, {e.get('artigo', '')}",
                                  e.get("motivo", "")])
        abas.append(aba_cva)

    # --- Checkpoint --------------------------------------------------------
    inventario = mod_checkpoint.como_dicionario(contexto_checkpoint)
    check = pl.Aba("Checkpoint", larguras=[44, 52, 26, 22, 26, 12, 70],
                   autofiltro=True)
    check.escrever([pl.cabecalho(t) for t in
                    ["Seção", "Parâmetro", "Valor", "Resolução", "Artigo",
                     "Configurável", "Observação"]])
    for secao in inventario["secoes"]:
        for p in secao["parametros"]:
            check.escrever([secao["secao"], p["nome"], p["valor_exibicao"],
                            p["resolucao"] or "—", p["artigo"] or "—",
                            "Sim" if p["configuravel"] else "Não",
                            p["observacao"]])
    abas.append(check)

    return pl.escrever_xlsx(abas)
