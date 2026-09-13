# -*- coding: utf-8 -*-
"""Leitura e escrita de planilhas XLSX usando apenas a biblioteca padrão.

Um arquivo .xlsx é um zip de partes XML. Ler e escrever esse formato
diretamente evita impor openpyxl ou pandas ao ambiente, mantendo a instalação
do Risk Data em zero dependências externas — requisito para rodar em estação
corporativa sem liberação de pacotes.

Escopo deliberadamente restrito ao que o Portfólio de Cotas precisa: células de
texto, número e data, uma ou mais abas, cabeçalho fixo e formatos de moeda e
percentual.
"""

import csv
import datetime
import io
import re
import zipfile
from typing import Dict, Iterable, List, Optional, Sequence
from xml.etree import ElementTree as ET

NS_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
NS_REL_PKG = "http://schemas.openxmlformats.org/package/2006/relationships"
NS_REL_DOC = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"

#: Estilos disponíveis para as células escritas (índices de cellXfs).
ESTILO_TEXTO = 0
ESTILO_CABECALHO = 1
ESTILO_MOEDA = 2
ESTILO_PERCENTUAL = 3
ESTILO_TOTAL = 4
ESTILO_TOTAL_MOEDA = 5
ESTILO_DESTAQUE = 6

#: Epoch do sistema de datas 1900 do Excel, com o bug histórico do ano bissexto.
_EPOCH_EXCEL = datetime.datetime(1899, 12, 30)

_CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


class ErroPlanilha(ValueError):
    """Arquivo de planilha ausente, corrompido ou em formato não suportado."""


# ---------------------------------------------------------------------------
# Leitura
# ---------------------------------------------------------------------------

def _coluna_para_indice(referencia: str) -> int:
    """Converte a referência de célula (ex.: 'BC12') no índice da coluna."""
    indice = 0
    for caractere in referencia:
        if not caractere.isalpha():
            break
        indice = indice * 26 + (ord(caractere.upper()) - 64)
    return indice - 1


def _texto_de(elemento) -> str:
    """Concatena os nós <t>, inclusive de texto rico (<r><t>)."""
    if elemento is None:
        return ""
    return "".join(no.text or "" for no in elemento.iter(f"{{{NS_MAIN}}}t"))


def _ler_strings_compartilhadas(zf: zipfile.ZipFile) -> List[str]:
    try:
        dados = zf.read("xl/sharedStrings.xml")
    except KeyError:
        return []
    raiz = ET.fromstring(dados)
    return [_texto_de(si) for si in raiz.findall(f"{{{NS_MAIN}}}si")]


def _mapear_abas(zf: zipfile.ZipFile) -> List[tuple]:
    """Devolve [(nome_da_aba, caminho_do_xml)] na ordem do workbook."""
    raiz = ET.fromstring(zf.read("xl/workbook.xml"))
    rels = {}
    try:
        raiz_rels = ET.fromstring(zf.read("xl/_rels/workbook.xml.rels"))
        for rel in raiz_rels.findall(f"{{{NS_REL_PKG}}}Relationship"):
            alvo = rel.get("Target", "")
            if alvo.startswith("/xl/"):
                alvo = alvo[1:]
            elif not alvo.startswith("xl/"):
                alvo = "xl/" + alvo.lstrip("/")
            rels[rel.get("Id")] = alvo
    except KeyError:
        pass

    abas = []
    for indice, aba in enumerate(raiz.iter(f"{{{NS_MAIN}}}sheet"), start=1):
        rid = aba.get(f"{{{NS_REL_DOC}}}id")
        caminho = rels.get(rid) or f"xl/worksheets/sheet{indice}.xml"
        abas.append((aba.get("name") or f"Planilha{indice}", caminho))
    return abas


def _valor_da_celula(celula, compartilhadas: List[str]):
    tipo = celula.get("t")
    if tipo == "inlineStr":
        return _texto_de(celula.find(f"{{{NS_MAIN}}}is"))
    no_valor = celula.find(f"{{{NS_MAIN}}}v")
    if no_valor is None or no_valor.text is None:
        return ""
    bruto = no_valor.text
    if tipo == "s":
        try:
            return compartilhadas[int(bruto)]
        except (ValueError, IndexError):
            return ""
    if tipo == "b":
        return bruto == "1"
    if tipo in ("str", "e"):
        return bruto
    return bruto  # número: mantido como texto e convertido pelo consumidor


def ler_xlsx(dados: bytes, aba: Optional[str] = None) -> List[List[str]]:
    """Devolve as linhas da aba pedida (a primeira, por padrão) como texto."""
    try:
        zf = zipfile.ZipFile(io.BytesIO(dados))
    except zipfile.BadZipFile as exc:
        raise ErroPlanilha(
            "O arquivo não é um .xlsx válido. Se for um .xls antigo, salve como "
            ".xlsx ou .csv antes de importar.") from exc

    with zf:
        compartilhadas = _ler_strings_compartilhadas(zf)
        abas = _mapear_abas(zf)
        if not abas:
            raise ErroPlanilha("A planilha não contém nenhuma aba legível.")

        caminho = abas[0][1]
        if aba:
            for nome, alvo in abas:
                if nome.strip().lower() == aba.strip().lower():
                    caminho = alvo
                    break
        try:
            xml_aba = zf.read(caminho)
        except KeyError as exc:
            raise ErroPlanilha(f"Aba não encontrada no arquivo: {caminho}") from exc

        raiz = ET.fromstring(xml_aba)
        linhas: List[List[str]] = []
        for linha in raiz.iter(f"{{{NS_MAIN}}}row"):
            celulas: Dict[int, str] = {}
            for indice, celula in enumerate(linha.findall(f"{{{NS_MAIN}}}c")):
                referencia = celula.get("r")
                coluna = _coluna_para_indice(referencia) if referencia else indice
                valor = _valor_da_celula(celula, compartilhadas)
                celulas[coluna] = "" if valor is None else str(valor)
            if not celulas:
                continue
            largura = max(celulas) + 1
            linhas.append([celulas.get(i, "") for i in range(largura)])
        return linhas


def ler_csv(dados: bytes) -> List[List[str]]:
    """Lê CSV detectando codificação e separador."""
    texto = None
    for codificacao in ("utf-8-sig", "utf-8", "latin-1"):
        try:
            texto = dados.decode(codificacao)
            break
        except UnicodeDecodeError:
            continue
    if texto is None:
        raise ErroPlanilha("Não foi possível interpretar a codificação do arquivo.")

    amostra = texto[:8192]
    delimitador = ";" if amostra.count(";") >= amostra.count(",") else ","
    return [linha for linha in csv.reader(io.StringIO(texto), delimiter=delimitador)
            if any((celula or "").strip() for celula in linha)]


def ler_tabela(nome_arquivo: str, dados: bytes) -> List[List[str]]:
    """Lê CSV ou XLSX conforme a extensão do arquivo enviado."""
    nome = (nome_arquivo or "").lower()
    if nome.endswith(".xlsx") or nome.endswith(".xlsm"):
        return ler_xlsx(dados)
    if nome.endswith(".xls"):
        raise ErroPlanilha(
            "Formato .xls (Excel 97-2003) não é suportado. Abra no Excel e salve "
            "como .xlsx ou .csv.")
    if nome.endswith(".csv") or nome.endswith(".txt"):
        return ler_csv(dados)
    # Sem extensão reconhecível: tenta xlsx pela assinatura do zip.
    if dados[:2] == b"PK":
        return ler_xlsx(dados)
    return ler_csv(dados)


# ---------------------------------------------------------------------------
# Escrita
# ---------------------------------------------------------------------------

def _xml_escape(texto: str) -> str:
    texto = _CTRL.sub("", str(texto))
    return (texto.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;"))


def _indice_para_coluna(indice: int) -> str:
    letras = ""
    indice += 1
    while indice > 0:
        indice, resto = divmod(indice - 1, 26)
        letras = chr(65 + resto) + letras
    return letras


class Celula:
    """Uma célula com valor e estilo."""

    __slots__ = ("valor", "estilo")

    def __init__(self, valor, estilo: int = ESTILO_TEXTO):
        self.valor = valor
        self.estilo = estilo


def moeda(valor, total: bool = False) -> Celula:
    return Celula(valor, ESTILO_TOTAL_MOEDA if total else ESTILO_MOEDA)


def percentual(valor) -> Celula:
    return Celula(valor, ESTILO_PERCENTUAL)


def cabecalho(valor) -> Celula:
    return Celula(valor, ESTILO_CABECALHO)


def total(valor) -> Celula:
    return Celula(valor, ESTILO_TOTAL)


def destaque(valor) -> Celula:
    return Celula(valor, ESTILO_DESTAQUE)


class Aba:
    """Uma aba da pasta de trabalho."""

    def __init__(self, nome: str, larguras: Optional[Sequence[float]] = None,
                 congelar_cabecalho: bool = True, autofiltro: bool = False):
        self.nome = self._sanear(nome)
        self.linhas: List[List] = []
        self.larguras = list(larguras or [])
        self.congelar_cabecalho = congelar_cabecalho
        self.autofiltro = autofiltro

    @staticmethod
    def _sanear(nome: str) -> str:
        limpo = re.sub(r"[\\/*?:\[\]]", "-", str(nome or "Planilha"))
        return limpo[:31] or "Planilha"

    def escrever(self, celulas: Iterable):
        self.linhas.append(list(celulas))

    def vazia(self) -> bool:
        return not self.linhas


CONTENT_TYPES = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>
{abas}
</Types>"""

RELS_RAIZ = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>
</Relationships>"""

ESTILOS = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<numFmts count="2">
<numFmt numFmtId="164" formatCode="#,##0.00"/>
<numFmt numFmtId="165" formatCode="0.00%"/>
</numFmts>
<fonts count="4">
<font><sz val="10"/><name val="Calibri"/></font>
<font><b/><sz val="10"/><color rgb="FFFFFFFF"/><name val="Calibri"/></font>
<font><b/><sz val="10"/><name val="Calibri"/></font>
<font><b/><sz val="11"/><color rgb="FF0F766E"/><name val="Calibri"/></font>
</fonts>
<fills count="3">
<fill><patternFill patternType="none"/></fill>
<fill><patternFill patternType="gray125"/></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FF14293D"/><bgColor indexed="64"/></patternFill></fill>
</fills>
<borders count="2">
<border><left/><right/><top/><bottom/><diagonal/></border>
<border><left/><right/><top style="thin"><color rgb="FF8FA8B8"/></top><bottom/><diagonal/></border>
</borders>
<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="7">
<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>
<xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1" applyAlignment="1"><alignment vertical="center" wrapText="1"/></xf>
<xf numFmtId="164" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1" applyAlignment="1"><alignment vertical="top"/></xf>
<xf numFmtId="165" fontId="0" fillId="0" borderId="0" xfId="0" applyNumberFormat="1" applyAlignment="1"><alignment vertical="top"/></xf>
<xf numFmtId="0" fontId="2" fillId="0" borderId="1" xfId="0" applyFont="1" applyBorder="1"/>
<xf numFmtId="164" fontId="2" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyFont="1" applyBorder="1"/>
<xf numFmtId="0" fontId="3" fillId="0" borderId="0" xfId="0" applyFont="1"/>
</cellXfs>
<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
</styleSheet>"""


def _xml_aba(aba: Aba) -> str:
    partes = ['<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
              '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">']

    if aba.congelar_cabecalho and aba.linhas:
        partes.append('<sheetViews><sheetView workbookViewId="0">'
                      '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" '
                      'state="frozen"/></sheetView></sheetViews>')

    if aba.larguras:
        cols = "".join(
            f'<col min="{i + 1}" max="{i + 1}" width="{largura:.1f}" customWidth="1"/>'
            for i, largura in enumerate(aba.larguras))
        partes.append(f"<cols>{cols}</cols>")

    partes.append("<sheetData>")
    largura_max = 0
    for numero, linha in enumerate(aba.linhas, start=1):
        largura_max = max(largura_max, len(linha))
        celulas = []
        for coluna, bruta in enumerate(linha):
            celula = bruta if isinstance(bruta, Celula) else Celula(bruta)
            valor = celula.valor
            if valor is None or valor == "":
                continue
            ref = f"{_indice_para_coluna(coluna)}{numero}"
            estilo = f' s="{celula.estilo}"' if celula.estilo else ""
            if isinstance(valor, bool):
                celulas.append(f'<c r="{ref}"{estilo} t="b"><v>{1 if valor else 0}</v></c>')
            elif isinstance(valor, (int, float)):
                celulas.append(f'<c r="{ref}"{estilo}><v>{valor!r}</v></c>')
            elif isinstance(valor, (datetime.date, datetime.datetime)):
                momento = (valor if isinstance(valor, datetime.datetime)
                           else datetime.datetime(valor.year, valor.month, valor.day))
                serial = (momento - _EPOCH_EXCEL).total_seconds() / 86400.0
                celulas.append(f'<c r="{ref}"{estilo}><v>{serial!r}</v></c>')
            else:
                texto = _xml_escape(valor)
                celulas.append(f'<c r="{ref}"{estilo} t="inlineStr"><is><t xml:space='
                               f'"preserve">{texto}</t></is></c>')
        partes.append(f'<row r="{numero}">{"".join(celulas)}</row>')
    partes.append("</sheetData>")

    if aba.autofiltro and len(aba.linhas) > 1 and largura_max:
        ultima = _indice_para_coluna(largura_max - 1)
        partes.append(f'<autoFilter ref="A1:{ultima}{len(aba.linhas)}"/>')

    partes.append("</worksheet>")
    return "".join(partes)


def escrever_xlsx(abas: Sequence[Aba]) -> bytes:
    """Monta a pasta de trabalho e devolve os bytes do arquivo .xlsx."""
    abas = [a for a in abas if not a.vazia()] or [Aba("Vazio")]

    overrides = "\n".join(
        f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType='
        f'"application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        for i in range(1, len(abas) + 1))

    folhas = "".join(
        f'<sheet name="{_xml_escape(aba.nome)}" sheetId="{i}" r:id="rId{i}"/>'
        for i, aba in enumerate(abas, start=1))
    workbook = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        f"<sheets>{folhas}</sheets></workbook>")

    relacoes = "".join(
        f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/'
        f'officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>'
        for i in range(1, len(abas) + 1))
    relacoes += (
        f'<Relationship Id="rId{len(abas) + 1}" Type="http://schemas.openxmlformats.org/'
        'officeDocument/2006/relationships/styles" Target="styles.xml"/>')
    rels_workbook = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/'
        f'relationships">{relacoes}</Relationships>')

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", CONTENT_TYPES.format(abas=overrides))
        zf.writestr("_rels/.rels", RELS_RAIZ)
        zf.writestr("xl/workbook.xml", workbook)
        zf.writestr("xl/_rels/workbook.xml.rels", rels_workbook)
        zf.writestr("xl/styles.xml", ESTILOS)
        for i, aba in enumerate(abas, start=1):
            zf.writestr(f"xl/worksheets/sheet{i}.xml", _xml_aba(aba))
    return buffer.getvalue()
