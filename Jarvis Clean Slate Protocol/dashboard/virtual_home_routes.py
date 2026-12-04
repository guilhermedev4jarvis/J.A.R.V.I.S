"""Authenticated HTTP routes for the J.A.R.V.I.S. 3D virtual-home editor."""
from __future__ import annotations

import re
import uuid
from pathlib import Path
from typing import Callable

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, JSONResponse

_ALLOWED_EXT = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
_MAX_IMAGE = 8 * 1024 * 1024
_NAME_RE = re.compile(r"^[\w .-]{1,80}$", re.UNICODE)
_ASSET_RE = re.compile(r"^vh_[a-f0-9]{24}\.(jpg|png|webp)$")


def _point_in_polygon(x: float, z: float, polygon: list[dict]) -> bool:
    inside = False
    j = len(polygon) - 1
    for i, point in enumerate(polygon):
        other = polygon[j]
        cross = (x - point["x"]) * (other["z"] - point["z"]) - (z - point["z"]) * (other["x"] - point["x"])
        if abs(cross) < 1e-8 and min(point["x"], other["x"]) - 1e-8 <= x <= max(point["x"], other["x"]) + 1e-8 and min(point["z"], other["z"]) - 1e-8 <= z <= max(point["z"], other["z"]) + 1e-8:
            return True
        if ((point["z"] > z) != (other["z"] > z)) and (x < (other["x"] - point["x"]) * (z - point["z"]) / ((other["z"] - point["z"]) or 1e-12) + point["x"]):
            inside = not inside
        j = i
    return inside


def _object_inside_polygon(x: float, z: float, w: float, d: float, polygon: list[dict]) -> bool:
    samples = ((x, z), (x + w, z), (x, z + d), (x + w, z + d), (x + w / 2, z + d / 2))
    return all(_point_in_polygon(px, pz, polygon) for px, pz in samples)


def _clean_map(payload: object) -> dict:
    """Validate browser-supplied map data before writing it to memory."""
    if not isinstance(payload, dict):
        raise ValueError("O mapa precisa ser um objeto JSON.")
    rooms_in = payload.get("rooms", {})
    if not isinstance(rooms_in, dict) or len(rooms_in) > 40:
        raise ValueError("O mapa pode conter até 40 cômodos.")
    rooms = {}
    for raw_name, raw_room in rooms_in.items():
        name = str(raw_name).strip()
        if not _NAME_RE.fullmatch(name) or not isinstance(raw_room, dict):
            raise ValueError("Nome ou dados de cômodo inválidos.")
        width = float(raw_room.get("width_m", 4))
        depth = float(raw_room.get("height_m", 3))
        if not (1 <= width <= 50 and 1 <= depth <= 50):
            raise ValueError(f"Dimensões inválidas no cômodo {name}.")
        layout_x = max(-100.0, min(100.0, float(raw_room.get("layout_x", 0))))
        layout_z = max(-100.0, min(100.0, float(raw_room.get("layout_z", 0))))
        polygon_in = raw_room.get("polygon")
        if polygon_in is None:
            polygon = [{"x": 0.0, "z": 0.0}, {"x": width, "z": 0.0},
                       {"x": width, "z": depth}, {"x": 0.0, "z": depth}]
        else:
            if not isinstance(polygon_in, list) or not (3 <= len(polygon_in) <= 64):
                raise ValueError(f"O contorno de {name} precisa ter entre 3 e 64 vértices.")
            polygon = []
            for point in polygon_in:
                if not isinstance(point, dict):
                    raise ValueError(f"Vértice inválido no contorno de {name}.")
                px, pz = float(point.get("x", -1)), float(point.get("z", -1))
                if not (0 <= px <= width and 0 <= pz <= depth):
                    raise ValueError(f"Vértice do contorno de {name} fora das dimensões do cômodo.")
                polygon.append({"x": px, "z": pz})
            area = abs(sum(polygon[i]["x"] * polygon[(i + 1) % len(polygon)]["z"] - polygon[(i + 1) % len(polygon)]["x"] * polygon[i]["z"] for i in range(len(polygon)))) / 2
            if area < 0.1:
                raise ValueError(f"O contorno de {name} é pequeno demais ou inválido.")
        objects_in = raw_room.get("objects", [])
        if not isinstance(objects_in, list) or len(objects_in) > 150:
            raise ValueError(f"Limite de objetos excedido no cômodo {name}.")
        objects = []
        for obj in objects_in:
            if not isinstance(obj, dict):
                continue
            obj_name = str(obj.get("name", "Objeto")).strip()[:80] or "Objeto"
            x, z = float(obj.get("x", 0)), float(obj.get("y", 0))
            w, d = float(obj.get("width_m", 0.7)), float(obj.get("height_m", 0.7))
            if min(x, z, w, d) < 0 or w < 0.1 or d < 0.1 or x + w > width or z + d > depth:
                raise ValueError(f"Objeto '{obj_name}' fora dos limites de {name}.")
            if not _object_inside_polygon(x, z, w, d, polygon):
                raise ValueError(f"Objeto '{obj_name}' fora do contorno de {name}.")
            image_url = str(obj.get("image_url", ""))[:180]
            if image_url and not re.fullmatch(r"/api/virtual-home/assets/vh_[a-f0-9]{24}\.(?:jpg|png|webp)", image_url):
                image_url = ""
            objects.append({
                "name": obj_name, "x": x, "y": z, "width_m": w, "height_m": d,
                "category": str(obj.get("category", "furniture"))[:30],
                "blocks_path": bool(obj.get("blocks_path", True)), "image_url": image_url,
            })
        rooms[name] = {"width_m": width, "height_m": depth, "layout_x": layout_x,
                       "layout_z": layout_z, "polygon": polygon, "objects": objects}

    connections = []
    for c in payload.get("connections", [])[:100]:
        if isinstance(c, dict):
            a, b = str(c.get("from", "")), str(c.get("to", ""))
            if a in rooms and b in rooms and a != b:
                connections.append({"from": a, "to": b, "label": str(c.get("label", "porta"))[:40]})
    pos = payload.get("position")
    if isinstance(pos, dict) and pos.get("room") in rooms:
        room = rooms[pos["room"]]
        position = {"room": pos["room"], "x": max(0, min(room["width_m"], float(pos.get("x", 0.5)))),
                    "y": max(0, min(room["height_m"], float(pos.get("y", 0.5))))}
    else:
        position = None
    return {"version": 2, "home": str(payload.get("home", "Minha casa"))[:80],
            "rooms": rooms, "selected_room": payload.get("selected_room") if payload.get("selected_room") in rooms else next(iter(rooms), None),
            "position": position, "connections": connections, "history": payload.get("history", [])[-500:] if isinstance(payload.get("history", []), list) else []}


def create_virtual_home_router(authenticate: Callable, base_dir: Path, static_dir: Path) -> APIRouter:
    router = APIRouter()
    memory_dir = Path(base_dir) / "memory"
    assets_dir = memory_dir / "virtual_home_assets"

    def _deny(req: Request):
        if not authenticate(req):
            return JSONResponse({"error": "Não autorizado. Entre no J.A.R.V.I.S. primeiro."}, status_code=401)
        return None

    @router.get("/virtual-home-3d")
    async def virtual_home_3d():
        page = Path(static_dir) / "virtual_home_3d.html"
        if not page.is_file():
            return JSONResponse({"error": "Tela 3D não instalada."}, status_code=404)
        return FileResponse(str(page), media_type="text/html", headers={"Cache-Control": "no-store"})

    @router.get("/api/virtual-home/map")
    async def get_virtual_home_map(req: Request):
        denied = _deny(req)
        if denied:
            return denied
        from core.virtual_home_map import load_map
        data = load_map()
        # Add default positions for legacy rooms, without mutating the file until the next save.
        offset = 0.0
        for room in data.get("rooms", {}).values():
            room.setdefault("layout_x", offset)
            room.setdefault("layout_z", 0.0)
            offset += float(room.get("width_m", 4)) + 1.5
        return JSONResponse(data)

    @router.put("/api/virtual-home/map")
    async def put_virtual_home_map(req: Request):
        denied = _deny(req)
        if denied:
            return denied
        try:
            from core.virtual_home_map import save_map
            payload = _clean_map(await req.json())
            save_map(payload)
            return JSONResponse({"ok": True, "map": payload})
        except (ValueError, TypeError, KeyError) as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)

    @router.post("/api/virtual-home/assets")
    async def upload_virtual_home_asset(req: Request):
        denied = _deny(req)
        if denied:
            return denied
        content_type = (req.headers.get("content-type") or "").split(";")[0].strip().lower()
        ext = _ALLOWED_EXT.get(content_type)
        if not ext:
            return JSONResponse({"error": "Envie uma imagem JPG, PNG ou WebP."}, status_code=415)
        raw = await req.body()
        if len(raw) > _MAX_IMAGE:
            return JSONResponse({"error": "A imagem deve ter no máximo 8 MB."}, status_code=413)
        valid = ((ext == ".jpg" and raw.startswith(b"\xff\xd8\xff")) or
                 (ext == ".png" and raw.startswith(b"\x89PNG\r\n\x1a\n")) or
                 (ext == ".webp" and raw.startswith(b"RIFF") and raw[8:12] == b"WEBP"))
        if not valid:
            return JSONResponse({"error": "O conteúdo do arquivo não corresponde ao formato da imagem."}, status_code=415)
        assets_dir.mkdir(parents=True, exist_ok=True)
        name = f"vh_{uuid.uuid4().hex[:24]}{ext}"
        (assets_dir / name).write_bytes(raw)
        return JSONResponse({"ok": True, "url": f"/api/virtual-home/assets/{name}"})

    @router.get("/api/virtual-home/assets/{filename}")
    async def get_virtual_home_asset(filename: str, req: Request):
        denied = _deny(req)
        if denied:
            return denied
        if not _ASSET_RE.fullmatch(filename):
            return JSONResponse({"error": "Nome de imagem inválido."}, status_code=400)
        path = assets_dir / filename
        if not path.is_file():
            return JSONResponse({"error": "Imagem não encontrada."}, status_code=404)
        return FileResponse(str(path), headers={"Cache-Control": "private, max-age=3600"})

    return router
