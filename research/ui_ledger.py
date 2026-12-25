"""Browser integration with an isolated temporary personal ledger."""
import tempfile,threading,subprocess
from pathlib import Path
from unittest.mock import patch
from werkzeug.serving import make_server
import app
from research.collect import ROOT,RAW,read
from backend import observatory as o,personal as p,database as db

if __name__=='__main__':
    with tempfile.TemporaryDirectory(dir=ROOT/'research') as tmp,patch.object(app.client.session,'get') as get:
        path=Path(tmp)
        db.DB_PATH=path/'simulation.db'
        db.init_db()
        p.DB=path/'personal.db'
        o.DB=path/'observations.db'
        get.return_value.json.return_value=dict(success=True,value=read(RAW/'calendar.json')['value'])
        server=make_server('127.0.0.1',0,app.app,threaded=True)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        try:
            subprocess.run(['node','research/ledger.cjs',str(server.server_port)],check=True)
            assert len(db.list_tickets())==0
            assert len(p.commit()['events'])==6
        finally:
            server.shutdown()
            server.server_close()
