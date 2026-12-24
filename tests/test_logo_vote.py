"""Exercises SQLite in a temporary directory; never contacts the invoice database."""
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
spec=importlib.util.spec_from_file_location('logo_vote_store',ROOT/'invoice_tool/logo_vote/store.py')
mod=importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
Store, VoteError=mod.Store, mod.VoteError

class VoteStoreTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.store=Store(Path(self.temp.name)/'test.sqlite3')
        self.store.initialize()
        self.addCleanup(self.temp.cleanup)
    def test_seed_is_idempotent_and_initial_limit(self):
        self.store.initialize()
        a=self.store.overview('a')
        self.assertEqual(len(a['designs']),41)
        self.assertEqual([d['filename'] for d in a['designs'] if 23<=d['id']<=26],[f'design-{i}.webp' for i in range(23,27)])
        self.assertEqual([d['name'] for d in a['designs'] if d['filename']=='current-company-logo.webp'],['公司现用 Logo'])
        self.assertEqual(a['round']['max_choices'],5)
        self.assertEqual(a['votes'],0)
    def test_selection_update_and_withdraw(self):
        self.store.save_vote('a',1,[1,2,3,4,5],'Alice','a@example.com')
        self.store.save_vote('b',1,[1,3],'Bob')
        self.assertEqual(self.store.overview('a')['votes'],7)
        self.assertEqual(self.store.overview('a')['people'],2)
        with self.assertRaises(VoteError):
            self.store.save_vote('a',1,[1,2,3,4,5,6],'Alice')
        self.store.save_vote('a',1,[2,3],'Alice')
        self.assertEqual(self.store.overview('b')['chosen'],[1,3])
        self.assertEqual(self.store.overview('b')['profile']['name'],'Bob')
        self.assertEqual(self.store.overview('a')['votes'],4)
        self.store.save_vote('a',1,[],'')
        self.assertEqual(self.store.overview('a')['votes'],2)
        self.assertEqual(self.store.overview('a')['chosen'],[])
    def test_round_isolation_and_top_finalists(self):
        self.store.save_vote('a',1,[3,4,5],'Alice')
        self.store.save_vote('b',1,[3],'Bob')
        with self.assertRaises(VoteError):
            self.store.next_round(1,'Round 2',2,3,[])
        self.store.set_state(1,'closed')
        self.store.next_round(1,'Round 2',2,3,[])
        a=self.store.overview('a')
        self.assertEqual([d['id'] for d in a['designs']],[3,4,5])
        self.assertEqual(a['votes'],0)
        self.assertEqual(self.store.overview('a',1)['votes'],4)
        for rid,ids in [(1,[3]),(2,[1]),(2,[3,4,5])]:
            with self.assertRaises(VoteError):
                self.store.save_vote('a',rid,ids,'Alice')
        self.store.save_vote('a',2,[4],'Alice')
        self.assertEqual(self.store.overview('a',1)['chosen'],[3,4,5])
        self.assertEqual(self.store.overview('a',2)['chosen'],[4])
    def test_moderated_upload_and_comment(self):
        self.store.upload('u','New','Uploader',b'webp')
        pending=self.store.admin_data()['uploads'][0]
        self.assertIsNone(self.store.image(pending['id']))
        self.store.moderate('design',pending['id'],'approved')
        self.assertEqual(len(self.store.overview('a')['designs']),42)
        self.store.add_comment('u',pending['id'],'Uploader','Nice')
        self.assertEqual(self.store.overview('a')['comments'],[])
        comment=self.store.admin_data()['comments'][0]
        self.store.moderate('comment',comment['id'],'approved')
        self.assertEqual(len(self.store.overview('a')['comments']),1)
        self.store.moderate('comment',comment['id'],'rejected')
        self.assertEqual(self.store.overview('a')['comments'],[])
    def test_upgrade_existing_data_and_upload_collision(self):
        old_seed=Path(self.temp.name)/'old.json'
        old_seed.write_text(json.dumps([d for d in json.loads(self.store.seed_file.read_text()) if d['id']<=21]),encoding='utf-8')
        path=Path(self.temp.name)/'old.sqlite3'
        old=Store(path,old_seed)
        old.initialize()
        old.save_vote('alice',1,[1,2],'Alice','alice@example.com')
        old.upload('u','New upload','User',b'webp')
        self.assertEqual(old.admin_data()['uploads'][0]['id'],22)
        old.add_comment('alice',1,'Alice','Great')
        old.moderate('comment',old.admin_data()['comments'][0]['id'],'approved')
        with old.connect(True) as db:
            db.execute("UPDATE participants SET department='Legacy' WHERE id='alice'")
        upgraded=Store(path)
        upgraded.initialize()
        upgraded.initialize()
        data=upgraded.overview('alice')
        baseline=[d['id'] for d in data['designs'] if d['filename']=='current-company-logo.webp']
        self.assertEqual(baseline,[23])
        self.assertEqual(data['chosen'],[1,2])
        self.assertEqual(data['votes'],2)
        self.assertEqual(len(data['comments']),1)
        self.assertEqual(data['profile'],{'name':'Alice','email':'alice@example.com'})
        self.assertNotIn('department',upgraded.admin_data()['ballots'][0])
        upgraded.save_vote('alice',1,[1,23],'Alice','alice@example.com')
        with upgraded.connect() as db:
            self.assertEqual(db.execute("SELECT department FROM participants WHERE id='alice'").fetchone()[0],'Legacy')
        upgraded.set_state(1,'closed')
        upgraded.next_round(1,'Final',1,1,[])
        upgraded.initialize()
        self.assertEqual(len(upgraded.overview('alice')['designs']),1)

    def test_upgrade_22_candidates_add_four_and_keep_existing_votes(self):
        old_seed=Path(self.temp.name)/'v654.json'
        old_seed.write_text(json.dumps([d for d in json.loads(self.store.seed_file.read_text()) if d['id']<=22]),encoding='utf-8')
        path=Path(self.temp.name)/'existing.sqlite3'
        old=Store(path,old_seed)
        old.initialize()
        old.save_vote('a',1,[1,22],'Alice')
        old.upload('u','Existing upload','User',b'webp')
        uploaded=old.admin_data()['uploads'][0]['id']
        self.assertEqual(uploaded,23)
        old.moderate('design',uploaded,'approved')
        old.save_vote('b',1,[uploaded],'Bob')
        old.add_comment('a',22,'Alice','Keep this')
        old.moderate('comment',old.admin_data()['comments'][0]['id'],'approved')
        upgraded=Store(path)
        upgraded.initialize()
        upgraded.initialize()
        data=upgraded.overview('a')
        self.assertEqual(len(data['designs']),42)
        new=[d for d in data['designs'] if d['filename'] in {f'design-{i}.webp' for i in range(23,27)}]
        self.assertEqual([d['id'] for d in new],[24,25,26,27])
        self.assertEqual(data['chosen'],[1,22])
        self.assertEqual(data['votes'],3)
        self.assertEqual(len(data['comments']),1)
        self.assertEqual(upgraded.overview('b')['chosen'],[23])
        upgraded.save_vote('a',1,[24,25,26,27],'Alice')
        self.assertEqual(upgraded.overview('a')['chosen'],[24,25,26,27])

    def test_add_folder_candidates_without_reset(self):
        old_seed=Path(self.temp.name)/'v688.json'
        old_seed.write_text(json.dumps([d for d in json.loads(self.store.seed_file.read_text()) if d['id']<=26]),encoding='utf-8')
        path=Path(self.temp.name)/'current.sqlite3'
        old=Store(path,old_seed)
        old.initialize()
        old.save_vote('a',1,[17,22,26],'Alice')
        old.upload('u','Existing upload','User',b'webp')
        old.moderate('design',old.admin_data()['uploads'][0]['id'],'approved')
        old.save_vote('b',1,[27],'Bob')
        old.add_comment('a',22,'Alice','Keep this')
        old.moderate('comment',old.admin_data()['comments'][0]['id'],'approved')
        upgraded=Store(path)
        upgraded.initialize()
        upgraded.initialize()
        data=upgraded.overview('a')
        self.assertEqual(len(data['designs']),42)
        new=[d for d in data['designs'] if d['filename'] in {f'design-{i}.jpg' for i in range(27,42)}]
        self.assertEqual([d['id'] for d in new],list(range(28,43)))
        self.assertEqual(data['chosen'],[17,22,26])
        self.assertEqual(data['votes'],4)
        self.assertEqual(len(data['comments']),1)
        self.assertEqual(upgraded.overview('b')['chosen'],[27])
        upgraded.save_vote('a',1,[28,42],'Alice')
        self.assertEqual(upgraded.overview('a')['chosen'],[28,42])
        upgraded.set_state(1,'closed')
        upgraded.next_round(1,'Final',1,1,[])
        upgraded.initialize()
        self.assertEqual(len(upgraded.overview('a')['designs']),1)

    def test_upgrade_preserves_closed_round(self):
        old_seed=Path(self.temp.name)/'old.json'
        old_seed.write_text(json.dumps([d for d in json.loads(self.store.seed_file.read_text()) if d['id']<=21]),encoding='utf-8')
        path=Path(self.temp.name)/'closed.sqlite3'
        old=Store(path,old_seed)
        old.initialize()
        old.set_state(1,'closed')
        upgraded=Store(path)
        upgraded.initialize()
        self.assertEqual(len(upgraded.overview('a')['designs']),21)
        self.assertEqual(len(upgraded.admin_data()['approved']),41)

    def test_pause_and_validations(self):
        for choices in ([1,1],[99],['1'],[True]):
            with self.assertRaises(VoteError):
                self.store.save_vote('a',1,choices,'Alice')
        self.store.set_state(1,'paused')
        with self.assertRaises(VoteError):
            self.store.save_vote('a',1,[1],'Alice')
        self.store.set_state(1,'open')
        self.store.save_vote('a',1,[1],'Alice')


# HTTP/CSRF tests run without the invoice app or its production database.
try:
    from flask import Flask, request, abort
    import sys
    sys.path.insert(0,str(ROOT))
    from invoice_tool.logo_vote.routes import register_logo_vote
    from functools import wraps
    from jinja2 import ChoiceLoader, DictLoader
    import re
    import io
    from PIL import Image
except ImportError:
    Flask=None

@unittest.skipIf(Flask is None,'Flask dependencies unavailable')
class VoteHTTPTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        app=Flask(__name__,template_folder=str(ROOT/'templates'),static_folder=str(ROOT/'static'))
        app.secret_key='test-secret'
        app.jinja_loader=ChoiceLoader([DictLoader({'base.html':'{% block content %}{% endblock %}'}),app.jinja_loader])
        def admin_required(view):
            @wraps(view)
            def wrapped(*args,**kwargs):
                if request.headers.get('X-Test-Admin')!='yes':
                    abort(403)
                return view(*args,**kwargs)
            return wrapped
        self.store=register_logo_vote(app,self.temp.name,admin_required)
        self.client=app.test_client()
        self.url='https://localhost'
        page=self.client.get('/logo-vote',base_url=self.url)
        self.assertEqual(page.status_code,200)
        self.assertNotIn('id="department"',page.text)
        self.assertNotIn('collection-1.webp',page.text)
        self.assertNotIn('collection-2.webp',page.text)
        self.csrf=re.search(r'name="logo-csrf" content="([^"]+)"',page.text).group(1)
    def post(self,path,json):
        return self.client.post('/logo-vote'+path,json=json,headers={'X-Logo-CSRF':self.csrf},base_url=self.url)
    def test_public_vote_csrf_and_admin_auth(self):
        self.assertEqual(self.client.get('/logo-vote/admin',base_url=self.url).status_code,403)
        self.assertEqual(self.client.get('/logo-vote/admin/export',base_url=self.url).status_code,403)
        payload={'round_id':1,'choices':[1,2,3,4,5],'name':'Alice','department':'Ops'}
        self.assertEqual(self.client.post('/logo-vote/api/vote',json=payload,base_url=self.url).status_code,403)
        self.assertEqual(self.post('/api/vote',payload).status_code,200)
        result=self.client.get('/logo-vote/api/results',base_url=self.url).get_json()
        self.assertEqual(result['chosen'],[1,2,3,4,5])
        self.assertEqual(result['votes'],5)
        self.assertEqual(result['profile'],{'name':'Alice','email':''})
        with self.client.get('/static/logo-vote/current-company-logo.webp',base_url=self.url) as response:
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.mimetype,'image/webp')
        for i in range(23,27):
            with self.client.get(f'/static/logo-vote/design-{i}.webp',base_url=self.url) as response:
                self.assertEqual(response.status_code,200)
                self.assertEqual(response.mimetype,'image/webp')
        from openpyxl import load_workbook
        exported=self.client.get('/logo-vote/admin/export',headers={'X-Test-Admin':'yes'},base_url=self.url)
        self.assertEqual(exported.status_code,200)
        ws=load_workbook(io.BytesIO(exported.data),read_only=True).active
        self.assertEqual([c.value for c in ws[1]],['Round','Name','Email','Design','Time (Unix)'])
        self.assertEqual(self.post('/api/vote',{'round_id':1,'choices':[]}).status_code,200)
        other=self.client.application.test_client().get('/logo-vote/api/results',base_url=self.url).get_json()
        self.assertEqual(other['profile'],{})
        self.assertEqual(other['votes'],0)
        self.assertEqual(self.client.get('/logo-vote/admin',headers={'X-Test-Admin':'yes'},base_url=self.url).status_code,200)
    def test_upload_moderation(self):
        stream=io.BytesIO()
        Image.new('RGB',(50,50),'red').save(stream,'PNG')
        stream.seek(0)
        r=self.client.post('/logo-vote/api/upload',data={'image':(stream,'logo.png'),'name':'Test','author':'User'},headers={'X-Logo-CSRF':self.csrf},base_url=self.url)
        self.assertEqual(r.status_code,200)
        id=self.store.admin_data()['uploads'][0]['id']
        self.assertEqual(self.client.get('/logo-vote/image/'+str(id),base_url=self.url).status_code,404)
        self.store.moderate('design',id,'approved')
        self.assertEqual(self.client.get('/logo-vote/image/'+str(id),base_url=self.url).mimetype,'image/webp')

if __name__=='__main__':
    unittest.main()
