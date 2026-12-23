"""Public voting blueprint. Public endpoints have no invoice permissions or data."""
import hashlib
import hmac
import io
import secrets
import threading
from pathlib import Path

from flask import Blueprint, abort, current_app, g, jsonify, redirect, render_template, request, send_file, url_for, flash
from itsdangerous import BadSignature, URLSafeTimedSerializer
from PIL import Image, ImageOps, UnidentifiedImageError
from .store import Store, VoteError

def register_logo_vote(app, data_dir, admin_required):
    store=Store(Path(data_dir)/'logo-vote'/'votes.sqlite3')
    bp=Blueprint('logo_vote',__name__,url_prefix='/logo-vote')
    cookie='pp_logo_voter'
    ready=False
    ready_lock=threading.Lock()
    def signer():
        return URLSafeTimedSerializer(current_app.secret_key,salt='pp-logo-voter-v1')

    @bp.before_request
    def voter_identity():
        nonlocal ready
        if not ready:
            with ready_lock:
                if not ready:
                    store.initialize()
                    ready=True
        if request.endpoint=='logo_vote.upload' and request.content_length and request.content_length>7_000_000:
            return jsonify(error='Maximum file size is 6 MB.'),413
        signed=request.cookies.get(cookie,'')
        try:
            voter=signer().loads(signed)
            if not isinstance(voter,str) or len(voter)!=48:
                raise BadSignature('Invalid voter')
        except BadSignature:
            voter=secrets.token_hex(24)
            g.logo_new_cookie=signer().dumps(voter)
        g.logo_voter=voter
        key=str(current_app.secret_key).encode()
        g.logo_csrf=hmac.new(key,('logo-vote:'+voter).encode(),hashlib.sha256).hexdigest()
        if request.method=='POST':
            token=request.headers.get('X-Logo-CSRF') or request.form.get('csrf','')
            if not hmac.compare_digest(token,g.logo_csrf):
                abort(403)

    @bp.after_request
    def no_cache(response):
        if getattr(g,'logo_new_cookie',None):
            response.set_cookie(cookie,g.logo_new_cookie,max_age=365*86400,httponly=True,
                                secure=True,samesite='Lax',path='/logo-vote')
        response.headers['Cache-Control']='no-store'
        return response

    @bp.get('/')
    @bp.get('')
    def index():
        return render_template('logo_vote.html',csrf=g.logo_csrf)

    @bp.get('/api/results')
    def results():
        data=store.overview(g.logo_voter,request.args.get('round',type=int))
        # The only voter profile returned is that of the current browser.
        return jsonify(data)

    @bp.get('/image/<int:design_id>')
    def design_image(design_id):
        row=store.image(design_id)
        if not row or not row['image']:
            abort(404)
        return send_file(io.BytesIO(row['image']),mimetype='image/webp')

    @bp.post('/api/vote')
    def vote():
        body=request.get_json(silent=True)
        if not isinstance(body,dict):
            return jsonify(error='Invalid request'),400
        try:
            rid=body.get('round_id')
            if type(rid) is not int:
                raise VoteError('Invalid round.')
            store.save_vote(g.logo_voter,rid,body.get('choices',[]),body.get('name'),body.get('department'),body.get('email'))
            return jsonify(ok=True)
        except (VoteError,TypeError):
            return jsonify(error='Unable to save. Check your name, selected designs, round status and allowed number of choices.'),400

    @bp.post('/api/comment')
    def comment():
        try:
            body=request.get_json(silent=True)
            if not isinstance(body,dict) or type(body.get('design_id')) is not int:
                raise VoteError('Invalid comment.')
            store.add_comment(g.logo_voter,body['design_id'],body.get('name'),body.get('body'))
            return jsonify(ok=True)
        except (VoteError,TypeError) as e:
            return jsonify(error=str(e)),400

    @bp.post('/api/upload')
    def upload():
        try:
            if request.content_length and request.content_length>7_000_000:
                return jsonify(error='Maximum file size is 6 MB.'),413
            f=request.files.get('image')
            raw=f.read(6_000_001) if f else b''
            if not raw or len(raw)>6_000_000:
                raise VoteError('Please select an image under 6 MB.')
            with Image.open(io.BytesIO(raw)) as im:
                if im.format not in ('PNG','JPEG','WEBP') or im.width*im.height>20_000_000:
                    raise VoteError('Use PNG, JPEG or WebP under 20 megapixels.')
                im=ImageOps.exif_transpose(im)
                im.thumbnail((1600,1600))
                im=im.convert('RGBA' if 'A' in im.getbands() else 'RGB')
                out=io.BytesIO()
                im.save(out,'WEBP',quality=88)
            store.upload(g.logo_voter,request.form.get('name'),request.form.get('author'),out.getvalue())
            return jsonify(ok=True)
        except (VoteError,UnidentifiedImageError,OSError,Image.DecompressionBombError) as e:
            return jsonify(error='Invalid image or upload limit. '+str(e)[:160]),400

    @bp.get('/admin')
    @admin_required
    def admin():
        return render_template('logo_vote_admin.html',csrf=g.logo_csrf,overview=store.overview(g.logo_voter),**store.admin_data())

    @bp.get('/admin/image/<int:design_id>')
    @admin_required
    def admin_image(design_id):
        row=store.image(design_id,admin=True)
        if not row or not row['image']:
            abort(404)
        return send_file(io.BytesIO(row['image']),mimetype='image/webp')

    @bp.post('/admin/action')
    @admin_required
    def admin_action():
        try:
            action=request.form['action']
            if action=='state':
                store.set_state(int(request.form['round_id']),request.form['state'])
            elif action=='next':
                store.next_round(int(request.form['round_id']),request.form['name'],int(request.form['limit']),
                    int(request.form.get('top_n') or 0),[int(x) for x in request.form.getlist('manual')])
            elif action=='moderate':
                store.moderate(request.form['kind'],int(request.form['id']),request.form['decision'])
            else:
                abort(400)
            flash('Logo 评选已更新。','success')
        except (VoteError,ValueError,KeyError) as e:
            flash(str(e) or '操作失败','error')
        return redirect(url_for('logo_vote.admin'))

    @bp.get('/admin/export')
    @admin_required
    def export():
        # Protect the spreadsheet against formula injection from public text fields.
        def safe(x):
            x=str(x or '')
            return "'"+x if x.lstrip().startswith(('=','+','-','@')) or x.startswith(('\t','\r','\n')) else x
        from openpyxl import Workbook
        wb=Workbook()
        ws=wb.active
        ws.title='Logo votes'
        ws.append(['Round','Name','Department','Email','Design','Time (Unix)'])
        for b in store.admin_data()['ballots']:
            ws.append([safe(b[k]) for k in ('round_name','name','department','email','design_name','created')])
        ws.freeze_panes='A2'
        out=io.BytesIO()
        wb.save(out)
        out.seek(0)
        return send_file(out,mimetype='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',as_attachment=True,download_name='logo-votes.xlsx')

    app.register_blueprint(bp)
    return store
