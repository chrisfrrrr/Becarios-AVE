import requests
class DB:
    def __init__(self,url,key):
        self.url=url.rstrip('/'); self.key=key
    def request(self,method,path,**kw):
        headers={'apikey':self.key,'Authorization':'Bearer '+self.key,**kw.pop('headers',{})}
        r=requests.request(method,self.url+path,headers=headers,timeout=45,allow_redirects=False,**kw)
        if not 200<=r.status_code<300: raise RuntimeError(f'Supabase rechazó la operación ({r.status_code}). Revise la configuración del servidor.')
        return r.json() if r.content else None
    def rows(self,table,params=None):
        out=[]; offset=0
        while True:
            batch=self.request('GET','/rest/v1/'+table,params={**(params or {}),'limit':500,'offset':offset})
            out+=batch
            if len(batch)<500:return out
            offset+=len(batch)
    def upsert(self,rows):
        return self.request('POST','/rest/v1/becarios',params={'on_conflict':'carne,cohorte'},headers={'Prefer':'resolution=merge-duplicates,return=minimal'},json=rows)
    def insert(self,table,row): return self.request('POST','/rest/v1/'+table,headers={'Prefer':'return=minimal'},json=row)
