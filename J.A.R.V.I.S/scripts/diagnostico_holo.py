"""Diagnóstico do acesso a /holo. Rode com o J.A.R.V.I.S. aberto:  python scripts/diagnostico_holo.py"""
import socket, ssl, sys, urllib.request, urllib.error
sys.path.insert(0, __import__("pathlib").Path(__file__).resolve().parent.parent.as_posix())
ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
try:
    from dashboard.server import _local_ip; lan = _local_ip()
except Exception as e: lan = "?"; print("aviso: não importei dashboard.server:", e)
falhas = 0
for host in ("127.0.0.1", "localhost", lan):
    s = socket.socket(); s.settimeout(1.5)
    ok = s.connect_ex((host, 8000)) == 0; s.close(); print(f"porta 8000 em {host}: {'ABERTA' if ok else 'FECHADA'}")
    if not ok: falhas += host != "?"; continue
    for sch in ("https", "http"):
        for path in ("/holo", "/holo/static/js/app.js", "/holo/static/css/holo.css", "/holo/manifest.json", "/holo/model/hand_landmarker.task"):
            try:
                r = urllib.request.urlopen(f"{sch}://{host}:8000{path}", timeout=4, context=ctx if sch == "https" else None); st = r.status
            except urllib.error.HTTPError as e: st = e.code
            except Exception as e: st = type(e).__name__
            print(f"  {sch}://{host}:8000{path} -> {st}")
            if sch == "https" and st != 200: falhas += 1
print("RESULTADO:", "OK (HTTPS)" if not falhas else "há falhas — veja acima")
