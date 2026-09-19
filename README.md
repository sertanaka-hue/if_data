# Risk Data

Sistema de abertura de carteiras de fundos de investimento (*look-through*) com
apuração de FPR e RWA segundo os normativos prudenciais do Banco Central.

A consulta parte do **CNPJ ou do nome do fundo**. Quando o fundo detém cotas de
outros fundos, o Risk Data abre cada um deles recursivamente até chegar aos
**ativos finais**, atribui a cada ativo o **Fator de Ponderação de Risco (FPR)**
correspondente — **citando o artigo e a resolução que originaram o FPR** — e
totaliza o RWA e o capital requerido em dois cenários: **carteira de negociação**
e **carteira bancária**, acrescidos da parcela **RWA<sub>CVA</sub>**, comum aos
dois livros.

---

## Como executar

Requer apenas **Python 3.8 ou superior**. Não há dependências externas — decisão
deliberada, para que o sistema rode em ambiente corporativo restrito sem
instalação de pacotes.

```bash
# 1. Subir a interface
python3 run.py servir --porta 8000

# 2. Abrir no navegador
http://127.0.0.1:8000
```

Para conhecer o sistema antes de baixar as bases públicas (que levam alguns
minutos), suba com a carteira de demonstração:

```bash
python3 run.py servir --demo
```

### Primeira carga dos dados públicos

Na tela, escolha a competência e clique em **Carregar dados da CVM**. Isso baixa
e indexa, em SQLite local:

| Conjunto | Origem |
| --- | --- |
| Cadastro de fundos | `dados.cvm.gov.br/dados/FI/CAD/DADOS/cad_fi.csv` |
| Composição da carteira (CDA) | `dados.cvm.gov.br/dados/FI/DOC/CDA/DADOS/cda_fi_AAAAMM.zip` |
| Patrimônio líquido (informe diário) | `dados.cvm.gov.br/dados/FI/DOC/INF_DIARIO/DADOS/inf_diario_fi_AAAAMM.zip` |

Equivalente por linha de comando:

```bash
python3 run.py carregar --competencia 202608
```

### ANBIMA (opcional)

O Feed de Dados da ANBIMA exige credenciais. Com elas configuradas, o relatório
é enriquecido com a classificação ANBIMA e dados cadastrais complementares.
Sem elas, o sistema opera normalmente com a base da CVM e sinaliza isso no
cabeçalho.

```bash
export ANBIMA_CLIENT_ID="..."
export ANBIMA_CLIENT_SECRET="..."
```

### Uso em lote

```bash
python3 run.py analisar --cnpj 00.000.000/0001-00 \
                        --data 2026-08-31 \
                        --valor 100000000 \
                        --cenario bancaria \
                        --formato csv --saida relatorio.csv
```

---

## O relatório

O topo traz o resumo — fundo, CNPJ, categoria, gestor, administrador, data-base,
patrimônio líquido, participação apurada, exposição total, **RWA total**, FPR
médio ponderado e capital requerido. Abaixo vem o detalhamento, uma linha por
ativo final:

| Coluna | Conteúdo |
| --- | --- |
| Nome do fundo | fundo que detém diretamente o ativo |
| CNPJ | do fundo detentor |
| Categoria | classe CVM ou classificação ANBIMA |
| Gestor / Administrador | do fundo detentor |
| Ativo | descrição do ativo final |
| Valor | exposição atribuída à instituição |
| FPR / RW | fator aplicado |
| Artigo e Resolução | **dispositivo que originou o fator** |
| RWA e Capital | resultado da ponderação |

Exportação em **CSV** (separador `;`, decimal com vírgula, BOM para abertura
direta no Excel) e **XML**, sempre incluindo resumo, pendências de dados e
detalhamento. Há também impressão em PDF pelo navegador.

O seletor **Data da pesquisa** define a competência da carteira consultada.

---

## Os dois cenários

### Cenário 1 — Carteira de negociação (RWA<sub>DRC</sub>)

Resolução BCB nº 313/2023. Para cada instrumento:

```
JTD  = ValorBase × FP           (art. 4º, I, c/c art. 6º)
DRC  = Σ RW × JTDL              (art. 15)
RWA  = (1 / F) × DRC   com F = 8%  →  12,5 × DRC   (art. 3º)
```

Fatores de perda: 100% para ações e dívida subordinada, 75% para dívida não
subordinada, 25% para *covered bonds* (art. 6º). Cota de fundo com uma única
classe de priorização é Referência DRC própria, com RW de 15% (art. 14), e a
cota é tratada como ação (art. 4º, § 7º).

**Escopo:** este total cobre apenas o risco de crédito. O risco de mercado das
posições corre pela parcela RWA<sub>MPAD</sub> e a variação do valor dos
derivativos pela RWA<sub>CVA</sub> (Resolução BCB nº 291/2023) — nenhuma das
duas está somada aqui. Na carteira de negociação, a RWA<sub>CPAD</sub> alcança
somente o risco de crédito de contraparte (Res. BCB 229/2022, art. 3º, II).

### Cenário 2 — Carteira bancária (RWA<sub>CPAD</sub>)

Resolução BCB nº 229/2022: `RWA = Σ (exposição × FPR)` (art. 2º), com a carteira
aberta por transparência.

### Parcela RWA<sub>CVA</sub> — comum aos dois cenários

Resolução BCB nº 291/2023. O art. 3º alcança tanto a carteira bancária quanto a
de negociação, de modo que a parcela é apurada uma vez e somada ao RWA dos dois
cenários, no indicador **RWA com CVA**.

Abordagem **alternativa** (art. 2º, § 2º) — padrão, dispensa prazo e não
reconhece hedge:

```
RWA_CVA = 0,1 × (1/F) × √( 0,25 × (Σᵢ EXPᵢ)² + 0,75 × Σᵢ EXPᵢ² )
```

Abordagem **completa** (art. 2º, caput), com reconhecimento de hedge de crédito:

```
RWA_CVA = 2,33 × 0,01 × (1/F) × √( (Σᵢ 0,5 × (dᵢ·EXPᵢ − Σₕ dᵢʰ·Bᵢʰ) − Σ dᵢₙd·Bᵢₙd)²
                                  + Σᵢ 0,75 × (dᵢ·EXPᵢ − Σₕ dᵢʰ·Bᵢʰ)² )
```

com o fator de desconto `d = (1 − e^(−0,05 × M)) / 0,05` (incisos II, IV e VI) e
o prazo médio ponderado por valor de referência `Mᵢ = Σ(M₀ × R₀) / Σ R₀`
(inciso II, alínea "a").

`EXPᵢ` é a exposição por contraparte apurada pelos Anexos I (SA-CCR, com alfa de
1,4) ou II (CEM) da Resolução BCB nº 229/2022 — a escolha fica na tela. Para
derivativos de carteira de fundo, quando o valor de reposição e o ganho potencial
futuro não podem ser determinados, aplicam-se as faculdades do art. 17, §§ 5º e
6º, daquela resolução: o nocional serve de valor de reposição e o ganho potencial
futuro usa o fator de 15%.

**Exclusões do art. 2º, § 1º**, reconhecidas automaticamente:

| Inciso | Operação excluída | Como é identificada |
| --- | --- | --- |
| I | Liquidada em câmara com interposição de contraparte central | Derivativo padronizado de bolsa (futuro, opção) ou contraparte reconhecida como CCP; pode ser forçado pelo campo `liquidacao_ccp` |
| II | Contraparte é a União, o Banco Central ou organismo multilateral / EMD | Campo `contraparte_isenta` |
| III | Swap de crédito em que a instituição recebe o risco | Campo `receptor_risco_credito` |

Derivativos sem valor de referência ficam fora da parcela e são listados
nominalmente, com a advertência de que o RWA<sub>CVA</sub> apurado está
subestimado nessa medida.

---

## Portfólio de Cotas

Módulo para processar **várias posições de uma vez**. Arraste uma planilha Excel
(.xlsx) ou CSV com as cotas detidas, escolha o cenário e o sistema abre cada
fundo por transparência, consolida o portfólio inteiro e gera o relatório.

### O arquivo de entrada

Basta uma linha de cabeçalho e uma linha por posição. O botão **Baixar modelo**
gera um arquivo pronto.

| Coluna | Obrigatória | Sinônimos aceitos |
| --- | --- | --- |
| CNPJ | sim | `cnpj`, `cnpj do fundo`, `cnpj da classe`, `cpf/cnpj`, `documento` |
| Nome do fundo | não | `nome`, `fundo`, `denominacao`, `razao social`, `produto` |
| Valor da posição | não | `valor`, `posicao`, `saldo`, `valor aplicado`, `financeiro`, `exposicao` |
| Quantidade | não | `quantidade`, `qtd`, `cotas` |

O cabeçalho não precisa estar na primeira linha — planilhas com título no topo
são reconhecidas. Números aceitam formato brasileiro (`1.234.567,89`) ou
americano. Sem CNPJ válido, o fundo é procurado pelo nome na base da CVM. Sem o
valor da posição, a carteira é analisada integralmente, sem a proporção do
art. 16.

### Os dois cenários

O cálculo roda em um cenário por vez, escolhido na tela:

1. **Carteira bancária** — RWA<sub>CPAD</sub>, Resolução BCB nº 229/2022, art. 2º
2. **Carteira de negociação** — RWA<sub>DRC</sub>, Resolução BCB nº 313/2023, art. 3º

A parcela RWA<sub>CVA</sub> é apurada uma única vez sobre os derivativos de
**todo** o portfólio, porque a agregação do art. 2º da Resolução BCB nº 291/2023
é por contraparte e atravessa os fundos — um mesmo banco aparecendo em três
fundos é uma exposição só. Ela entra nos dois cenários (art. 3º).

### O resumo no dashboard

- **Quantidade de fundos** — no portfólio e abertos no look-through
- **RWA por tipo de ativo** — classe do ativo final, com FPR médio e participação
- **Top 5 fundos por exposição**
- **Top 5 fundos por RWA gerado**
- Exposição, RWA da parcela, RWA<sub>CVA</sub>, RWA combinado, capital e FPR médio

### O relatório exportado

**CSV** e **Excel**, ambos com a explosão hierárquica: cada fundo do portfólio
com seus ativos abaixo e, quando há cotas de outros fundos, esses fundos abertos
no nível seguinte, indentados.

```
RISK DATA DEMO MULTIMERCADO FIC FIM                    100.000.000,00   247,65%
├─ LETRA FINANCEIRA DO TESOURO 01/03/2029               14.000.000,00        0%   Art. 23, I
└─ SALDO EM CONTA CORRENTE                               1.000.000,00        0%   Art. 23, II
├─ RISK DATA DEMO CREDITO PRIVADO MASTER FI RF          60.000.000,00   316,92%
    ├─ NOTA DO TESOURO NACIONAL SERIE B 15/05/2035      15.000.000,00        0%   Art. 23, I
    ├─ DEBENTURE VALE S.A. 2028                         12.000.000,00       65%   Art. 35
    ├─ CERTIFICADO DE RECEBIVEIS IMOBILIARIOS            4.500.000,00     1250%   Art. 62
    └─ RISK DATA DEMO FIDC MULTISETORIAL SENIOR          9.000.000,00     1250%   Art. 59, II
```

A linha do fundo soma os ativos abaixo dela. O Excel sai com dez abas: Resumo,
RWA por tipo, RWA por artigo, Fundos, Top 5, Explosão de ativos, Dados faltantes,
Não processadas, RWA CVA e Checkpoint.

O leitor e o escritor de XLSX são escritos sobre `zipfile` e XML da biblioteca
padrão, mantendo a instalação sem dependências externas.

---

## Checkpoint

Seção do dashboard que lista **todo parâmetro aplicado pelo motor**, com o valor,
a resolução e o artigo que o originaram — para conferir contra a parametrização
vigente na instituição. São 151 parâmetros em sete seções, na ordem em que
entram no cálculo:

| Seção | Conteúdo |
| --- | --- |
| 1. Requerimento de capital | Fator F, multiplicador 1/F, ACP |
| 2. Abertura do fundo | Arts. 16 a 18 e 59: proporção, defasagens, majoração, teto, vedação de inferência |
| 3. FPR — carteira bancária | As 44 regras da Resolução BCB nº 229/2022 |
| 4. RW e fator de perda — negociação | As 25 regras da Resolução BCB nº 313/2023, mais os fatores do art. 6º |
| 5. RWA<sub>CVA</sub> | Fórmulas, fatores de escala, correlação, decaimento, alfa, exclusões |
| 6. Escolhas desta execução | O que foi selecionado na consulta, não fixado pelo normativo |
| 7. Dados exigidos fora da CDA | Os campos que a planilha de enriquecimento alimenta |

Três marcações importam na conferência:

- **sem base normativa** (44 parâmetros) — decisões operacionais do Risk Data ou
  dados de entrada. É aqui que a divergência costuma estar, e cada um traz a
  explicação do que faz e por quê.
- **configurável** (12 parâmetros) — definido na consulta, não pelo normativo.
- **exige** — os campos que a regra precisa e que a CDA não fornece.

Duas divergências conhecidas estão declaradas explicitamente no Checkpoint: o
RWA<sub>DRC</sub> não reconhece compensação com posições vendidas (arts. 7º e 9º)
e o RWA<sub>CVA</sub> agrega por contraparte sem conjunto de compensação.

O Checkpoint é exportável em CSV pela própria tela e sai como aba do Excel do
portfólio, para conferência lado a lado.

---

## Planilha de enriquecimento

A CDA informa o que o fundo detém, mas não os atributos de contraparte que
discriminam o enquadramento. Uma planilha CSV mantida pela própria instituição
preenche essa lacuna e elimina as pendências correspondentes:

```bash
python3 run.py servir --enriquecimento caminho/planilha.csv
```

Sem o parâmetro, o sistema procura `cache/enriquecimento.csv` e recarrega o
arquivo sozinho sempre que ele muda em disco. Há um exemplo em
`samples/enriquecimento_exemplo.csv`.

Colunas de identificação (o casamento ocorre nesta ordem): `codigo`,
`cnpj_emissor`, `descricao`. Colunas de atributo, todas opcionais:

| Coluna | Efeito |
| --- | --- |
| `porte_emissor` | `grande`, `pequeno` ou `medio` — leva a debênture de 100% (art. 41) a 65% (art. 35) ou 85% (art. 36) |
| `demonstracoes_auditadas`, `ativo_problematico` | Completam os requisitos do art. 35 |
| `categoria_risco_if`, `prazo_original` | Categoria A/B/C e prazo, para o FPR do art. 33 |
| `listada_em_bolsa` | Distingue o art. 43, III (250%) do art. 43, I (400%) |
| `investment_grade` | Reduz o RW do RWA<sub>DRC</sub> de 30% para 6% (art. 10, II) |
| `rating_soberano` | FPR dos arts. 24 e 25 |
| `valor_nocional`, `valor_reposicao`, `prazo_derivativo` | Tornam o RWA<sub>CVA</sub> apurável |
| `contraparte`, `liquidacao_ccp` | Agrupamento por contraparte e exclusão do art. 2º, § 1º, I |
| `classe_priorizacao` | Classe sênior apurada como fundo (art. 19, § 2º) |

Números aceitam vírgula decimal e booleanos aceitam `sim`/`nao`. A planilha
nunca sobrescreve um atributo já presente.

---

## Regras de look-through implementadas

| Dispositivo | Tratamento |
| --- | --- |
| Art. 16 | Exposição = total das exposições do fundo na proporção da participação da instituição no PL. Informe o valor da posição para apurar a proporção; em branco, a carteira é analisada integralmente. |
| Art. 17 | Identificação das exposições pela CDA/CVM, tratadas como se fossem detidas pela instituição. |
| Art. 17, §§ 2º e 3º | Alerta quando a defasagem da carteira ultrapassa 30 dias (ou 90 dias, para fundos com sigilo autorizado pela CVM). |
| Art. 17, § 7º | Majoração de 120% quando a informação não é de domínio público nem fornecida pelo administrador — controlada pela caixa de seleção na tela. |
| Art. 17, § 8º | A diferença entre o PL e a soma das posições informadas vira uma linha de *fração não identificada*, a 1.250%. |
| Art. 18, § 5º | É vedado inferir a exposição de fundo cuja cota foi adquirida por meio de outro fundo igualmente adquirido via fundo. A partir do terceiro nível sem CDA, a cota vai a 1.250%. |
| Art. 59, I | Exposição identificada recebe o FPR da respectiva contraparte. |
| Art. 59, II | Cota sem identificação nem inferência recebe FPR de 1.250%. |
| Art. 59, § 3º | O RWA da exposição ao fundo é limitado a 1.250% do valor contábil das cotas. |
| Art. 60 | Demais exposições a fundos: FPR de 100%. |

Ciclos de participação entre fundos são detectados e interrompem a recursão, com
registro do aviso no relatório.

---

## Dados faltantes

Este é um ponto central do sistema. Quando a CDA/CVM não traz o dado que
discrimina o enquadramento, o Risk Data **não arbitra em silêncio**: aplica o
tratamento conservador previsto no normativo, marca a linha e informa, na seção
*Dados faltantes para o cálculo*, qual dado falta, quantos ativos e quanto de
exposição estão afetados, a base legal e o tratamento adotado.

Exemplos frequentes:

| Dado faltante | Efeito |
| --- | --- |
| Ativo total e receita bruta do emissor | FPR residual de 100% (art. 41) em vez de 65% (art. 35) ou 85% (art. 36) |
| Categoria de risco A/B/C da instituição financeira | Aplicada a categoria B com prazo superior a 90 dias (75%) |
| Negociação em bolsa | Assumida entidade listada (250%, art. 43, III) em vez de 400% (art. 43, I) |
| Pontos de encaixe (A) e desencaixe (D), razão de inadimplência (W), capital hipotético (K) | Securitização a 1.250%, por falta dos parâmetros dos arts. 61 e 62 |
| Nocional, valor de reposição e contraparte do derivativo | Exposição de CCR não apurável pelo SA-CCR/CEM (art. 11) |
| Composição da carteira do fundo investido | Fração não identificada a 1.250% (art. 59, II) |

Para eliminar uma pendência, basta enriquecer o ativo com o atributo
correspondente — o vocabulário está em `riskdata/regulation.py`, no dicionário
`DESCRICAO_CAMPOS`.

---

## Estrutura

```
riskdata/
  regulation.py   catálogo de FPR e RW, cada regra com resolução e artigo
  taxonomy.py     classificação dos ativos da CDA em regras
  cvm.py          download e indexação em SQLite dos dados abertos da CVM
  anbima.py       Feed de Dados da ANBIMA (opcional)
  enriquecimento.py  planilha de atributos ausentes na CDA
  lookthrough.py  abertura recursiva com as travas dos arts. 17 e 18
  cva.py          parcela RWACVA (Resolução BCB nº 291/2023)
  planilha.py     leitor e escritor de XLSX sobre a biblioteca padrão
  portfolio.py    Portfólio de Cotas: importação e consolidação
  portfolio_export.py  relatório do portfólio em CSV e Excel
  checkpoint.py   inventário de parâmetros com a base normativa
  engine.py       motores RWACPAD, RWADRC e RWACVA e consolidação
  report.py       montagem do relatório e exportadores CSV/XML
  server.py       API HTTP e servidor da interface
  demo.py         carteira sintética de demonstração
web/              interface Risk Data (HTML, CSS e JavaScript)
samples/          planilhas de exemplo (enriquecimento e portfólio)
docs/             normativos de referência
tests/            verificação dos cálculos
```

Testes:

```bash
python3 -m unittest discover -s tests -v
```

---

## Perímetro regulatório

O montante RWA é a soma das parcelas do art. 3º da Resolução CMN nº 4.958/2021.
O Risk Data calcula **três** delas. A seção 0 do Checkpoint declara o mapa
completo, para que um total parcial não seja lido como o RWA da instituição.

| Parcela | Norma | Situação |
| --- | --- | --- |
| RWA<sub>CPAD</sub> — risco de crédito, abordagem padronizada | Res. BCB nº 229/2022 | **calculado** (cenário 2) |
| RWA<sub>DRC</sub> — risco de crédito da carteira de negociação | Res. BCB nº 313/2023 | **calculado** (cenário 1) |
| RWA<sub>CVA</sub> — qualidade creditícia da contraparte | Res. BCB nº 291/2023 | **calculado** |
| RWA<sub>CIRB</sub> — risco de crédito por modelos internos | Res. BCB nº 303/2023 | não calculado |
| RWA<sub>JUR1..4</sub> — juros prefixados, cupons cambiais, de índices e de juros | Circ. nº 3.634 a 3.637/2013 | não calculado |
| RWA<sub>ACS</sub> — preço de ações | Circ. nº 3.638/2013 | não calculado |
| RWA<sub>COM</sub> — preço de mercadorias | Circ. nº 3.639/2013 | não calculado |
| RWA<sub>CAM</sub> — ouro, moeda estrangeira e variação cambial | Circ. nº 3.641/2013 | não calculado |
| RWA<sub>MINT</sub> — risco de mercado por modelos internos | Circ. nº 3.646/2013 | não calculado |
| RWA<sub>SENS</sub> — sensibilidades | Res. BCB nº 470/2025 | não calculado (vigência em 1º/1/2027) |
| RWA<sub>OPAD</sub> — risco operacional | Res. BCB nº 356/2023 | não calculado |
| RWA<sub>SP</sub> — riscos de serviços de pagamento | Res. BCB nº 202/2022 | não calculado |

Normas que condicionam o cálculo sem constituir parcela:

- **Resolução CMN nº 4.958/2021** — montante RWA, requerimentos mínimos e ACP
- **Resolução CMN nº 4.955/2021** — apuração do Patrimônio de Referência
- **Resolução BCB nº 111/2021** — critérios de classificação na carteira de
  negociação; define de qual cenário a posição participa, e entra no sistema
  como classificação dada, não apurada
- **Resolução nº 4.557/2017** — ativo problemático (art. 24) e definição das
  carteiras bancária e de negociação (art. 26)
- **Circular nº 3.809/2016** — mitigadores do risco de crédito, reconhecidos
  pelo normativo no RWA<sub>CPAD</sub> mas ainda não aplicados pelo sistema

---

## Limites conhecidos

- O enquadramento parte do que a CDA/CVM publica. Atributos de contraparte
  (porte, rating, categoria de risco, nocional e prazo de derivativo) não constam
  da CDA: alimente a planilha de enriquecimento para eliminá-los das pendências.
- Mitigadores de risco de crédito (Circular nº 3.809/2016) ainda não reduzem a
  exposição: o efeito de colateral, garantia e acordo de compensação deve ser
  aplicado sobre o resultado.
- O RWA<sub>CVA</sub> é apurado por contraparte, sem conjunto de compensação
  (*netting set*): a exposição de cada derivativo é somada, sem compensação
  entre operações da mesma contraparte.
- As parcelas RWA<sub>MPAD</sub> (risco de mercado) e RWA<sub>SP</sub> (risco
  operacional) não são calculadas.
