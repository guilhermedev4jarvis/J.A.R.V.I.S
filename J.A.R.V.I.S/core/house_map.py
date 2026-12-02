"""House spatial awareness — dimensions, rooms graph, BTU estimates, images."""
from __future__ import annotations

import json
import re
import shutil
import unicodedata
from collections import deque
from pathlib import Path
from typing import Any

_DEFAULT = {
    "casa": {
        "nome": "Residência",
        "area_total_construida_m2": 0,
        "area_terreno_m2": 0,
        "pavimentos": 1,
        "observacoes": "",
    },
    "comodos": {
        "sala_estar": {
            "nome_exibicao": "Sala de Estar",
            "andar": 1,
            "largura_m": 4.0,
            "comprimento_m": 5.0,
            "pe_direito_m": 2.80,
            "area_m2": 20.0,
            "volume_m3": 56.0,
            "conectado_com": ["cozinha", "escritorio"],
            "imagens": [],
            "dispositivos_e_cameras": [],
            "notas": "",
        },
        "cozinha": {
            "nome_exibicao": "Cozinha",
            "andar": 1,
            "largura_m": 3.0,
            "comprimento_m": 4.0,
            "pe_direito_m": 2.80,
            "area_m2": 12.0,
            "volume_m3": 33.6,
            "conectado_com": ["sala_estar"],
            "imagens": [],
            "dispositivos_e_cameras": [],
            "notas": "",
        },
        "quarto_principal": {
            "nome_exibicao": "Quarto Principal",
            "andar": 1,
            "largura_m": 3.5,
            "comprimento_m": 4.0,
            "pe_direito_m": 2.80,
            "area_m2": 14.0,
            "volume_m3": 39.2,
            "conectado_com": ["sala_estar"],
            "imagens": [],
            "dispositivos_e_cameras": [],
            "notas": "",
        },
        "escritorio": {
            "nome_exibicao": "Escritório",
            "andar": 1,
            "largura_m": 3.0,
            "comprimento_m": 3.0,
            "pe_direito_m": 2.80,
            "area_m2": 9.0,
            "volume_m3": 25.2,
            "conectado_com": ["sala_estar"],
            "imagens": [],
            "dispositivos_e_cameras": [],
            "notas": "",
        },
    },
}

_SYNONYMS = {
    "sala": "sala_estar",
    "sala de estar": "sala_estar",
    "living": "sala_estar",
    "quarto": "quarto_principal",
    "meu quarto": "quarto_principal",
    "suite": "quarto_principal",
    "suíte": "quarto_principal",
    "cozinha": "cozinha",
    "escritorio": "escritorio",
    "escritório": "escritorio",
    "office": "escritorio",
    "garagem": "garagem",
    "area gourmet": "area_gourmet",
    "área gourmet": "area_gourmet",
}


def _strip_acc(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn")


def _norm_key(name: str) -> str:
    s = _strip_acc((name or "").strip().lower())
    s = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return s


def _paths():
    from core.paths import get_house_dimensions_file, get_house_map_dir, memory_dir
    return get_house_dimensions_file(), get_house_map_dir(), memory_dir()


def ensure_default_dimensions() -> Path:
    dim, hdir, _ = _paths()
    hdir.mkdir(parents=True, exist_ok=True)
    dim.parent.mkdir(parents=True, exist_ok=True)
    if not dim.is_file():
        dim.write_text(json.dumps(_DEFAULT, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return dim


def _recalc(room: dict) -> dict:
    w = float(room.get("largura_m") or 0)
    c = float(room.get("comprimento_m") or 0)
    h = float(room.get("pe_direito_m") or 2.80)
    room["area_m2"] = round(w * c, 2)
    room["volume_m3"] = round(w * c * h, 2)
    return room


class HouseMapManager:
    def __init__(self) -> None:
        self._data: dict[str, Any] = {}

    def load(self) -> dict[str, Any]:
        ensure_default_dimensions()
        dim, hdir, _ = _paths()
        try:
            self._data = json.loads(dim.read_text(encoding="utf-8"))
        except Exception:
            self._data = json.loads(json.dumps(_DEFAULT))
        rooms = self._data.setdefault("comodos", {})
        for key, room in list(rooms.items()):
            rooms[key] = _recalc(dict(room))
            # auto-associate images by prefix
            imgs = list(room.get("imagens") or [])
            for img in hdir.iterdir() if hdir.is_dir() else []:
                if not img.is_file():
                    continue
                if img.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp", ".svg"):
                    continue
                stem = img.stem.lower()
                if stem.startswith(key) or key in stem or _norm_key(room.get("nome_exibicao", "")) in stem:
                    rel = img.name
                    if rel not in imgs:
                        imgs.append(rel)
            room["imagens"] = imgs
            rooms[key] = room
        # update total built area from rooms if zero
        casa = self._data.setdefault("casa", {})
        if not casa.get("area_total_construida_m2"):
            casa["area_total_construida_m2"] = round(sum(float(r.get("area_m2") or 0) for r in rooms.values()), 2)
        return self._data

    def save(self) -> Path:
        dim, _, _ = _paths()
        dim.parent.mkdir(parents=True, exist_ok=True)
        if not self._data:
            self.load()
        for k, r in self._data.get("comodos", {}).items():
            self._data["comodos"][k] = _recalc(dict(r))
        dim.write_text(json.dumps(self._data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return dim

    def get_room(self, name: str) -> tuple[str, dict] | None:
        data = self.load()
        rooms = data.get("comodos") or {}
        raw = (name or "").strip().lower()
        key = _SYNONYMS.get(raw) or _SYNONYMS.get(_strip_acc(raw)) or _norm_key(name)
        if key in rooms:
            return key, rooms[key]
        # fuzzy
        target = _strip_acc(raw)
        for k, r in rooms.items():
            if target in _strip_acc(k) or target in _strip_acc(str(r.get("nome_exibicao", "")).lower()):
                return k, r
        return None

    def get_house_summary(self) -> dict[str, Any]:
        data = self.load()
        rooms = data.get("comodos") or {}
        areas = [(k, float(r.get("area_m2") or 0)) for k, r in rooms.items()]
        areas_sorted = sorted(areas, key=lambda x: x[1], reverse=True)
        return {
            "casa": data.get("casa"),
            "total_comodos": len(rooms),
            "area_total_m2": (data.get("casa") or {}).get("area_total_construida_m2")
            or round(sum(a for _, a in areas), 2),
            "maior": areas_sorted[0] if areas_sorted else None,
            "menor": areas_sorted[-1] if areas_sorted else None,
            "comodos": {
                k: {
                    "nome": r.get("nome_exibicao"),
                    "LxCxH": f"{r.get('largura_m')}x{r.get('comprimento_m')}x{r.get('pe_direito_m')}",
                    "area_m2": r.get("area_m2"),
                    "imagens": r.get("imagens") or [],
                }
                for k, r in rooms.items()
            },
        }

    def calculate_route(self, origem: str, destino: str) -> dict[str, Any]:
        data = self.load()
        rooms = data.get("comodos") or {}
        o = self.get_room(origem)
        d = self.get_room(destino)
        if not o or not d:
            return {"ok": False, "error": "cômodo não encontrado", "origem": origem, "destino": destino}
        ok, dk = o[0], d[0]
        if ok == dk:
            return {"ok": True, "path": [ok], "steps": 0}
        q = deque([[ok]])
        seen = {ok}
        while q:
            path = q.popleft()
            cur = path[-1]
            for nb in rooms.get(cur, {}).get("conectado_com") or []:
                nb_key = _norm_key(nb) if nb not in rooms else nb
                if nb in rooms:
                    nb_key = nb
                else:
                    found = self.get_room(nb)
                    if not found:
                        continue
                    nb_key = found[0]
                if nb_key in seen:
                    continue
                npath = path + [nb_key]
                if nb_key == dk:
                    return {"ok": True, "path": npath, "steps": len(npath) - 1}
                seen.add(nb_key)
                q.append(npath)
        return {"ok": False, "error": "sem caminho", "origem": ok, "destino": dk}

    def estimate_room_needs(self, room_name: str) -> dict[str, Any]:
        found = self.get_room(room_name)
        if not found:
            return {"ok": False, "error": f"cômodo não encontrado: {room_name}"}
        key, room = found
        area = float(room.get("area_m2") or 0)
        h = float(room.get("pe_direito_m") or 2.8)
        # rule of thumb BR: ~600 BTU/m² (mild climate baseline)
        btu = int(round(area * 600 / 500) * 500) or 5000
        wall = round(2 * (float(room.get("largura_m") or 0) + float(room.get("comprimento_m") or 0)) * h, 1)
        wifi = "1 AP" if area <= 25 else ("1 AP central + mesh se paredes grossas" if area <= 50 else "mesh 2+ nós")
        return {
            "ok": True,
            "room": key,
            "area_m2": area,
            "volume_m3": room.get("volume_m3"),
            "btu_recomendado": btu,
            "area_paredes_m2_approx": wall,
            "piso_m2": area,
            "wifi": wifi,
        }

    def register_room(
        self,
        key: str,
        *,
        nome_exibicao: str | None = None,
        largura_m: float = 0,
        comprimento_m: float = 0,
        pe_direito_m: float = 2.80,
        andar: int = 1,
        conectado_com: list[str] | None = None,
        notas: str = "",
    ) -> dict[str, Any]:
        data = self.load()
        k = _norm_key(key)
        room = dict(data.get("comodos", {}).get(k) or {})
        room.update({
            "nome_exibicao": nome_exibicao or key.replace("_", " ").title(),
            "andar": andar,
            "largura_m": float(largura_m),
            "comprimento_m": float(comprimento_m),
            "pe_direito_m": float(pe_direito_m),
            "conectado_com": list(conectado_com or room.get("conectado_com") or []),
            "imagens": list(room.get("imagens") or []),
            "dispositivos_e_cameras": list(room.get("dispositivos_e_cameras") or []),
            "notas": notas or room.get("notas") or "",
        })
        data.setdefault("comodos", {})[k] = _recalc(room)
        total = round(sum(float(r.get("area_m2") or 0) for r in data["comodos"].values()), 2)
        data.setdefault("casa", {})["area_total_construida_m2"] = total
        self._data = data
        self.save()
        return data["comodos"][k]

    def attach_image(self, room_name: str, image_path: str | Path) -> dict[str, Any]:
        found = self.get_room(room_name)
        if not found:
            raise ValueError(f"cômodo não encontrado: {room_name}")
        key, room = found
        src = Path(image_path)
        if not src.is_file():
            raise FileNotFoundError(str(src))
        _, hdir, _ = _paths()
        dest = hdir / f"{key}_{src.name}"
        shutil.copy2(src, dest)
        imgs = list(room.get("imagens") or [])
        if dest.name not in imgs:
            imgs.append(dest.name)
        room["imagens"] = imgs
        self._data.setdefault("comodos", {})[key] = room
        self.save()
        return {"room": key, "image": dest.name, "path": str(dest)}


def get_manager() -> HouseMapManager:
    return HouseMapManager()
