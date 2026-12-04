"""Question 2: human labeling of saved responses; never calls an LLM.

Adapted from backup/capstone-20261121-1740:label_evals.py for the quality batch.
"""
import json
import os
from pathlib import Path

import streamlit as st

from evals import labeling


st.set_page_config(page_title='Revisió de respostes · Capstone', layout='wide')
st.title('Revisió manual de respostes')
st.caption('Question 2 · Cada torn es valora per separat: completa la revisió dels 54 torns del batch. El mínim del lliurament són 15 revisions humanes. Aquesta app llegeix resultats desats i no fa crides al model.')

run_path = st.sidebar.text_input('Directori de resultats',
    value=os.getenv('CAPSTONE_LABEL_RUN', str(labeling.DEFAULT_RUN)), key='run_path')
try:
    run = labeling.load_run(run_path)
    label_path = Path(os.getenv('CAPSTONE_LABELS_CSV', str(labeling.default_label_path(run))))
    labels = labeling.read_labels(label_path, run)
except (OSError, ValueError, KeyError, TypeError) as exc:
    st.error(f'No es poden carregar les dades de revisió: {exc}')
    st.stop()

reviewer = st.sidebar.text_input('Revisor (nom o inicials)', key='reviewer')
st.sidebar.caption(f'Etiquetes: {label_path}')
stats = labeling.statistics(labels)
st.sidebar.progress(stats['complete'] / len(run['items']))
st.sidebar.write(f"{stats['complete']} / {len(run['items'])} revisions completes")
st.sidebar.write(f"Objectiu de revisió humana: {min(stats['human_complete'], 15)} / 15")
statuses = {status: sum(item['status'] == status for item in run['items'])
            for status in ('completed', 'error', 'not_run')}
st.sidebar.caption(f"Respostes: {statuses['completed']} · Errors: {statuses['error']} · No executats: {statuses['not_run']}")
if stats['assistant']:
    st.sidebar.info(f"{stats['assistant']} etiquetes de l’assistent. Revisa-les i prem Good o Bad per confirmar la teva valoració humana.")
if stats['pending_categories']:
    st.sidebar.warning(f"{stats['pending_categories']} Bad pendents de categoria")

items = {item['response_id']: item for item in run['items']}
identifiers = list(items)
prefix = run['run_id'][:16]
nav_key = prefix + '_response'
if st.session_state.get(nav_key) not in identifiers:
    st.session_state[nav_key] = next((key for key in identifiers if key not in labels
        or labels[key]['reviewer_type'] == 'assistant'
        or (labels[key]['label'] == 'bad' and not labels[key]['failure_category'])), identifiers[0])


def description(key):
    row = labels.get(key)
    status = 'pendent' if row is None else row['label']
    if row and row['reviewer_type'] == 'assistant':
        status += ' · assistent'
    if row and row['label'] == 'bad' and not row['failure_category']:
        status += ' · falta categoria'
    return f'{key} · {items[key]["status"]} · {status}'


selected = st.sidebar.selectbox('Resposta', identifiers, format_func=description, key=nav_key)
index = identifiers.index(selected)


def navigate(offset):
    st.session_state[nav_key] = identifiers[(index + offset) % len(identifiers)]


def next_pending():
    for offset in range(1, len(identifiers) + 1):
        key = identifiers[(index + offset) % len(identifiers)]
        row = labels.get(key)
        if row is None or row['reviewer_type'] == 'assistant' or (row['label'] == 'bad' and not row['failure_category']):
            st.session_state[nav_key] = key
            return


left, right = st.sidebar.columns(2)
left.button('← Anterior', on_click=navigate, args=(-1,), key='previous')
right.button('Següent →', on_click=navigate, args=(1,), key='next')
st.sidebar.button('Següent pendent', on_click=next_pending, key='next_pending')
st.sidebar.download_button('Descarrega labels.csv', labeling.labels_csv(labels),
                           file_name='labels.csv', mime='text/csv', key='download_labels')

item = items[selected]
saved = labels.get(selected, {})
item_key = prefix + '_' + item['evidence_hash'][:16] + '_' + labeling.digest(saved)[:12]
notes_key, category_key = item_key + '_notes', item_key + '_category'
message_key = prefix + '_message'


def persist(label=None):
    reviewer_type = 'human' if label is not None else saved.get('reviewer_type', 'human')
    label = label or saved.get('label')
    if label is None:
        return  # Keep an unlabelled draft until the reviewer clicks Good or Bad.
    try:
        labeling.save_label(label_path, run, selected, label,
            category=st.session_state.get(category_key, ''),
            notes=st.session_state.get(notes_key, ''), reviewer=st.session_state.get('reviewer', ''),
            reviewer_type=reviewer_type)
        st.session_state[message_key] = ('success', 'Etiqueta i comentari desats al CSV.')
    except (OSError, ValueError) as exc:
        message = str(exc) if isinstance(exc, ValueError) else 'No s’ha pogut desar al disc. Conservem els camps perquè ho puguis tornar a intentar.'
        st.session_state[message_key] = ('error', message)


def clear_current():
    try:
        labeling.clear_label(label_path, run, selected)
        for key in (notes_key, category_key):
            st.session_state.pop(key, None)
        st.session_state[message_key] = ('success', 'Etiqueta retirada. La resposta torna a estar pendent.')
    except (OSError, ValueError):
        st.session_state[message_key] = ('error', 'No s’ha pogut retirar l’etiqueta; el CSV es conserva.')


review_tab, summary_tab = st.tabs(['Revisió', 'Resum i formulari'])
with review_tab:
    st.subheader(f'Resposta {index + 1} / {len(identifiers)} · {selected}')
    st.caption(f"Tipus: {item['category']} · Cas d’ús: {item['use_case']} · Model: {item['model']} · Data de referència: {item['reference_date']}")
    if item['context']:
        with st.expander('Conversa anterior i evidència dels torns previs'):
            for previous in item['context']:
                st.markdown('**Pregunta anterior**')
                st.text(previous['query'])
                st.markdown('**Resposta anterior**')
                st.markdown(previous['answer'] or '(Sense resposta)')
                if previous['tool_calls']:
                    st.json(previous['tool_calls'], expanded=False)
                if previous['error']:
                    st.json(previous['error'])
    st.markdown('**Pregunta**')
    st.text(item['query'])
    st.markdown('**Resposta completa de l’agent**')
    st.markdown(item['answer'] or '(Sense resposta)')
    if item['status'] != 'completed':
        st.warning(f"Estat d’execució: {item['status']}")
        if item['error']:
            st.json(item['error'])
        if item['diagnostic_history']:
            with st.expander('Historial diagnòstic de l’error (no és una resposta final validada)'):
                st.json(item['diagnostic_history'], expanded=False)
    with st.expander('Comportament esperat de l’escenari', expanded=True):
        st.write(item['expected_behavior'])
        st.caption('Criteri orientatiu creat amb ajuda de l’assistent, pendent de revisió humana. En converses amb seguiment, valora cada torn segons el context que tenia.')
        st.caption('Procedència: ' + item['provenance'])
        st.text(item['reference_case'])
        st.caption('Les fonts del batch es conserven al seu directori source_snapshot/.')
    st.subheader('Context recuperat: crides i resultats de les tools')
    if not item['tool_calls']:
        st.info('Aquest torn no ha cridat cap tool. Pot ser adequat si demana un aclariment o la petició queda fora de l’abast.')
    for number, call in enumerate(item['tool_calls'], 1):
        with st.expander(f'{number}. {call["name"]}'):
            st.markdown('**Arguments**')
            try:
                arguments = json.loads(call['arguments'])
            except (ValueError, TypeError):
                arguments = call['arguments']
            if isinstance(arguments, (dict, list)):
                st.json(arguments)
            else:
                st.text(arguments)
            st.markdown('**Resultat complet recuperat**')
            st.json(call['result'], expanded=False)

    st.subheader('La resposta ha resolt correctament la petició?')
    st.caption('Good: resposta correcta i suficient. Bad: conté un error o una omissió rellevant. Que la tool retorni dades correctes no garanteix que el text les interpreti bé.')
    if saved:
        st.write(f"Etiqueta desada: **{saved['label']}** · Revisor: {saved['reviewer']} · Origen: {saved['reviewer_type']}")
    if saved.get('label') == 'bad':
        options = ['', *labeling.CATEGORIES]
        st.selectbox('Categoria principal de l’error', options,
            index=options.index(saved.get('failure_category', '')),
            format_func=lambda value: value or 'Selecciona una categoria',
            key=category_key, on_change=persist)
        category = st.session_state[category_key]
        if category:
            st.caption(labeling.CATEGORIES[category])
        else:
            st.warning('Bad ja està desat. Tria una categoria per completar aquesta revisió.')
    st.text_area('Evidència i comentari', value=saved.get('notes', ''),
                 key=notes_key, on_change=persist,
                 help='Cita una frase de la resposta i explica què falla o per què és correcta. Es desa en sortir del camp si ja hi ha etiqueta.')
    good, bad, retry, clear = st.columns(4)
    good.button('👍 Good', on_click=persist, args=('good',), key='good',
                disabled=not reviewer.strip() or item['status'] != 'completed')
    bad.button('👎 Bad', on_click=persist, args=('bad',), key='bad',
               disabled=not reviewer.strip() or item['status'] == 'not_run')
    retry.button('Desa els canvis', on_click=persist, key='save_changes',
                 disabled=not saved or not reviewer.strip())
    clear.button('Retira l’etiqueta', on_click=clear_current, key='clear_label', disabled=not saved)
    if not reviewer.strip():
        st.info('Indica el teu nom o inicials a la barra lateral per començar a etiquetar.')
    if message_key in st.session_state:
        kind, message = st.session_state[message_key]
        getattr(st, kind)(message)

with summary_tab:
    st.subheader('Resultats de la teva revisió')
    if stats['assistant']:
        st.info(f"Origen de les etiquetes: {stats['assistant']} de l’assistent i {stats['human']} humanes. El text descarregat conserva aquesta distinció.")
    a, b, c = st.columns(3)
    a.metric('Revisions completes', stats['complete'])
    b.metric('Good', stats['good'])
    c.metric('Bad', stats['bad'])
    if stats['categories']:
        st.dataframe([dict(category=category, count=count) for category, count in stats['categories'].items()], hide_index=True)
        st.write('Categoria més freqüent (totes en cas d’empat): ' + ', '.join(stats['most_common']))
    else:
        st.info('Encara no hi ha errors amb categoria desada.')
    bad_rows = [dict(response_id=row['response_id'], category=row['failure_category'] or 'pendent',
                    evidence=row['notes']) for row in labels.values() if row['label'] == 'bad']
    if bad_rows:
        st.dataframe(bad_rows, hide_index=True)
    patterns_path = label_path.with_name('patterns.json')
    patterns_key = prefix + '_patterns'
    if patterns_key not in st.session_state:
        try:
            patterns = json.loads(patterns_path.read_text(encoding='utf-8')) if patterns_path.exists() else {}
            if patterns and patterns['run_id'] != run['run_id']:
                raise ValueError('Els patrons desats pertanyen a una altra execució.')
            st.session_state[patterns_key] = patterns.get('patterns', '')
        except (OSError, ValueError, KeyError) as exc:
            st.error(f'No es poden carregar els patrons: {exc}')
            st.stop()

    def save_patterns():
        try:
            labeling.atomic_write(patterns_path, json.dumps(dict(run_id=run['run_id'],
                patterns=st.session_state[patterns_key], reviewer=st.session_state.get('reviewer', '')),
                ensure_ascii=False, indent=2) + '\n')
            st.session_state[prefix + '_patterns_error'] = False
        except OSError:
            st.session_state[prefix + '_patterns_error'] = True

    st.text_area('Patrons d’error que has observat (en anglès per al formulari)',
                 key=patterns_key, on_change=save_patterns,
                 help='Descriu les regularitats que has trobat i algun exemple. Es desa en sortir del camp.')
    if st.session_state.get(prefix + '_patterns_error'):
        st.error('No s’han pogut desar els patrons. El text continua al camp.')
        st.button('Torna a desar els patrons', on_click=save_patterns)
    ready = stats['ready'] and bool(st.session_state[patterns_key].strip())
    if not stats['ready']:
        st.info('Per preparar l’entrega: etiqueta almenys 15 respostes amb revisió humana i assigna categoria a tots els Bad.')
    report = labeling.form_answer(labels, st.session_state[patterns_key]) if ready else ''
    st.download_button('Descarrega el text en anglès per al formulari', report,
                       file_name='question-2-answer.txt', mime='text/plain', disabled=not ready,
                       key='download_form')
    if ready:
        st.code(report, language=None, wrap_lines=True)
