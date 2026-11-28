"""Action: battery_integrity — estimates battery wear from Windows capacity data."""
from __future__ import annotations

from actions.system.battery import _battery_health_windows


def battery_integrity_action(parameters: dict | None = None, **_ctx) -> str:
    result = _battery_health_windows()
    if not result.get("available"):
        return (
            "Não foi possível determinar a integridade da bateria: "
            + str(result.get("reason") or "dados indisponíveis")
            + ". Verifique se o computador possui bateria e gere um relatório com: powercfg /batteryreport."
        )
    return (
        "Verificação de integridade da bateria concluída. "
        f"Saúde estimada: {result['health_percent']}%; desgaste estimado: {result['wear_percent']}%; "
        f"capacidade de projeto: {result['design_capacity_mwh']} mWh; "
        f"capacidade máxima atual: {result['full_charge_capacity_mwh']} mWh. "
        f"Avaliação: {result['assessment']}. Fonte: {result.get('source', 'Windows')}. "
        "Estimativa baseada nos dados fornecidos pelo firmware/Windows."
    )


TOOL = {
    "name": "battery_integrity",
    "description": "Verifica a saúde e o desgaste estimado da bateria usando capacidade de projeto e capacidade máxima de carga informadas pelo Windows. Use quando o usuário pedir integridade, saúde ou desgaste da bateria.",
    "parameters": {"type": "OBJECT", "properties": {}, "required": []},
    "handler": battery_integrity_action,
}
