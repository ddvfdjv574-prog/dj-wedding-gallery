import os, secrets, sqlite3, uuid, hmac
from pathlib import Path
from flask import Flask, request, session, redirect, abort, send_from_directory, render_template_string, jsonify
from PIL import Image, ImageOps
from werkzeug.utils import secure_filename
ROOT=Path(os.environ.get('GALLERY_DATA','data')).resolve(); ROOT.mkdir(parents=True,exist_ok=True)
for d in ('original','thumb'): (ROOT/d).mkdir(exist_ok=True)
app=Flask(__name__); app.secret_key=os.environ['SECRET_KEY']; app.config.update(MAX_CONTENT_LENGTH=80*1024*1024, SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax', SESSION_COOKIE_SECURE=os.getenv('HTTPS')=='1')
GUEST=os.environ['GUEST_PASSWORD']; ADMIN=os.environ['ADMIN_PASSWORD']
if not GUEST or not ADMIN or GUEST==ADMIN: raise ValueError('Use distinct nonempty passwords')
def db():
 c=sqlite3.connect(ROOT/'gallery.sqlite'); c.execute('CREATE TABLE IF NOT EXISTS photos(id TEXT PRIMARY KEY, name TEXT)'); return c
@app.before_request
def csrf():
 if request.method=='POST' and not hmac.compare_digest(session.get('csrf','missing'),request.headers.get('X-CSRF-Token',request.form.get('csrf',''))): abort(403)
@app.get('/')
def home():
 session.setdefault('csrf',secrets.token_hex(24)); return render_template_string(PAGE,role=session.get('role',''),token=session['csrf'])
@app.post('/login')
def login():
 p=request.form.get('password',''); role='admin' if hmac.compare_digest(p.encode(),ADMIN.encode()) else 'guest' if hmac.compare_digest(p.encode(),GUEST.encode()) else ''
 if not role: return 'Fel lösenord. <a href="/">Försök igen</a>',401
 session.clear(); session['role']=role; return redirect('/')
@app.post('/logout')
def logout(): session.clear(); return redirect('/')
def auth(admin=False):
 if session.get('role') not in (('admin',) if admin else ('admin','guest')): abort(403)
@app.get('/photos')
def photos():
 auth(); offset=max(0,request.args.get('offset',0,type=int));
 with db() as c: rows=c.execute('SELECT id,name FROM photos ORDER BY rowid LIMIT 60 OFFSET ?', (offset,)).fetchall(); total=c.execute('SELECT count(*) FROM photos').fetchone()[0]
 return jsonify(items=[dict(id=i,name=n) for i,n in rows],total=total)
@app.post('/upload')
def upload():
 auth(True); f=request.files['photo']; i=uuid.uuid4().hex; name=secure_filename(f.filename) or 'photo.jpg'; p=ROOT/'original'/i
 try:
  f.save(p)
  with Image.open(p) as im:
   if im.format not in ('JPEG','PNG','WEBP','TIFF'): raise ValueError('Unsupported image')
   im=ImageOps.exif_transpose(im); im.thumbnail((1200,1200)); im.convert('RGB').save(ROOT/'thumb'/i,'JPEG',quality=82)
  with db() as c: c.execute('INSERT INTO photos VALUES (?,?)',(i,name))
 except Exception:
  p.unlink(missing_ok=True); (ROOT/'thumb'/i).unlink(missing_ok=True); return 'Bilden kunde inte läsas',400
 return jsonify(ok=True)
@app.get('/image/<i>')
def thumb(i): auth(); return send_from_directory(ROOT/'thumb',i,mimetype='image/jpeg',max_age=0)
@app.get('/download/<i>')
def download(i):
 auth()
 with db() as c: row=c.execute('SELECT name FROM photos WHERE id=?',(i,)).fetchone()
 if not row: abort(404)
 return send_from_directory(ROOT/'original',i,as_attachment=True,download_name=row[0],max_age=0)
@app.post('/delete/<i>')
def delete(i):
 auth(True)
 with db() as c: c.execute('DELETE FROM photos WHERE id=?',(i,))
 for d in ('original','thumb'): (ROOT/d/i).unlink(missing_ok=True)
 return jsonify(ok=True)
PAGE='''<!doctype html><html lang="sv"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>D&amp;J Wedding Gallery</title><style>
*{box-sizing:border-box}body{margin:0;background:#faf7f1;color:#40382f;font:16px system-ui}header{text-align:center;padding:55px 15px 32px;border-bottom:1px solid #dfd3bf}h1{font:italic 48px Georgia;margin:12px 0}small{letter-spacing:4px;color:#947b55}main{max-width:1200px;margin:auto;padding:20px}button,a.btn{background:#806a49;color:white;border:0;border-radius:6px;padding:12px 18px;font:inherit;text-decoration:none;cursor:pointer}input{padding:12px;border:1px solid #c8b99f;border-radius:6px;font:inherit;max-width:100%}.login{max-width:360px;margin:50px auto;text-align:center}.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:8px}.tile{position:relative}.tile img{width:100%;aspect-ratio:3/4;object-fit:cover;cursor:pointer;display:block}.tile input{position:absolute;top:8px;left:8px;width:22px;height:22px}.bar{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-bottom:20px}dialog{border:0;background:#211e1a;color:white;width:100%;height:100%;max-width:none;max-height:none;margin:0;padding:12px}dialog[open]{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:12px}dialog img{max-width:100%;max-height:76vh;object-fit:contain}dialog .bar{justify-content:center;margin:0}progress{width:100%}@media(max-width:500px){h1{font-size:36px}.grid{grid-template-columns:repeat(2,1fr)}}
</style><header><small>22 AUGUSTI 2026</small><h1>D&amp;J<br><span style="font-size:.48em;letter-spacing:.18em;line-height:1.2;display:inline-block">WEDDING<br>GALLERY</span></h1><p>Minnen att bära med sig för alltid.</p></header><main>
{% if not role %}<form class="login" method="post" action="/login"><h2>Välkommen</h2><p>Ange lösenordet för att öppna galleriet.</p><input type="hidden" name="csrf" value="{{token}}"><input name="password" type="password" required placeholder="Lösenord"><p><button>Öppna galleriet</button></p></form>{% else %}
<div class="bar"><span id="count"></span><button id="multi">Spara markerade</button><form method="post" action="/logout"><input type="hidden" name="csrf" value="{{token}}"><button>Logga ut</button></form></div>
{% if role=='admin' %}<section><h2>Administratör</h2><input id="files" type="file" multiple accept="image/*"><button id="upload">Ladda upp</button><p id="status"></p><progress id="progress" value="0" max="1"></progress></section>{% endif %}
<div class="grid" id="grid"></div><p id="sentinel">Laddar…</p><dialog id="viewer"><button id="close">Stäng ×</button><img id="large"><div class="bar"><button id="prev">←</button><a class="btn" id="save">Spara original</a><button id="next">→</button>{% if role=='admin' %}<button id="remove">Radera</button>{% endif %}</div></dialog>
<script>
const token={{token|tojson}}, items=[], selected=new Set();let total=Infinity,busy=false,index=0;const $=id=>document.getElementById(id);async function load(){if(busy||items.length>=total)return;busy=true;try{let r=await fetch('/photos?offset='+items.length);if(!r.ok)throw Error();let d=await r.json();total=d.total;$('count').textContent=total+' bilder';for(let p of d.items){let n=items.length;items.push(p);let tile=document.createElement('div');tile.className='tile';let img=document.createElement('img');img.src='/image/'+p.id;img.loading='lazy';img.alt=p.name;img.onclick=()=>show(n);let cb=document.createElement('input');cb.type='checkbox';cb.setAttribute('aria-label','Markera '+p.name);cb.onchange=()=>cb.checked?selected.add(p.id):selected.delete(p.id);tile.append(img,cb);$('grid').append(tile)}$('sentinel').textContent=items.length>=total?'Alla bilder visas':'Visa fler';}catch(e){$('sentinel').textContent='Kunde inte ladda. Tryck för att försöka igen.'}finally{busy=false}}$('sentinel').onclick=load;new IntersectionObserver(e=>{if(e[0].isIntersecting)load()}).observe($('sentinel'));function show(n){if(n<0||n>=items.length)return;index=n;let p=items[n];$('large').src='/image/'+p.id;$('save').href='/download/'+p.id;if(!$('viewer').open)$('viewer').showModal();if(n>=items.length-3)load()}$('close').onclick=()=>$('viewer').close();$('prev').onclick=()=>show(index-1);$('next').onclick=()=>show(index+1);let x=0;$('large').ontouchstart=e=>x=e.touches[0].clientX;$('large').ontouchend=e=>{let dx=e.changedTouches[0].clientX-x;if(Math.abs(dx)>50)show(index+(dx<0?1:-1))};$('multi').onclick=()=>{if(!selected.size)return alert('Markera bilder först');for(let id of selected){let a=document.createElement('a');a.href='/download/'+id;a.download='';a.click()} };if($('upload'))$('upload').onclick=async()=>{let fs=$('files').files,failed=[];$('upload').disabled=true;$('progress').max=fs.length||1;for(let i=0;i<fs.length;i++){let f=new FormData();f.append('photo',fs[i]);try{let r=await fetch('/upload',{method:'POST',headers:{'X-CSRF-Token':token},body:f});if(!r.ok)throw Error()}catch(e){failed.push(fs[i].name)}$('progress').value=i+1;$('status').textContent=(i+1)+' / '+fs.length+' uppladdade försök'}$('upload').disabled=false;if(failed.length)alert('Misslyckades: '+failed.join(', '));location.reload()};if($('remove'))$('remove').onclick=async()=>{if(confirm('Radera bilden?')){let r=await fetch('/delete/'+items[index].id,{method:'POST',headers:{'X-CSRF-Token':token}});if(r.ok)location.reload()}};load();</script>{% endif %}</main></html>'''
if __name__=='__main__': app.run(host='127.0.0.1',port=8000)
