import json
from datetime import datetime,timezone
import pandas as pd
import streamlit as st
from services.db import DB
from services.canvas_service import CanvasService
from services.core import import_file,scan_course,consolidate,excel,FIELDS,carne,email,reconcile,safe_error,key,confirm_matches

st.set_page_config(page_title='SISBE · AVE',page_icon='🎓',layout='wide')
st.title('SISBE · AVE'); st.caption('Sistema de seguimiento académico de becarios | UVG')
s=st.session_state
from urllib.parse import urlsplit
import os

# Never print secret values or raw exceptions from configuration parsing.
try:
    secrets = st.secrets.to_dict()
except FileNotFoundError:
    secrets = {}
except Exception as exc:
    st.error('No se pudieron leer los Secrets de Streamlit (' + type(exc).__name__ + '). Revise el formato TOML en Settings > Secrets.')
    st.stop()

def config(name, default=''):
    value = secrets.get(name, os.environ.get(name, default))
    if not isinstance(value, str):
        return '', 'Debe ser texto entre comillas.'
    value = value.strip()
    if not value:
        return '', 'No configurado o vacío. Debe estar en el nivel principal de Secrets.'
    return value, None

url, uerr = config('SUPABASE_URL')
key, kerr = config('SUPABASE_SERVICE_ROLE_KEY')
canvas_url, cerr = config('CANVAS_URL', 'https://uvg.instructure.com')

def valid_url(value):
    try:
        parts = urlsplit(value)
        return parts.scheme == 'https' and bool(parts.hostname) and not parts.username and not parts.password and not parts.query and not parts.fragment and parts.path in ('', '/') and not any(c.isspace() for c in value)
    except ValueError:
        return False

if not uerr and (not valid_url(url) or 'TU-PROYECTO' in url.upper()):
    uerr = 'Use la URL base HTTPS real del proyecto, sin rutas adicionales.'
if not cerr and not valid_url(canvas_url):
    cerr = 'Use la URL base HTTPS de Canvas, sin rutas adicionales.'
if not kerr and (key.startswith('sb_publishable_') or key.upper().startswith('TU-') or any(c.isspace() for c in key)):
    kerr = 'Use la clave privada del proyecto, sin espacios internos ni valores de ejemplo.'
if not kerr and key.count('.') == 2:
    try:
        import base64
        payload = key.split('.')[1]
        role = json.loads(base64.urlsafe_b64decode(payload + '=' * (-len(payload) % 4))).get('role')
        if role != 'service_role':
            kerr = 'La clave JWT no tiene el rol service_role.'
    except Exception:
        kerr = 'La clave JWT tiene un formato inválido.'
if uerr or kerr or cerr:
    st.error('Configuración incompleta. Revise los siguientes campos en Settings > Secrets.')
    for name, err in [('SUPABASE_URL', uerr), ('SUPABASE_SERVICE_ROLE_KEY', kerr), ('CANVAS_URL', cerr)]:
        if err: st.warning(name + ': ' + err)
        else: st.success(name + ': configurado')
    st.caption('SISBE v0.2.2 · Diagnóstico seguro: no se muestran valores privados.')
    st.stop()
url = url.rstrip('/')
canvas_url = canvas_url.rstrip('/')
db=DB(url,key)
st.sidebar.caption('Uso institucional restringido')
if st.sidebar.button('Limpiar sesión de Canvas'):
    s.clear(); st.rerun()
page=st.sidebar.radio('Menú',['Inicio y Canvas','Gestión de becarios','Resultados','Historial'])
try: registry=db.rows('becarios',{'order':'carne,cohorte'})
except RuntimeError as exc:
    st.error(str(exc)); st.caption('401/403: revise la clave y su proyecto. 404: verifique que ejecutó schema.sql.'); st.stop()
except Exception as exc:
    st.error('No se pudo consultar el registro de becarios (' + type(exc).__name__ + '). Revise conectividad y URL.'); st.stop()
if page=='Inicio y Canvas':
    st.metric('Registros de becas',len(registry)); st.caption('Solo inscripciones activas y cursos/secciones seleccionados. El token permanece en la sesión.')
    with st.form('canvas'):
        token=st.text_input('Token de Canvas',type='password'); connect=st.form_submit_button('Conectar y listar cursos')
    if connect:
        s.pop('courses',None); s.pop('api',None); s.pop('sections',None); s.pop('results',None); s.pop('details',None)
        try:
            api=CanvasService(canvas_url,token); res=api.test_connection()
            if not res.ok: raise RuntimeError(res.message)
            s.courses=api.list_courses(); s.api=api; s.sections={}; st.success('Conexión establecida.')
        except Exception as e: st.error(str(e))
    if 'api' in s:
        courses={str(c['id']):c for c in s.courses}; label=lambda k:f"{courses[k].get('name','Curso')} · {k}"
        allc=st.checkbox('Todos los cursos disponibles'); chosen=list(courses) if allc else st.multiselect('Cursos',list(courses),format_func=label)
        if st.button('Cargar secciones de los cursos seleccionados'):
            s.sections={}; errors=[]
            for cid in chosen:
                try: s.sections[cid]={str(x['id']):x.get('name',str(x['id'])) for x in s.api.list_sections(cid)}
                except Exception: errors.append(label(cid))
            if errors: st.warning('No se pudieron cargar: '+', '.join(errors))
        selection={}
        for cid in chosen:
            if cid not in s.sections: continue
            sec=s.sections[cid]; allsec=st.checkbox('Todas las secciones · '+label(cid),value=True,key='all'+cid)
            selected=list(sec) if allsec else st.multiselect('Secciones · '+label(cid),list(sec),format_func=lambda k:sec[k],key='sec'+cid)
            if selected: selection[cid]={k:sec[k] for k in selected}
        cohorts=sorted({r['cohorte'] for r in registry}); cohort=st.multiselect('Cohortes del padrón (vacío = todas)',cohorts)
        grades_only=st.radio('Tipo de informe',['Calificaciones (recomendado)','Calificaciones y entregas'])=='Calificaciones (recomendado)'
        if st.button('Generar resultados',type='primary',disabled=not selection or set(chosen)-set(s.sections)!=set()):
            now=datetime.now(timezone.utc); regs=[r for r in registry if not cohort or r['cohorte'] in cohort]; rows=[]; details=[]; errors=[]; bar=st.progress(0)
            for i,(cid,sec) in enumerate(selection.items()):
                try:
                    course_issues=[]
                    a,b=scan_course(s.api,courses[cid],sec,regs,now,issues=course_issues,grades_only=grades_only); rows+=a; details+=b
                    errors.extend(label(cid)+' — '+issue for issue in course_issues)
                except Exception as exc: errors.append(label(cid)+' — Inscripciones o procesamiento: '+safe_error(exc))
                bar.progress((i+1)/len(selection),text=label(cid))
            s.results=pd.DataFrame(reconcile(rows)); s.details=pd.DataFrame(details); s.errors=errors; s.scope={'cursos':selection,'cohortes':cohort,'fecha':now.isoformat(),'modo':'Solo calificaciones' if grades_only else 'Calificaciones y entregas'}; s.registry_at_cut=regs
            st.success(f'{len(rows)} resultados estudiante-curso. Abra Resultados.')
            if errors: st.warning('Informe parcial: '+', '.join(errors))
elif page=='Gestión de becarios':
    st.subheader('Padrón institucional')
    display=pd.DataFrame(registry).drop(columns=['correo_personal'],errors='ignore'); st.dataframe(display,hide_index=True,use_container_width=True)
    st.subheader('Importación masiva')
    files=st.file_uploader('Excel o CSV',type=['xlsx','csv'],accept_multiple_files=True)
    cohorts={f.name:st.text_input('Cohorte · '+f.name,key='coh'+f.name) for f in files}
    if st.button('Preparar vista previa',disabled=not files):
        s.pop('preview',None)
        try:
            records=[]; issues=[]
            for f in files:
                a,b=import_file(f.getvalue(),f.name,cohorts[f.name]); records+=a; issues+=b
            groups={}; conflicts=[]
            for r in records:
                k=(r['carne'],r['cohorte']); old=groups.get(k)
                if old and any(old[f]!=r[f] for f in FIELDS+['estado']): conflicts.append(k)
                else: groups[k]=r
            s.preview=[r for k,r in groups.items() if k not in conflicts]; s.issues=issues+[f'Carné {k[0]} / {k[1]}: duplicado conflictivo excluido.' for k in set(conflicts)]
        except Exception as e: st.error(str(e))
    if 'preview' in s:
        if s.issues: st.warning('\n'.join(s.issues))
        existing={(r['carne'],r['cohorte']):r for r in registry}; preview=pd.DataFrame(s.preview)
        st.dataframe(preview.drop(columns=['correo_personal'],errors='ignore'),hide_index=True)
        updates=sum((r['carne'],r['cohorte']) in existing for r in s.preview); st.caption(f'{len(s.preview)} registros válidos; {updates} actualizarían registros existentes.')
        confirm=st.checkbox('Confirmo la cohorte y autorizo actualizar los registros existentes, incluidos sus estados.')
        if st.button('Guardar en Supabase',disabled=not confirm or not s.preview):
            try:
                db.upsert(s.preview); n=len(s.preview); s.pop('preview'); db.insert('importaciones',{'archivo':'Carga múltiple','cantidad':n}); st.success('Padrón guardado.'); st.rerun()
            except Exception as e: st.error(str(e))
    st.subheader('Alta o actualización individual')
    opts={f"{r['carne']} | {r['cohorte']}":r for r in registry}; target=st.selectbox('Registro',['Nuevo']+list(opts)); old=opts.get(target,{})
    with st.form('individual'+target):
        record={f:st.text_input(f.replace('_',' ').title(),value=old.get(f,''),disabled=bool(old) and f in ('carne','cohorte')) for f in FIELDS}
        status=['Por verificar','Vigente','No vigente']; record['estado']=st.selectbox('Estado',status,index=status.index(old.get('estado','Por verificar'))); submit=st.form_submit_button('Guardar registro')
    if submit:
        if not carne(record['carne']) or not all(record[f].strip() for f in ('nombre','cohorte','beca')): st.error('Complete carné numérico, nombre, cohorte y beca.')
        else:
            try:
                record.update(carne=carne(record['carne']),correo=email(record['correo']),correo_personal=email(record['correo_personal']),fuente='Edición manual'); db.upsert([record]); st.success('Registro guardado.'); st.rerun()
            except Exception as e: st.error(str(e))
elif page=='Resultados':
    if 'results' not in s: st.info('Genere primero un corte en Inicio y Canvas.'); st.stop()
    df=s.results; st.caption('Corte: '+s.scope['fecha']+' · '+s.scope.get('modo','Calificaciones y entregas'));
    if s.scope.get('modo')=='Solo calificaciones': st.info('Informe de notas: no se consultaron entregas. El avance y las actividades pendientes no están disponibles.')
    if s.errors: st.error('Informe parcial: '+', '.join(s.errors)+'. No se puede guardar como corte completo.')
    if df.empty: st.warning('No se obtuvieron inscripciones activas.'); st.stop()
    confirmed=df['Estado beca']!='Sin confirmar'; matched=set(zip(df.loc[confirmed,'Carné'],df.loc[confirmed,'Cohorte'])); absent=pd.DataFrame([r for r in s.registry_at_cut if (r['carne'],r['cohorte']) not in matched]).drop(columns=['correo_personal'],errors='ignore')
    a,b,c=st.columns(3); a.metric('Estudiantes consultados',df['ID Canvas'].nunique()); b.metric('Con registro vinculado',df.loc[confirmed,'ID Canvas'].nunique()); c.metric('Registros sin vincular en alcance',len(absent))
    mode=st.radio('Población',['Con registro de beca','Todos','Sin vinculación confirmada'],horizontal=True,index=0 if confirmed.any() else 1); view=df[confirmed] if mode=='Con registro de beca' else df[~confirmed] if mode=='Sin vinculación confirmada' else df
    for col in ['Cohorte','Beca','Empresa','Estado beca','Curso','Riesgo desconexión']:
        selected=st.multiselect(col,sorted(view[col].dropna().unique().tolist()),key='filter'+col)
        if selected: view=view[view[col].isin(selected)]
    st.caption('Los promedios son simples, solo con notas disponibles. Sin dato no equivale a cero. El avance considera actividades vencidas aplicables con información disponible.')
    summary=consolidate(view); tabs=st.tabs(['Consolidado','Detalle por curso','Ficha individual','Sin vincular','Validación','Por beca'])
    with tabs[0]:
        st.dataframe(summary,hide_index=True); chart=view.groupby('Curso')['Nota actual %'].mean(); st.bar_chart(chart)
    with tabs[1]: st.dataframe(view,hide_index=True)
    with tabs[2]:
        ids={str(r['ID Canvas']):f"{r['Estudiante']} · {r['Carné']} · {r['ID Canvas']}" for _,r in view.drop_duplicates('ID Canvas').iterrows()}
        if ids:
            uid=st.selectbox('Estudiante',list(ids),format_func=ids.get); st.dataframe(view[view['ID Canvas']==uid],hide_index=True)
    with tabs[3]: st.caption('No vinculado en los cursos consultados; no implica que el estudiante no esté inscrito.'); st.dataframe(absent,hide_index=True)
    with tabs[4]:
        st.subheader('Diagnóstico de vinculación')
        st.dataframe(df.groupby(['Coincidencia','Identificadores Canvas disponibles'],dropna=False)['ID Canvas'].nunique().reset_index(name='Estudiantes'),hide_index=True)
        st.dataframe(df[~confirmed],hide_index=True)
        st.caption('Confirme la identidad con el padrón institucional antes de vincular. No se vincula automáticamente por nombre.')
        candidates=df[~confirmed & ~df['Coincidencia'].str.contains('Conflicto',na=False)].drop_duplicates('ID Canvas')
        if not candidates.empty:
            people={r['ID Canvas']:r['Estudiante'] for _,r in candidates.iterrows()}
            uid=st.selectbox('Estudiante Canvas por validar',list(people),format_func=lambda u:f'{people[u]} · {u}')
            available=[r for r in s.registry_at_cut if (r['carne'],r['cohorte']) not in matched]
            def words(name): return sorted(key(w) for w in str(name).split() if key(w))
            available.sort(key=lambda r:(words(r['nombre'])!=words(people[uid]),r['nombre']))
            choices={(r['carne'],r['cohorte']):r for r in available}
            if choices:
                target=st.selectbox('Registro de beca',list(choices),index=None,format_func=lambda t:f"{choices[t]['nombre']} · {t[0]} · {t[1]} · {choices[t]['beca']}")
                checked=st.checkbox('He verificado que ambos registros pertenecen al mismo estudiante',key='confirm_identity')
                if st.button('Confirmar vinculación',disabled=not checked or target is None):
                    updated=pd.DataFrame(confirm_matches(df.to_dict('records'),s.registry_at_cut,{uid:target}))
                    if (updated.loc[updated['ID Canvas']==uid,'Coincidencia']=='Confirmación manual').any():
                        s.results=updated; st.rerun()
                    else: st.error('No se pudo confirmar: existe un conflicto de identidad o un carné ya asignado.')
            st.caption('Las confirmaciones se conservan en este corte y su historial, no se reutilizan automáticamente en nuevos cortes.')
    executive=view.groupby(['Beca','Empresa'],dropna=False).agg(Becarios=('ID Canvas','nunique'),Resultados=('ID curso','size'),Nota_media=('Nota actual %','mean'),Avance_medio=('Avance %','mean')).reset_index()
    with tabs[5]:
        st.caption('Medias por inscripción estudiante-curso; no ponderadas por créditos.')
        st.dataframe(executive,hide_index=True)
    detail=s.details; detail=detail.merge(view[['ID Canvas','ID curso']].drop_duplicates(),on=['ID Canvas','ID curso']) if not detail.empty else detail
    st.download_button('Descargar informe Excel',excel({'Consolidado':summary,'Por curso':view,'Actividades':detail,'Por beca':executive,'Sin vincular':absent,'Alcance':pd.DataFrame([{'Fecha':s.scope['fecha'],'Cursos y secciones':json.dumps(s.scope['cursos'],ensure_ascii=False),'Cohortes':', '.join(s.scope['cohortes']) or 'Todas','Modo':s.scope.get('modo','Calificaciones y entregas'),'Errores':', '.join(s.errors) or 'Ninguno'}])}),'SISBE_resultados.xlsx',mime='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
    if st.button('Guardar corte completo en historial',disabled=bool(s.errors) or not confirmed.any()):
        try: db.insert('cortes',{'alcance':s.scope,'resultados':json.loads(df.to_json(orient='records'))}); st.success('Corte guardado.')
        except Exception as e: st.error(str(e))
else:
    st.subheader('Historial de cortes')
    cuts=db.rows('cortes',{'select':'id,fecha,alcance','order':'fecha.desc'}); labels={c['id']:c['fecha'] for c in cuts}
    if not cuts: st.info('Todavía no hay cortes guardados.')
    else:
        selected=st.selectbox('Corte',list(labels),format_func=labels.get); cut=db.rows('cortes',{'id':'eq.'+selected,'select':'resultados,alcance'})[0]; df=pd.DataFrame(cut['resultados']); st.dataframe(df,hide_index=True); st.download_button('Descargar corte',excel({'Consolidado':consolidate(df),'Por curso':df}),'corte.xlsx')
