"""Importación, identidad y métricas; sin dependencias de Streamlit."""
import re, unicodedata, csv
from io import BytesIO, StringIO
from datetime import datetime, timezone
from collections import defaultdict
import pandas as pd
from openpyxl import load_workbook

FIELDS=['carne','nombre','correo','correo_personal','carrera','beca','empresa','situacion','cohorte','asesor']
ALIASES={'carne':['carne','carnet','numerodecarne'],'nombre':['nombre','nombrecompleto'],'correo':['correouvg','correoinstitucional','correo','email'],'correo_personal':['correoelectronicopersonal','correopersonal'],'carrera':['carrera'],'beca':['beca','tipobeca','tipodebeca'],'empresa':['empresa','patrocinador'],'situacion':['situacion','estadobeca'],'asesor':['asesorbienestar','asesordebienestar']}
def clean(v):
    return '' if v is None else str(v).strip()
def key(v):
    return re.sub('[^a-z0-9]','',unicodedata.normalize('NFKD',clean(v).lower()).encode('ascii','ignore').decode())
def carne(v):
    s=clean(v).removesuffix('.0')
    return s if s.isdigit() else ''
def email(v): return clean(v).lower() if '@' in clean(v) else ''
def state(v):
    k=key(v)
    if any(x in k for x in ('pierdelabeca','desertor','retir','suspend','cancel','renuncia')): return 'No vigente'
    if k in ('activo','activa','vigente'): return 'Vigente'
    return 'Por verificar' # vacío no acredita vigencia

def import_file(data, filename, cohort):
    if not cohort.strip(): raise ValueError('Indique la cohorte.')
    if filename.lower().endswith('.csv'):
        raw=data.decode('utf-8-sig'); dialect=csv.Sniffer().sniff(raw[:8192],delimiters=',;\t'); sheets=[('CSV',list(csv.reader(StringIO(raw),dialect)))]
    else:
        wb=load_workbook(BytesIO(data),read_only=True,data_only=True)
        sheets=[(s.title,list(s.iter_rows(max_col=min(s.max_column,80),values_only=True))) for s in wb]; wb.close()
    out=[]; issues=[]
    for sheet, rows in sheets:
        header=None
        for i,row in enumerate(rows[:25]):
            keys=[key(x) for x in row]; pos={f:next((j for j,k in enumerate(keys) if k in a),None) for f,a in ALIASES.items()}
            if pos['carne'] is not None and pos['beca'] is not None and pos['nombre'] is not None: header=i; break
        if header is None: continue
        for i,row in enumerate(rows[header+1:],header+2):
            r={f:clean(row[j]) if j is not None and j<len(row) else '' for f,j in pos.items()}
            if not any(r.values()): continue
            r['carne']=carne(r['carne']); r['correo']=email(r['correo']); r['correo_personal']=email(r['correo_personal'])
            if not r['carne'] or not r['nombre'] or not r['beca']:
                issues.append(f'{sheet}, fila {i}: falta carné, nombre o beca.'); continue
            r.update(cohorte=cohort.strip(), estado=state(r['situacion']), fuente=f'{filename} / {sheet} / {i}')
            out.append(r)
    if not out: raise ValueError('No se encontraron registros válidos.')
    return out,issues

def identity(user):
    emails={email(user.get(k)) for k in ('email','login_id','sis_user_id')}-{''}
    ids={carne(user.get(k)) for k in ('sis_user_id','login_id')}-{''}
    for e in emails:
        if e.endswith('@uvg.edu.gt'):
            m=re.search(r'(\d+)$',e.split('@')[0]);
            if m: ids.add(m.group(1))
    return ids,emails

def match(user,registry):
    ids,emails=identity(user); byid=[r for r in registry if r['carne'] in ids]; bye=[r for r in registry if emails & {email(r.get('correo')),email(r.get('correo_personal'))}-{''}]
    matches={ (r['carne'],r['cohorte']):r for r in byid+bye }
    if len(matches)>1: return None,'Conflicto de identidad/cohorte'
    if matches:
        r=next(iter(matches.values()))
        if ids and (r['carne'] not in ids or len(ids)>1): return None,'Conflicto carné/correo'
        return r,'Carné y correo' if byid and bye else 'Carné' if byid else 'Correo'
    return None,'Nombre por validar' if any(key(r['nombre'])==key(user.get('name')) for r in registry) else 'Sin identificadores Canvas' if not ids and not emails else 'Sin coincidencia en padrón'

def dt(v):
    try:
        x=datetime.fromisoformat(str(v).replace('Z','+00:00')); return x if x.tzinfo else x.replace(tzinfo=timezone.utc)
    except (ValueError,TypeError): return None

def metrics(assignments, submissions, now):
    # Solo actividades publicadas, evaluables, con vencimiento conocido y aplicable.
    expected=done=late=unknown=0; pending=[]; detail=[]
    for a in assignments:
        if a.get('published') is False or 'not_graded' in (a.get('submission_types') or []): continue
        s=submissions.get(str(a['id']))
        if s and s.get('excused'): continue
        if s is None: unknown+=1; continue
        due=dt(s.get('cached_due_date'))
        if not due and not a.get('only_visible_to_overrides') and not any(x.get('id') for x in (a.get('all_dates') or []) if isinstance(x,dict)):
            due=dt(a.get('due_at'))
        if not due: unknown+=1; continue
        if due>now: continue
        expected+=1
        submitted=dt(s.get('submitted_at')); graded=s.get('score') is not None and s.get('workflow_state')=='graded' and not s.get('missing')
        completed=bool((submitted and submitted<=now) or graded)
        done+=int(completed); late+=int(completed and bool(s.get('late') or (submitted and submitted>due)))
        if not completed: pending.append(a.get('name','Actividad'))
        detail.append({'Actividad':a.get('name',''),'Vencimiento':due.isoformat(),'Entregada':completed,'Puntos':s.get('score'),'Puntos posibles':a.get('points_possible')})
    return {'Esperadas':expected,'Completadas':done,'Pendientes':expected-done,'Tardías':late,'Avance %':round(100*done/expected,2) if expected else None,'Actividades sin dato aplicable':unknown,'Detalle pendientes':' | '.join(pending)},detail

def safe_error(exc):
    # No mostrar cuerpos HTTP, URLs, tokens ni datos personales.
    msg=str(exc)
    code=re.search(r'\b(400|401|403|404|406|429|500|502|503|504)\b',msg)
    if code: return 'HTTP '+code.group(1)
    if 'Paginación' in msg: return 'Paginación incompleta'
    if 'demasiado' in msg or 'timeout' in msg.lower(): return 'Tiempo de espera agotado'
    return type(exc).__name__

def scan_course(api,course,sections,registry,now,issues=None,grades_only=False):
    issues=[] if issues is None else issues
    cid=course['id']; enroll=api.list_enrollments(cid)
    def optional(stage, fn, default):
        try: return fn()
        except Exception as exc:
            issues.append(stage+': '+safe_error(exc)); return default
    students=optional('Directorio de estudiantes',lambda:{str(u['id']):u for u in api.list_course_students(cid)}, {})
    grouped=defaultdict(list)
    for e in enroll:
        if str(e.get('course_section_id')) in sections: grouped[str(e['user_id'])].append(e)
    if not grouped: return [],[]
    assignments=None if grades_only else optional('Actividades',lambda:api.list_assignments(cid),None); subs=defaultdict(dict); submissions_ok=assignments is not None
    if assignments:
        items=optional('Entregas',lambda:api.list_submissions(cid,student_ids=list(grouped),assignment_ids=[a['id'] for a in assignments]),None)
        submissions_ok=items is not None
        for item in items or []:
            for s in item.get('submissions') or ([item] if 'assignment_id' in item else []):
                uid=str(s.get('user_id') or item.get('user_id')); subs[uid][str(s.get('assignment_id'))]=s
    rows=[]; details=[]
    for uid, es in grouped.items():
        user={**(es[0].get('user') or {}),**{k:v for k,v in students.get(uid,{}).items() if v is not None and v!=''}}
        r,method=match(user,registry); ids,emails=identity(user)
        grades=[e.get('grades') or {} for e in es]; scores={g.get('current_score') for g in grades if g.get('current_score') is not None}; finals={g.get('final_score') for g in grades if g.get('final_score') is not None}
        last=max((d for e in es if (d:=dt(e.get('last_activity_at')))),default=None); hours=round(max(0,(now-last).total_seconds()/3600),1) if last else None
        m,detail=metrics(assignments or [],subs[uid],now)
        if not submissions_ok:
            m.update({k:None for k in ('Esperadas','Completadas','Pendientes','Tardías','Avance %','Actividades sin dato aplicable')}); m['Detalle pendientes']='No solicitado: solo calificaciones' if grades_only else 'Sin datos de actividades o entregas'
        m['Identificadores Canvas disponibles']=', '.join(k for k in ('sis_user_id','login_id','email','integration_id') if user.get(k)) or 'Ninguno'
        m['Estado consulta']='Parcial' if issues else 'Solo calificaciones' if grades_only else 'Completa'
        row={'ID Canvas':uid,'Carné':r['carne'] if r else next(iter(ids)) if len(ids)==1 else '', 'Estudiante':user.get('name') or (r or {}).get('nombre',''), 'Correo':(r or {}).get('correo') or next(iter(sorted(emails)),''),'Cohorte':(r or {}).get('cohorte',''),'Beca':(r or {}).get('beca','Sin registro confirmado'),'Empresa':(r or {}).get('empresa',''),'Estado beca':(r or {}).get('estado','Sin confirmar'),'Situación original':(r or {}).get('situacion',''),'Carrera':(r or {}).get('carrera',''),'Asesor':(r or {}).get('asesor',''),'Coincidencia':method,'ID curso':str(cid),'Curso':course.get('name',''),'Sección':', '.join(sorted({sections[str(e['course_section_id'])] for e in es})),'Nota actual %':next(iter(scores)) if len(scores)==1 else None,'Nota final Canvas %':next(iter(finals)) if len(finals)==1 else None,'Horas desconexión':hours,'Riesgo desconexión':'Sin dato' if hours is None else 'Alto' if hours>72 else 'Medio' if hours>24 else 'Bajo','Fecha corte':now.isoformat(),**m}
        rows.append(row); details.extend({'ID Canvas':uid,'ID curso':str(cid),'Estudiante':row['Estudiante'],'Curso':row['Curso'],**d} for d in detail)
    return rows,details

def consolidate(df):
    if df.empty: return df
    ident=['ID Canvas','Carné','Estudiante','Correo','Cohorte','Beca','Empresa','Estado beca','Carrera','Asesor']
    base=df[ident].drop_duplicates('ID Canvas').set_index('ID Canvas')
    base['Cursos']=df.groupby('ID Canvas')['ID curso'].nunique(); base['Promedio simple %']=df.groupby('ID Canvas')['Nota actual %'].mean(); base['Cursos con nota']=df.groupby('ID Canvas')['Nota actual %'].count()
    for (cid,course),g in df.groupby(['ID curso','Curso']):
        g=g.set_index('ID Canvas')
        for col in ['Nota actual %','Avance %','Pendientes','Sección','Riesgo desconexión']:
            base[f'{course} [{cid}] · {col}']=g[col]
    return base.reset_index()

def excel(tables):
    b=BytesIO()
    with pd.ExcelWriter(b,engine='openpyxl') as writer:
        for name,df in tables.items():
            safe=df.copy().map(lambda x: "'"+x if isinstance(x,str) and x.startswith(('=','+','-','@')) else x)
            safe.to_excel(writer,sheet_name=name[:31],index=False); ws=writer.sheets[name[:31]]; ws.freeze_panes='A2'; ws.auto_filter.ref=ws.dimensions
            from openpyxl.styles import Font,PatternFill
            for c in ws[1]: c.font=Font(bold=True,color='FFFFFF'); c.fill=PatternFill('solid',fgColor='17483B')
            for cells in ws.columns:
                ws.column_dimensions[cells[0].column_letter].width=min(48,max(13,len(str(cells[0].value))+2))
    return b.getvalue()

def reconcile(rows):
    """Mantiene una identidad coherente por usuario Canvas en todos los cursos."""
    groups=defaultdict(list)
    for row in rows: groups[row['ID Canvas']].append(row)
    fields=['Carné','Cohorte','Beca','Empresa','Estado beca','Situación original','Carrera','Asesor']
    for group in groups.values():
        known=[r for r in group if r['Estado beca']!='Sin confirmar']
        keys={(r['Carné'],r['Cohorte']) for r in known}
        if len(keys)>1 or any('Conflicto' in r['Coincidencia'] for r in group) or (known and any(r['Carné'] and r['Carné']!=known[0]['Carné'] for r in group)):
            for r in group:
                r.update({'Cohorte':'','Beca':'Sin registro confirmado','Empresa':'','Estado beca':'Sin confirmar','Situación original':'','Carrera':'','Asesor':'','Coincidencia':'Conflicto entre cursos'})
        elif known:
            for r in group:
                if r['Estado beca']=='Sin confirmar':
                    r.update({f:known[0][f] for f in fields}); r['Coincidencia']='Identidad Canvas confirmada en otro curso'
    return rows


def confirm_matches(rows, registry, mapping):
    """Apply explicit human confirmations, one Canvas user per registry identity."""
    lookup={(r['carne'],r['cohorte']):r for r in registry}
    used={(r['Carné'],r['Cohorte']):r['ID Canvas'] for r in rows if r['Estado beca']!='Sin confirmar'}
    for uid, target in mapping.items():
        target=tuple(target); r=lookup.get(target)
        group=[x for x in rows if x['ID Canvas']==uid]
        if not r or not group or target in used and used[target]!=uid: continue
        if any(x['Estado beca']!='Sin confirmar' or 'Conflicto' in x['Coincidencia'] or (x['Carné'] and x['Carné']!=r['carne']) for x in group): continue
        for x in group:
            x.update({'Carné':r['carne'],'Cohorte':r['cohorte'],'Beca':r['beca'],'Empresa':r.get('empresa',''),'Estado beca':r['estado'],'Situación original':r.get('situacion',''),'Carrera':r.get('carrera',''),'Asesor':r.get('asesor',''),'Coincidencia':'Confirmación manual'})
        used[target]=uid
    return rows
