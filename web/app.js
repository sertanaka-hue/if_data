/* Risk Data — camada de interface */
(function () {
  "use strict";

  const estado = {
    relatorio: null,
    cenario: "negociacao",
    status: null,
    indiceSugestao: -1,
    sugestoes: [],
  };

  const $ = (id) => document.getElementById(id);

  // ------------------------------------------------------------ formatação

  const moeda = (v) =>
    (v === null || v === undefined || isNaN(v))
      ? "—"
      : Number(v).toLocaleString("pt-BR", { style: "currency", currency: "BRL",
          minimumFractionDigits: 2, maximumFractionDigits: 2 });

  const moedaCurta = (v) => {
    if (v === null || v === undefined || isNaN(v)) return "—";
    const n = Number(v), abs = Math.abs(n);
    if (abs >= 1e9) return "R$ " + (n / 1e9).toLocaleString("pt-BR", { maximumFractionDigits: 2 }) + " bi";
    if (abs >= 1e6) return "R$ " + (n / 1e6).toLocaleString("pt-BR", { maximumFractionDigits: 2 }) + " mi";
    if (abs >= 1e3) return "R$ " + (n / 1e3).toLocaleString("pt-BR", { maximumFractionDigits: 1 }) + " mil";
    return moeda(n);
  };

  const pct = (v, casas = 2) =>
    (v === null || v === undefined || isNaN(v))
      ? "—"
      : (Number(v) * 100).toLocaleString("pt-BR", {
          minimumFractionDigits: casas, maximumFractionDigits: casas }) + "%";

  const esc = (t) =>
    String(t === null || t === undefined ? "" : t)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;");

  const classeFator = (f) => {
    if (f >= 12.5) return "fpr-critico";
    if (f >= 1.5) return "fpr-alto";
    if (f >= 0.5) return "fpr-medio";
    return "fpr-baixo";
  };

  // ------------------------------------------------------------------- rede

  async function api(caminho, opcoes) {
    const resposta = await fetch(caminho, opcoes);
    const texto = await resposta.text();
    let dados;
    try { dados = texto ? JSON.parse(texto) : {}; }
    catch (e) { throw new Error("Resposta inesperada do servidor: " + texto.slice(0, 200)); }
    if (!resposta.ok) throw new Error(dados.erro || ("Erro HTTP " + resposta.status));
    return dados;
  }

  function alerta(destino, tipo, titulo, texto) {
    const icones = {
      alerta: "M12 9v4m0 4h.01M10.3 3.9 2 18a2 2 0 0 0 1.7 3h16.6a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z",
      critico: "M12 9v4m0 4h.01M10.3 3.9 2 18a2 2 0 0 0 1.7 3h16.6a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0Z",
      info: "M12 16v-4m0-4h.01M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0Z",
      ok: "m9 12 2 2 4-4m7 2a10 10 0 1 1-20 0 10 10 0 0 1 20 0Z",
    };
    return `<div class="aviso-caixa ${tipo}">
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"
        stroke-linecap="round" stroke-linejoin="round"><path d="${icones[tipo]}"/></svg>
      <div><strong>${esc(titulo)}</strong>${texto ? esc(texto) : ""}</div></div>`;
  }

  // ------------------------------------------------------------------ status

  async function carregarStatus() {
    try {
      const s = await api("/api/status");
      estado.status = s;

      const sel = $("competenciaCarga");
      if (!sel.options.length) {
        s.competencias_sugeridas.forEach((c) => {
          const o = document.createElement("option");
          o.value = c;
          o.textContent = c.slice(0, 4) + "/" + c.slice(4) +
            (s.competencias_carregadas.includes(c) ? " — carregada" : "");
          sel.appendChild(o);
        });
        const carregada = s.competencias_sugeridas.find((c) =>
          s.competencias_carregadas.includes(c));
        if (carregada) sel.value = carregada;
        else if (sel.options.length > 1) sel.selectedIndex = 1;
      }

      const temDados = s.fundos_cadastrados > 0;
      $("seloFonte").className = "selo " + (temDados ? "ativo" : "aviso");
      $("seloFonteTexto").textContent = temDados
        ? s.fundos_cadastrados.toLocaleString("pt-BR") + " fundos · " +
          (s.competencias_carregadas.length || 0) + " competência(s)"
        : "Base da CVM não carregada";

      $("seloAnbima").className = "selo " + (s.anbima.configurado ? "ativo" : "");
      $("seloAnbimaTexto").textContent = s.anbima.configurado
        ? "ANBIMA conectada" : "ANBIMA sem credenciais";

      const enr = s.enriquecimento || {};
      $("seloEnriquecimento").className = "selo " + (enr.ativa ? "ativo" : "");
      $("seloEnriquecimentoTexto").textContent = enr.ativa
        ? "Enriquecimento: " + enr.linhas + " linha(s)"
        : "Sem planilha de enriquecimento";

      $("resumoBase").innerHTML = temDados
        ? alerta("", "ok", "Base disponível. ",
            "Competências carregadas: " + (s.competencias_carregadas.join(", ") || "—") +
            ". " + s.anbima.observacao)
        : alerta("", "alerta", "Base da CVM ainda não carregada. ",
            "Selecione a competência e clique em “Carregar dados da CVM”. O primeiro " +
            "carregamento baixa e indexa os arquivos públicos e pode levar alguns minutos.");
    } catch (e) {
      $("seloFonteTexto").textContent = "Servidor indisponível";
    }
  }

  // ------------------------------------------------------------------- carga

  async function carregarBase() {
    const competencia = $("competenciaCarga").value;
    const botao = $("btnCarregar");
    botao.disabled = true;
    botao.innerHTML = '<span class="carregando"></span> Carregando…';
    $("statusCarga").classList.remove("oculto");
    $("registroCarga").textContent = "Iniciando…";
    try {
      const r = await api("/api/carregar", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ competencia, forcar: $("forcarDownload").checked }),
      });
      await acompanhar(r.trabalho);
    } catch (e) {
      $("registroCarga").textContent += "\nERRO: " + e.message;
    } finally {
      botao.disabled = false;
      botao.textContent = "Carregar dados da CVM";
      carregarStatus();
    }
  }

  function acompanhar(id) {
    return new Promise((resolve) => {
      const timer = setInterval(async () => {
        try {
          const t = await api("/api/trabalho?id=" + encodeURIComponent(id));
          if (t.mensagens) $("registroCarga").textContent = t.mensagens.join("\n");
          if (t.estado === "concluido" || t.estado === "erro") {
            clearInterval(timer);
            if (t.erro) $("registroCarga").textContent += "\nERRO: " + t.erro;
            else $("registroCarga").textContent += "\nConcluído.";
            resolve(t);
          }
        } catch (e) { clearInterval(timer); resolve(null); }
      }, 1200);
    });
  }

  // ------------------------------------------------------------------ busca

  let temporizadorBusca = null;

  function ligarBusca() {
    const campo = $("busca"), caixa = $("sugestoes");

    campo.addEventListener("input", () => {
      $("cnpjSelecionado").value = "";
      clearTimeout(temporizadorBusca);
      const termo = campo.value.trim();
      if (termo.length < 2) { caixa.innerHTML = ""; return; }
      temporizadorBusca = setTimeout(async () => {
        try {
          const r = await api("/api/buscar?q=" + encodeURIComponent(termo));
          estado.sugestoes = r.resultados || [];
          estado.indiceSugestao = -1;
          caixa.innerHTML = estado.sugestoes.map((f, i) => `
            <div class="sugestao" data-indice="${i}">
              <strong>${esc(f.denominacao)}</strong>
              <span>${esc(formatarCnpj(f.cnpj))} · ${esc(f.classe || "—")} · ${esc(f.situacao || "")}</span>
            </div>`).join("");
        } catch (e) { caixa.innerHTML = ""; }
      }, 260);
    });

    caixa.addEventListener("click", (ev) => {
      const alvo = ev.target.closest(".sugestao");
      if (alvo) escolher(estado.sugestoes[Number(alvo.dataset.indice)]);
    });

    campo.addEventListener("keydown", (ev) => {
      const itens = caixa.querySelectorAll(".sugestao");
      if (ev.key === "ArrowDown" || ev.key === "ArrowUp") {
        ev.preventDefault();
        if (!itens.length) return;
        estado.indiceSugestao += ev.key === "ArrowDown" ? 1 : -1;
        if (estado.indiceSugestao < 0) estado.indiceSugestao = itens.length - 1;
        if (estado.indiceSugestao >= itens.length) estado.indiceSugestao = 0;
        itens.forEach((n, i) => n.classList.toggle("ativa", i === estado.indiceSugestao));
        itens[estado.indiceSugestao].scrollIntoView({ block: "nearest" });
      } else if (ev.key === "Enter") {
        ev.preventDefault();
        if (estado.indiceSugestao >= 0) escolher(estado.sugestoes[estado.indiceSugestao]);
        else analisar();
      } else if (ev.key === "Escape") { caixa.innerHTML = ""; }
    });

    document.addEventListener("click", (ev) => {
      if (!ev.target.closest(".campo")) caixa.innerHTML = "";
    });
  }

  function escolher(fundo) {
    if (!fundo) return;
    $("busca").value = fundo.denominacao;
    $("cnpjSelecionado").value = fundo.cnpj;
    $("sugestoes").innerHTML = "";
  }

  function formatarCnpj(c) {
    const d = String(c || "").replace(/\D/g, "").padStart(14, "0");
    if (d.length !== 14) return c || "";
    return `${d.slice(0,2)}.${d.slice(2,5)}.${d.slice(5,8)}/${d.slice(8,12)}-${d.slice(12)}`;
  }

  // ----------------------------------------------------------------- análise

  async function analisar() {
    const botao = $("btnAnalisar");
    $("erroConsulta").innerHTML = "";
    botao.disabled = true;
    botao.innerHTML = '<span class="carregando"></span> Abrindo a carteira…';
    try {
      const corpo = {
        cnpj: $("cnpjSelecionado").value,
        termo: $("busca").value,
        data: $("dataPesquisa").value,
        valor_posicao: $("valorPosicao").value || null,
        profundidade: $("profundidade").value,
        info_publica: $("infoPublica").checked,
        acp: Number($("acp").value),
        metodo_cva: $("metodoCva").value,
        metodo_ccr: $("metodoCcr").value,
      };
      const relatorio = await api("/api/analisar", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(corpo),
      });
      estado.relatorio = relatorio;
      $("estadoVazio").classList.add("oculto");
      $("relatorio").classList.remove("oculto");
      desenhar();
      $("relatorio").scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (e) {
      $("erroConsulta").innerHTML = alerta("", "critico", "Não foi possível gerar o relatório. ", e.message);
    } finally {
      botao.disabled = false;
      botao.textContent = "Gerar relatório";
    }
  }

  // ------------------------------------------------------------------ render

  function desenhar() {
    const r = estado.relatorio;
    if (!r) return;
    const cab = r.cabecalho;
    const dados = r.cenarios[estado.cenario];
    const resumo = dados.resumo;

    $("tituloRelatorio").textContent = resumo.rotulo;

    $("fichaFundo").innerHTML = [
      ["Nome do fundo", cab.fundo_nome],
      ["CNPJ", cab.fundo_cnpj],
      ["Categoria", cab.fundo_categoria || "Não informada"],
      ["Gestor", cab.fundo_gestor || "Não informado"],
      ["Administrador", cab.fundo_administrador || "Não informado"],
      ["Data da pesquisa", cab.data_consulta],
      ["Competência da carteira", cab.competencia.slice(0,4) + "/" + cab.competencia.slice(4)],
      ["Data-base da carteira", cab.data_base_carteira || "Não informada"],
      ["Patrimônio líquido", moeda(cab.patrimonio_liquido)],
      ["Posição da instituição", cab.valor_posicao ? moeda(cab.valor_posicao) : "Carteira integral"],
      ["Participação apurada", pct(cab.participacao_instituicao, 4)],
      ["Majoração art. 17, § 7º", cab.majoracao_art_17_7 > 1 ? "120% aplicada" : "Não aplicável"],
    ].map(([t, v]) => `<div><dt>${esc(t)}</dt><dd>${esc(v)}</dd></div>`).join("");

    const criticos = resumo.valor_com_pendencia > 0;
    $("indicadores").innerHTML = [
      { rotulo: "Exposição total", valor: moedaCurta(resumo.exposicao_total),
        complemento: moeda(resumo.exposicao_total), classe: "" },
      { rotulo: "RWA total", valor: moedaCurta(resumo.rwa_total),
        complemento: moeda(resumo.rwa_total), classe: "destaque" },
      { rotulo: "FPR médio ponderado", valor: pct(resumo.fpr_medio),
        complemento: "RWA ÷ exposição", classe: "" },
      { rotulo: "Capital requerido", valor: moedaCurta(resumo.capital_minimo),
        complemento: "F = " + pct(cab.fator_f, 1), classe: "destaque" },
      { rotulo: "RWA CVA", valor: moedaCurta(resumo.rwa_cva),
        complemento: (r.cva && r.cva.calculavel) ? "Res. BCB no 291/2023"
          : "nao apuravel - faltam parametros",
        classe: (r.cva && !r.cva.calculavel) ? "aviso" : "" },
      { rotulo: "RWA com CVA", valor: moedaCurta(resumo.rwa_com_cva),
        complemento: "capital " + moedaCurta(resumo.capital_com_cva),
        classe: "destaque" },
      { rotulo: "Capital com ACP", valor: moedaCurta(resumo.capital_com_acp),
        complemento: "inclui ACP de " + pct(cab.acp_conservacao, 1), classe: "" },
      { rotulo: "Ativos finais", valor: String(cab.qtd_ativos_finais),
        complemento: cab.qtd_fundos + " fundo(s), " + cab.profundidade_maxima + " nível(is)", classe: "" },
      { rotulo: "Com pendência de dados", valor: String(resumo.qtd_com_pendencia),
        complemento: moedaCurta(resumo.valor_com_pendencia) + " de exposição",
        classe: criticos ? "aviso" : "" },
    ].map((i) => `<div class="indicador ${i.classe}">
        <div class="rotulo">${esc(i.rotulo)}</div>
        <div class="valor">${esc(i.valor)}</div>
        <div class="complemento">${esc(i.complemento)}</div></div>`).join("");

    let avisos = "";
    if (estado.cenario === "negociacao") {
      avisos += alerta("", "info", "Escopo do cenário 1. ",
        "O RWA total é a parcela RWA DRC (Resolução BCB nº 313/2023), que cobre o risco " +
        "de crédito dos instrumentos da carteira de negociação. A parcela RWA CVA " +
        "(Resolução BCB nº 291/2023) é apurada à parte e aparece no indicador “RWA com " +
        "CVA” e na seção própria. O risco de mercado dessas posições corre pela parcela " +
        "RWA MPAD, que não é calculada aqui. Na carteira de negociação, a RWA CPAD " +
        "alcança apenas o risco de crédito de contraparte (Resolução BCB nº 229/2022, " +
        "art. 3º, II).");
    } else {
      avisos += alerta("", "info", "Escopo do cenário 2. ",
        "O RWA total é a parcela RWA CPAD (Resolução BCB nº 229/2022), apurada como o " +
        "somatório das exposições ponderadas pelos respectivos FPR (art. 2º), com a " +
        "carteira aberta por transparência na forma dos arts. 16 a 18 e o tratamento do " +
        "art. 59 para as cotas. A parcela RWA CVA também incide sobre a carteira bancária " +
        "(Resolução BCB nº 291/2023, art. 3º) e aparece no indicador “RWA com CVA”.");
    }
    (resumo.observacoes || []).forEach((o) => { avisos += alerta("", "alerta", "Teto do art. 59, § 3º. ", o); });
    (r.avisos || []).forEach((a) => { avisos += alerta("", "alerta", "Atenção. ", a); });
    $("avisosCenario").innerHTML = avisos;

    desenharCva(r);
    desenharPendencias(r);
    desenharAlocacao(resumo);
    desenharArvore(r);
    desenharTabela();

    document.querySelectorAll(".aba").forEach((b) =>
      b.classList.toggle("ativa", b.dataset.cenario === estado.cenario));
  }

  function desenharCva(r) {
    const c = r.cva;
    if (!c) { $("cartaoCva").classList.add("oculto"); return; }
    $("cartaoCva").classList.remove("oculto");

    if (!c.qtd_derivativos) {
      $("corpoCva").innerHTML = alerta("", "ok",
        "Nenhum derivativo na carteira aberta. ",
        "A parcela RWA CVA \u00e9 zero: n\u00e3o h\u00e1 instrumento financeiro derivativo " +
        "sujeito ao risco de varia\u00e7\u00e3o do valor pela qualidade credit\u00edcia da contraparte.");
      return;
    }

    const abordagem = c.metodo === "completa"
      ? "Completa (art. 2\u00ba, caput), com reconhecimento de hedge de cr\u00e9dito"
      : "Alternativa (art. 2\u00ba, \u00a7 2\u00ba), sem reconhecimento de hedge";
    const formula = c.metodo === "completa"
      ? "RWA CVA = 2,33 \u00d7 0,01 \u00d7 (1/F) \u00d7 \u221a[ (\u03a3\u1d62 0,5 \u00d7 (d\u1d62\u00b7EXP\u1d62 \u2212 \u03a3\u2095 d\u1d62\u02b0\u00b7B\u1d62\u02b0) \u2212 \u03a3 d\u1d62\u2099d\u00b7B\u1d62\u2099d)\u00b2 + \u03a3\u1d62 0,75 \u00d7 (d\u1d62\u00b7EXP\u1d62 \u2212 \u03a3\u2095 d\u1d62\u02b0\u00b7B\u1d62\u02b0)\u00b2 ]"
      : "RWA CVA = 0,1 \u00d7 (1/F) \u00d7 \u221a[ 0,25 \u00d7 (\u03a3\u1d62 EXP\u1d62)\u00b2 + 0,75 \u00d7 \u03a3\u1d62 EXP\u1d62\u00b2 ]";

    let html = '<div class="grade-resumo" style="margin-bottom:16px">' +
      '<div class="indicador destaque"><div class="rotulo">RWA CVA</div>' +
      '<div class="valor">' + esc(moedaCurta(c.rwa)) + '</div>' +
      '<div class="complemento">' + esc(moeda(c.rwa)) + '</div></div>' +
      '<div class="indicador"><div class="rotulo">Capital CVA</div>' +
      '<div class="valor">' + esc(moedaCurta(c.capital)) + '</div>' +
      '<div class="complemento">F = 8%</div></div>' +
      '<div class="indicador"><div class="rotulo">Exposi\u00e7\u00e3o total</div>' +
      '<div class="valor">' + esc(moedaCurta(c.exposicao_total)) + '</div>' +
      '<div class="complemento">' + esc(c.metodo_ccr === "cem" ? "CEM \u2014 Anexo II" : "SA-CCR \u2014 Anexo I") + '</div></div>' +
      '<div class="indicador ' + (c.nao_apurados.length ? "aviso" : "") + '">' +
      '<div class="rotulo">Derivativos</div>' +
      '<div class="valor">' + c.qtd_considerados + '/' + c.qtd_derivativos + '</div>' +
      '<div class="complemento">' + c.excluidos.length + ' exclu\u00eddo(s), ' +
      c.nao_apurados.length + ' sem par\u00e2metros</div></div></div>';

    html += alerta("", "info", abordagem + ". ", formula);
    (c.avisos || []).forEach(function (a) { html += alerta("", "alerta", "Aten\u00e7\u00e3o. ", a); });

    if (c.contrapartes.length) {
      html += '<h3 style="font-size:13px;margin:16px 0 8px">Exposi\u00e7\u00e3o por contraparte</h3>' +
        '<div class="envolve-tabela"><table><thead><tr>' +
        '<th>Contraparte</th><th class="direita">Opera\u00e7\u00f5es</th>' +
        '<th class="direita">Exposi\u00e7\u00e3o</th><th class="direita">Prazo m\u00e9dio</th>' +
        '<th class="direita">Fator de desconto</th><th class="direita">Hedge</th>' +
        '<th class="direita">Termo agregado</th><th>Situa\u00e7\u00e3o</th></tr></thead><tbody>' +
        c.contrapartes.map(function (cp) {
          return '<tr class="' + (cp.faltantes.length ? "linha-pendente" : "") + '">' +
            '<td>' + esc(cp.contraparte) + '</td>' +
            '<td class="direita">' + cp.qtd_operacoes + '</td>' +
            '<td class="direita">' + moeda(cp.exposicao) + '</td>' +
            '<td class="direita">' + (cp.prazo_medio === null ? "\u2014" : Number(cp.prazo_medio).toFixed(2)) + '</td>' +
            '<td class="direita">' + (cp.fator_desconto === null ? "\u2014" : Number(cp.fator_desconto).toFixed(4)) + '</td>' +
            '<td class="direita">' + moeda(cp.hedge_reconhecido) + '</td>' +
            '<td class="direita">' + moeda(cp.termo) + '</td>' +
            '<td>' + ((cp.faltantes_descritos || []).map(function (f) {
              return '<span class="pendencia-chip">' + esc(f) + '</span>'; }).join("") ||
              '<span class="etiqueta fpr-baixo">apurada</span>') + '</td></tr>';
        }).join("") + '</tbody></table></div>';
    }

    if (c.excluidos.length) {
      html += '<h3 style="font-size:13px;margin:16px 0 8px">Derivativos exclu\u00eddos da parcela (art. 2\u00ba, \u00a7 1\u00ba)</h3>' +
        '<div class="envolve-tabela"><table><thead><tr><th>Derivativo</th><th>Fundo</th>' +
        '<th class="direita">Valor</th><th>Base legal</th><th>Motivo</th></tr></thead><tbody>' +
        c.excluidos.map(function (e) {
          return '<tr><td>' + esc(e.descricao) + '</td><td>' + esc(e.fundo) + '</td>' +
            '<td class="direita">' + moeda(e.valor_mercado) + '</td>' +
            '<td><span class="artigo">' + esc(e.artigo) + '</span>' +
            '<span class="base-legal">' + esc(e.resolucao) + '</span></td>' +
            '<td>' + esc(e.motivo) + '</td></tr>';
        }).join("") + '</tbody></table></div>';
    }

    if (c.nao_apurados.length) {
      html += '<h3 style="font-size:13px;margin:16px 0 8px">Derivativos sem par\u00e2metros para o c\u00e1lculo</h3>' +
        '<div class="envolve-tabela"><table><thead><tr><th>Derivativo</th><th>Fundo</th>' +
        '<th>Contraparte</th><th class="direita">Valor na CDA</th>' +
        '<th>Dados faltantes</th></tr></thead><tbody>' +
        c.nao_apurados.map(function (n) {
          return '<tr class="linha-pendente"><td>' + esc(n.descricao) + '</td>' +
            '<td>' + esc(n.fundo) + '</td><td>' + esc(n.contraparte) + '</td>' +
            '<td class="direita">' + moeda(n.valor_mercado) + '</td>' +
            '<td>' + (n.faltantes_descritos || []).map(function (f) {
              return '<span class="pendencia-chip">' + esc(f) + '</span>'; }).join("") +
            '</td></tr>';
        }).join("") + '</tbody></table></div>';
    }

    $("corpoCva").innerHTML = html;
  }

  function desenharPendencias(r) {
    const p = r.pendencias || [];
    if (!p.length) {
      $("corpoPendencias").innerHTML = alerta("", "ok",
        "Nenhuma pendência de dados. ",
        "Todos os ativos finais puderam ser enquadrados com as informações disponíveis.");
      return;
    }
    $("corpoPendencias").innerHTML =
      alerta("", "alerta", "Há informações faltantes que impedem o enquadramento definitivo. ",
        "Enquanto o dado não é fornecido, o Risk Data aplica o tratamento conservador " +
        "previsto no normativo e registra a premissa na linha correspondente.") +
      `<div class="envolve-tabela"><table>
        <thead><tr>
          <th>Dado faltante</th><th>Onde falta</th>
          <th class="direita">Ocorrências</th><th class="direita">Exposição afetada</th>
          <th>Base legal</th><th>Tratamento adotado</th>
        </tr></thead><tbody>${p.map((i) => `
          <tr>
            <td><strong>${esc(i.descricao)}</strong><span class="base-legal">campo: ${esc(i.campo)}</span></td>
            <td>${(i.exemplos || []).slice(0, 3).map((e) => `<div>${esc(String(e).slice(0, 150))}</div>`).join("") || "—"}</td>
            <td class="direita">${i.ocorrencias}</td>
            <td class="direita">${moeda(i.valor_afetado)}</td>
            <td>${esc(i.base_legal || "—")}</td>
            <td>${esc(i.efeito || "Aplicado o tratamento conservador do normativo.")}</td>
          </tr>`).join("")}</tbody></table></div>`;
  }

  function desenharAlocacao(resumo) {
    const grupos = resumo.rwa_por_artigo || [];
    if (!grupos.length) { $("corpoAlocacao").innerHTML = '<p class="vazio">Sem dados.</p>'; return; }
    const maior = Math.max.apply(null, grupos.map((g) => g.rwa)) || 1;
    $("corpoAlocacao").innerHTML = grupos.map((g) => `
      <div class="barra-grupo">
        <div class="barra-rotulo">
          <span><strong>${esc(g.chave)}</strong> — ${g.qtd} ativo(s), FPR médio ${pct(g.fpr_medio)}</span>
          <span class="peso">${moeda(g.rwa)} &nbsp;(${pct(g.participacao_rwa)})</span>
        </div>
        <div class="barra-trilha"><div class="barra-preenchida"
          style="width:${(g.rwa / maior * 100).toFixed(2)}%"></div></div>
      </div>`).join("");
  }

  function desenharArvore(r) {
    if (!r.arvore) { $("corpoArvore").innerHTML = '<p class="vazio">Sem estrutura.</p>'; return; }
    const porCnpj = {};
    (r.fundos || []).forEach((f) => { porCnpj[f.cnpj] = f; });

    function no(n, raiz) {
      const f = porCnpj[n.cnpj] || {};
      const alerta_ = n.nao_aberto
        ? `<div class="aviso-caixa alerta" style="margin-top:7px">
             <div>${esc(n.nao_aberto)}</div></div>` : "";
      return `<div class="arvore-no ${raiz ? "raiz" : ""}">
        <div class="arvore-titulo">
          <span class="nivel-marca">N${n.nivel}</span>
          <strong>${esc(n.nome)}</strong>
          <span class="arvore-meta">${esc(n.cnpj_formatado)}</span>
        </div>
        <div class="arvore-meta">
          ${esc(f.categoria || "Categoria não informada")} ·
          Gestor: ${esc(f.gestor || "—")} · Administrador: ${esc(f.administrador || "—")} ·
          PL: ${moeda(f.patrimonio_liquido)} · Carteira informada: ${moeda(n.total_carteira)} ·
          Participação acumulada: ${pct(n.fator, 4)} · ${n.qtd_ativos} ativo(s) diretos
        </div>
        ${alerta_}
        ${(n.filhos || []).map((c) => no(c, false)).join("")}
      </div>`;
    }
    $("corpoArvore").innerHTML = `<div class="arvore">${no(r.arvore, true)}</div>`;
  }

  const COLUNAS = [
    { campo: "fundo_nome", titulo: "Fundo detentor" },
    { campo: "ativo", titulo: "Ativo" },
    { campo: "valor", titulo: "Valor", direita: true, tipo: "moeda" },
    { campo: "fator_pct", titulo: "FPR / RW", direita: true, tipo: "fator" },
    { campo: "artigo", titulo: "Base normativa" },
    { campo: "rwa", titulo: "RWA", direita: true, tipo: "moeda" },
    { campo: "capital", titulo: "Capital", direita: true, tipo: "moeda" },
  ];

  function linhasFiltradas() {
    const r = estado.relatorio;
    if (!r) return [];
    const termo = ($("filtroTexto").value || "").toLowerCase().trim();
    const artigo = $("filtroArtigo").value;
    const soPendentes = $("filtroPendentes").checked;
    return r.cenarios[estado.cenario].linhas.filter((l) => {
      if (soPendentes && !(l.faltantes || []).length && !l.residual) return false;
      if (artigo && (l.resolucao + " - " + l.artigo) !== artigo) return false;
      if (termo) {
        const alvo = [l.ativo, l.emissor, l.fundo_nome, l.tipo_aplicacao, l.codigo]
          .join(" ").toLowerCase();
        if (alvo.indexOf(termo) === -1) return false;
      }
      return true;
    });
  }

  function desenharTabela() {
    const r = estado.relatorio;
    const dados = r.cenarios[estado.cenario];

    const sel = $("filtroArtigo");
    const atual = sel.value;
    const artigos = Array.from(new Set(dados.linhas.map((l) => l.resolucao + " - " + l.artigo))).sort();
    sel.innerHTML = '<option value="">Todos os artigos</option>' +
      artigos.map((a) => `<option value="${esc(a)}">${esc(a)}</option>`).join("");
    if (artigos.indexOf(atual) !== -1) sel.value = atual;

    $("cabecalhoTabela").innerHTML =
      '<th>Nível</th>' +
      COLUNAS.map((c) => `<th class="${c.direita ? "direita" : ""}">${esc(c.titulo)}</th>`).join("") +
      "<th>Situação</th>";

    const linhas = linhasFiltradas();
    $("legendaTabela").textContent =
      estado.cenario === "negociacao"
        ? "JTD = valor × fator de perda (art. 4º c/c art. 6º); RWA = 12,5 × RW × JTD (art. 3º)"
        : "RWA = exposição × FPR (art. 2º da Resolução BCB nº 229/2022)";
    $("contadorLinhas").textContent =
      linhas.length + " de " + dados.linhas.length + " ativo(s)";

    $("corpoTabela").innerHTML = linhas.map((l) => {
      const pendente = (l.faltantes || []).length > 0;
      const classe = l.residual ? "linha-critica" : (pendente ? "linha-pendente" : "");
      const drc = estado.cenario === "negociacao" && l.fator_perda !== null
        ? `<span class="base-legal">FP ${pct(l.fator_perda, 0)} (${esc(l.artigo_fator_perda)}) ·
           JTD ${moedaCurta(l.jtd)}</span>` : "";
      const situacao = [
        ...(l.faltantes || []).map((f) => `<span class="pendencia-chip">${esc(f)}</span>`),
        ...(l.residual ? ['<span class="pendencia-chip">não identificado</span>'] : []),
      ].join("") || '<span class="etiqueta fpr-baixo">enquadrado</span>';

      return `<tr class="${classe}">
        <td><span class="nivel-marca">N${l.nivel}</span></td>
        <td>${esc(l.fundo_nome)}<span class="base-legal">${esc(l.fundo_cnpj_formatado)} ·
          ${esc(l.fundo_categoria || "—")}</span></td>
        <td>${esc(l.ativo)}<span class="base-legal">${esc(l.tipo_aplicacao || "")}${
          l.emissor ? " · " + esc(l.emissor) : ""}</span></td>
        <td class="direita">${moeda(l.valor)}</td>
        <td class="direita"><span class="etiqueta ${classeFator(l.fator)}">${esc(l.fator_pct)}</span>${drc}</td>
        <td><span class="artigo">${esc(l.artigo)}</span>
          <span class="base-legal">${esc(l.resolucao)}</span>
          <span class="base-legal">${esc(String(l.descricao_regra).slice(0, 190))}</span></td>
        <td class="direita">${moeda(l.rwa)}</td>
        <td class="direita">${moeda(l.capital)}</td>
        <td>${situacao}</td>
      </tr>`;
    }).join("");

    const somaExp = linhas.reduce((a, l) => a + l.valor, 0);
    const somaRwa = linhas.reduce((a, l) => a + l.rwa, 0);
    const somaCap = linhas.reduce((a, l) => a + l.capital, 0);
    $("rodapeTabela").innerHTML = `<tr>
      <td colspan="3">Somatório${linhas.length !== dados.linhas.length ? " (filtrado)" : ""}</td>
      <td class="direita">${moeda(somaExp)}</td>
      <td class="direita">${pct(somaExp ? somaRwa / somaExp : 0)}</td>
      <td>${dados.resumo.teto_aplicado ? "Teto do art. 59, § 3º aplicado ao total" : ""}</td>
      <td class="direita">${moeda(somaRwa)}</td>
      <td class="direita">${moeda(somaCap)}</td>
      <td></td></tr>`;
  }

  // ----------------------------------------------------------------- eventos

  function ligar() {
    $("dataPesquisa").value = new Date().toISOString().slice(0, 10);

    $("btnCarregar").addEventListener("click", carregarBase);
    $("btnAnalisar").addEventListener("click", analisar);

    $("btnDemo").addEventListener("click", async () => {
      try {
        await api("/api/demo", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" });
        await carregarStatus();
        $("busca").value = "RISK DATA DEMO MULTIMERCADO FIC FIM";
        $("cnpjSelecionado").value = "11111111000191";
        $("dataPesquisa").value = "2026-08-31";
        if ($("dataPortfolio")) $("dataPortfolio").value = "2026-08-31";
        $("valorPosicao").value = "100000000";
        $("resumoBase").innerHTML = alerta("", "ok", "Carteira de demonstração carregada. ",
          "Estrutura de três níveis com um fundo sem composição publicada, para exercitar " +
          "as travas dos arts. 17, § 8º, 18, § 5º e 59, II. Clique em “Gerar relatório”.");
      } catch (e) {
        $("resumoBase").innerHTML = alerta("", "critico", "Falha ao carregar a demonstração. ", e.message);
      }
    });

    $("btnAlternarBase").addEventListener("click", () => {
      const corpo = $("corpoBase");
      const oculto = corpo.classList.toggle("oculto");
      $("btnAlternarBase").textContent = oculto ? "Mostrar" : "Ocultar";
    });

    document.querySelectorAll(".aba").forEach((b) =>
      b.addEventListener("click", () => {
        estado.cenario = b.dataset.cenario;
        desenhar();
      }));

    ["filtroTexto", "filtroArtigo", "filtroPendentes"].forEach((id) =>
      $(id).addEventListener("input", desenharTabela));

    $("btnCsv").addEventListener("click", () => exportar("csv"));
    $("btnXml").addEventListener("click", () => exportar("xml"));
    $("btnImprimir").addEventListener("click", () => window.print());

    ligarBusca();
    carregarStatus();
  }

  function exportar(formato) {
    if (!estado.relatorio) return;
    const url = "/api/exportar?id=" + encodeURIComponent(estado.relatorio.id) +
      "&formato=" + formato + "&cenario=" + estado.cenario;
    const link = document.createElement("a");
    link.href = url;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  }

  // Utilitários compartilhados com o módulo de portfólio e checkpoint.
  window.RiskData = {
    api: api, moeda: moeda, moedaCurta: moedaCurta, pct: pct, esc: esc,
    alerta: alerta, formatarCnpj: formatarCnpj, classeFator: classeFator,
  };

  if (document.readyState === "loading")
    document.addEventListener("DOMContentLoaded", ligar);
  else ligar();
})();

/* ==========================================================================
   Portfólio de Cotas e Checkpoint
   ========================================================================== */
(function () {
  "use strict";

  var U = window.RiskData;
  var $ = function (id) { return document.getElementById(id); };

  var estado = {
    posicoes: [],
    importacao: null,
    resultado: null,
    checkpoint: null,
    filtroFundo: "",
    filtroTexto: "",
    somentePendentes: false,
  };

  /* ---------------------------------------------------------- navegação */

  function trocarVisao(nome) {
    ["consulta", "portfolio", "checkpoint"].forEach(function (v) {
      var alvo = $("visao" + v.charAt(0).toUpperCase() + v.slice(1));
      if (alvo) alvo.classList.toggle("oculto", v !== nome);
    });
    document.querySelectorAll(".nav-item").forEach(function (b) {
      b.classList.toggle("ativa", b.dataset.visao === nome);
    });
    if (nome === "checkpoint" && !estado.checkpoint) carregarCheckpoint();
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  /* ------------------------------------------------------- importação */

  function ligarZonaSolta() {
    var zona = $("zonaSolta");
    var campo = $("arquivoPortfolio");
    if (!zona || !campo) return;

    zona.addEventListener("click", function () { campo.click(); });
    zona.addEventListener("keydown", function (ev) {
      if (ev.key === "Enter" || ev.key === " ") { ev.preventDefault(); campo.click(); }
    });
    campo.addEventListener("change", function () {
      if (campo.files && campo.files[0]) enviarArquivo(campo.files[0]);
    });

    ["dragenter", "dragover"].forEach(function (evento) {
      zona.addEventListener(evento, function (ev) {
        ev.preventDefault(); ev.stopPropagation();
        zona.classList.add("sobre");
      });
    });
    ["dragleave", "drop"].forEach(function (evento) {
      zona.addEventListener(evento, function (ev) {
        ev.preventDefault(); ev.stopPropagation();
        zona.classList.remove("sobre");
      });
    });
    zona.addEventListener("drop", function (ev) {
      var arquivos = ev.dataTransfer && ev.dataTransfer.files;
      if (arquivos && arquivos[0]) enviarArquivo(arquivos[0]);
    });
  }

  function lerComoBase64(arquivo) {
    return new Promise(function (resolver, rejeitar) {
      var leitor = new FileReader();
      leitor.onload = function () {
        var texto = String(leitor.result || "");
        resolver(texto.slice(texto.indexOf(",") + 1));
      };
      leitor.onerror = function () { rejeitar(new Error("Falha ao ler o arquivo.")); };
      leitor.readAsDataURL(arquivo);
    });
  }

  async function enviarArquivo(arquivo) {
    var zona = $("zonaSolta");
    $("infoImportacao").innerHTML = "";
    $("previaPosicoes").innerHTML = "";
    $("zonaTitulo").textContent = "Lendo " + arquivo.name + "…";
    zona.classList.remove("carregado");

    try {
      var conteudo = await lerComoBase64(arquivo);
      var resposta = await U.api("/api/portfolio/importar", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ arquivo: arquivo.name, conteudo: conteudo }),
      });
      estado.importacao = resposta;
      estado.posicoes = resposta.posicoes || [];
      zona.classList.add("carregado");
      $("zonaTitulo").textContent = arquivo.name;
      $("zonaDetalhe").textContent =
        estado.posicoes.length + " posição(ões) lida(s) — clique para trocar o arquivo";
      desenharImportacao();
      $("cartaoCenarioPortfolio").classList.remove("oculto");
    } catch (e) {
      zona.classList.remove("carregado");
      $("zonaTitulo").textContent = "Arraste a planilha aqui";
      $("zonaDetalhe").textContent =
        "ou clique para escolher — .xlsx, .xlsm ou .csv";
      $("infoImportacao").innerHTML = U.alerta("", "critico",
        "Não foi possível importar a planilha. ", e.message);
    }
  }

  function desenharImportacao() {
    var d = estado.importacao.diagnostico;
    var reconhecidas = Object.keys(d.colunas_reconhecidas).map(function (k) {
      return k + " → “" + d.colunas_reconhecidas[k] + "”";
    }).join("; ");

    var html = U.alerta("", "ok", "Planilha lida. ",
      d.posicoes_lidas + " posição(ões), somando " +
      U.moeda(d.total_informado) + ". Cabeçalho na linha " + d.linha_cabecalho +
      ". Colunas reconhecidas: " + reconhecidas + ".");

    if (d.colunas_ausentes && d.colunas_ausentes.length) {
      html += U.alerta("", "info", "Colunas não informadas: " +
        d.colunas_ausentes.join(", ") + ". ",
        d.colunas_ausentes.indexOf("valor") !== -1
          ? "Sem o valor da posição, a carteira de cada fundo será analisada " +
            "integralmente, sem a proporção do art. 16 da Resolução BCB nº 229/2022."
          : "Isso não impede o cálculo.");
    }
    if (d.linhas_descartadas) {
      html += U.alerta("", "alerta", d.linhas_descartadas +
        " linha(s) descartada(s). ", "Valor de posição ausente ou não positivo.");
    }
    $("infoImportacao").innerHTML = html;

    var avisadas = estado.posicoes.filter(function (p) { return p.avisos.length; });
    $("previaPosicoes").innerHTML =
      '<div class="envolve-tabela" style="margin-top:13px"><table>' +
      "<thead><tr><th>Linha</th><th>Nome informado</th><th>CNPJ</th>" +
      '<th class="direita">Valor</th><th>Situação</th></tr></thead><tbody>' +
      estado.posicoes.map(function (p) {
        return "<tr" + (p.avisos.length ? ' class="linha-pendente"' : "") + ">" +
          '<td class="direita">' + p.linha_origem + "</td>" +
          "<td>" + U.esc(p.nome || "—") + "</td>" +
          "<td>" + U.esc(p.cnpj_formatado || "—") + "</td>" +
          '<td class="direita">' + (p.valor === null ? "carteira integral" : U.moeda(p.valor)) + "</td>" +
          "<td>" + (p.avisos.map(function (a) {
            return '<span class="pendencia-chip">' + U.esc(a) + "</span>";
          }).join("") || '<span class="etiqueta fpr-baixo">pronta</span>') + "</td></tr>";
      }).join("") + "</tbody></table></div>" +
      (avisadas.length ? "" : "");
  }

  /* ----------------------------------------------------------- cálculo */

  async function calcular() {
    var botao = $("btnCalcularPortfolio");
    $("erroPortfolio").innerHTML = "";
    botao.disabled = true;
    botao.innerHTML = '<span class="carregando"></span> Abrindo as carteiras…';
    try {
      var cenario = document.querySelector(
        'input[name="cenarioPortfolio"]:checked').value;
      var resultado = await U.api("/api/portfolio/calcular", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          posicoes: estado.posicoes,
          cenario: cenario,
          data: $("dataPortfolio").value,
          profundidade: $("profundidadePortfolio").value,
          info_publica: $("infoPublicaPortfolio").checked,
          acp: Number($("acpPortfolio").value),
          metodo_cva: $("metodoCvaPortfolio").value,
          metodo_ccr: $("metodoCcrPortfolio").value,
        }),
      });
      estado.resultado = resultado;
      estado.checkpoint = resultado.checkpoint;
      $("resultadoPortfolio").classList.remove("oculto");
      desenharResultado();
      desenharCheckpoint();
      $("resultadoPortfolio").scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (e) {
      $("erroPortfolio").innerHTML = U.alerta("", "critico",
        "Não foi possível calcular o portfólio. ", e.message);
    } finally {
      botao.disabled = false;
      botao.textContent = "Calcular portfólio";
    }
  }

  /* ---------------------------------------------------------- resultado */

  function desenharResultado() {
    var r = estado.resultado, s = r.resumo, cva = r.cva || {};
    $("tituloPortfolio").textContent = "Resumo do portfólio — " + s.rotulo;

    $("indicadoresPortfolio").innerHTML = [
      { k: "Fundos no portfólio", v: String(s.qtd_fundos),
        c: s.qtd_posicoes + " posição(ões) informada(s)", cl: "" },
      { k: "Fundos abertos", v: String(s.qtd_fundos_abertos),
        c: s.qtd_ativos_finais + " ativos finais, " + s.profundidade_maxima + " nível(is)", cl: "" },
      { k: "Exposição total", v: U.moedaCurta(s.exposicao_total),
        c: U.moeda(s.exposicao_total), cl: "" },
      { k: "RWA da parcela", v: U.moedaCurta(s.rwa_total),
        c: U.moeda(s.rwa_total), cl: "" },
      { k: "RWA CVA", v: U.moedaCurta(s.rwa_cva),
        c: cva.calculavel ? "Res. BCB nº 291/2023" : "não apurável", cl: "" },
      { k: "RWA com CVA", v: U.moedaCurta(s.rwa_com_cva),
        c: "capital " + U.moedaCurta(s.capital_minimo), cl: "destaque" },
      { k: "FPR médio ponderado", v: U.pct(s.fpr_medio), c: "RWA ÷ exposição", cl: "" },
      { k: "Com pendência de dados", v: String(s.qtd_pendencias),
        c: U.moedaCurta(s.valor_pendente) + " de exposição",
        cl: s.valor_pendente > 0 ? "aviso" : "" },
    ].map(function (i) {
      return '<div class="indicador ' + i.cl + '"><div class="rotulo">' + U.esc(i.k) +
        '</div><div class="valor">' + U.esc(i.v) + '</div><div class="complemento">' +
        U.esc(i.c) + "</div></div>";
    }).join("");

    var avisos = "";
    if (s.qtd_nao_processadas) {
      avisos += U.alerta("", "alerta", s.qtd_nao_processadas +
        " posição(ões) não foram processadas. ",
        "Os motivos estão detalhados na seção de dados faltantes, no fim desta página.");
    }
    avisos += U.alerta("", "info", "Escopo do cálculo. ",
      s.cenario === "negociacao"
        ? "O RWA da parcela é o RWA DRC (Resolução BCB nº 313/2023). A parcela RWA CVA " +
          "é apurada à parte, agregada por contraparte para todo o portfólio " +
          "(Resolução BCB nº 291/2023, art. 2º). O risco de mercado das posições corre " +
          "pela parcela RWA MPAD, que não é calculada aqui."
        : "O RWA da parcela é o RWA CPAD (Resolução BCB nº 229/2022, art. 2º), com cada " +
          "fundo aberto por transparência na forma dos arts. 16 a 18. A parcela RWA CVA " +
          "é apurada à parte, agregada por contraparte para todo o portfólio.");
    $("avisosPortfolio").innerHTML = avisos;

    desenharBarras("rwaPorTipo", r.rwa_por_tipo);
    desenharTops();
    desenharTabelaPortfolio();
    desenharPendenciasPortfolio();
  }

  function desenharBarras(destino, grupos) {
    if (!grupos || !grupos.length) { $(destino).innerHTML = ""; return; }
    var maior = Math.max.apply(null, grupos.map(function (g) { return g.rwa; })) || 1;
    $(destino).innerHTML = grupos.map(function (g) {
      return '<div class="barra-grupo"><div class="barra-rotulo">' +
        "<span><strong>" + U.esc(g.chave) + "</strong> — " + g.qtd +
        " ativo(s), FPR médio " + U.pct(g.fpr_medio) + '</span><span class="peso">' +
        U.moeda(g.rwa) + " &nbsp;(" + U.pct(g.participacao_rwa) + ")</span></div>" +
        '<div class="barra-trilha"><div class="barra-preenchida" style="width:' +
        (g.rwa / maior * 100).toFixed(2) + '%"></div></div></div>';
    }).join("");
  }

  function tabelaTop(titulo, fundos, colunaValor) {
    return '<h3 style="font-size:13px;margin:4px 0 9px">' + U.esc(titulo) + "</h3>" +
      '<div class="envolve-tabela" style="margin-bottom:18px"><table><thead><tr>' +
      "<th>Fundo</th><th>CNPJ</th><th>Categoria</th>" +
      '<th class="direita">Exposição</th><th class="direita">RWA</th>' +
      '<th class="direita">FPR médio</th><th class="direita">' +
      (colunaValor === "rwa" ? "% do RWA" : "% da exposição") +
      "</th></tr></thead><tbody>" +
      fundos.map(function (f) {
        return "<tr><td>" + U.esc(f.nome) + "</td><td>" + U.esc(f.cnpj_formatado) +
          "</td><td>" + U.esc(f.categoria || "—") + "</td>" +
          '<td class="direita">' + U.moeda(f.exposicao) + "</td>" +
          '<td class="direita">' + U.moeda(f.rwa) + "</td>" +
          '<td class="direita"><span class="etiqueta ' + U.classeFator(f.fpr_medio) +
          '">' + U.pct(f.fpr_medio) + "</span></td>" +
          '<td class="direita">' + U.pct(colunaValor === "rwa"
            ? f.participacao_rwa : f.participacao_exposicao) + "</td></tr>";
      }).join("") + "</tbody></table></div>";
  }

  function desenharTops() {
    var r = estado.resultado;
    $("topFundos").innerHTML =
      tabelaTop("Top 5 fundos por exposição", r.top_fundos_exposicao, "exposicao") +
      tabelaTop("Top 5 fundos por RWA gerado", r.top_fundos_rwa, "rwa");
  }

  function linhasPortfolio() {
    var r = estado.resultado;
    if (!r) return [];
    var saida = [];
    r.itens.forEach(function (item) {
      if (!item.encontrado) return;
      if (estado.filtroFundo && item.fundo_cnpj !== estado.filtroFundo) return;
      item.linhas.forEach(function (l) {
        if (estado.somentePendentes && !(l.pendencias && l.pendencias.length)) return;
        if (estado.filtroTexto) {
          var alvo = [l.nome, l.emissor, l.tipo_aplicacao, item.fundo_nome]
            .join(" ").toLowerCase();
          if (alvo.indexOf(estado.filtroTexto) === -1) return;
        }
        var copia = Object.assign({}, l);
        copia.fundo_topo = item.fundo_nome;
        saida.push(copia);
      });
    });
    return saida;
  }

  function desenharTabelaPortfolio() {
    var r = estado.resultado;
    var seletor = $("filtroFundoPortfolio");
    if (seletor.options.length <= 1) {
      r.itens.filter(function (i) { return i.encontrado; }).forEach(function (i) {
        var o = document.createElement("option");
        o.value = i.fundo_cnpj;
        o.textContent = i.fundo_nome;
        seletor.appendChild(o);
      });
    }

    $("cabecalhoPortfolio").innerHTML =
      "<th>Fundo do portfólio</th><th>Nível</th><th>Estrutura</th>" +
      '<th class="direita">Valor</th><th class="direita">' +
      (r.resumo.cenario === "negociacao" ? "RW" : "FPR") + "</th>" +
      "<th>Base normativa</th>" +
      '<th class="direita">RWA</th><th class="direita">Capital</th><th>Situação</th>';

    var linhas = linhasPortfolio();
    $("contadorPortfolio").textContent = linhas.length + " linha(s)";

    $("corpoPortfolio").innerHTML = linhas.map(function (l) {
      var fundo = l.tipo === "FUNDO";
      var pend = (l.pendencias || []).length > 0;
      var classes = fundo ? "linha-fundo" : (pend ? "linha-pendente" : "");
      var situacao = fundo
        ? '<span class="etiqueta fpr-medio">' + (l.nivel === 0 ? "posição do portfólio"
            : "cota aberta") + "</span>"
        : ((l.pendencias || []).map(function (p) {
            return '<span class="pendencia-chip">' + U.esc(p) + "</span>";
          }).join("") || '<span class="etiqueta fpr-baixo">enquadrado</span>');

      return '<tr class="' + classes + '">' +
        "<td>" + U.esc(l.fundo_topo) + "</td>" +
        '<td><span class="nivel-marca">N' + l.nivel + "</span></td>" +
        '<td class="estrutura">' + U.esc(l.estrutura) +
          (fundo && l.cnpj_formatado ? '<span class="base-legal">' +
            U.esc(l.cnpj_formatado) + (l.categoria ? " · " + U.esc(l.categoria) : "") +
            "</span>" : "") +
          (!fundo && (l.tipo_aplicacao || l.emissor) ? '<span class="base-legal">' +
            U.esc(l.tipo_aplicacao || "") + (l.emissor ? " · " + U.esc(l.emissor) : "") +
            "</span>" : "") + "</td>" +
        '<td class="direita">' + (l.valor === null ? "—" : U.moeda(l.valor)) + "</td>" +
        '<td class="direita">' + (l.fator === null || l.fator === undefined ? "—" :
          '<span class="etiqueta ' + U.classeFator(l.fator) + '">' +
          U.esc(l.fator_pct) + "</span>") + "</td>" +
        "<td>" + (l.artigo ? '<span class="artigo">' + U.esc(l.artigo) +
          '</span><span class="base-legal">' + U.esc(l.resolucao) + "</span>" +
          (l.descricao_regra ? '<span class="base-legal resumo-regra">' +
            U.esc(String(l.descricao_regra).slice(0, 90)) +
            (String(l.descricao_regra).length > 90 ? "…" : "") + "</span>" : "")
          : '<span class="base-legal">soma dos ativos abaixo</span>') + "</td>" +
        '<td class="direita">' + U.moeda(l.rwa) + "</td>" +
        '<td class="direita">' + U.moeda(l.capital) + "</td>" +
        "<td>" + situacao + "</td></tr>";
    }).join("");
  }

  function desenharPendenciasPortfolio() {
    var r = estado.resultado;
    var html = "";

    if (r.nao_processadas && r.nao_processadas.length) {
      html += '<h3 style="font-size:13px;margin:0 0 9px">Posições não processadas</h3>' +
        '<div class="envolve-tabela" style="margin-bottom:18px"><table><thead><tr>' +
        "<th>Linha do arquivo</th><th>Nome informado</th><th>CNPJ informado</th>" +
        "<th>Motivo</th></tr></thead><tbody>" +
        r.nao_processadas.map(function (n) {
          return '<tr class="linha-critica"><td class="direita">' + n.linha + "</td>" +
            "<td>" + U.esc(n.nome || "—") + "</td><td>" +
            U.esc(n.cnpj ? U.formatarCnpj(n.cnpj) : "—") + "</td>" +
            "<td>" + U.esc(n.motivo) + "</td></tr>";
        }).join("") + "</tbody></table></div>";
    }

    if (r.pendencias && r.pendencias.length) {
      html += '<h3 style="font-size:13px;margin:0 0 9px">Dados faltantes</h3>' +
        U.alerta("", "alerta", "Enquanto o dado não é fornecido, o tratamento " +
          "conservador do normativo é aplicado. ",
          "Alimente a planilha de enriquecimento para eliminar estas pendências.") +
        '<div class="envolve-tabela" style="margin-top:12px"><table><thead><tr>' +
        "<th>Dado faltante</th><th class='direita'>Ocorrências</th>" +
        "<th class='direita'>Exposição afetada</th></tr></thead><tbody>" +
        r.pendencias.map(function (p) {
          return "<tr><td>" + U.esc(p.descricao) + '</td><td class="direita">' +
            p.ocorrencias + '</td><td class="direita">' +
            U.moeda(p.valor_afetado) + "</td></tr>";
        }).join("") + "</tbody></table></div>";
    }

    if (!html) {
      html = U.alerta("", "ok", "Nenhuma pendência. ",
        "Todas as posições foram processadas e todos os ativos finais enquadrados.");
    }
    $("pendPortfolio").innerHTML = html;
  }

  /* --------------------------------------------------------- checkpoint */

  async function carregarCheckpoint() {
    try {
      estado.checkpoint = await U.api("/api/checkpoint");
      desenharCheckpoint();
    } catch (e) {
      $("corpoCheckpoint").innerHTML = U.alerta("", "critico",
        "Não foi possível carregar o checkpoint. ", e.message);
    }
  }

  function desenharCheckpoint() {
    var c = estado.checkpoint;
    if (!c) return;

    $("resumoCheckpoint").innerHTML =
      '<div class="grade-resumo">' + [
        { k: "Parâmetros no motor", v: String(c.total), c: "todos listados abaixo" },
        { k: "Com base normativa", v: String(c.com_base_legal),
          c: "resolução e artigo identificados" },
        { k: "Sem base normativa", v: String(c.sem_base_legal),
          c: "operacionais ou de entrada de dados" },
        { k: "Configuráveis", v: String(c.configuraveis),
          c: "definidos na consulta, não pelo normativo" },
      ].map(function (i) {
        return '<div class="indicador"><div class="rotulo">' + U.esc(i.k) +
          '</div><div class="valor">' + U.esc(i.v) + '</div><div class="complemento">' +
          U.esc(i.c) + "</div></div>";
      }).join("") + "</div>" +
      U.alerta("", "info", "Para conferência contra a parametrização da instituição. ",
        "Cada linha traz o valor aplicado pelo Risk Data e o dispositivo que o " +
        "originou. Os parâmetros sem base normativa são decisões operacionais do " +
        "sistema ou dados que precisam vir de fora da CDA — é onde a divergência " +
        "costuma aparecer.");

    var seletor = $("filtroSecaoCheckpoint");
    if (seletor.options.length <= 1) {
      c.secoes.forEach(function (s) {
        var o = document.createElement("option");
        o.value = s.secao; o.textContent = s.secao;
        seletor.appendChild(o);
      });
    }
    filtrarCheckpoint();
  }

  function filtrarCheckpoint() {
    var c = estado.checkpoint;
    if (!c) return;
    var termo = ($("filtroCheckpoint").value || "").toLowerCase().trim();
    var secaoAlvo = $("filtroSecaoCheckpoint").value;
    var semNorma = $("filtroSemNorma").checked;

    var total = 0;
    var html = c.secoes.map(function (secao) {
      if (secaoAlvo && secao.secao !== secaoAlvo) return "";
      var parametros = secao.parametros.filter(function (p) {
        if (semNorma && p.resolucao) return false;
        if (!termo) return true;
        return [p.nome, p.artigo, p.resolucao, p.observacao, String(p.valor_exibicao)]
          .join(" ").toLowerCase().indexOf(termo) !== -1;
      });
      if (!parametros.length) return "";
      total += parametros.length;

      return '<div class="secao-checkpoint"><h3>' + U.esc(secao.secao) +
        "<span>" + parametros.length + " parâmetro(s)</span></h3>" +
        '<div class="envolve-tabela"><table><thead><tr>' +
        "<th>Parâmetro</th><th>Valor aplicado</th><th>Resolução</th><th>Artigo</th>" +
        "<th>Observação</th></tr></thead><tbody>" +
        parametros.map(function (p) {
          return "<tr" + (p.resolucao ? "" : ' class="linha-pendente"') + ">" +
            "<td>" + U.esc(p.nome) +
              (p.configuravel ? ' <span class="marca-config">configurável</span>' : "") +
              (p.resolucao ? "" : ' <span class="marca-sem-norma">sem base normativa</span>') +
              ((p.requer && p.requer.length)
                ? '<span class="base-legal">exige: ' +
                  U.esc(p.requer.join("; ")) + "</span>" : "") + "</td>" +
            '<td class="valor-param">' + U.esc(p.valor_exibicao) + "</td>" +
            "<td>" + U.esc(p.resolucao || "—") + "</td>" +
            '<td><span class="artigo">' + U.esc(p.artigo || "—") + "</span></td>" +
            '<td class="obs-param">' + U.esc(p.observacao || "") + "</td></tr>";
        }).join("") + "</tbody></table></div></div>";
    }).join("");

    $("contadorCheckpoint").textContent = total + " de " + c.total + " parâmetros";
    $("corpoCheckpoint").innerHTML = html ||
      '<p class="vazio">Nenhum parâmetro corresponde ao filtro.</p>';
  }

  function exportarCheckpointCsv() {
    var c = estado.checkpoint;
    if (!c) return;
    var linhas = [["Secao", "Parametro", "Valor aplicado", "Resolucao", "Artigo",
                   "Configuravel", "Dados exigidos", "Observacao"]];
    c.secoes.forEach(function (s) {
      s.parametros.forEach(function (p) {
        linhas.push([s.secao, p.nome, p.valor_exibicao, p.resolucao || "",
                     p.artigo || "", p.configuravel ? "Sim" : "Nao",
                     (p.requer || []).join("; "), p.observacao || ""]);
      });
    });
    var csv = "﻿" + linhas.map(function (linha) {
      return linha.map(function (celula) {
        var texto = String(celula === null || celula === undefined ? "" : celula);
        return /[;"\n\r]/.test(texto) ? '"' + texto.replace(/"/g, '""') + '"' : texto;
      }).join(";");
    }).join("\r\n");

    var blob = new Blob([csv], { type: "text/csv;charset=utf-8" });
    var url = URL.createObjectURL(blob);
    var link = document.createElement("a");
    link.href = url;
    link.download = "RiskData_checkpoint_parametros.csv";
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
  }

  /* ------------------------------------------------------------ eventos */

  function ligarPortfolio() {
    var hoje = new Date().toISOString().slice(0, 10);
    if ($("dataPortfolio")) $("dataPortfolio").value = hoje;

    document.querySelectorAll(".nav-item").forEach(function (b) {
      b.addEventListener("click", function () { trocarVisao(b.dataset.visao); });
    });

    ligarZonaSolta();

    document.querySelectorAll('input[name="cenarioPortfolio"]').forEach(function (r) {
      r.addEventListener("change", function () {
        document.querySelectorAll(".escolha").forEach(function (e) {
          var entrada = e.querySelector("input");
          e.classList.toggle("marcada", entrada && entrada.checked);
        });
      });
    });

    $("btnCalcularPortfolio").addEventListener("click", calcular);

    $("filtroFundoPortfolio").addEventListener("change", function () {
      estado.filtroFundo = this.value; desenharTabelaPortfolio();
    });
    $("filtroTextoPortfolio").addEventListener("input", function () {
      estado.filtroTexto = (this.value || "").toLowerCase().trim();
      desenharTabelaPortfolio();
    });
    $("filtroPendPortfolio").addEventListener("change", function () {
      estado.somentePendentes = this.checked; desenharTabelaPortfolio();
    });

    $("btnPortCsv").addEventListener("click", function () { exportarPortfolio("csv"); });
    $("btnPortXlsx").addEventListener("click", function () { exportarPortfolio("xlsx"); });
    $("btnPortImprimir").addEventListener("click", function () { window.print(); });

    ["filtroCheckpoint", "filtroSecaoCheckpoint", "filtroSemNorma"].forEach(function (id) {
      var alvo = $(id);
      if (alvo) alvo.addEventListener("input", filtrarCheckpoint);
      if (alvo) alvo.addEventListener("change", filtrarCheckpoint);
    });
    $("btnCheckCsv").addEventListener("click", exportarCheckpointCsv);
    $("btnCheckImprimir").addEventListener("click", function () { window.print(); });
  }

  function exportarPortfolio(formato) {
    if (!estado.resultado) return;
    var link = document.createElement("a");
    link.href = "/api/portfolio/exportar?id=" +
      encodeURIComponent(estado.resultado.id) + "&formato=" + formato;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  }

  if (document.readyState === "loading")
    document.addEventListener("DOMContentLoaded", ligarPortfolio);
  else ligarPortfolio();
})();
