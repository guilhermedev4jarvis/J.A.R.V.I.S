"""Upload seguro de imagens para o Construtor de Ambientes do J.A.R.V.I.S.

Este módulo é instalado dentro de dashboard.server._build_app() e reutiliza a
função de autenticação já existente no dashboard. Não altera o mapa 3D.
"""
from __future__ import annotations

import json
import os
import re
import unicodedata
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

try:
    from fastapi import FastAPI, Request, UploadFile, File, Form
    from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
    _FASTAPI_OK = True
except Exception:  # pragma: no cover - ambiente sem dependências do dashboard
    _FASTAPI_OK = False

try:
    import multipart  # noqa: F401
    _MULTIPART_OK = True
except Exception:  # FastAPI precisa deste pacote para receber multipart/form-data
    _MULTIPART_OK = False

MAX_IMAGE_BYTES = 15 * 1024 * 1024
MAX_FILES_PER_REQUEST = 20
MAX_ROOM_BYTES = 300 * 1024 * 1024
CATEGORIES = {
    "room": "Fotos do cômodo",
    "walls": "Paredes",
    "furniture": "Móveis",
    "references": "Referências",
}

_IMAGE_SIGNATURES = (
    ("jpg", "image/jpeg", lambda b: b.startswith(b"\xff\xd8\xff")),
    ("png", "image/png", lambda b: b.startswith(b"\x89PNG\r\n\x1a\n")),
    ("gif", "image/gif", lambda b: b.startswith((b"GIF87a", b"GIF89a"))),
    ("webp", "image/webp", lambda b: len(b) >= 12 and b[:4] == b"RIFF" and b[8:12] == b"WEBP"),
    ("bmp", "image/bmp", lambda b: b.startswith(b"BM")),
    ("tif", "image/tiff", lambda b: b.startswith((b"II*\x00", b"MM\x00*"))),
    ("avif", "image/avif", lambda b: len(b) >= 12 and b[4:8] == b"ftyp" and b[8:12] in (b"avif", b"avis")),
)


def _detect_image(data: bytes):
    for extension, mime, test in _IMAGE_SIGNATURES:
        try:
            if test(data):
                return extension, mime
        except Exception:
            pass
    return None


def _slug(value: str, fallback: str) -> str:
    raw = unicodedata.normalize("NFKD", str(value or ""))
    raw = "".join(ch for ch in raw if not unicodedata.combining(ch))
    raw = re.sub(r"[^a-zA-Z0-9_-]+", "-", raw.strip().lower())
    raw = re.sub(r"[-_]{2,}", "-", raw).strip("-_")
    return (raw[:48] or fallback)


def _safe_original_name(value: str) -> str:
    name = Path(str(value or "imagem")).name
    name = re.sub(r"[<>:\"/\\|?*\x00-\x1f]", "_", name).strip(" .")
    return (name or "imagem")[:160]


def _safe_json_write(path: Path, payload: dict) -> None:
    temp = path.with_name(path.name + ".tmp")
    temp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(temp, path)


def install_virtual_home_upload_routes(
    app: "FastAPI",
    auth_check: Callable[[Request], bool],
    base_dir: Path | str,
) -> None:
    """Registra página e APIs de upload. Seguro chamar mais de uma vez."""
    if not _FASTAPI_OK:
        print("[JARVIS Uploads] FastAPI indisponível; rotas de imagens não registradas.")
        return
    if getattr(app, "_jarvis_virtual_home_uploads_installed", False):
        return
    setattr(app, "_jarvis_virtual_home_uploads_installed", True)

    configured_root = os.environ.get("JARVIS_VIRTUAL_HOME_UPLOAD_DIR", "").strip()
    storage_root = Path(configured_root).expanduser() if configured_root else Path(base_dir) / "data" / "virtual_home_uploads"
    storage_root = storage_root.resolve()
    storage_root.mkdir(parents=True, exist_ok=True)
    page_path = Path(__file__).resolve().parent / "static" / "virtual_home_uploads.html"

    def _authorized(req: Request) -> bool:
        try:
            return bool(auth_check(req))
        except Exception:
            return False

    def _room_root(project_id: str, room_id: str) -> Path:
        project = _slug(project_id, "projeto")
        room = _slug(room_id, "comodo")
        folder = (storage_root / project / room).resolve()
        if storage_root not in folder.parents:
            raise ValueError("Caminho inválido")
        return folder

    def _category_dir(project_id: str, room_id: str, category: str) -> Path:
        if category not in CATEGORIES:
            raise ValueError("Categoria inválida")
        folder = (_room_root(project_id, room_id) / category).resolve()
        if storage_root not in folder.parents:
            raise ValueError("Caminho inválido")
        return folder

    def _room_usage(project_id: str, room_id: str) -> int:
        root = _room_root(project_id, room_id)
        if not root.exists():
            return 0
        total = 0
        for item in root.rglob("*"):
            try:
                if item.is_file() and not item.name.endswith((".tmp", ".part")):
                    total += item.stat().st_size
            except OSError:
                continue
        return total

    @app.get("/virtual-home/uploads", response_class=HTMLResponse)
    async def virtual_home_uploads_page():
        if not page_path.is_file():
            return HTMLResponse("<h2>Página de upload não instalada</h2>", status_code=404)
        return HTMLResponse(
            page_path.read_text(encoding="utf-8"),
            headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
        )

    @app.get("/api/virtual-home/uploads")
    async def virtual_home_uploads_list(req: Request, project_id: str = "projeto-quarto", room_id: str = "quarto"):
        if not _authorized(req):
            return JSONResponse({"error": "Sessão não autorizada. Entre novamente no J.A.R.V.I.S."}, status_code=401)
        try:
            result = {key: [] for key in CATEGORIES}
            room_root = _room_root(project_id, room_id)
            if room_root.exists():
                for category in CATEGORIES:
                    folder = room_root / category
                    if not folder.is_dir():
                        continue
                    for image_path in folder.iterdir():
                        if not image_path.is_file() or image_path.name.endswith((".json", ".tmp", ".part")):
                            continue
                        file_id = image_path.stem
                        if not re.fullmatch(r"[0-9a-f]{32}", file_id):
                            continue
                        meta_path = image_path.with_suffix(image_path.suffix + ".json")
                        try:
                            meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}
                        except (OSError, ValueError):
                            meta = {}
                        result[category].append({
                            "id": file_id,
                            "name": str(meta.get("original_name") or "Imagem"),
                            "size": image_path.stat().st_size,
                            "mime": str(meta.get("mime") or "application/octet-stream"),
                            "uploaded_at": str(meta.get("uploaded_at") or ""),
                            "url": f"/api/virtual-home/uploads/file/{_slug(project_id, 'projeto')}/{_slug(room_id, 'comodo')}/{category}/{image_path.name}",
                        })
                    result[category].sort(key=lambda item: item.get("uploaded_at", ""), reverse=True)
            return JSONResponse({"ok": True, "project_id": _slug(project_id, "projeto"),
                                 "room_id": _slug(room_id, "comodo"), "categories": CATEGORIES,
                                 "images": result, "used_bytes": _room_usage(project_id, room_id),
                                 "max_room_bytes": MAX_ROOM_BYTES})
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        except Exception:
            return JSONResponse({"error": "Não foi possível listar as imagens."}, status_code=500)

    if _MULTIPART_OK:
        @app.post("/api/virtual-home/uploads")
        async def virtual_home_uploads_post(
            req: Request,
            project_id: str = Form(...),
            room_id: str = Form(...),
            category: str = Form(...),
            files: list[UploadFile] = File(...),
            replace_id: str = Form(""),
        ):
            if not _authorized(req):
                return JSONResponse({"error": "Sessão não autorizada. Entre novamente no J.A.R.V.I.S."}, status_code=401)
            if category not in CATEGORIES:
                return JSONResponse({"error": "Categoria de imagem inválida."}, status_code=400)
            if not files or len(files) > MAX_FILES_PER_REQUEST:
                return JSONResponse({"error": f"Selecione de 1 a {MAX_FILES_PER_REQUEST} imagens por envio."}, status_code=400)
            try:
                folder = _category_dir(project_id, room_id, category)
                folder.mkdir(parents=True, exist_ok=True)
                room_usage = _room_usage(project_id, room_id)
                replace_path = None
                replace_meta = None
                if replace_id:
                    if not re.fullmatch(r"[0-9a-f]{32}", replace_id.lower()):
                        return JSONResponse({"error": "Imagem de substituição inválida."}, status_code=400)
                    for candidate in folder.iterdir():
                        if candidate.is_file() and candidate.stem == replace_id.lower() and not candidate.name.endswith(".json"):
                            replace_path = candidate
                            replace_meta = candidate.with_suffix(candidate.suffix + ".json")
                            break
                    if replace_path is None:
                        return JSONResponse({"error": "A imagem a substituir não foi encontrada."}, status_code=404)
                uploaded = []
                for index, upload in enumerate(files):
                    header = await upload.read(32)
                    detected = _detect_image(header)
                    if not detected:
                        for previous in uploaded:
                            Path(previous["path"]).unlink(missing_ok=True)
                            Path(previous["meta_path"]).unlink(missing_ok=True)
                        return JSONResponse({"error": f"'{_safe_original_name(upload.filename)}' não parece ser uma imagem válida. Use JPG, PNG, WEBP, GIF, BMP, TIFF ou AVIF."}, status_code=415)
                    extension, mime = detected
                    await upload.seek(0)
                    file_id = uuid.uuid4().hex
                    target = folder / f"{file_id}.{extension}"
                    temp = folder / f".{file_id}.part"
                    size = 0
                    try:
                        with temp.open("wb") as output:
                            while True:
                                chunk = await upload.read(1024 * 1024)
                                if not chunk:
                                    break
                                size += len(chunk)
                                if size > MAX_IMAGE_BYTES:
                                    raise OverflowError
                                output.write(chunk)
                        if size == 0:
                            raise ValueError("Arquivo vazio")
                        effective_usage = room_usage - (replace_path.stat().st_size if replace_path and index == 0 else 0)
                        if effective_usage + size > MAX_ROOM_BYTES:
                            raise RuntimeError("Limite de armazenamento do cômodo atingido (300 MB).")
                        os.replace(temp, target)
                    except OverflowError:
                        temp.unlink(missing_ok=True)
                        for previous in uploaded:
                            Path(previous["path"]).unlink(missing_ok=True)
                            Path(previous["meta_path"]).unlink(missing_ok=True)
                        return JSONResponse({"error": f"Cada imagem pode ter no máximo {MAX_IMAGE_BYTES // (1024 * 1024)} MB."}, status_code=413)
                    except RuntimeError as exc:
                        temp.unlink(missing_ok=True)
                        for previous in uploaded:
                            Path(previous["path"]).unlink(missing_ok=True)
                            Path(previous["meta_path"]).unlink(missing_ok=True)
                        return JSONResponse({"error": str(exc)}, status_code=413)
                    except Exception:
                        temp.unlink(missing_ok=True)
                        for previous in uploaded:
                            Path(previous["path"]).unlink(missing_ok=True)
                            Path(previous["meta_path"]).unlink(missing_ok=True)
                        return JSONResponse({"error": "Falha ao gravar uma das imagens."}, status_code=500)
                    meta_path = target.with_suffix(target.suffix + ".json")
                    meta = {"id": file_id, "original_name": _safe_original_name(upload.filename),
                            "mime": mime, "size": size,
                            "uploaded_at": datetime.now(timezone.utc).isoformat()}
                    try:
                        _safe_json_write(meta_path, meta)
                    except Exception:
                        target.unlink(missing_ok=True)
                        for previous in uploaded:
                            Path(previous["path"]).unlink(missing_ok=True)
                            Path(previous["meta_path"]).unlink(missing_ok=True)
                        return JSONResponse({"error": "Não foi possível salvar os dados da imagem."}, status_code=500)
                    uploaded.append({"id": file_id, "name": meta["original_name"], "size": size,
                                     "mime": mime, "path": str(target), "meta_path": str(meta_path)})
                    room_usage += size
                if replace_path:
                    replace_path.unlink(missing_ok=True)
                    if replace_meta:
                        replace_meta.unlink(missing_ok=True)
                return JSONResponse({"ok": True, "uploaded": [
                    {key: item[key] for key in ("id", "name", "size", "mime")} for item in uploaded
                ], "message": f"{len(uploaded)} imagem(ns) enviada(s) com sucesso."})
            except ValueError as exc:
                return JSONResponse({"error": str(exc)}, status_code=400)
            except Exception:
                return JSONResponse({"error": "Não foi possível concluir o envio das imagens."}, status_code=500)
            finally:
                for upload in files:
                    try:
                        await upload.close()
                    except Exception:
                        pass
    else:
        @app.post("/api/virtual-home/uploads")
        async def virtual_home_uploads_no_multipart(req: Request):
            if not _authorized(req):
                return JSONResponse({"error": "Não autorizado"}, status_code=401)
            return JSONResponse({"error": "Dependência ausente. Execute: py -m pip install python-multipart"}, status_code=503)

    @app.get("/api/virtual-home/uploads/file/{project_id}/{room_id}/{category}/{filename}")
    async def virtual_home_uploads_file(req: Request, project_id: str, room_id: str, category: str, filename: str):
        if not _authorized(req):
            return JSONResponse({"error": "Não autorizado"}, status_code=401)
        if category not in CATEGORIES or not re.fullmatch(r"[0-9a-f]{32}\.(jpg|png|gif|webp|bmp|tif|avif)", filename.lower()):
            return JSONResponse({"error": "Arquivo não encontrado"}, status_code=404)
        try:
            path = (_category_dir(project_id, room_id, category) / filename).resolve()
            if storage_root not in path.parents or not path.is_file():
                return JSONResponse({"error": "Arquivo não encontrado"}, status_code=404)
            meta_path = path.with_suffix(path.suffix + ".json")
            mime = "application/octet-stream"
            if meta_path.is_file():
                try:
                    mime = str(json.loads(meta_path.read_text(encoding="utf-8")).get("mime") or mime)
                except Exception:
                    pass
            return FileResponse(str(path), media_type=mime, headers={
                "Cache-Control": "private, max-age=300", "X-Content-Type-Options": "nosniff"
            })
        except ValueError:
            return JSONResponse({"error": "Arquivo não encontrado"}, status_code=404)

    @app.delete("/api/virtual-home/uploads/{project_id}/{room_id}/{category}/{file_id}")
    async def virtual_home_uploads_delete(req: Request, project_id: str, room_id: str, category: str, file_id: str):
        if not _authorized(req):
            return JSONResponse({"error": "Não autorizado"}, status_code=401)
        if category not in CATEGORIES or not re.fullmatch(r"[0-9a-f]{32}", file_id.lower()):
            return JSONResponse({"error": "Identificador inválido"}, status_code=400)
        try:
            folder = _category_dir(project_id, room_id, category)
            match = next((item for item in folder.iterdir()
                          if item.is_file() and item.stem == file_id.lower()
                          and not item.name.endswith(".json")), None) if folder.is_dir() else None
            if match is None:
                return JSONResponse({"error": "Imagem não encontrada"}, status_code=404)
            match.unlink(missing_ok=True)
            match.with_suffix(match.suffix + ".json").unlink(missing_ok=True)
            return JSONResponse({"ok": True})
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        except Exception:
            return JSONResponse({"error": "Não foi possível remover a imagem."}, status_code=500)
