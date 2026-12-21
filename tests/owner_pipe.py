"""Synthetic WSGI harness for DOM tests. No listening socket."""
import json,sys,tempfile
from pathlib import Path
from io import BytesIO
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from dieshi_trial.folio import OwnerApp,sample
with tempfile.TemporaryDirectory() as t:
    app=OwnerApp(sample(Path(t)/'gui'),'127.0.0.1:4500')
    print(json.dumps(dict(key=app.key,html=app.html.decode())),flush=True)
    for line in sys.stdin:
        packet=json.loads(line)
        raw=packet['body'].encode()
        e={'wsgi.input':BytesIO(raw),'HTTP_HOST':app.host,'HTTP_X_DESK':packet['headers']['X-Desk'],
           'HTTP_ORIGIN':'http://'+app.host,'REQUEST_METHOD':packet['method'],'PATH_INFO':packet['path'],
           'CONTENT_LENGTH':str(len(raw)),'CONTENT_TYPE':packet['headers']['Content-Type']}
        codes=[]
        body=b''.join(app(e,lambda s,h:codes.append(int(s[:3]))))
        print(json.dumps(dict(status=codes[0],value=json.loads(body))),flush=True)
