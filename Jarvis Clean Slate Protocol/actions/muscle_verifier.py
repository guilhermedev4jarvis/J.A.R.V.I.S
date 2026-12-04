"""J.A.R.V.I.S. live verifier for calves, glutes, back, shoulders, traps, arms and chest."""
from __future__ import annotations

import threading
import time
from datetime import datetime
from pathlib import Path

from actions._common import DATA_DIR, json_load, json_save, log
from core.muscle_verifier import EXERCISES, MuscleRepCounter, guess_exercise, normalize_exercise

STORE = DATA_DIR / "muscle_workouts.json"
_LOCK = threading.RLock()
_SESSION = None


class _MuscleSession:
    def __init__(self, player, speak, exercise, mode, equipment, camera, max_minutes):
        self.player, self.speak = player, speak
        self.requested_exercise = exercise
        self.exercise = exercise if exercise != "auto" else None
        self.mode, self.equipment, self.camera = mode, equipment, camera
        self.max_seconds = max(1, min(60, int(max_minutes))) * 60
        self.counter = MuscleRepCounter(exercise) if exercise else None
        self.stop_flag = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=True, name="jarvis-muscle-verifier")
        self.started = time.time()
        self.finished = False
        self.error = ""
        self.last_hint = "Posicione-se diante da câmera para a identificação automática."
        self._candidate_counts = {}
        self._stable_candidate = None
        self._frames = 0
        self.saved = None

    def _say(self, message):
        if self.speak:
            try:
                self.speak(message)
            except Exception:
                pass

    def _show(self, cv2, frame, title):
        fn = getattr(self.player, "show_media_frame", None)
        if not fn:
            return
        try:
            h, w = frame.shape[:2]
            if w > 1280:
                frame = cv2.resize(frame, (1280, int(h * 1280 / w)), interpolation=cv2.INTER_AREA)
            ok, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 82])
            if ok:
                fn(buf.tobytes(), title)
        except Exception:
            pass

    def _detect_auto(self, lm, aspect):
        candidate, confidence, hint = guess_exercise(lm, aspect)
        self.last_hint = hint
        if candidate:
            self._candidate_counts[candidate] = self._candidate_counts.get(candidate, 0) + 1
            # Require a stable suggestion across multiple frames, not a one-frame guess.
            if self._candidate_counts[candidate] >= 35:
                self._stable_candidate = candidate
                self.exercise = candidate
                self.counter = MuscleRepCounter(candidate)
                self._say(f"Identifiquei possivelmente {EXERCISES[candidate]['label']}. Confira se é esse exercício e continue se estiver correto.")
                return True
        return False

    def _run(self):
        pose = cap = None
        try:
            import cv2
            from actions.pushup_counter import _Pose, _open_source, _draw_skeleton
            pose = _Pose()
            cap = _open_source(self.player, self.camera)
            last_draw = 0.0
            while not self.stop_flag.is_set() and time.time() - self.started < self.max_seconds:
                ok, frame = cap.read()
                if not ok or frame is None:
                    time.sleep(0.03)
                    continue
                now = time.time()
                h, w = frame.shape[:2]
                small = frame if w <= 640 else cv2.resize(frame, (640, max(1, int(h * 640 / w))), interpolation=cv2.INTER_AREA)
                lm = pose.detect(cv2.cvtColor(small, cv2.COLOR_BGR2RGB))
                self._frames += 1
                if lm is None:
                    if self.counter:
                        self.counter.miss(now)
                    self.last_hint = "Não detectei a pose. Mostre as articulações necessárias."
                elif self.counter is None:
                    self._detect_auto(lm, w / h)
                else:
                    event = self.counter.update(lm, aspect=w / h, now=now)
                    if event:
                        log(f"[MuscleVerifier] {event}", self.player)
                if now - last_draw >= 0.07:
                    last_draw = now
                    if lm and self.counter:
                        _draw_skeleton(cv2, frame, lm, self.counter)
                    title = "VERIFICADOR MUSCULAR" if not self.exercise else EXERCISES[self.exercise]["group"].upper()
                    count = self.counter.reps if self.counter else 0
                    feedback = self.counter.feedback if self.counter else self.last_hint
                    cv2.rectangle(frame, (0, 0), (w, 92), (18, 18, 18), -1)
                    cv2.putText(frame, f"{title}  |  {count} reps", (16, 34), cv2.FONT_HERSHEY_SIMPLEX,
                                0.82, (255, 255, 255), 2, cv2.LINE_AA)
                    cv2.putText(frame, feedback[:72], (16, 70), cv2.FONT_HERSHEY_SIMPLEX,
                                0.53, (230, 230, 230), 1, cv2.LINE_AA)
                    self._show(cv2, frame, title)
                time.sleep(0.01)
        except Exception as exc:
            self.error = str(exc)
            log(f"[MuscleVerifier] Erro: {exc}", self.player)
        finally:
            try:
                if cap is not None:
                    cap.release()
                if pose is not None:
                    pose.close()
            except Exception:
                pass
            self._finish()

    def _finish(self):
        self.finished = True
        try:
            if self.player is not None and hasattr(self.player, "show_media_frame"):
                self.player.show_media_frame(b"", "")
        except Exception:
            pass
        if self.counter and self.counter.reps:
            result = {
                "date": datetime.now().strftime("%Y-%m-%d"),
                "start": datetime.fromtimestamp(self.started).strftime("%H:%M"),
                "duration_s": round(time.time() - self.started),
                "exercise": self.exercise,
                "group": EXERCISES[self.exercise]["group"],
                "equipment": self.equipment,
                "mode": self.mode,
                **self.counter.summary(),
                "rep_details": self.counter.rep_log,
            }
            data = json_load(STORE, {"sessions": []})
            data.setdefault("sessions", []).append(result)
            json_save(STORE, data)
            self.saved = result
            log(f"[MuscleVerifier] Sessão salva: {result['group']} — {result['reps']} repetições.", self.player)
            self._say(f"Verificação encerrada. Foram registradas {result['reps']} repetições de {result['group']}.")


def muscle_verifier(parameters: dict, player=None, speak=None) -> str:
    global _SESSION
    p = parameters or {}
    action = str(p.get("action") or "start").lower().strip()

    with _LOCK:
        if action == "status":
            if _SESSION is None or _SESSION.finished:
                return "Não há verificador muscular ativo."
            exercise = _SESSION.exercise or "identificando exercício"
            reps = _SESSION.counter.reps if _SESSION.counter else 0
            feedback = _SESSION.counter.feedback if _SESSION.counter else _SESSION.last_hint
            return f"Verificador ativo: {exercise}; {reps} repetições. {feedback}"

        if action in ("stop", "finish", "end"):
            if _SESSION is None or _SESSION.finished:
                return "Não há verificador muscular ativo."
            _SESSION.stop_flag.set()
            return "Solicitei o encerramento do verificador; a câmera será liberada ao finalizar o ciclo atual."

        if action != "start":
            return "Ações disponíveis: start, status e stop."
        if _SESSION is not None and not _SESSION.finished:
            return "Já existe um verificador muscular em execução."

        mode = str(p.get("mode") or "manual").lower().strip()
        mode = "auto" if mode in ("auto", "automatic", "automatico", "automático", "both") else "manual"
        exercise_raw = str(p.get("exercise") or "").strip()
        if mode == "auto" or exercise_raw.lower() == "auto":
            exercise = "auto"
            mode = "auto"
        else:
            exercise = normalize_exercise(exercise_raw)
            if not exercise:
                valid = ", ".join(EXERCISES)
                return f"Exercício não reconhecido. Escolha um destes: {valid}, ou use mode=auto."
        equipment = str(p.get("equipment") or "both").lower().strip()
        if equipment in ("halteres", "dumbbell", "dumbbells", "peso", "pesos"):
            equipment = "dumbbells"
        elif equipment in ("bodyweight", "peso corporal"):
            equipment = "bodyweight"
        elif equipment not in ("both", "dumbbells", "bodyweight"):
            equipment = "both"
        try:
            import cv2  # noqa: F401
            import mediapipe  # noqa: F401
        except ImportError as exc:
            return f"Falta uma dependência do verificador: instale opencv-python e mediapipe ({exc})."
        camera = max(0, min(8, int(p.get("camera", 0))))
        minutes = max(1, min(60, int(p.get("max_minutes", 15))))
        _SESSION = _MuscleSession(player, speak, exercise, mode, equipment, camera, minutes)
        _SESSION.thread.start()
        if exercise == "auto":
            return "Verificador automático iniciado. Vou sugerir um exercício pela postura; confirme visualmente se a sugestão corresponde ao movimento."
        spec = EXERCISES[exercise]
        return f"Verificador iniciado: {spec['label']} ({spec['group']}). {spec['hint']} Equipamento configurado: {equipment}."


TOOL = {
    "name": "muscle_verifier",
    "description": (
        "Verificador de movimento pela webcam para panturrilhas, glúteos, costas, ombros, trapézio, bíceps, tríceps e peito. "
        "Pode usar seleção manual (exercise) ou tentativa de identificação automática (mode=auto). Aceita equipment=bodyweight, "
        "dumbbells ou both. A câmera conta ciclos visíveis e dá orientações de enquadramento; não mede ativação muscular nem reconhece "
        "o peso dos halteres. Ações: start, status, stop. Use para iniciar ou controlar este verificador adicional sem substituir pushup_counter."
    ),
    "parameters": {
        "type": "OBJECT",
        "properties": {
            "action": {"type": "STRING", "description": "start (padrão), status ou stop"},
            "mode": {"type": "STRING", "description": "manual ou auto (padrão manual)"},
            "exercise": {"type": "STRING", "description": "calf_raise, glute_bridge, back_row, shoulder_press, shrug, biceps_curl, triceps_extension, chest_press ou auto"},
            "equipment": {"type": "STRING", "description": "bodyweight, dumbbells ou both (padrão both)"},
            "camera": {"type": "INTEGER", "description": "Índice da câmera; padrão 0"},
            "max_minutes": {"type": "INTEGER", "description": "Limite de duração em minutos; padrão 15, máximo 60"},
        },
    },
    "handler": muscle_verifier,
}
