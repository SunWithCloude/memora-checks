"use strict";
(() => {
  const $ = id => document.getElementById(id);
  const put = (id, text) => { $(id).textContent = text; };
  const el = (tag, name, text) => {
    const element = document.createElement(tag);
    if (name) element.className = name;
    if (text !== undefined) element.textContent = text;
    return element;
  };
  const page = "https://danielfullsite.github.io/memora-checks/cutoff/";
  const hash = () => "#" + lang + "/" + k + "/" + mode;
  let lang, k, mode, result, generation = 0;
  const t = (en, es) => lang === "es" ? es : en;

  function readState() {
    const m = /^#(en|es)(?:\/(10|[1-9])(?:\/(out|in))?)?$/.exec(location.hash);
    lang = m ? m[1] : navigator.language.startsWith("es") ? "es" : "en";
    k = Number(m?.[2] || 6);
    mode = m?.[3] || "out";
    render();
  }
  function update() {
    history.replaceState(null, "", hash());
    render();
  }
  function compare() {
    let common = 0, missing = 0, lower = 0;
    const lost = [], gained = [];
    for (const row of rankings) {
      const [, , a, b] = row;
      const before = a !== null && a <= k;
      const after = b !== null && b <= k;
      if (before && after) {
        common++;
        if (a < b) lower++;
      } else if (before) lost.push(row);
      else if (after) gained.push(row);
      else missing++;
    }
    return {common, missing, lower, lost, gained,
      before: common + lost.length, after: common + gained.length};
  }

  // Ten rank columns plus a wider final column for sources absent from the saved ten.
  const position = n => 100 * (n === null ? 10.725 : n - 0.5) / 11.45;
  function point([question, doc, a, b]) {
    const item = el("div", "point");
    const q = el("div", "q");
    const label = el("span", "", question);
    label.lang = "en";
    const meta = el("span", "source", doc + "   ·   ");
    const rank = n => n ?? t("not in top 10", "fuera de los 10");
    meta.append(el("strong", "", rank(a) + " → " + rank(b)));
    q.append(label, meta);
    const plot = el("div", "positions plot");
    plot.setAttribute("aria-hidden", "true");
    for (let i = 0; i < 11; ++i) plot.append(el("i"));
    const track = el("span", "path");
    track.style.left = Math.min(position(a),position(b)) + "%";
    track.style.width = Math.abs(position(a) - position(b)) + "%";
    plot.append(track);
    for (const [n, style] of [[a, "marker"], [b, "marker dest"]]) {
      const mark = el("span", style, n ?? "–");
      mark.style.left = position(n) + "%";
      plot.append(mark);
    }
    item.append(q, plot);
    return item;
  }

  function render() {
    generation++;
    put("notice", "");
    $("manual").hidden = true;
    $("manual").value = "";
    document.documentElement.lang = lang;
    document.querySelector("nav").setAttribute("aria-label", t("Language","Idioma"));
    for (const id of ["en","es","in","out"]) {
      $(id).setAttribute("aria-pressed", String(id === lang || id === mode));
    }
    const {common, missing, lower, lost, gained, before, after} = compare();
    const diff = after - before, changes = lost.length + gained.length;
    const size = Math.abs(diff);
    const hits = t(size === 1 ? "hit" : "hits", size === 1 ? "acierto" : "aciertos");
    const delta = diff === 0 ? t("Same score.", "Mismo puntaje.") :
      t(size + (diff > 0 ? " more " : " fewer ") + hits + ".",
        size + " " + hits + (diff > 0 ? " más." : " menos."));
    const flips = t(changes + " different outcomes.", changes + " resultados distintos.");
    put("delta", delta);
    put("flips", flips);
    document.title = delta + " " + flips + " · Memora Checks";
    const cutoff = k === 1 ? t("first", "en primer lugar") :
      t("in the top " + k, "entre los primeros " + k + " resultados");
    put("intro", t(
      "We tested 300 questions before and after a full-text search upgrade. A hit means the expected paragraph ranked " + cutoff + ".",
      "Probamos 300 preguntas antes y después de actualizar la búsqueda de texto. Hay un acierto si el párrafo esperado aparece " + cutoff + "."
    ));
    put("a", before); put("b", after);
    put("old", t("Before","Antes")); put("new", t("After","Después"));
    put("lost", t("− " + lost.length + " lost", "− " + lost.length + " pérdidas"));
    put("gained", t("+ " + gained.length + " gained", "+ " + gained.length + " mejoras"));
    put("steady", t(common + " hits in both · " + missing + " misses in both",
      common + " aciertos en ambas · " + missing + " fallos en ambas"));
    put("klabel", t("Results per question","Resultados por pregunta"));
    put("limit", k); $("k").value = String(k);
    put("move", t("Drag to change the cutoff", "Desliza para cambiar el límite"));
    put("changes", t("Which questions changed?", "¿Qué preguntas cambiaron?"));
    put("out", t("Lost", "Pérdidas") + " · " + lost.length);
    put("in", t("Gained", "Mejoras") + " · " + gained.length);
    put("help", t("Rank before → after. The filled dot shows the new position. The line marks your cutoff.",
      "Posición antes → después. El punto de color indica la posición nueva y la línea marca el límite."));
    put("col", t("Question / expected paragraph", "Pregunta / párrafo esperado"));
    const sheet = document.querySelector(".sheet");
    sheet.dataset.mode = mode;
    sheet.style.setProperty("--shade", (100 * k / 11.45) + "%");
    $("numbers").replaceChildren(...Array.from({length:11},(_,i) =>
      el("span", i < k ? "active" : "", i === 10 ? t("Out","Fuera") : i + 1)));
    $("rows").replaceChildren(...(mode === "in" ? gained : lost).map(point));
    put("lower", t(
      lower + " other questions kept the expected paragraph within the cutoff at a lower rank. A dash means it was absent from the ten saved results.",
      "En otras " + lower + " preguntas el párrafo bajó de posición sin salir del límite. Un guion indica que faltó entre los diez resultados guardados."
    ));
    $("repo").setAttribute("aria-label", t("Memora Checks on GitHub", "Memora Checks en GitHub"));
    put("own", t("Test my own question ↗","Probar mi pregunta ↗"));
    put("share", t("Copy result","Copiar resultado"));
    put("next",t("Which loss would stop your release?", "¿Qué pérdida frenaría tu lanzamiento?"));
    put("explain", t(
      "Pick one question your customers rely on. Use aliases for the sources, compare your two rankings and set k to what your app actually reads. Save the pair privately. On the next change, check whether the same source returns.",
      "Elige una pregunta clave para tus clientes. Usa alias para las fuentes, compara tus dos listas y ajusta k al número de resultados que lee tu app. Guarda el par en privado. En el siguiente cambio, revisa si la fuente vuelve a aparecer."
    ));
    put("team",t("Compare my results ↗","Comparar mis resultados ↗"));
    put("ci",t("Set up every PR","Configurar cada PR"));
    put("pilot",t("Join the team pilot","Solicitar piloto"));
    $("own").href = $("team").href = "../try/#" + lang + "/one";
    $("ci").href = "../try/#" + lang + "/pr";
    put("how",t("Reproduce the comparison","Reproducir la comparación"));
    put("scope", t(
      "These are the first saved runs of LanceDB 0.17.0 and 0.42.1 with default full-text settings on 2,067 English paragraphs. Each question has one labeled paragraph. Other sources may also be useful. This measures retrieval only. We chose six after exploring the cutoffs because the totals tie there. Use the cutoff your application uses.",
      "Son las primeras ejecuciones guardadas de LanceDB 0.17.0 y 0.42.1 con búsqueda de texto por defecto sobre 2,067 párrafos en inglés. Cada pregunta tiene un párrafo etiquetado. Puede haber otras fuentes útiles. Solo medimos recuperación. Elegimos seis al explorar los resultados porque ahí empatan. Usa el límite real de tu aplicación."
    ));
    put("run",t("From the root of a checkout of memora-checks at b08440b4, run this in Python 3. No dependencies or API key needed.",
      "En la raíz de memora-checks, revisión b08440b4, ejecuta este comando con Python 3. No requiere dependencias ni clave de API."));
    put("command","python examples/ranked/ranked_diff.py examples/lancedb-upgrade/before.jsonl examples/lancedb-upgrade/after.jsonl --k " + k);
    put("exit",t("Expected exit code 1 because at least one source was lost. Each row above compares the same question and expected paragraph.",
      "El código de salida esperado es 1 porque se perdió al menos una fuente. Cada fila compara la misma pregunta y el mismo párrafo esperado."));
    put("data",t("Original rankings","Listas originales"));
    put("paper",t("Full experiment","Experimento completo"));
    put("credit",t("Question text and adapted ranks, limited to the labeled paragraph, from",
      "Preguntas y posiciones adaptadas, limitadas al párrafo etiquetado, de"));
    put("star",t("☆ Useful? Star Memora Checks on GitHub","☆ Si te sirvió, dale una estrella en GitHub"));
    put("download",t("Download the top 6 chart · PNG","Descargar gráfica de los primeros 6 · PNG"));
    $("download").href = "share-" + lang + ".png";
    $("download").download = "memora-lancedb-top6-" + lang + ".png";
    result = "LanceDB 0.17.0 → 0.42.1 · Top " + k + " · " + before + "/300 → " + after + "/300. " +
      t(lost.length + " questions lost their expected source and " + gained.length + " gained it.",
        lost.length + " preguntas perdieron su fuente esperada y " + gained.length + " la ganaron.") +
      "\n" + page + hash();
  }
  $("share").onclick = async () => {
    const ticket = ++generation;
    try {
      await navigator.clipboard.writeText(result);
      if (generation === ticket) put("notice", t("Counts and link copied.","Cifras y enlace copiados."));
    } catch {
      if (generation !== ticket) return;
      $("manual").value = result;
      $("manual").hidden = false;
      $("manual").select();
      put("notice", t("Copy the selected text.", "Copia el texto seleccionado."));
    }
  };
  for (const id of ["es","en"]) $(id).onclick = () => { lang = id; update(); };
  for (const id of ["out","in"]) $(id).onclick = () => { mode = id; update(); };
  $("k").oninput = () => { k = Number($("k").value); update(); };
  window.addEventListener("hashchange",readState);
  readState();
})();
