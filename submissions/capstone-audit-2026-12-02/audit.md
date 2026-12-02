# Auditoria del capstone segons la rúbrica facilitada

Data: **2 de desembre de 2026**. Objecte: estat del workspace local a
`/workspaces/ai-capstone-lab`, no una versió publicada o desplegada comprovada.

Fonts: [rúbrica extreta de l'adjunt](criteria.md),
[registre de verificació](verification.json), codi actual, proves, README i
artefactes històrics. Aquesta és una estimació argumentada, no la qualificació
oficial del curs. La rúbrica fixa **18 punts base + 17 bonus = 35**, considera
opcionals tots els criteris i **no indica la puntuació mínima d'aprovat**.
L'adjunt anuncia una entrega el 7 de desembre, sense concretar-hi any o hora.

## 1. Dictamen executiu

El projecte té una base funcional i verificable: backend determinista amb
contracte de negoci, quatre tools, agent PydanticAI, Streamlit, feedback,
instrumentació, escenaris, etiquetes humanes i cinc execucions del jutge.
La suite offline completa passa: **287 tests, 30 proves excloses i 7 subtests
aprovats**, en 27,74 segons. `uv lock --check --offline` també passa
(163 paquets resolts), sense actualitzar el lock. Les proves excloses són d'integració/calibratge;
aquesta execució no acredita haver tornat a executar tot el sistema amb models
reals avui.

Estimació sobre el contingut local complet:

| Bloc | Estimació | Màxim |
| --- | ---: | ---: |
| Criteris base | **15–17** | 18 |
| Bonus | **5–7** | 17 |
| Total | **20–24** | 35 |

El rang depèn sobretot de l'evidència de dashboard, de si el tuning històric o
del jutge satisfà el punt addicional d'avaluació, i de la interpretació de
«hand-crafted ground truth». No és una nota condicionada a assolir una accuracy
determinada: la rúbrica no exigeix cap percentatge mínim del jutge o de l'agent.

**Risc de lliurament més important:** aquest resultat descriu el workspace.
`git status` mostra el nou backend, les tres dades, `evals/`, `evaluations/`,
la revisió i bona part dels tests com a no versionats. També hi ha fitxers
versionats modificats. El HEAD local és `8b2a99c`, de 2026-11-06, i encara usa
l'agent anterior a `app.py`. No s'ha verificat el remot. Un enllaç al repositori
no acredita automàticament el treball local que s'audita aquí.

## 2. Criteris base: evidència i mancances

| Criteri | Punts | Estat i justificació |
| --- | ---: | --- |
| Problem description | **2/2** | El README explica el problema de dependència d'IT per obtenir informes i l'objectiu de consulta directa amb accés controlat. Cal actualitzar el resum de capacitats. |
| Knowledge base and retrieval | **1/2** | Hi ha fonts consultables, recuperació de catàleg, registres i documents, i tests de correcció. Falta una avaluació comparativa de cerca que justifiqui l'enfocament escollit. |
| Agents and LLM | **3/3** | LLM amb quatre tools tipades i documentades, selecció d'eines, historial, retries i límits. |
| Code organization | **2/2** | Projecte Python modular amb separació de domini, models, tools, agent, UI i avaluació. La convivència amb el runtime antic dificulta la lectura, però no elimina l'organització. |
| Testing | **2/2** | Unit tests, integració local amb models simulats, tests de jutge i execucions reals guardades; les instruccions d'execució estan documentades. |
| Evaluation | **2–3/3** | Ground truth humà i avaluació LLM documentada, més tuning del jutge i antecedents de tuning de l'agent antic. Falta una comparació abans/després clara de la versió actual de l'agent. |
| Monitoring | **1–2/2** | Instrumentació i logs, configuració de Logfire i lectura remota històrica acreditada. Falta verificar i mostrar el dashboard amb la versió actual de quatre tools. |
| Reproducibility | **2/2 local** | README, `pyproject.toml`, lock, `.env.example`, dades locals i ordres. La reproduïbilitat de l'entrega queda condicionada a incloure aquests fitxers en la versió lliurada. |

### 2.1. Descripció del problema

[README](../../README.md) descriu un usuari industrial que necessita informació
no coberta pels informes existents i ha de demanar-la a IT. El límit de només
lectura i els càlculs deterministes concreten la solució. Això acredita el criteri.

La presentació inicial encara exemplifica TE/TV i setembre de 2026, afirma que
no hi ha taxes de defectuositat validades i parla de construir l'avaluació en
futur. Més avall ja documenta el nou contracte amb taxa definida i l'avaluació
executada. L'apartat final de dades explica sobretot el fixture antic, mentre
que el nou s'explica abans. No és una mancança de codi, però pot fer valorar
equivocadament l'abast actual.

Millora: presentar primer el cas d'ús actual, les quatre tools, les dades del
snapshot i els resultats; separar explícitament l'històric.

### 2.2. Knowledge base i retrieval

La base actual és estructurada; **la rúbrica no exigeix RAG, embeddings ni una
base vectorial**. No seria apropiat afegir-los només per semblar més complet.

Fonts reals del runtime:

- `manufacturing_cases.json`: 16 OF i 28 controls, dades operatives sintètiques.
- `defect_catalog.json`: 873 codis, 417 relacions i 76 seccions, export de l'ERP
  de desenvolupament; no és una connexió viva amb l'ERP.
- `quality_documents.json`: 10 documents sintètics vinculats als casos.

La cerca del catàleg normalitza accents i caixa, exigeix que tots els termes
apareguin i ordena per codi. Els antecedents es prioritzen per article/versió/codi,
després altra versió i després família, amb desempats deterministes. L'evidència
manté claus, conversions, contribucions, documents i paginació.

[quality.py](../../est_prog/capstone_reporting/quality.py) i
[tests del backend](../../tests/test_quality_backend.py) acrediten recuperació
funcional, reconciliació i ordre. **No he trobat un benchmark de rellevància ni
una comparació de mètodes de cerca**. Els vuit casos originals i els 50 escenaris
avaluen molts comportaments, però no comparen estratègies de retrieval de manera
separada.

Per justificar el segon punt: definir consultes representatives de catàleg i
antecedents, revisar resultats rellevants i ordre esperat, comparar dues o tres
estratègies adequades al domini i documentar encert, recall/precision o ranking,
latència i decisió. La correcció dels filtres exactes ha de continuar sent una
restricció, no una propietat sacrificada per una cerca més flexible.

### 2.3. Agent i tools

[quality_agent.py](../../est_prog/capstone_reporting/quality_agent.py) registra
`search_defect_catalog`, `analyze_quality`, `get_quality_evidence` i
`find_quality_precedents`. L'agent decideix la investigació, i Python determina
les quantitats i regles. Els esquemes són estrictes; hi ha historial natiu,
streaming, pressupost de peticions, retries i gestió de recursos.

Els tests i les traces reals demostren ús efectiu de diverses eines. Els 3 punts
no exigeixen eliminar tots els errors de resposta. Tot i això, persisteixen
fallades de síntesi i seguiment de regles; aquesta és una limitació del producte.

### 2.4. Organització

La separació és clara: `quality.py` per al domini, `quality_models.py` per als
esquemes, `tools.py` com a façana, `quality_agent.py`/`quality_instructions.py`
per a l'agent, `app.py` per a la UI i `evals/` per a l'avaluació extensa.

Els notebooks no són necessaris per executar el runtime. El punt feble és la
duplicació conceptual amb `agent.py`/`instructions.py`/`defects.py`, les dades
antigues i els informes setmanals que descriuen estats ja superats. El runtime
compartit és legítim; cal una ruta de lectura inequívoca, no necessàriament
esborrar l'històric.

### 2.5. Testing

Ordre executada durant l'auditoria:

```sh
.venv/bin/python -B -m pytest \
  -m 'not integration and not judge_calibration' -q \
  -p no:cacheprovider --tb=short
```

Resultat: **287 passed, 30 deselected, 7 subtests passed**.

Hi ha tests de fórmules i casos límit, referències/paginació, validació, agent
amb models simulats i tools reals, converses, streaming, UI, feedback, monitoratge,
batch, etiquetatge i jutge. Les peticions externes estan desactivades en les
proves offline. No s'ha calculat cobertura de línies; el recompte no substitueix
una mesura de qualitat de les respostes del model.

Els tests LLM d'integració antics usen el runtime de tres tools. L'agent nou té
el runner de vuit escenaris i el batch de 50, amb dades reals d'execució
guardades. Això és suficient per acreditar existència de judge tests, però cal
explicar quines comprovacions pertanyen a cada generació per no presentar un
test antic com a validació del nou contracte.

### 2.6. Avaluació i tuning

Evidència actual:

- 50 escenaris, 54 torns, 53 respostes i un error d'execució.
- 54 etiquetes amb `reviewer_type=human`: 35 Good i 19 Bad.
- Categories de Bad: 10 misinterpretation, 4 wrong_scope, 3 incomplete,
  1 hallucination i 1 execution_error.
- Cinc execucions de jutge, dos canvis de prompt, canvi de política de cites
  de l'executor i comparació de models, amb còpies i hashes.
- [Informe d'entrega](../evaluation_submission.md),
  [auditoria dels desacords](../evaluation-q3/disagreement_review_03.md) i
  [comparativa de models](../evaluation-q3/model_comparison_05.md).

**Distingir dos resultats que no són intercanviables:**

| Què es mesura | Resultat |
| --- | --- |
| Torn de l'agent acceptat per l'humà, inclòs l'error | 35/54 = **64,8%** |
| Resposta completada de l'agent acceptada per l'humà | 35/53 = **66,0%** |
| Acord del jutge GPT-6.2 Sol amb l'humà | 43/53 = **81,1%** |
| Precision de Bad del jutge | 18/28 = **64,3%** |
| Recall de Bad del jutge | 18/18 = **100%** |

El 81,1% **no és el percentatge de respostes correctes de l'agent**. És la
capacitat del jutge de reproduir les etiquetes humanes en aquests casos. Els
deu desacords del nou jutge són human Good/judge Bad; alguns demanen adjudicació
de materialitat, no una correcció automàtica de l'etiqueta.

Per als 3 punts hi ha un argument favorable: el projecte documenta millores
històriques de prompt de l'agent i calibratge, incloses a
[l'informe de setmana 4](../week4-judge-improvements.md). També hi ha iteracions
exploratòries del nou agent al novembre. No s'han d'ignorar aquests antecedents.

Tanmateix, el criteri parla del rendiment de l'agent. Les darreres cinc execucions
reavaluen les mateixes respostes; **no demostren que l'agent actual millori**.
He comprovat que `quality_agent.py`, `quality_instructions.py` i `quality.py`
coincideixen amb les còpies del baseline de novembre. Les proves exploratòries
de vuit casos barregen revisions i judicis no calibrats. La manera més clara de
blindar el tercer punt és fer una millora concreta de l'agent actual i documentar
el seu abans/després amb casos fixos, regressions i evidències.

La manca de holdout no impedeix acreditar l'avaluació segons el text de la rúbrica,
però limita el que podem afirmar del producte. Els escenaris s'han utilitzat per
analitzar i ajustar el jutge; no són una mostra independent de generalització.

### 2.7. Monitoratge

[monitoring.py](../../est_prog/capstone_reporting/monitoring.py) instrumenta
sessions i ús amb Logfire/OpenTelemetry. El runtime nou comparteix aquesta capa
i PydanticAI afegeix model/tool spans. L'app mostra traces i ús per resposta.
Hi ha export JSONL opcional i inspector local/remot.

Evidència històrica: deu interaccions reals de model a través de Streamlit AppTest,
65 spans recuperats de Logfire, ús i costos reconciliats. L'artefacte especifica
que la verificació va ser per API de consulta, **sense inspecció de la UI del
dashboard**. Els noms d'eina i el dataset indiquen que correspon al runtime antic.

El README explica configurar tokens i accedir al Live view. Això pot justificar
els 2 punts si el corrector accepta l'evidència històrica i la configuració
compartida. L'auditoria no ha entrat avui al dashboard ni n'ha comprovat l'accés.
Una demostració de l'agent actual amb les quatre tools eliminaria el dubte.

Hi ha dues limitacions concretes: `monitoring_demo.py` encara crida `run_agent`
antic; els runners actuals de batch configuren `send_to_logfire=False`. Les traces
del batch són evidència local, però no acrediten dashboard remot. L'inspector
remot limita la consulta als últims dos dies, de manera que l'ID històric del
README no es recuperaria avui amb aquesta ordre sense ajustar el rang temporal.

No es necessita construir un dashboard propi si el de Logfire satisfà el criteri.

### 2.8. Reproduïbilitat

Hi ha `pyproject.toml`, `uv.lock`, `.python-version`, `.env.example`, instruccions
i dades. L'app actual és `uv run --locked streamlit run app.py`; no necessita
notebooks, l'ERP ni el paquet original ignorat per Git. Els oracles necessaris
són copiats a `evaluations/quality_reporting/`.

Les fonts i manifests congelats permeten identificar què s'ha executat. Això no
significa que una crida futura al model retorni el mateix text. La cinquena prova
del jutge documenta una interrupció i continuació de cinc casos, amb els 49
checkpoints previs conservats; no és una segona execució completa seleccionada.

Cal provar el projecte des d'un checkout net de la versió que es lliurarà.
**No s'ha fet aquest pas avui**: el workspace conté fitxers que encara no són
al HEAD. Això afecta la materialització de tota l'estimació, no només 1–2 punts.

## 3. Bonus: comprovació completa

| Bonus | Estimació | Evidència o mancança |
| --- | ---: | --- |
| Ground truth artesanal en lloc de generat per LLM | **0–2/2** | Les 54 etiquetes són humanes; escenaris i criteris proposats són assistits per LLM. Cal aclarir la procedència i què considera el curs «dataset artesanal». |
| Avaluació manual contra ground truth | **2/2** | Revisió de 54 torns amb resposta, context i traces, etiquetes persistides i categories. |
| Feedback d'usuari recollit i documentat | **1/1** | UI de polzes, comentari opcional, SQLite i export; he comprovat un vot positiu persistit, sense inspeccionar-ne el contingut. |
| Logs transformables automàticament en ground truth i avaluació | **0/2** | Hi ha logs, export de feedback i eines d'avaluació, però falta el connector automàtic i un flux demostrat de promoció a exemples revisats. |
| Containerització | **0/1** | No hi ha Dockerfile/Compose del projecte. Fitxers de cursos o dependències no compten. |
| `docker-compose up` aixeca el sistema complet | **0/2** | No hi ha configuració equivalent del projecte. |
| Makefile | **0/1** | No existeix al projecte. |
| Gestió de dependències i entorn | **1/1** | `uv`, lock i projecte Python. |
| CI/CD de tests, evals o desplegament | **0/2** | No hi ha workflow de CI/CD del projecte. No cal que executi models de pagament per satisfer la part de tests. |
| UI terminal o web | **1/1** | Streamlit i CLI. No se sumen dos punts per tenir totes dues. |
| Aplicació desplegada al cloud | **0/2 acreditats** | No he trobat URL o evidència de desplegament verificable. Un entorn de desenvolupament al núvol no acredita per si sol un servei desplegat. |
| **Total** | **5–7/17** | Ambigüitat principal: procedència del ground truth. |

La rúbrica presenta containerització i Compose com a elements de checklist;
per això aquí es tracten com a bonus acumulables d'1 i 2 punts, no com a dos
nivells alternatius d'un mateix màxim de 2.

### Procedència del gold: no confondre tres capes

1. **Preguntes/escenaris:** 50 casos dissenyats amb assistència del coding agent.
2. **Referència proposada:** valors de l'oracle/contracte i expectatives assistides;
   les 50 files declaren `coding_assistant; human_review_pending`.
3. **Etiquetes de correcció:** 54 decisions registrades com a humanes, revisades
   contra l'evidència. Aquest és el gold de calibratge del jutge.

Tenir preguntes assistides no converteix automàticament les etiquetes humanes en
LLM-generated. Tampoc permet afirmar que totes les respostes de referència van
ser redactades manualment. És defensable reclamar el bonus si s'accepta gold
manualment etiquetat; cal explicar-ho explícitament. No modificaria ara la
procedència ni declararia que és íntegrament artesanal sense evidència.

### Logs i feedback

El codi de recollida històrica exporta interaccions i missatges, però no genera
els CSV actuals amb la seva revisió humana ni executa aquest pipeline complet.
Els polzes són feedback d'usuari, no una veritat de correcció garantida. Per
acreditar el bonus, el flux hauria de seleccionar traces, crear casos candidats
amb pregunta/resposta/evidència, permetre validar-los i executar el jutge sobre
el dataset aprovat. No cal ni seria correcte inventar un gold a partir dels logs.

## 4. Mancances de producte que no són punts obligatoris addicionals

- **Fiabilitat de l'agent:** 19 Bad originals no estan corregits pel fet de tenir
  un jutge millor; cal una iteració mesurada del runtime que respon a l'usuari.
- **Independència de validació:** falten casos nous reservats i una separació
  clara entre desenvolupament/calibratge i validació no utilitzada per ajustar.
- **Criteri humà:** cal adjudicar casos ambigus amb política consistent, guardant
  versions de les etiquetes. No s'han de canviar per augmentar l'accuracy.
- **Escala de dades:** 16 OF i 10 documents són suficients per demostrar regles,
  però no representen la diversitat de trànsit real o un benchmark de rendiment.
- **Persistència:** converses en sessió de Streamlit i referències de consulta
  que expiren en reiniciar; és una limitació explícita, no una garantia de
  continuïtat en desplegaments amb múltiples processos o reinicis.
- **Cost:** el nou jutge té estimació suplementària, però el cost tracker del
  runtime només tarifa `gpt-4o-mini`. Amb altres models retorna desconegut;
  no s'ha de presentar com a cost zero o cobertura de facturació completa.
- **Abast:** no hi ha connexió operativa a l'ERP, dades productives ni procediments
  industrials aprovats. La rúbrica no els exigeix; són futurs objectius del producte.

## 5. Priorització recomanada

| Prioritat | Acció | Valor per a l'avaluació | Criteri d'acabament |
| --- | --- | --- | --- |
| **P0** | Preparar una versió lliurable amb tot el codi, dades i evidències necessàries; verificar checkout net. | Fa visible el treball ja fet i evita valorar només el projecte antic. | App, tests offline, validació de CSV/etiquetes i lectura d'artefactes funcionen des de la versió lliurada. |
| **P0** | Reordenar README: arquitectura actual, fonts, quatre tools, avaluació i ordres; històric al final. | Redueix dubtes transversals sobre abast i reproducció. | Un lector nou sap què executar i quins resultats corresponen a la versió actual. |
| **P1** | Fer una millora concreta de l'agent actual amb comparació abans/després. | Blinda el tercer punt d'Evaluation i millora el producte. | Mateixos casos, evidència nova, errors corregits i regressions quantificades; els judicis discutits es revisen. |
| **P1** | Demostrar una traça actual a Logfire/dashboard. | Consolida fins a 1 punt de Monitoring en dubte. | Eina nova visible, ús/cost/error i accés documentats, amb evidència datada. |
| **P1** | Aclarir la procedència del gold i documentar el criteri humà. | Pot consolidar els 2 punts del bonus artesanal. | Distinció explícita entre escenaris assistits, referències proposades i etiquetes humanes. |
| **P2** | Afegir Makefile i CI offline. | Fins a 3 bonus avui absents, amb utilitat real. | Ordres clares, workflow en una versió lliurada i execució satisfactòria. |
| **P2** | Comparar retrieval amb un conjunt de rellevància revisat. | Pot afegir 1 punt base. | Taula de resultats, decisió justificada i tests que preservin el contracte. |
| **P2** | Dockerfile i Compose útils, sense serveis ficticis. | Fins a 3 bonus si es compleixen els dos elements. | Una ordre aixeca l'app i les dependències necessàries, amb dades disponibles i persistència definida. |
| **P3** | Pipeline traces/feedback → candidats → gold revisat → evals. | Fins a 2 bonus i tanca el bucle de millora. | Demostració de punta a punta amb un exemple i procedència conservada. |
| **P3** | Desplegament cloud verificable. | Fins a 2 bonus; millora la demostració. | URL funcional, configuració documentada i prova d'una consulta. |

No sumaria aquests guanys mecànicament: alguns consoliden punts que el corrector
ja podria concedir i tota la puntuació depèn de la versió realment lliurada.
Per completar la base i guanyar confiança, prioritzaria la iteració de l'agent i
les evidències de retrieval/monitoratge. Per bonus pràctics, Makefile i CI tenen
un objectiu més acotat que un desplegament complet.

## 6. Abast de l'auditoria i conclusió

S'ha llegit la rúbrica proporcionada, inspeccionat codi i documents, comprovat
estat de Git i recompte d'etiquetes/fonts, contrastat els resultats dels cinc
jutges i executat la suite offline completa. No s'ha consultat el scorer del
curs, el repositori remot, un dashboard viu ni un desplegament. No s'han fet
crides de pagament, canviat prompts/etiquetes o implementat correccions.

El projecte és més complet que la impressió que donava el 66% del primer jutge:
té un bon nucli tècnic i una avaluació extensa. **No és encara un cicle de millora
tancat de l'agent ni una solució validada per a ús industrial real.** Per a la
rúbrica, els principals riscos són evidència, coherència de presentació i lliurament;
per al producte, continuen sent síntesi correcta, generalització i ús del
monitoratge per generar noves proves.
