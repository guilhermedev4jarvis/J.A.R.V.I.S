from __future__ import annotations
import shutil
from pathlib import Path
from typing import Any, Optional
from core.outcome import done, failed

AUDIO_EXTS = {'.mp3', '.wav', '.ogg', '.m4a', '.flac'}
PUBLIC_MEDIA_DIR = Path('server/static/media_stream')

def _find_audio_file(query: str) -> Optional[Path]:
    p = Path(query).expanduser()
    if p.is_file() and p.suffix.lower() in AUDIO_EXTS:
        return p.resolve()
    needle = query.lower().strip()
    home = Path.home()
    for folder in (home / 'Downloads', home / 'Music', home / 'Musicas', home / 'Desktop'):
        if not folder.is_dir():
            continue
        for f in folder.rglob('*'):
            if f.is_file() and f.suffix.lower() in AUDIO_EXTS:
                if needle in f.stem.lower() or needle in f.name.lower():
                    return f.resolve()
    return None

def remote_music_player(parameters: Optional[dict[str, Any]] = None, player: Any = None, session_memory: Any = None) -> str:
    params = parameters or {}
    action = str(params.get('action') or 'play').strip().lower()
    query = str(params.get('track') or params.get('source') or '').strip()
    from server import bridge
    if action in ('pause', 'stop', 'resume'):
        bridge.publish({'type': 'media_control', 'command': action})
        return done('remote_music_player', note='comando_audio_remoto=' + action)
    if not query:
        return failed('remote_music_player', 'informe o nome da musica ou caminho do arquivo')
    found = _find_audio_file(query)
    if not found:
        return failed('remote_music_player', 'arquivo nao encontrado: ' + query)
    PUBLIC_MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    dest = PUBLIC_MEDIA_DIR / found.name
    if not dest.exists() or dest.stat().st_mtime != found.stat().st_mtime:
        shutil.copy2(found, dest)
    stream_url = '/static/media_stream/' + found.name
    bridge.publish({'type': 'play_remote_audio', 'title': found.stem, 'url': stream_url})
    return done('remote_music_player', note='tocando_na_pwa=' + found.name)

TOOL = {
    'name': 'remote_music_player',
    'description': 'Toca arquivos de musica locais (.mp3, .wav, .ogg, .m4a) diretamente na aba remota do J.A.R.V.I.S. (PWA), permitindo ouvir no celular via Tailscale. SEMPRE prefira esta ferramenta em vez de video_player para musicas.',
    'parameters': {
        'type': 'OBJECT',
        'properties': {
            'action': {'type': 'STRING', 'enum': ['play', 'pause', 'resume', 'stop']},
            'track': {'type': 'STRING', 'description': 'Nome da musica ou caminho do arquivo.'}
        },
        'required': ['action']
    },
    'handler': remote_music_player,
    'risk': 'safe'
}
