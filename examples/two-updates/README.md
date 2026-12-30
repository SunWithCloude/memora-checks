# A source disappears, then comes back

[Español](#dos-cambios-de-índice) · [Open the worksheet file](review.html)

**Which change would you investigate?** Two booking questions should retrieve the current policy, one in English and one in Spanish. Both versions of the index score 60% on recall@3. Only one language still finds the policy.

[Open the example in your browser](https://danielfullsite.github.io/memora-checks/try/#en) or download the raw HTML file and open it locally. It includes the public Checks parser and comparison code, six synthetic questions and three saved runs. No install, account or network needed. Select **See the fix** to compare the second change. The page never calls a retriever or approves a release.

| Question | Approved alias | Baseline | Index 1 | Index 2 |
| --- | --- | --- | --- | --- |
| booking-es | policy-es-v2 | 1 | 4 | 1 |
| booking-en | policy-en-v2 | 1 | 1 | 1 |
| hours | hours | absent | 1 | 1 |
| invoice | invoice | empty | empty | empty |
| location | map | 1 | 2 | 2 |
| unlisted | return nothing | empty | empty | empty |

The numbers are ranks. Only the first three results reach the app. Mean recall on the five answerable questions is 60% → 60% → 80%. The sixth checks abstention separately.

- **First decision.** Investigate `booking-es` before accepting index 1. An old policy ranks first and the current one falls below the cutoff. The improvement on `hours` hides this loss in the mean. Keep `booking-en` as an unchanged control.
- **Second decision.** Continue the review of index 2. The approved Spanish source is back. Compare with the original reference as well to catch any unresolved loss. Leave the missing invoice on the backlog. The map is still in the top three. These checks say nothing about final answer quality.

## Use your own results

[Start a new question](https://danielfullsite.github.io/memora-checks/try/#en/one) · [Reopen a saved one-question pair](https://danielfullsite.github.io/memora-checks/try/#en/resume). Both links open a blank form. Your private file stays on your device.

Choose **Try one question** for an approved alias and space-separated ranked aliases, or **Use my files** for two or three JSONL files. Use one method and cutoff throughout. Supply the same question IDs and labels in every file. Use anonymous aliases, and keep private data outside the repository.

```json
{"id":"Q1","relevant":["D2"],"retrieved":["D2","D1"]}
```

The worksheet accepts a labeled subset of the CLI format. Optional fields are `group` and `abstain`. For negatives, set `abstain` to true, omit `relevant` or use an empty array and give the results in `retrieved`. For other field names use [the CLI mapping](../../python/README.md#your-own-result-file). The reviewer must verify version order, method and cutoff. File contents cannot establish origin.

**Return after a change.** Select **Save pair with IDs**. Keep the file private. It contains the reference and the displayed result, including IDs, groups, rankings and cutoff. Next time, open the worksheet, select **Use my files**, choose the pair first, then one fresh result. Use the same cutoff. For a one-question pair, you can also reopen **Try one question**, load that pair and type only the new ranked aliases. The original reference stays fixed. For a new reference, use two ordinary result files instead. Nothing is saved automatically.

**Share a result.** After comparing your own data, select **Share report**. Preview the counts and copy a link or Markdown. Anyone with the link can read and edit the numbers. Check the original run before approving a change. The link leaves out IDs, group names, rankings and your decision. Keep the saved pair private.

**[Set up every PR](https://danielfullsite.github.io/memora-checks/try/#en/pr).** Download a read-only Python workflow for public-safe test cases or copy a step into the same job that exports both rankings on each PR. The Python workflow reports losses and can expose names in logs and artifacts. The rankings step fails on losses or invalid inputs. It writes counts and a summary link for up to 500 labeled cases. Verify that your exporter used the right commits. Check your Actions allowance before enabling either option.

**Optional feedback.** Choose a decision and a reason. **Save decision without IDs** exports just the dataset type, step, counts, cutoff and choices. It never sends them. If you volunteer feedback in [#159](https://github.com/danielfullsite/memora-checks/issues/159), mention whether this was your first or next change, who prompted the check and what decision changed. Share only aggregate information you are free to disclose.

## Reproduce from the repository root

Python 3.10+ or Node.js 20+. The first command in each pair exits 1 because a source was lost. Run the second separately. It exits 0. Add `--report-only` to print without failing on regressions.

```sh
python3 examples/ranked/ranked_diff.py examples/two-updates/baseline.jsonl examples/two-updates/index-1.jsonl --k 3
python3 examples/ranked/ranked_diff.py examples/two-updates/index-1.jsonl examples/two-updates/index-2.jsonl --k 3
```

```sh
node javascript/cli/check.js examples/two-updates/baseline.jsonl examples/two-updates/index-1.jsonl --k 3
node javascript/cli/check.js examples/two-updates/index-1.jsonl examples/two-updates/index-2.jsonl --k 3
```

Maintainers with both runtimes can run `python3 examples/two-updates/check.py` to check three pairs, including baseline against index 2, and verify that the embedded fixtures and JS functions match the repository. After changes to these sources, use `--sync` and review the generated block.

## Dos cambios de índice

[Probar una pregunta](https://danielfullsite.github.io/memora-checks/try/#es/one) · [Abrir un par guardado de una pregunta](https://danielfullsite.github.io/memora-checks/try/#es/resume). Ambos enlaces abren un formulario vacío. Tu archivo privado se queda en tu dispositivo.

[Abre el ejemplo en tu navegador](https://danielfullsite.github.io/memora-checks/try/#es) o descarga el [HTML](review.html) y ábrelo localmente. Selecciona **ES** y después **Ver la corrección**. Funciona sin instalar paquetes ni crear una cuenta. Todos los casos del ejemplo son sintéticos.

1. **Primer cambio.** Investiga la reserva en español. La política anterior ocupa el primer lugar y la vigente cae del 1 al 4. Sólo llegan tres fuentes al agente. El acierto en horarios compensa esa pérdida y el promedio queda en 60 %. La reserva en inglés sirve como control.
2. **Segundo cambio.** La política correcta vuelve al primer lugar y el promedio sube al 80 %. La factura ya faltaba en la referencia. El mapa sigue entre los tres primeros. Cinco preguntas tienen fuentes esperadas y la sexta exige abstención. La respuesta final del asistente requiere otra prueba.
3. **Tu siguiente versión.** Abre **Probar una pregunta** y usa alias anónimos, o elige **Usar mis archivos** para comparar dos o tres resultados guardados. Conserva las mismas preguntas, etiquetas, método y límite. **Guardar par con identificadores** crea un archivo privado con la referencia y el resultado visible. En la siguiente actualización carga primero ese par y luego un resultado nuevo. Si guardaste una sola pregunta, puedes volver a **Probar una pregunta**, cargar el par y escribir sólo los alias de la nueva búsqueda.
4. **Decisión.** Elige qué revisarías y por qué. La descarga sin identificadores contiene únicamente el tipo de ejemplo, paso, límite, totales y dos elecciones. Si decides comentar en [#159](https://github.com/danielfullsite/memora-checks/issues/159), basta indicar si fue otro cambio, quién inició la revisión y qué decisión cambió. Omite archivos, datos de clientes y fuentes privadas.

5. **Compartir reporte.** Tras comparar datos propios, revisa la vista previa y copia el enlace o el texto Markdown. Solo incluye cifras editables. Verifica la ejecución original antes de decidir. Conserva en privado el par guardado.
6. **[Configurar cada PR](https://danielfullsite.github.io/memora-checks/try/#es/pr).** El flujo de Python informa las pérdidas y puede mostrar nombres en registros y archivos. Usa datos aptos para publicación. Si ya exportas ambos rankings en cada PR, pega el paso en el mismo job. Falla ante pérdidas o entradas inválidas y genera un enlace hasta 500 casos etiquetados. Verifica los commits y el cupo de Actions antes de activarlo.
