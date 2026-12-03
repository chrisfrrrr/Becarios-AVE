import unittest
from datetime import datetime, timezone
from io import BytesIO
from openpyxl import Workbook,load_workbook
import pandas as pd
from services.core import import_file, match, metrics, scan_course, consolidate, excel
NOW=datetime(2026,12,3,tzinfo=timezone.utc)
R={'carne':'123456','cohorte':'2026','nombre':'Ejemplo','correo':'abc123456@uvg.edu.gt','correo_personal':'','beca':'DESPEGA','empresa':'Ejemplo','estado':'Por verificar','situacion':'','carrera':'','asesor':''}
class Fake:
    def list_enrollments(self,cid): return [{'user_id':1,'course_section_id':sec,'grades':{'current_score':80,'final_score':70},'last_activity_at':'2026-12-01T00:00:00Z'} for sec in (10,20)]
    def list_course_students(self,cid): return [{'id':1,'name':'Ejemplo','sis_user_id':'123456'}]
    def list_assignments(self,cid): return [{'id':1,'name':'Tarea','due_at':'2026-12-02T00:00:00Z','published':True}]
    def list_submissions(self,cid,**kw): return [{'user_id':1,'submissions':[{'assignment_id':1,'submitted_at':'2026-12-01T00:00:00Z','score':8,'workflow_state':'graded'}]}]
class Test(unittest.TestCase):
    def test_import(self):
        w=Workbook(); sh=w.active; sh.append(['Título']); sh.append(['Carné','Nombre','Beca','Correo UVG','Situación','DPI']); sh.append([123456,'Ejemplo','DESPEGA','ABC123456@UVG.EDU.GT','DESERTOR','PRIVADO']); b=BytesIO(); w.save(b); r,issues=import_file(b.getvalue(),'ejemplo.xlsx','2026'); self.assertEqual(r[0]['estado'],'No vigente'); self.assertNotIn('DPI',r[0]); self.assertEqual(r[0]['correo'],R['correo']); self.assertFalse(issues)
    def test_match(self):
        self.assertEqual(match({'sis_user_id':'123456'},[R])[0],R)
        self.assertIsNone(match({'name':'Ejemplo'},[R])[0]); self.assertIsNone(match({'email':R['correo'],'sis_user_id':'999999'},[R])[0]); self.assertIsNone(match({'sis_user_id':'123456'},[R,{**R,'cohorte':'2027'}])[0])
    def test_metrics(self):
        a=[{'id':1,'due_at':'2026-12-02T00:00:00Z'},{'id':2,'due_at':'2026-12-05T00:00:00Z'},{'id':3,'due_at':'2026-12-02T00:00:00Z'}]; m,_=metrics(a,{'1':{'submitted_at':'2026-12-02T01:00:00Z'},'2':{}},NOW); self.assertEqual(m['Avance %'],100); self.assertEqual(m['Tardías'],1); self.assertEqual(m['Actividades sin dato aplicable'],1)
    def test_partial_preserves_grades(self):
        class Broken(Fake):
            def list_submissions(self,cid,**kw): raise RuntimeError('HTTP 403')
        issues=[]
        a,d=scan_course(Broken(),{'id':5,'name':'Matemáticas'},{'10':'A'},[R],NOW,issues=issues)
        self.assertEqual(a[0]['Nota actual %'],80)
        self.assertIsNone(a[0]['Avance %'])
        self.assertEqual(a[0]['Estado consulta'],'Parcial')
        self.assertEqual(issues,['Entregas: HTTP 403'])
    def test_missing_identifiers(self):
        self.assertEqual(match({'name':'Otro'},[R])[1],'Sin identificadores Canvas')
    def test_scan_export(self):
        a,d=scan_course(Fake(),{'id':5,'name':'Matemáticas'},{'10':'A','20':'B'},[R],NOW); self.assertEqual(len(a),1); self.assertEqual(a[0]['Sección'],'A, B'); self.assertEqual(a[0]['Nota actual %'],80); self.assertEqual(a[0]['Riesgo desconexión'],'Medio'); df=pd.DataFrame(a); summary=consolidate(df); self.assertEqual(summary.iloc[0]['Cursos'],1); b=excel({'Consolidado':summary,'Detalle':df}); self.assertEqual(load_workbook(BytesIO(b)).sheetnames,['Consolidado','Detalle'])
if __name__=='__main__':unittest.main()
