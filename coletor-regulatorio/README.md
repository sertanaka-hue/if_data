# Coletor do painel regulatório

Roda de hora em hora no GitHub Actions e grava em `dados/` os arquivos brutos das fontes que não têm espelho público:

| Fonte | O que grava |
|---|---|
| BCBS/BIS | página de publicações, RSS do BIS, HTML e PDF de cada publicação nova (texto e imagens extraídos) |
| Federal Register | documentos da SEC dos últimos 90 dias e o texto bruto de cada regra final ou proposta |
| SEC | página Rulemaking Activity |
| EDGAR | arquivamentos da XP Inc. (CIK 1787425) e o documento principal de cada um |
| FINRA | página de Regulatory Notices e cada notice novo |
| BCB | RSS de normativos e, para as normas listadas em `config/bcb_normas_pdf.txt`, o JSON oficial e os PDFs anexos (texto e imagens extraídos) |

`dados/status.json` registra, por fonte, a última leitura bem-sucedida e o último erro. `dados/novidades.jsonl` recebe uma linha por item novo.
BCB/CMN e CVM em texto vêm dos espelhos públicos BrunooMoniz/normas-bcb e normas-cvm.

Variável opcional do repositório: `SEC_USER_AGENT` (nome e e-mail de contato, exigido pela política de acesso da SEC).
