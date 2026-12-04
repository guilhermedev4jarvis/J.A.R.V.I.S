"""Voice/tool interface for Jarvis' editable virtual home map."""
from __future__ import annotations

from core import virtual_home_map as vm


def virtual_home_map(parameters: dict, player=None, speak=None) -> str:
    p = parameters or {}
    action = str(p.get("action") or "status").lower().strip()
    try:
        if action in ("init", "create_home"):
            vm.create_home(p.get("name") or "Minha casa")
            result = f"Mapa criado: {p.get('name') or 'Minha casa'}. Adicione os cômodos com add_room."
        elif action == "add_room":
            vm.add_room(p.get("name"), p.get("width_m", 4), p.get("height_m", 3))
            result = f"Cômodo {p.get('name')} adicionado."
        elif action == "select_room":
            vm.select_room(p.get("name"))
            result = f"Cômodo selecionado: {p.get('name')}."
        elif action == "add_object":
            vm.add_object(p.get("room"), p.get("name"), p.get("x", 0), p.get("y", 0),
                          p.get("width", 0.5), p.get("height", 0.5), p.get("category", "furniture"),
                          p.get("blocks_path", True))
            result = f"Objeto {p.get('name')} adicionado ao mapa."
        elif action == "connect_rooms":
            vm.connect_rooms(p.get("room_a"), p.get("room_b"), p.get("label", "porta"))
            result = f"Conexão criada entre {p.get('room_a')} e {p.get('room_b')}."
        elif action == "step":
            dx = p.get("dx", 0)
            dy = p.get("dy", 0)
            data = vm.step(dx, dy)
            pos = data["position"]
            result = f"Marcador virtual avançou para {pos['room']}, x={pos['x']} m, y={pos['y']} m."
        elif action in ("route", "navigate"):
            route = vm.route_to(p.get("x", 0), p.get("y", 0))
            result = (f"Rota calculada em {route['room']}: {route['distance_m']} m, {len(route['cells'])} pontos. "
                      "Use step para avançar o marcador um passo por vez." if route["found"] else "Não encontrei uma rota livre até esse ponto.")
        elif action in ("show", "status", "map"):
            result = vm.describe_map()
        else:
            return "Ações: init, add_room, select_room, add_object, connect_rooms, route, step, show."
        if player is not None and hasattr(player, "show_content") and action in ("show", "status", "map"):
            try:
                player.show_content("MAPA VIRTUAL DA CASA", result)
            except Exception:
                pass
        return result
    except (ValueError, TypeError) as exc:
        return f"Não consegui atualizar o mapa: {exc}"


TOOL = {
    "name": "virtual_home_map",
    "description": (
        "Cria e edita um mapa virtual 2D da casa do usuário. Permite criar cômodos com dimensões em metros, selecionar cômodos, "
        "adicionar móveis/obstáculos em coordenadas, conectar cômodos, calcular uma rota dentro do cômodo e mover passo a passo "
        "um marcador virtual do J.A.R.V.I.S. A posição é manual/simulada nesta versão; não representa rastreamento físico real. "
        "Ações: init, add_room, select_room, add_object, connect_rooms, route, step, show/status."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "init | add_room | select_room | add_object | connect_rooms | route | step | show | status"},
            "name": {"type": "STRING", "description": "Nome da casa, cômodo ou objeto conforme a ação"},
            "width_m": {"type": "NUMBER", "description": "Largura do cômodo em metros"},
            "height_m": {"type": "NUMBER", "description": "Comprimento do cômodo em metros"},
            "room": {"type": "STRING", "description": "Nome do cômodo para adicionar objeto"},
            "x": {"type": "NUMBER", "description": "Coordenada X em metros"},
            "y": {"type": "NUMBER", "description": "Coordenada Y em metros"},
            "width": {"type": "NUMBER", "description": "Largura do objeto em metros"},
            "height": {"type": "NUMBER", "description": "Comprimento do objeto em metros"},
            "category": {"type": "STRING", "description": "Tipo do objeto: furniture, obstacle, landmark ou outro"},
            "blocks_path": {"type": "BOOLEAN", "description": "Se o objeto bloqueia a rota"},
            "room_a": {"type": "STRING", "description": "Primeiro cômodo conectado"},
            "room_b": {"type": "STRING", "description": "Segundo cômodo conectado"},
            "label": {"type": "STRING", "description": "Tipo de conexão, por exemplo porta"},
            "dx": {"type": "INTEGER", "description": "Passo X: -1, 0 ou 1"},
            "dy": {"type": "INTEGER", "description": "Passo Y: -1, 0 ou 1"},
        },
    },
    "handler": virtual_home_map,
}
