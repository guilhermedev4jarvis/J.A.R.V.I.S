"""Voice/text action for residential spatial map."""
from __future__ import annotations

from core.outcome import done, failed, ask

def handler(parameters=None, **_ctx):
    p = dict(parameters or {})
    action = str(p.get("action") or "summary").strip().lower()
    try:
        from core.house_map import get_manager
        mgr = get_manager()
    except Exception as e:
        return failed("house_map", f"{e}")

    try:
        if action in ("summary", "planta", "resumo"):
            s = mgr.get_house_summary()
            msg = (
                f"Casa com {s.get('total_comodos')} cômodos, "
                f"{s.get('area_total_m2')} m² construídos."
            )
            return done("house_map", message=msg, spoken=msg, **s)

        if action in ("room", "comodo", "size"):
            name = str(p.get("room") or p.get("name") or "").strip()
            if not name:
                return ask("house_map", "Qual cômodo?")
            found = mgr.get_room(name)
            if not found:
                return failed("house_map", f"Cômodo não encontrado: {name}")
            k, r = found
            msg = (
                f"{r.get('nome_exibicao')}: {r.get('largura_m')}m x {r.get('comprimento_m')}m "
                f"({r.get('area_m2')} m²), pé-direito {r.get('pe_direito_m')}m."
            )
            return done("house_map", message=msg, spoken=msg, key=k, room=r)

        if action in ("route", "rota"):
            o = str(p.get("from") or p.get("origem") or "")
            d = str(p.get("to") or p.get("destino") or "")
            return done("house_map", **mgr.calculate_route(o, d))

        if action in ("btu", "estimate", "needs"):
            name = str(p.get("room") or p.get("name") or "")
            return done("house_map", **mgr.estimate_room_needs(name))

        if action in ("register", "cadastrar"):
            room = mgr.register_room(
                str(p.get("key") or p.get("name") or "comodo"),
                nome_exibicao=p.get("nome_exibicao") or p.get("name"),
                largura_m=float(p.get("largura_m") or p.get("width") or 0),
                comprimento_m=float(p.get("comprimento_m") or p.get("length") or 0),
                pe_direito_m=float(p.get("pe_direito_m") or 2.8),
                andar=int(p.get("andar") or 1),
                conectado_com=list(p.get("conectado_com") or []),
                notas=str(p.get("notas") or ""),
            )
            return done("house_map", message="Cômodo cadastrado.", room=room)

        if action in ("images", "fotos"):
            name = str(p.get("room") or p.get("name") or "")
            found = mgr.get_room(name)
            if not found:
                return failed("house_map", f"Cômodo não encontrado: {name}")
            return done("house_map", key=found[0], imagens=found[1].get("imagens") or [])

        return ask("house_map", "action=summary|room|route|btu|register|images")
    except Exception as e:
        return failed("house_map", f"{type(e).__name__}: {e}")


TOOL = {
    "name": "house_map",
    "description": (
        "Mapa espacial da residência: m², cômodos, rotas, BTUs, imagens da planta. "
        "Ex: tamanho do quarto, metros da casa, cadastrar cozinha 4x3.5."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "action": {"type": "string"},
            "room": {"type": "string"},
            "name": {"type": "string"},
            "from": {"type": "string"},
            "to": {"type": "string"},
            "largura_m": {"type": "number"},
            "comprimento_m": {"type": "number"},
            "key": {"type": "string"},
        },
        "required": [],
    },
    "handler": handler,
    "tier": "core",
    "risk": "safe",
}
