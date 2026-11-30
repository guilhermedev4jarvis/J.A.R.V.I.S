"""Action para alterar plano de fundo e estilo visual (tema claro/escuro) do Windows."""
from __future__ import annotations

import ctypes
from pathlib import Path
from typing import Any, Optional
from core.outcome import done, failed

SPI_SETDESKWALLPAPER = 20
SPIF_UPDATEINIFILE = 0x01
SPIF_SENDCHANGE = 0x02
IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".bmp", ".webp"}


def _find_image_by_name(query: str) -> Optional[Path]:
    p = Path(query).expanduser()
    if p.is_file() and p.suffix.lower() in IMAGE_EXTS:
        return p.resolve()

    needle = query.lower().strip()
    home = Path.home()
    search_dirs = [
        home / "Pictures",
        home / "Imagens",
        home / "Downloads",
        home / "Desktop",
        home / "Área de Trabalho",
        Path("wallpapers"),
    ]
    for folder in search_dirs:
        if not folder.is_dir():
            continue
        for f in folder.rglob("*"):
            if f.is_file() and f.suffix.lower() in IMAGE_EXTS:
                if needle in f.stem.lower() or needle in f.name.lower():
                    return f.resolve()
    return None


def _apply_wallpaper(image_path: Path) -> bool:
    target = image_path
    if image_path.suffix.lower() == ".webp":
        try:
            from PIL import Image
            tmp_bmp = Path("cache") / "current_wallpaper.bmp"
            tmp_bmp.parent.mkdir(parents=True, exist_ok=True)
            with Image.open(image_path) as im:
                im.convert("RGB").save(tmp_bmp, "BMP")
            target = tmp_bmp.resolve()
        except Exception:
            pass

    res = ctypes.windll.user32.SystemParametersInfoW(
        SPI_SETDESKWALLPAPER,
        0,
        str(target),
        SPIF_UPDATEINIFILE | SPIF_SENDCHANGE,
    )
    return bool(res)


def _set_windows_theme(dark: bool) -> bool:
    import winreg
    key_path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
    val = 0 if dark else 1
    try:
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key_path) as key:
            winreg.SetValueEx(key, "AppsUseLightTheme", 0, winreg.REG_DWORD, val)
            winreg.SetValueEx(key, "SystemUsesLightTheme", 0, winreg.REG_DWORD, val)
        ctypes.windll.user32.SendMessageTimeoutW(
            0xFFFF, 0x001A, 0, "ImmersiveColorSet", 0x0002, 100, None
        )
        return True
    except Exception:
        return False


def desktop_style(
    parameters: Optional[dict[str, Any]] = None,
    player: Any = None,
    session_memory: Any = None,
) -> str:
    params = parameters or {}
    action = str(params.get("action") or "").strip().lower()

    if action == "set_wallpaper":
        source = str(params.get("image") or params.get("path") or "").strip()
        if not source:
            return failed("desktop_style", "informe o caminho ou nome da imagem")
        found = _find_image_by_name(source)
        if not found:
            return failed("desktop_style", f"imagem '{source}' não encontrada")
        if not _apply_wallpaper(found):
            return failed("desktop_style", "o Windows recusou a alteração do papel de parede")
        return done("desktop_style", note=f"plano_de_fundo_alterado={found.name}")

    if action == "wallpaper_from_screen":
        try:
            from core.continuous_screen_stream import screen_stream
            if not screen_stream.latest_frame_bytes:
                return failed("desktop_style", "nenhum frame de tela disponível no momento")
            out_img = Path("cache") / "screen_wallpaper.jpg"
            out_img.parent.mkdir(parents=True, exist_ok=True)
            out_img.write_bytes(screen_stream.latest_frame_bytes)
            if _apply_wallpaper(out_img.resolve()):
                return done("desktop_style", note="captura_atual_definida_como_plano_de_fundo")
            return failed("desktop_style", "falha ao aplicar captura como papel de parede")
        except Exception as e:
            return failed("desktop_style", str(e))

    if action in ("dark_mode", "light_mode"):
        is_dark = action == "dark_mode"
        if _set_windows_theme(is_dark):
            return done("desktop_style", note=f"tema_windows={'escuro' if is_dark else 'claro'}")
        return failed("desktop_style", "não foi possível alterar o tema do Windows")

    return failed("desktop_style", "ação inválida")


TOOL = {
    "name": "desktop_style",
    "description": (
        "Altera o estilo visual do Windows: define o plano de fundo (wallpaper) a partir de um arquivo "
        "ou nome de imagem nas pastas do usuário ('set_wallpaper'), usa a tela atual ('wallpaper_from_screen'), "
        "ou alterna o tema do sistema entre modo escuro ('dark_mode') e modo claro ('light_mode')."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {
                "type": "STRING",
                "enum": ["set_wallpaper", "wallpaper_from_screen", "dark_mode", "light_mode"],
                "description": "Ação de personalização visual desejada.",
            },
            "image": {
                "type": "STRING",
                "description": "Caminho completo ou parte do nome do arquivo de imagem.",
            },
        },
        "required": ["action"],
    },
    "handler": desktop_style,
    "risk": "safe",
}
