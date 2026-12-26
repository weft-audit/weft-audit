"""Local-only Codex reproduction. Requires pre-reviewed hook in disposable home."""
import os,json,queue,sys,time,subprocess,threading,signal,uuid,contextlib
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
root=Path(sys.argv[1]).resolve()
cli=Path(sys.argv[2]).resolve()
home=root/'h'
wd=root/'wd'
assert root.parent==Path('/private/tmp') and root.name.startswith('cdx56316.')
assert home.is_dir() and wd.is_dir() and not home.is_symlink() and not wd.is_symlink()
signal.alarm(240)
token='T56316_DELIVER_D1A7'
summary='T56316_SUMMARY_308B'
cmd="printf '%s\\n' '"+json.dumps(dict(hookSpecificOutput=dict(hookEventName="SessionStart",additionalContext=token)),separators=(',',':'))+"'"
assert json.loads((home/'hooks.json').read_text())==dict(hooks=dict(SessionStart=[dict(matcher='^compact$',hooks=[dict(type='command',command=cmd,timeout=5)])]))
calls=[]
stage='init'
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*a): pass
    def do_GET(self):
        self.send_error(404)
    def do_POST(self):
        if self.path!='/v1/responses':
            print('unexpected endpoint',self.path.split('?')[0][:40],flush=True)
            return self.send_error(404)
        assert int(self.headers['Content-Length'])<4000000
        obj=json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        user_input=obj['input']
        raw=json.dumps(user_input)
        roles=[x.get('role') for x in user_input if token in json.dumps(x)]
        calls.append((stage,summary in raw,raw.count(token),roles))
        value=summary if stage.startswith('compact') else 'synthetic reply'
        mid='msg_'+uuid.uuid4().hex
        rid='resp_'+uuid.uuid4().hex
        item=dict(type='message',role='assistant',id=mid,status='completed',content=[dict(type='output_text',text=value,annotations=[])])
        events=[
          dict(type='response.created',response=dict(id=rid,status='in_progress',output=[])),
          dict(type='response.output_item.done',item=item,output_index=0),
          dict(type='response.completed',response=dict(id=rid,status='completed',output=[item],usage=dict(input_tokens=128,output_tokens=12,total_tokens=140)))]
        body=''.join('event: '+e['type']+'\ndata: '+json.dumps(e)+'\n\n' for e in events).encode()
        self.send_response(200)
        self.send_header('Content-Type','text/event-stream')
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        self.wfile.write(body)
server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
threading.Thread(target=server.serve_forever,daemon=True).start()
url='http://127.0.0.1:'+str(server.server_port)+'/v1'
env=dict(HOME=str(home),CODEX_HOME=str(home),TMPDIR=str(root),PATH='/usr/bin:/bin:/usr/sbin:/sbin',LANG='en_US.UTF-8',HTTP_PROXY='http://127.0.0.1:1',HTTPS_PROXY='http://127.0.0.1:1',NO_PROXY='localhost,127.0.0.1',OPENAI_BASE_URL=url)
opts=['model_provider="fixture"','model_providers.fixture={name="fixture",base_url="'+url+'",wire_api="responses",requires_openai_auth=false,stream_max_retries=0,request_max_retries=0}','check_for_update_on_startup=false','analytics.enabled=false','features.hooks=true','features.shell_snapshot=false','model_auto_compact_token_limit=500000']
def reader(pipe,q):
    for line in pipe:q.put(line)
    q.put(None)
class Client:
    def __init__(self):
        self.q=queue.Queue()
        self.n=0
        self.notes=[]
        self.p=subprocess.Popen([str(cli),'app-server','--stdio']+sum((['-c',x] for x in opts),[]),cwd=wd,env=env,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
        threading.Thread(target=reader,args=(self.p.stdout,self.q),daemon=True).start()
    def stop(self):
        self.p.stdin.close()
        try:rc=self.p.wait(timeout=6)
        except subprocess.TimeoutExpired:
            self.p.terminate()
            try:self.p.wait(timeout=3)
            except subprocess.TimeoutExpired:self.p.kill();self.p.wait()
            raise RuntimeError('unclean shutdown')
        err=self.p.stderr.read()
        if rc:raise RuntimeError((rc,err[-500:]))
    def receive(self,end):
        try:line=self.q.get(timeout=max(.01,end-time.monotonic()))
        except queue.Empty:raise RuntimeError(('timeout',self.notes[-8:]))
        if not line:raise RuntimeError('process exited')
        x=json.loads(line)
        if 'method' in x:
            method=x['method']
            if 'id' in x:raise RuntimeError(('unexpected server request',method))
            par=x.get('params',{})
            if method=='error':raise RuntimeError(str(par.get('error',''))[:400])
            if method=='hook/completed':
                run=par['run']
                self.notes.append([stage,method,run.get('status'),[o.get('kind') for o in run.get('entries',[])]])
            elif method=='turn/completed':
                t=par['turn']
                self.notes.append([stage,method,t['status']])
                if t['status']!='completed':raise RuntimeError(str(t.get('error'))[:350])
            elif method=='thread/compacted' or (method=='item/completed' and par['item']['type']=='contextCompaction'):
                self.notes.append([stage,'compaction'])
        return x
    def rpc(self,m,**kw):
        self.n+=1
        req=dict(method=m,params=kw)
        if m!='initialized':req.update(id=self.n)
        self.p.stdin.write(json.dumps(req)+'\n')
        self.p.stdin.flush()
        if m=='initialized':return
        end=time.monotonic()+15
        while True:
            r=self.receive(end)
            if r.get('id')==self.n:
                if 'error' in r:raise RuntimeError((m,str(r['error'])[:400]))
                return r['result']
    def start(self,tid,init=True):
        if init:
            self.rpc('initialize',clientInfo=dict(name='compact_repro',version='1'),capabilities=dict(experimentalApi=True))
            self.rpc('initialized')
        cfg=dict(cwd=str(wd),model='gpt-5.2',modelProvider='fixture',sandbox='read-only',approvalPolicy='never')
        r=self.rpc('thread/resume',threadId=tid,**cfg) if tid else self.rpc('thread/start',**cfg)
        assert r['modelProvider']=='fixture' and r['sandbox']['type']=='readOnly'
        self.tid=r['thread']['id']
        assert not tid or tid==self.tid
        h=self.rpc('hooks/list',threadId=self.tid)
        active=[x for g in h['data'] for x in g['hooks'] if x['enabled']]
        brief=[(x['eventName'],x['trustStatus']) for x in active]
        assert brief==[('sessionStart','trusted')],brief
        return self.tid
    def send(self,op):
        global stage
        stage=op
        pos=len(calls)
        args={} if op.startswith('compact') else {'input':[dict(type='text',text='fixture-'+op,text_elements=[])]}
        self.rpc('thread/compact/start' if not args else 'turn/start',threadId=self.tid,**args)
        end=time.monotonic()+15
        while not any(n[:2]==[op,'turn/completed'] for n in self.notes): self.receive(end)
        assert len(calls)==pos+1,(op,calls[pos:])
        if not args:assert [op,'compaction'] in self.notes,self.notes
plans={'same':['initial','compact1','next1','later'],
       'between':['initial','compact1','restart','next1','later','compact2','next2'],
       'before':['initial','restart','compact1','next1','later'],
       'after':['initial','compact1','next1','restart','later'],
       'plain':['initial','restart','later'],
       'hot':['initial','compact1','rejoin','next1','later'],
       'quick':['initial','compact1','quick_join','next1','later'],
       'wait':['initial','compact1','wait_join','next1','later'],
       'double_restart':['initial','compact1','compact2','restart','next1','later'],
       'cold':['initial','compact1','unload','next1','later','compact2','next2'],
       'double':['initial','compact1','compact2','next1','later']}
def rollout_events(tid):
    files=list((home/'sessions').rglob('rollout-*-'+tid+'.jsonl'))
    assert len(files)==1,len(files)
    events=[]
    with files[0].open() as f:
        for line in f:
            record=json.loads(line)
            data=record['payload']
            if record['type']=='compacted':
                assert summary in line
                events.append('checkpoint')
            if record['type']!='response_item':continue
            if data.get('role')=='developer':
                events.extend(['marker']*line.count(token))
            if data.get('role')=='user':
                events.extend(s for s in ('initial','next1','next2','later') if 'fixture-'+s in line)
    return events
def run(name):
    global stage
    stage='init'
    calls.clear()
    tid=None
    c=None
    notes=[]
    lifecycle=[]
    try:
        for op in plans[name]:
            if op in ('unload','rejoin','quick_join','wait_join'):
                stage=op
                def loaded():
                    return tid in c.rpc('thread/loaded/list')['data']
                assert loaded()
                if op in ('unload','quick_join'):
                    result=c.rpc('thread/unsubscribe',threadId=tid)
                    assert result['status']=='unsubscribed',result
                if op=='wait_join':
                    began=time.monotonic()
                    time.sleep(62)
                    lifecycle.append(['wait_seconds',round(time.monotonic()-began,2)])
                if op=='unload':
                    began=time.monotonic()
                    for _ in range(165):
                        if not loaded():break
                        time.sleep(.5)
                    lifecycle.append(['wait_seconds',round(time.monotonic()-began,2)])
                resident=loaded()
                assert resident==(op!='unload'),('residency mismatch',resident)
                pid=c.p.pid
                c.start(tid,False)
                assert loaded() and c.p.pid==pid
                lifecycle.append([op,resident,'same_process'])
                continue
            if op=='restart':
                stage=op
                c.stop()
                lifecycle.append(['restart','clean_exit'])
                notes.extend(c.notes)
                c=None
                continue
            if c is None:
                c=Client()
                tid=c.start(tid)
            c.send(op)
    finally:
        if c:
            notes.extend(c.notes)
            c.stop()
    print(json.dumps(dict(case=name,requests=calls,lifecycle=lifecycle,hooks=[n for n in notes if n[1]=='hook/completed'],compact=[n[0] for n in notes if n[1]=='compaction'],completed=sum(n[1]=='turn/completed' for n in notes),rollout=rollout_events(tid))),flush=True)
try:
    print(subprocess.check_output([str(cli),'--version'],env=env,cwd=wd,text=True).strip(),flush=True)
    for case in sys.argv[3:] or plans:
        run(case)
finally:
    server.shutdown()
    server.server_close()

