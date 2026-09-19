# -*- coding: utf-8 -*-
"""Portfólio de Cotas: leitura de planilha, consolidação e checkpoint.

Execução:  python3 -m unittest discover -s tests -v
"""

import os
import shutil
import sys
import tempfile
import unittest
import zipfile
from xml.etree import ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from riskdata import checkpoint as mod_checkpoint
from riskdata import engine, planilha, portfolio, portfolio_export
from riskdata import regulation as reg
from riskdata.cvm import RepositorioCVM
from riskdata.demo import COMPETENCIA_DEMO, semear
from riskdata.enriquecimento import TabelaEnriquecimento
from riskdata.lookthrough import MotorLookthrough

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class TestePlanilha(unittest.TestCase):
    """Leitura e escrita de XLSX com a biblioteca padrão."""

    def test_ida_e_volta_do_xlsx(self):
        aba = planilha.Aba("Dados", larguras=[30, 14])
        aba.escrever([planilha.cabecalho("Fundo"), planilha.cabecalho("Valor")])
        aba.escrever(["FUNDO A & CIA <LTDA>", planilha.moeda(1234567.89)])
        dados = planilha.escrever_xlsx([aba])
        linhas = planilha.ler_xlsx(dados)
        self.assertEqual(linhas[0], ["Fundo", "Valor"])
        self.assertEqual(linhas[1][0], "FUNDO A & CIA <LTDA>")
        self.assertAlmostEqual(float(linhas[1][1]), 1234567.89, places=2)

    def test_xlsx_e_um_zip_com_as_partes_obrigatorias(self):
        dados = planilha.escrever_xlsx([planilha.Aba("X")])
        with zipfile.ZipFile(__import__("io").BytesIO(dados)) as zf:
            nomes = set(zf.namelist())
        for parte in ("[Content_Types].xml", "_rels/.rels", "xl/workbook.xml",
                      "xl/_rels/workbook.xml.rels", "xl/styles.xml",
                      "xl/worksheets/sheet1.xml"):
            self.assertIn(parte, nomes)

    def test_varias_abas_preservam_os_nomes(self):
        abas = []
        for nome in ("Resumo", "Explosão de ativos", "Checkpoint"):
            aba = planilha.Aba(nome)
            aba.escrever([nome])
            abas.append(aba)
        dados = planilha.escrever_xlsx(abas)
        raiz = ET.fromstring(zipfile.ZipFile(
            __import__("io").BytesIO(dados)).read("xl/workbook.xml"))
        ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
        nomes = [s.get("name") for s in raiz.iter(f"{ns}sheet")]
        self.assertEqual(nomes, ["Resumo", "Explosão de ativos", "Checkpoint"])

    def test_nome_de_aba_e_saneado(self):
        self.assertEqual(planilha.Aba("a/b:c[d]").nome, "a-b-c-d-")
        self.assertLessEqual(len(planilha.Aba("x" * 60).nome), 31)

    def test_csv_detecta_separador_e_codificacao(self):
        linhas = planilha.ler_csv("Nome;Valor\r\nFundo Ação;10,50\r\n".encode("latin-1"))
        self.assertEqual(linhas[1], ["Fundo Ação", "10,50"])
        linhas = planilha.ler_csv(b"Nome,Valor\nFundo,10.50\n")
        self.assertEqual(linhas[1], ["Fundo", "10.50"])

    def test_xls_antigo_recebe_mensagem_util(self):
        with self.assertRaises(planilha.ErroPlanilha) as ctx:
            planilha.ler_tabela("carteira.xls", b"qualquer coisa")
        self.assertIn("xlsx", str(ctx.exception).lower())

    def test_arquivo_corrompido_nao_passa_por_xlsx(self):
        with self.assertRaises(planilha.ErroPlanilha):
            planilha.ler_xlsx(b"isto nao e um zip")


class TesteInterpretacao(unittest.TestCase):
    """Reconhecimento do cabeçalho e dos valores da planilha importada."""

    def test_numeros_em_formato_brasileiro_e_americano(self):
        self.assertAlmostEqual(portfolio._numero("1.234.567,89"), 1234567.89, places=2)
        self.assertAlmostEqual(portfolio._numero("1,234,567.89"), 1234567.89, places=2)
        self.assertAlmostEqual(portfolio._numero("R$ 1.000,50"), 1000.50, places=2)
        self.assertAlmostEqual(portfolio._numero("(500,00)"), -500.0, places=2)
        self.assertIsNone(portfolio._numero(""))
        self.assertIsNone(portfolio._numero("n/d"))

    def test_cabecalho_fora_da_primeira_linha(self):
        linhas = [["Carteira de cotas — agosto"], [],
                  ["Nome do Fundo", "CNPJ", "Valor da Posicao"],
                  ["Fundo A", "11.111.111/0001-91", "100.000,00"]]
        posicoes, diagnostico = portfolio.interpretar(linhas)
        self.assertEqual(diagnostico["linha_cabecalho"], 3)
        self.assertEqual(posicoes[0].cnpj, "11111111000191")
        self.assertAlmostEqual(posicoes[0].valor, 100000.0, places=2)
        self.assertEqual(posicoes[0].linha_origem, 4)

    def test_sinonimos_de_coluna(self):
        linhas = [["fundo", "cpf/cnpj", "saldo"],
                  ["Fundo B", "22222222000172", "50000"]]
        posicoes, diagnostico = portfolio.interpretar(linhas)
        self.assertEqual(set(diagnostico["colunas_reconhecidas"]),
                         {"nome", "cnpj", "valor"})
        self.assertEqual(posicoes[0].cnpj, "22222222000172")

    def test_linha_sem_valor_analisa_carteira_integral(self):
        linhas = [["Nome", "CNPJ", "Valor"], ["Fundo C", "33333333000153", ""]]
        posicoes, _ = portfolio.interpretar(linhas)
        self.assertIsNone(posicoes[0].valor)
        self.assertTrue(any("integralmente" in a for a in posicoes[0].avisos))

    def test_valor_nao_positivo_e_descartado(self):
        linhas = [["Nome", "CNPJ", "Valor"],
                  ["Fundo D", "11111111000191", "-100"],
                  ["Fundo E", "22222222000172", "100"]]
        posicoes, diagnostico = portfolio.interpretar(linhas)
        self.assertEqual(len(posicoes), 1)
        self.assertEqual(diagnostico["linhas_descartadas"], 1)

    def test_cnpj_fora_do_padrao_gera_aviso(self):
        linhas = [["Nome", "CNPJ", "Valor"], ["Fundo F", "123456", "100"]]
        posicoes, _ = portfolio.interpretar(linhas)
        self.assertTrue(any("14" in a for a in posicoes[0].avisos))

    def test_sem_cabecalho_reconhecivel_a_mensagem_orienta(self):
        with self.assertRaises(portfolio.ErroImportacao) as ctx:
            portfolio.interpretar([["a", "b"], ["1", "2"]])
        self.assertIn("cabeçalho", str(ctx.exception).lower())

    def test_arquivo_vazio(self):
        with self.assertRaises(portfolio.ErroImportacao):
            portfolio.interpretar([])


class BasePortfolio(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir_temp = tempfile.mkdtemp(prefix="riskdata-portfolio-")
        cls.repo = RepositorioCVM(dir_cache=cls.dir_temp)
        semear(cls.repo)
        tabela = TabelaEnriquecimento.carregar(
            os.path.join(RAIZ, "samples", "enriquecimento_exemplo.csv"))
        cls.motor = MotorLookthrough(cls.repo, enriquecimento=tabela)
        with open(os.path.join(RAIZ, "samples", "portfolio_exemplo.csv"), "rb") as fh:
            linhas = planilha.ler_tabela("portfolio_exemplo.csv", fh.read())
        cls.posicoes, _ = portfolio.interpretar(linhas)

    @classmethod
    def tearDownClass(cls):
        cls.repo.fechar()
        shutil.rmtree(cls.dir_temp, ignore_errors=True)

    def processar(self, cenario=engine.CENARIO_BANCARIA, **kwargs):
        return portfolio.processar(self.motor, self.posicoes, COMPETENCIA_DEMO,
                                   cenario=cenario, repositorio=self.repo, **kwargs)


class TesteConsolidacao(BasePortfolio):
    """Totais e agregações do portfólio."""

    def test_posicao_inexistente_e_reportada_sem_derrubar_o_calculo(self):
        r = self.processar()
        self.assertEqual(r["resumo"]["qtd_posicoes"], 4)
        self.assertEqual(r["resumo"]["qtd_fundos"], 3)
        self.assertEqual(r["resumo"]["qtd_nao_processadas"], 1)
        self.assertEqual(len(r["nao_processadas"]), 1)
        self.assertIn("99.999.999", r["nao_processadas"][0]["motivo"])

    def test_exposicao_e_a_soma_das_posicoes_processadas(self):
        r = self.processar()
        # 100 mi + 60 mi + 25 mi; a quarta posição não foi processada
        self.assertAlmostEqual(r["resumo"]["exposicao_total"], 185_000_000.0, places=2)

    def test_rwa_total_e_a_soma_dos_itens(self):
        r = self.processar()
        soma = sum(i["rwa"] for i in r["itens"] if i["encontrado"])
        self.assertAlmostEqual(soma, r["resumo"]["rwa_total"], places=2)

    def test_rwa_com_cva_soma_as_duas_parcelas(self):
        r = self.processar()
        s = r["resumo"]
        self.assertAlmostEqual(s["rwa_com_cva"], s["rwa_total"] + s["rwa_cva"],
                               places=2)
        self.assertAlmostEqual(s["capital_minimo"], s["rwa_com_cva"] * reg.FATOR_F,
                               places=2)

    def test_cva_agrega_por_contraparte_em_todo_o_portfolio(self):
        """O swap aparece por dois caminhos; a exposição da contraparte soma."""
        r = self.processar()
        cva = r["cva"]
        self.assertEqual(len(cva["contrapartes"]), 1)
        # 1,4 × (1,2 mi + 0,15 × 25 mi) = 6,93 mi por caminho, dois caminhos
        self.assertAlmostEqual(cva["exposicao_total"], 13_860_000.0, places=2)
        self.assertAlmostEqual(cva["rwa"], 17_325_000.0, places=2)

    def test_cva_e_o_mesmo_nos_dois_cenarios(self):
        """Art. 3º da Res. BCB 291/2023: alcança os dois livros."""
        banc = self.processar(engine.CENARIO_BANCARIA)
        neg = self.processar(engine.CENARIO_NEGOCIACAO)
        self.assertAlmostEqual(banc["resumo"]["rwa_cva"], neg["resumo"]["rwa_cva"],
                               places=2)

    def test_negociacao_produz_rwa_distinto_da_bancaria(self):
        banc = self.processar(engine.CENARIO_BANCARIA)
        neg = self.processar(engine.CENARIO_NEGOCIACAO)
        self.assertNotAlmostEqual(banc["resumo"]["rwa_total"],
                                  neg["resumo"]["rwa_total"], places=2)

    def test_rwa_por_tipo_soma_o_total(self):
        r = self.processar()
        soma = sum(g["rwa"] for g in r["rwa_por_tipo"])
        self.assertAlmostEqual(soma, r["resumo"]["rwa_total"], places=2)

    def test_rwa_por_artigo_soma_o_total_e_cita_a_norma(self):
        r = self.processar()
        soma = sum(g["rwa"] for g in r["rwa_por_artigo"])
        self.assertAlmostEqual(soma, r["resumo"]["rwa_total"], places=2)
        for g in r["rwa_por_artigo"]:
            self.assertTrue(g["resolucao"])
            self.assertTrue(g["artigo"])

    def test_top_cinco_vem_ordenado_e_limitado(self):
        r = self.processar()
        for chave, campo in (("top_fundos_exposicao", "exposicao"),
                             ("top_fundos_rwa", "rwa")):
            lista = r[chave]
            self.assertLessEqual(len(lista), 5)
            valores = [f[campo] for f in lista]
            self.assertEqual(valores, sorted(valores, reverse=True))


class TesteHierarquia(BasePortfolio):
    """Explosão hierárquica dos ativos."""

    def primeiro_item(self):
        r = self.processar()
        return next(i for i in r["itens"] if i["encontrado"])

    def test_a_raiz_e_o_fundo_do_portfolio(self):
        linhas = self.primeiro_item()["linhas"]
        self.assertEqual(linhas[0]["tipo"], "FUNDO")
        self.assertEqual(linhas[0]["nivel"], 0)

    def test_cota_de_fundo_vira_no_com_ativos_abaixo(self):
        linhas = self.primeiro_item()["linhas"]
        fundos = [l for l in linhas if l["tipo"] == "FUNDO"]
        self.assertGreater(len(fundos), 1, "a cota de fundo deveria ter sido aberta")
        aninhados = [l for l in linhas if l["nivel"] >= 2]
        self.assertTrue(aninhados, "faltam ativos no segundo nível")

    def test_o_valor_do_fundo_e_a_soma_dos_filhos(self):
        linhas = self.primeiro_item()["linhas"]
        raiz = linhas[0]
        diretos = sum(l["valor"] or 0.0 for l in linhas[1:]
                      if l["nivel"] == 1 and l["tipo"] == "ATIVO")
        subfundos = sum(l["valor"] or 0.0 for l in linhas[1:]
                        if l["nivel"] == 1 and l["tipo"] == "FUNDO")
        self.assertAlmostEqual(raiz["valor"], diretos + subfundos, places=2)

    def test_o_rwa_do_fundo_e_a_soma_dos_ativos_finais(self):
        item = self.primeiro_item()
        linhas = item["linhas"]
        soma_ativos = sum(l["rwa"] for l in linhas if l["tipo"] == "ATIVO")
        self.assertAlmostEqual(linhas[0]["rwa"], soma_ativos, places=2)
        self.assertAlmostEqual(linhas[0]["rwa"], item["rwa"], places=2)

    def test_indentacao_cresce_com_o_nivel(self):
        linhas = self.primeiro_item()["linhas"]
        for linha in linhas:
            if linha["nivel"] >= 2:
                self.assertTrue(linha["estrutura"].startswith(" "),
                                "linha aninhada sem indentação")

    def test_todo_ativo_final_cita_resolucao_e_artigo(self):
        r = self.processar()
        for item in r["itens"]:
            if not item["encontrado"]:
                continue
            for linha in item["linhas"]:
                if linha["tipo"] == "ATIVO":
                    self.assertTrue(linha["resolucao"], linha["nome"])
                    self.assertTrue(linha["artigo"], linha["nome"])


class TesteExportacaoPortfolio(BasePortfolio):
    """Saídas em CSV e Excel."""

    def test_csv_traz_todas_as_secoes(self):
        texto = portfolio_export.exportar_csv(self.processar())
        for secao in ("RESUMO DO PORTFÓLIO", "RWA POR TIPO DE ATIVO",
                      "RWA POR DISPOSITIVO NORMATIVO", "TOP 5 FUNDOS POR EXPOSIÇÃO",
                      "TOP 5 FUNDOS POR RWA", "EXPLOSÃO HIERÁRQUICA DOS ATIVOS",
                      "POSIÇÕES NÃO PROCESSADAS"):
            self.assertIn(secao, texto)

    def test_excel_tem_as_abas_esperadas(self):
        dados = portfolio_export.exportar_xlsx(self.processar())
        raiz = ET.fromstring(zipfile.ZipFile(
            __import__("io").BytesIO(dados)).read("xl/workbook.xml"))
        ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
        nomes = [s.get("name") for s in raiz.iter(f"{ns}sheet")]
        for esperada in ("Resumo", "RWA por tipo", "RWA por artigo", "Fundos",
                         "Top 5", "Explosão de ativos", "Checkpoint"):
            self.assertIn(esperada, nomes)

    def test_excel_e_relido_pelo_proprio_leitor(self):
        dados = portfolio_export.exportar_xlsx(self.processar())
        linhas = planilha.ler_xlsx(dados, aba="Explosão de ativos")
        self.assertGreater(len(linhas), 5)
        self.assertEqual(linhas[0][0], "Fundo do portfólio")

    def test_aba_de_checkpoint_lista_os_parametros(self):
        dados = portfolio_export.exportar_xlsx(self.processar())
        linhas = planilha.ler_xlsx(dados, aba="Checkpoint")
        self.assertEqual(linhas[0][:3], ["Seção", "Parâmetro", "Valor"])
        self.assertGreater(len(linhas) - 1, 100)


class TesteCheckpoint(unittest.TestCase):
    """Inventário de parâmetros."""

    def setUp(self):
        self.inventario = mod_checkpoint.como_dicionario({
            "cenario": "bancaria", "rotulo": "Carteira bancária",
            "competencia": "202608", "profundidade": 6, "acp": 0.025,
            "metodo_cva": "alternativa", "metodo_ccr": "sa-ccr",
            "majoracao_art_17_7": 1.0})

    def test_secoes_vem_na_ordem_do_calculo(self):
        titulos = [s["secao"] for s in self.inventario["secoes"]]
        self.assertEqual(titulos, sorted(titulos))

    def test_todo_parametro_tem_nome_e_valor(self):
        for secao in self.inventario["secoes"]:
            for p in secao["parametros"]:
                self.assertTrue(p["nome"], secao["secao"])
                self.assertTrue(p["valor_exibicao"], p["nome"])

    def test_contagens_do_resumo_batem(self):
        total = sum(len(s["parametros"]) for s in self.inventario["secoes"])
        self.assertEqual(total, self.inventario["total"])
        self.assertEqual(self.inventario["com_base_legal"] +
                         self.inventario["sem_base_legal"],
                         self.inventario["total"])

    def test_fator_f_e_multiplicador_aparecem_com_a_norma(self):
        parametros = [p for s in self.inventario["secoes"] for p in s["parametros"]]
        fator = next(p for p in parametros if "Fator F" in p["nome"])
        self.assertEqual(fator["valor"], reg.FATOR_F)
        self.assertIn("313", fator["resolucao"])
        mult = next(p for p in parametros if "Multiplicador" in p["nome"])
        self.assertAlmostEqual(mult["valor"], 12.5, places=10)

    def test_todas_as_regras_de_fpr_estao_listadas(self):
        secao = next(s for s in self.inventario["secoes"] if s["secao"].startswith("3."))
        self.assertEqual(len(secao["parametros"]), len(reg.REGRAS_FPR))

    def test_todas_as_regras_de_drc_estao_listadas(self):
        secao = next(s for s in self.inventario["secoes"] if s["secao"].startswith("4."))
        self.assertGreaterEqual(len(secao["parametros"]), len(reg.REGRAS_DRC))

    def test_parametros_sem_norma_sao_declarados_como_tal(self):
        parametros = [p for s in self.inventario["secoes"] for p in s["parametros"]]
        sem_norma = [p for p in parametros if not p["resolucao"]]
        self.assertTrue(sem_norma)
        for p in sem_norma:
            self.assertEqual(p["base_legal"], "—")
            self.assertTrue(p["observacao"],
                            f"parâmetro sem norma e sem explicação: {p['nome']}")

    def test_escolhas_da_execucao_sao_marcadas_como_configuraveis(self):
        secao = next(s for s in self.inventario["secoes"] if s["secao"].startswith("6."))
        for p in secao["parametros"]:
            self.assertTrue(p["configuravel"], p["nome"])

    def test_inventario_funciona_sem_contexto_de_execucao(self):
        sem_contexto = mod_checkpoint.como_dicionario(None)
        titulos = [s["secao"] for s in sem_contexto["secoes"]]
        self.assertFalse(any(t.startswith("6.") for t in titulos))
        self.assertGreater(sem_contexto["total"], 100)


if __name__ == "__main__":
    unittest.main(verbosity=2)


class TestePerimetroRegulatorio(unittest.TestCase):
    """Mapa de parcelas do RWA e exatidão das citações.

    Conferido contra o catálogo de normativos prudenciais mantido pela área
    (146 normas BCB/CMN e BIS), que apontou três citações erradas no motor.
    """

    def test_parcelas_calculadas_sao_exatamente_tres(self):
        calculadas = [p[0] for p in reg.MAPA_PARCELAS if p[4] == "calculado"]
        self.assertEqual(sorted(calculadas), ["RWACPAD", "RWACVA", "RWADRC"])

    def test_toda_parcela_declara_norma_situacao_e_observacao(self):
        for sigla, nome, resolucao, artigo, situacao, observacao in reg.MAPA_PARCELAS:
            self.assertTrue(sigla, "parcela sem sigla")
            self.assertTrue(nome, sigla)
            self.assertTrue(resolucao, sigla)
            self.assertTrue(artigo, sigla)
            self.assertIn(situacao, ("calculado", "não calculado"), sigla)
            self.assertTrue(observacao, sigla)

    def test_parcelas_de_risco_de_mercado_estao_declaradas_como_nao_calculadas(self):
        """RWAMPAD e componentes ficam fora: sem isso o total parece o RWA todo."""
        mercado = {"RWAJUR1", "RWAJUR2", "RWAJUR3", "RWAJUR4", "RWAACS",
                   "RWACOM", "RWACAM", "RWAMINT", "RWASENS"}
        nao_calculadas = {p[0] for p in reg.MAPA_PARCELAS if p[4] != "calculado"}
        self.assertTrue(mercado.issubset(nao_calculadas))

    def test_res_202_e_servicos_de_pagamento_e_nao_risco_operacional(self):
        """O risco operacional é a Res. BCB 356/2023, não a 202/2022."""
        por_sigla = {p[0]: p for p in reg.MAPA_PARCELAS}
        self.assertEqual(por_sigla["RWASP"][2], reg.RES_202)
        self.assertIn("pagamento", por_sigla["RWASP"][1].lower())
        self.assertEqual(por_sigla["RWAOPAD"][2], reg.RES_356)
        self.assertIn("operacional", por_sigla["RWAOPAD"][1].lower())

    def test_datas_das_resolucoes_no_cabecalho_do_modulo(self):
        """Datas conferidas contra o catálogo e contra os PDFs oficiais."""
        import inspect
        doc = inspect.getdoc(reg) or ""
        self.assertIn("nº 313, de 26/4/2023", doc)
        self.assertIn("nº 291, de 8/2/2023", doc)
        self.assertIn("nº 229, de 12/5/2022", doc)
        self.assertNotIn("11/4/2023", doc)
        self.assertNotIn("16/2/2023", doc)

    def test_normas_de_apoio_nao_sao_parcelas(self):
        siglas = {p[0] for p in reg.MAPA_PARCELAS}
        for resolucao, artigo, observacao in reg.NORMAS_DE_APOIO:
            self.assertNotIn(resolucao, siglas)
            self.assertTrue(artigo and observacao, resolucao)

    def test_checkpoint_abre_com_a_secao_de_perimetro(self):
        inventario = mod_checkpoint.como_dicionario(None)
        primeira = inventario["secoes"][0]
        self.assertTrue(primeira["secao"].startswith("0."))
        self.assertEqual(len(primeira["parametros"]),
                         len(reg.MAPA_PARCELAS) + len(reg.NORMAS_DE_APOIO))

    def test_checkpoint_separa_calculadas_de_nao_calculadas(self):
        inventario = mod_checkpoint.como_dicionario(None)
        self.assertEqual(sorted(inventario["parcelas_calculadas"]),
                         ["RWACPAD", "RWACVA", "RWADRC"])
        self.assertGreaterEqual(len(inventario["parcelas_nao_calculadas"]), 10)

    def test_parcela_nao_calculada_diz_isso_no_valor(self):
        inventario = mod_checkpoint.como_dicionario(None)
        primeira = inventario["secoes"][0]
        nao = [p for p in primeira["parametros"]
               if p["valor_exibicao"].startswith("NÃO calculado")]
        self.assertGreaterEqual(len(nao), 10)


class TesteNormativosNoRelatorio(BasePortfolio):
    """A lista de normativos do relatório reflete o perímetro."""

    def test_relatorio_lista_todas_as_parcelas_com_a_marca_de_cobertura(self):
        from riskdata.report import montar_relatorio as montar
        resultado = self.motor.resolver("11111111000191", COMPETENCIA_DEMO,
                                        valor_posicao=100_000_000.0)
        relatorio = montar(resultado, COMPETENCIA_DEMO, "2026-08-31",
                           valor_posicao=100_000_000.0)
        normativos = relatorio["normativos"]
        self.assertEqual(len(normativos), len(reg.MAPA_PARCELAS))
        calculadas = [n for n in normativos if n["calculado"]]
        self.assertEqual(len(calculadas), 3)
        for n in normativos:
            self.assertTrue(n["resolucao"] and n["artigo"] and n["objeto"])
