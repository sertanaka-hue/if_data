"""Coletor de fontes regulatórias para o painel.

Roda no GitHub Actions (internet aberta) e grava os arquivos brutos no próprio
repositório, para o painel ler pelo GitHub sem resumo e sem cache.

Saídas:
  dados/<fonte>/...        arquivos brutos (HTML, JSON, XML, PDF) e texto extraído
  dados/status.json        por fonte: última leitura ok, último erro, itens vistos
  dados/novidades.jsonl    uma linha por item novo detectado (fonte, id, título, data, url)
Só usa a biblioteca padrão do Python, mais pdftotext/pdfimages (poppler) para PDFs.
"""
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from html import unescape

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DADOS = os.path.join(RAIZ, "dados")
AGORA = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
UA_SEC = os.environ.get("SEC_USER_AGENT") or "dash-regulatorio-coletor (contato via GitHub)"
UA = "Mozilla/5.0 (compatible; dash-regulatorio-coletor/1.0)"


def baixar(url, ua=UA, tentativas=3):
    ultimo = None
    for i in range(tentativas):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": ua, "Accept": "*/*"})
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001
            ultimo = e
            time.sleep(2 * (i + 1))
    raise RuntimeError(f"{url}: {ultimo}")


def gravar(rel, conteudo):
    """Grava se mudou. Devolve True quando o arquivo é novo ou mudou."""
    caminho = os.path.join(DADOS, rel)
    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    if isinstance(conteudo, str):
        conteudo = conteudo.encode("utf-8")
    if os.path.exists(caminho) and open(caminho, "rb").read() == conteudo:
        return False
    with open(caminho, "wb") as f:
        f.write(conteudo)
    return True


def ja_tem(rel):
    return os.path.exists(os.path.join(DADOS, rel))


def nome_seguro(s):
    return re.sub(r"[^A-Za-z0-9._-]+", "_", s)[:120]


def pdf_extrair(rel_pdf):
    """Extrai texto (com layout) e imagens de um PDF já gravado."""
    pdf = os.path.join(DADOS, rel_pdf)
    base = pdf[:-4]
    try:
        subprocess.run(["pdftotext", "-layout", pdf, base + ".txt"], check=True, timeout=120)
        os.makedirs(base + "_imagens", exist_ok=True)
        subprocess.run(["pdfimages", "-png", "-p", pdf, os.path.join(base + "_imagens", "img")],
                       check=True, timeout=180)
    except Exception as e:  # noqa: BLE001
        print("  extração falhou:", rel_pdf, e)


NOVIDADES = []


def novidade(fonte, ident, titulo, data, url):
    NOVIDADES.append({"fonte": fonte, "id": ident, "titulo": titulo, "data": data,
                      "url": url, "detectado_em": AGORA})


# ---------------------------------------------------------------- fontes

def bcbs():
    """BCBS: página de publicações + RSS de press releases do BIS; baixa HTML e PDF de cada publicação nova."""
    html = baixar("https://www.bis.org/committees/bcbs/publications").decode("utf-8", "replace")
    gravar("bcbs/publicacoes.html", html)
    for rss in ["all_pressrels", "bis_fsi_publs"]:
        try:
            gravar(f"bcbs/rss_{rss}.xml", baixar(f"https://www.bis.org/doclist/{rss}.rss"))
        except Exception as e:  # noqa: BLE001
            print("  rss", rss, e)
    links = sorted(set(re.findall(r'href="(/publications/[a-z0-9][a-z0-9-]*)" class="card-link"', html)))
    vistos = 0
    for link in links:
        cod = link.rsplit("/", 1)[-1]
        rel = f"bcbs/publ/{nome_seguro(cod)}.html"
        if ja_tem(rel):
            continue
        pagina = baixar("https://www.bis.org" + link)
        gravar(rel, pagina)
        titulo = re.search(rb"<title>(.*?)</title>", pagina, re.S)
        titulo = unescape(titulo.group(1).decode("utf-8", "replace").strip()) if titulo else cod
        novidade("bcbs", cod, titulo, None, "https://www.bis.org" + link)
        for pdf in sorted(set(re.findall(rb'href="([^"]+?\.pdf)"', pagina)))[:5]:
            url = urllib.parse.urljoin("https://www.bis.org/", pdf.decode())
            if "bis.org" not in url:
                continue
            relp = f"bcbs/publ/{nome_seguro(cod)}__{nome_seguro(url.rsplit('/', 1)[-1])}"
            try:
                if gravar(relp, baixar(url, tentativas=2)):
                    pdf_extrair(relp)
            except RuntimeError as e:
                print("  bcbs: PDF ignorado,", e)
        vistos += 1
        time.sleep(1)
    return {"itens_na_pagina": len(links), "novos": vistos}


def federal_register():
    """Documentos da SEC no Federal Register (90 dias), com texto bruto de cada um."""
    ini = (dt.date.today() - dt.timedelta(days=90)).isoformat()
    q = urllib.parse.urlencode([
        ("conditions[agencies][]", "securities-and-exchange-commission"),
        ("conditions[publication_date][gte]", ini),
        ("per_page", "200"), ("order", "newest"),
        ("fields[]", "document_number"), ("fields[]", "title"), ("fields[]", "type"),
        ("fields[]", "publication_date"), ("fields[]", "html_url"), ("fields[]", "raw_text_url"),
        ("fields[]", "pdf_url"), ("fields[]", "effective_on"), ("fields[]", "comments_close_on"),
    ])
    dados = json.loads(baixar("https://www.federalregister.gov/api/v1/documents.json?" + q))
    gravar("federal_register/sec_90dias.json", json.dumps(dados, ensure_ascii=False, indent=1))
    novos = 0
    for d in dados.get("results", []):
        if d.get("type") not in ("Rule", "Proposed Rule"):
            continue
        rel = f"federal_register/{d['document_number']}.txt"
        if ja_tem(rel) or not d.get("raw_text_url"):
            continue
        gravar(rel, baixar(d["raw_text_url"]))
        novidade("federal_register", d["document_number"], d["title"], d["publication_date"], d["html_url"])
        novos += 1
    return {"documentos": dados.get("count"), "novos": novos}


def sec_rulemaking():
    html = baixar("https://www.sec.gov/rules-regulations/rulemaking-activity", ua=UA_SEC)
    mudou = gravar("sec/rulemaking-activity.html", html)
    return {"pagina_mudou": mudou}


def edgar_xp():
    """Arquivamentos da XP Inc. (CIK 1787425): JSON e documento principal de cada arquivamento novo."""
    sub = json.loads(baixar("https://data.sec.gov/submissions/CIK0001787425.json", ua=UA_SEC))
    gravar("edgar_xp/submissions.json", json.dumps(sub, ensure_ascii=False, indent=1))
    r = sub["filings"]["recent"]
    novos = 0
    for i in range(min(40, len(r["accessionNumber"]))):
        acc, forma, data, doc = r["accessionNumber"][i], r["form"][i], r["filingDate"][i], r["primaryDocument"][i]
        rel = f"edgar_xp/{data}_{nome_seguro(forma)}_{acc}_{nome_seguro(doc)}"
        if ja_tem(rel) or not doc:
            continue
        url = f"https://www.sec.gov/Archives/edgar/data/1787425/{acc.replace('-', '')}/{doc}"
        gravar(rel, baixar(url, ua=UA_SEC))
        novidade("edgar_xp", acc, f"{forma} {doc}", data, url)
        novos += 1
        time.sleep(0.3)  # respeita o limite de acesso da SEC
    return {"novos": novos}


def finra():
    html = baixar("https://www.finra.org/rules-guidance/notices").decode("utf-8", "replace")
    gravar("finra/notices.html", html)
    links = sorted(set(re.findall(r'href="(/rules-guidance/notices/\d{2}-\d{2})"', html)))
    novos = 0
    for link in links:
        cod = link.rsplit("/", 1)[-1]
        rel = f"finra/notices/{cod}.html"
        if ja_tem(rel):
            continue
        if novos >= 5:  # no máximo 5 por execução, para não ser bloqueado (HTTP 429)
            break
        time.sleep(5)
        try:
            gravar(rel, baixar("https://www.finra.org" + link, tentativas=1))
        except RuntimeError as e:
            print("  finra: parou nesta execução,", e)
            break
        novidade("finra", cod, f"Regulatory Notice {cod}", None, "https://www.finra.org" + link)
        novos += 1
    return {"itens_na_pagina": len(links), "novos": novos}


def bcb_rss():
    """RSS de normativos do BCB (sinal rápido; o texto vem do espelho normas-bcb)."""
    ano = dt.date.today().year
    for nome, url in [
        ("normativos", f"https://www.bcb.gov.br/api/feed/app/normativos/normativos?ano={ano}"),
        ("atosecomunicados", f"https://www.bcb.gov.br/api/feed/app/demaisnormativos/atosecomunicados?ano={ano}"),
    ]:
        gravar(f"bcb/rss_{nome}.xml", baixar(url))
    return {"ok": True}


def bcb_pdfs():
    """Normas do BCB listadas em config/bcb_normas_pdf.txt ("Tipo|Número"): JSON oficial + todos os PDFs anexos.
    E URLs avulsas de config/pdfs.txt. Texto e imagens extraídos com poppler."""
    n = 0
    lista = os.path.join(RAIZ, "config", "bcb_normas_pdf.txt")
    for linha in open(lista, encoding="utf-8") if os.path.exists(lista) else []:
        linha = linha.strip()
        if not linha or linha.startswith("#"):
            continue
        tipo, num = [x.strip() for x in linha.split("|", 1)]
        base = f"bcb/normas/{nome_seguro(tipo)}_{num}"
        url = ("https://www.bcb.gov.br/api/conteudo/app/normativos/exibenormativo?p1="
               + urllib.parse.quote(tipo) + "&p2=" + num)
        js = baixar(url)
        gravar(base + "/normativo.json", js)
        item = json.loads(js)["conteudo"][0]
        if item.get("Texto"):  # normas com texto em HTML no portal
            # imagens (fórmulas) na ordem do texto, com marcador [imagem NNN] no .txt
            cont = [0]
            def _img(m):
                cont[0] += 1
                src = unescape(m.group(1))
                nome = f"{base}/_imagens/img_{cont[0]:03d}"
                try:
                    if src.startswith("data:"):
                        import base64
                        cab, dado = src.split(",", 1)
                        ext = re.search(r"image/(\w+)", cab)
                        gravar(nome + "." + (ext.group(1) if ext else "png"), base64.b64decode(dado))
                    else:
                        url = urllib.parse.urljoin("https://www.bcb.gov.br/", src).replace("//edicao-www.bcb.gov.br", "//www.bcb.gov.br")
                        ext = re.search(r"\.(png|jpe?g|gif|svg|bmp|emf|wmf)(\?|$)", url, re.I)
                        gravar(nome + "." + (ext.group(1).lower() if ext else "png"), baixar(url, tentativas=2))
                except Exception as e:  # noqa: BLE001
                    print("  imagem não baixada:", base, cont[0], str(e)[:120])
                return f" [imagem {cont[0]:03d}] "
            item["Texto"] = re.sub(r'(?is)<img[^>]*?src=["\']([^"\']+)["\'][^>]*>', _img, item["Texto"])
            h = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>|</li>|</h\d>", "\n", item["Texto"])
            h = unescape(re.sub(r"<[^>]+>", "", h))
            gravar(base + "/texto.txt", re.sub(r"\n\s*\n+", "\n\n", h).strip() + "\n")
        arquivos = [a.strip(";").split(";")[0] for a in (item.get("Documentos") or "").split("#") if a.strip(";").strip()]
        # versão compilada mais recente (_vN_L) e a original (_v1_O ou _O)
        def versao(a):
            m = re.search(r"_v(\d+)_", a)
            return int(m.group(1)) if m else 0
        lidas = [a for a in arquivos if a.upper().endswith("_L.PDF")]
        escolhidos = ([max(lidas, key=versao)] if lidas else []) + [a for a in arquivos if a.upper().endswith("_O.PDF")][:1]
        if not escolhidos:
            escolhidos = arquivos[-1:]
        for a in escolhidos:
            url = f"https://normativos.bcb.gov.br/Lists/Normativos/Attachments/{item['Id']}/{urllib.parse.quote(a)}"
            relp = f"{base}/{nome_seguro(a)}"
            if gravar(relp, baixar(url)):
                pdf_extrair(relp)
            n += 1
    avulsos = os.path.join(RAIZ, "config", "pdfs.txt")
    for linha in open(avulsos, encoding="utf-8") if os.path.exists(avulsos) else []:
        linha = linha.strip()
        if not linha or linha.startswith("#"):
            continue
        relp = f"pdfs/{nome_seguro(urllib.parse.unquote(linha.rsplit('/', 1)[-1]))}"
        if gravar(relp, baixar(linha)):
            pdf_extrair(relp)
        n += 1
    return {"pdfs": n}


FONTES = {
    "bcbs": bcbs,
    "federal_register": federal_register,
    "sec_rulemaking": sec_rulemaking,
    "edgar_xp": edgar_xp,
    "finra": finra,
    "bcb_rss": bcb_rss,
    "bcb_pdfs": bcb_pdfs,
}


def main():
    os.makedirs(DADOS, exist_ok=True)
    caminho_status = os.path.join(DADOS, "status.json")
    status = json.load(open(caminho_status)) if os.path.exists(caminho_status) else {}
    falhas = 0
    for nome, fn in FONTES.items():
        s = status.setdefault(nome, {})
        s["ultima_tentativa"] = AGORA
        try:
            s["resultado"] = fn()
            s["ultima_ok"] = AGORA
            s.pop("erro", None)
            print("ok   ", nome, s["resultado"])
        except Exception as e:  # noqa: BLE001
            falhas += 1
            s["erro"] = str(e)[:500]
            print("FALHA", nome, e)
    with open(caminho_status, "w") as f:
        json.dump(status, f, ensure_ascii=False, indent=1, sort_keys=True)
    if NOVIDADES:
        with open(os.path.join(DADOS, "novidades.jsonl"), "a") as f:
            for n in NOVIDADES:
                f.write(json.dumps(n, ensure_ascii=False) + "\n")
    print(f"{len(NOVIDADES)} novidades, {falhas} fontes com falha")
    # não falha o job por uma fonte: o status.json registra e o painel alerta


if __name__ == "__main__":
    sys.exit(main())
