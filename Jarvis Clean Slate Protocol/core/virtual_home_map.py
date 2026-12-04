"""Persistent editable 2D home map and manually controlled Jarvis marker.

Coordinates are meters in a room-local coordinate system. This first version
supports map authoring and simulated/manual movement; it does not locate a
person or robot physically inside the house.
"""
from __future__ import annotations

from collections import deque
from pathlib import Path

from actions._common import DATA_DIR, json_load, json_save

STORE = DATA_DIR / "virtual_home_map.json"
CELL = 0.25  # meters per navigation cell


def _default():
    return {"version": 1, "home": "Minha casa", "rooms": {}, "selected_room": None,
            "position": None, "connections": [], "history": []}


def load_map():
    data = json_load(STORE, _default())
    if not isinstance(data, dict) or not isinstance(data.get("rooms"), dict):
        data = _default()
    data.setdefault("connections", [])
    data.setdefault("history", [])
    return data


def save_map(data):
    json_save(STORE, data)


def _room(data, room_name):
    key = str(room_name or data.get("selected_room") or "").strip()
    if key not in data["rooms"]:
        raise ValueError(f"Cômodo não encontrado: {key or '(não selecionado)'}")
    return key, data["rooms"][key]


def create_home(name="Minha casa"):
    data = _default()
    data["home"] = str(name).strip() or "Minha casa"
    save_map(data)
    return data


def add_room(name, width_m, height_m):
    data = load_map()
    name = str(name or "").strip()
    if not name:
        raise ValueError("Informe o nome do cômodo.")
    width, height = float(width_m), float(height_m)
    if not (1.0 <= width <= 50 and 1.0 <= height <= 50):
        raise ValueError("Use dimensões entre 1 e 50 metros.")
    if name in data["rooms"]:
        raise ValueError(f"O cômodo '{name}' já existe.")
    data["rooms"][name] = {"width_m": width, "height_m": height, "objects": []}
    if data["selected_room"] is None:
        data["selected_room"] = name
        data["position"] = {"room": name, "x": 0.5, "y": 0.5}
    save_map(data)
    return data


def select_room(name):
    data = load_map()
    key, _ = _room(data, name)
    data["selected_room"] = key
    pos = data.get("position") or {}
    if pos.get("room") != key:
        data["position"] = {"room": key, "x": min(0.5, data["rooms"][key]["width_m"]),
                            "y": min(0.5, data["rooms"][key]["height_m"])}
    save_map(data)
    return data


def add_object(room_name, name, x, y, width=0.5, height=0.5, category="furniture", blocks_path=True):
    data = load_map()
    key, room = _room(data, room_name)
    obj = {"name": str(name).strip(), "x": float(x), "y": float(y),
           "width_m": float(width), "height_m": float(height),
           "category": str(category or "furniture"), "blocks_path": bool(blocks_path)}
    if not obj["name"]:
        raise ValueError("Informe o nome do objeto.")
    if min(obj["x"], obj["y"]) < 0 or obj["x"] + obj["width_m"] > room["width_m"] or obj["y"] + obj["height_m"] > room["height_m"]:
        raise ValueError("O objeto precisa ficar dentro dos limites do cômodo.")
    room["objects"].append(obj)
    save_map(data)
    return data


def connect_rooms(room_a, room_b, label="porta"):
    data = load_map()
    if room_a not in data["rooms"] or room_b not in data["rooms"]:
        raise ValueError("Crie os dois cômodos antes de conectá-los.")
    if room_a == room_b:
        raise ValueError("Escolha dois cômodos diferentes.")
    pair = {"from": room_a, "to": room_b, "label": str(label or "porta")}
    reverse = {"from": room_b, "to": room_a, "label": str(label or "porta")}
    if pair not in data["connections"]:
        data["connections"].extend([pair, reverse])
    save_map(data)
    return data


def _blocked(room, x, y):
    for obj in room.get("objects", []):
        if not obj.get("blocks_path", True):
            continue
        if obj["x"] <= x < obj["x"] + obj["width_m"] and obj["y"] <= y < obj["y"] + obj["height_m"]:
            return True
    return False


def step(dx, dy):
    """Move the virtual Jarvis marker by one cell; dx/dy are -1, 0 or 1."""
    data = load_map()
    pos = data.get("position")
    if not pos:
        raise ValueError("Adicione um cômodo primeiro.")
    key, room = _room(data, pos.get("room"))
    dx, dy = int(dx), int(dy)
    if abs(dx) > 1 or abs(dy) > 1 or (dx == 0 and dy == 0):
        raise ValueError("Use um passo por vez: dx e dy entre -1 e 1, sem ambos zero.")
    nx = round(float(pos["x"]) + dx * CELL, 3)
    ny = round(float(pos["y"]) + dy * CELL, 3)
    if nx < 0 or ny < 0 or nx > room["width_m"] or ny > room["height_m"]:
        raise ValueError("Limite do cômodo alcançado. Conecte outro cômodo ou ajuste o mapa.")
    if _blocked(room, nx, ny):
        raise ValueError("O caminho está ocupado por um objeto marcado como obstáculo.")
    data["position"] = {"room": key, "x": nx, "y": ny}
    data["history"].append({"room": key, "x": nx, "y": ny})
    data["history"] = data["history"][-500:]
    save_map(data)
    return data


def route_to(x, y):
    """Return a simple 4-neighbour A* route in the currently selected room."""
    data = load_map()
    pos = data.get("position")
    if not pos:
        raise ValueError("Adicione um cômodo primeiro.")
    key, room = _room(data, pos.get("room"))
    start = (round(float(pos["x"]) / CELL), round(float(pos["y"]) / CELL))
    goal = (round(float(x) / CELL), round(float(y) / CELL))
    max_x, max_y = int(room["width_m"] / CELL), int(room["height_m"] / CELL)
    if not (0 <= goal[0] <= max_x and 0 <= goal[1] <= max_y):
        raise ValueError("Destino fora dos limites do cômodo.")
    queue = deque([start])
    parent = {start: None}
    directions = ((1, 0), (-1, 0), (0, 1), (0, -1))
    while queue:
        current = queue.popleft()
        if current == goal:
            break
        for dx, dy in directions:
            nxt = (current[0] + dx, current[1] + dy)
            if nxt in parent or not (0 <= nxt[0] <= max_x and 0 <= nxt[1] <= max_y):
                continue
            if _blocked(room, nxt[0] * CELL, nxt[1] * CELL):
                continue
            parent[nxt] = current
            queue.append(nxt)
    if goal not in parent:
        return {"room": key, "found": False, "cells": []}
    path = []
    cur = goal
    while cur is not None:
        path.append({"x": round(cur[0] * CELL, 2), "y": round(cur[1] * CELL, 2)})
        cur = parent[cur]
    path.reverse()
    return {"room": key, "found": True, "cells": path, "distance_m": round(max(0, len(path) - 1) * CELL, 2)}


def describe_map():
    data = load_map()
    if not data["rooms"]:
        return "Mapa vazio. Crie um cômodo informando nome, largura e comprimento em metros."
    lines = [f"Mapa virtual: {data.get('home', 'Minha casa')}"]
    for name, room in data["rooms"].items():
        lines.append(f"- {name}: {room['width_m']} m × {room['height_m']} m; {len(room.get('objects', []))} objetos")
        for obj in room.get("objects", []):
            lines.append(f"    • {obj['name']} ({obj['category']}) em x={obj['x']} m, y={obj['y']} m")
    pos = data.get("position")
    if pos:
        lines.append(f"Marcador virtual J.A.R.V.I.S.: {pos['room']}, x={pos['x']} m, y={pos['y']} m")
    if data["connections"]:
        unique = [c for c in data["connections"] if c["from"] < c["to"]]
        lines.append("Conexões: " + ", ".join(f"{c['from']} ↔ {c['to']} ({c['label']})" for c in unique))
    return "\n".join(lines)
