"""Temporary public API compatibility check. Numeric results only, no downloads."""
import os
import json
from pathlib import Path
import tempfile
from contextlib import closing
import collector
import ledger
import edits

def probe():
    token=os.environ.get("GITHUB_TOKEN")
    with tempfile.TemporaryDirectory() as work:
        root=Path(work)
        with closing(ledger.Ledger(root)) as store:
            client=collector.Client(store,20,token)
            client.identify()
            client.refresh()
            result=store.report()
            revisions=edits.collect(store,token,2)
            verified=ledger.rebuild(root)
            if verified!=store.report():
                raise RuntimeError()
            print(json.dumps({"metadata":verified["metadata"],"families":verified["families"],
                              "gaps":verified["gaps"],"requests":client.used,"edits":revisions,
                              "response_bytes":client.received}))
            if result["metadata"]["pages"]<7:
                raise RuntimeError()

if __name__=="__main__":
    try:
        probe()
    except Exception as error:
        import traceback
        print(json.dumps({"failure":[x.lineno for x in traceback.extract_tb(error.__traceback__)]}))
        raise SystemExit(1)
