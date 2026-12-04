"""Camera-based movement counters for additional muscle-group exercises.

MediaPipe Pose landmarks are used to count visible movement cycles. This is a
movement/range-of-motion aid; it does NOT measure muscle activation, identify
weights, diagnose injuries, or prove that a particular muscle was recruited.
"""
from __future__ import annotations

import math
import time
from collections import deque

# MediaPipe Pose landmark indices.
LM = {
    "nose": 0, "left_ear": 7, "right_ear": 8,
    "left_shoulder": 11, "right_shoulder": 12,
    "left_elbow": 13, "right_elbow": 14,
    "left_wrist": 15, "right_wrist": 16,
    "left_hip": 23, "right_hip": 24,
    "left_knee": 25, "right_knee": 26,
    "left_ankle": 27, "right_ankle": 28,
    "left_heel": 29, "right_heel": 30,
    "left_foot": 31, "right_foot": 32,
}
MIN_VISIBILITY = 0.45

EXERCISES = {
    "calf_raise": {
        "group": "Panturrilhas", "label": "Elevação de panturrilhas",
        "hint": "Fique de frente para a câmera, com tornozelos e pés visíveis.",
        "equipment": "Peso corporal ou halteres; a câmera não identifica a carga.",
    },
    "glute_bridge": {
        "group": "Glúteos", "label": "Ponte de glúteos",
        "hint": "Deite de lado para a câmera, com ombros, quadris e joelhos visíveis.",
        "equipment": "Peso corporal; carga externa só deve ser usada com orientação adequada.",
    },
    "back_row": {
        "group": "Costas", "label": "Remada",
        "hint": "Incline o tronco de forma confortável e mantenha ombros, cotovelos e punhos visíveis.",
        "equipment": "Halteres ou variação sem carga, conforme o exercício escolhido.",
    },
    "shoulder_press": {
        "group": "Ombros", "label": "Desenvolvimento de ombros",
        "hint": "Fique de frente para a câmera, com tronco, cotovelos e punhos visíveis.",
        "equipment": "Peso corporal adaptado ou halteres; mantenha amplitude confortável.",
    },
    "shrug": {
        "group": "Trapézio", "label": "Encolhimento de ombros",
        "hint": "Fique de frente para a câmera, com ombros e orelhas visíveis.",
        "equipment": "Peso corporal ou halteres; a câmera não identifica a carga.",
    },
    "biceps_curl": {
        "group": "Bíceps", "label": "Rosca de bíceps",
        "hint": "Fique de frente para a câmera, com ombros, cotovelos e punhos visíveis.",
        "equipment": "Peso corporal adaptado ou halteres.",
    },
    "triceps_extension": {
        "group": "Tríceps", "label": "Extensão de tríceps",
        "hint": "Mantenha o tronco e os cotovelos visíveis; escolha uma variação confortável.",
        "equipment": "Peso corporal ou halteres, dependendo da variação.",
    },
    "chest_press": {
        "group": "Peito", "label": "Pressão de peito",
        "hint": "Deite de lado para a câmera, com ombros, cotovelos e punhos visíveis.",
        "equipment": "Halteres ou variação de peso corporal; a câmera verifica o movimento.",
    },
}

ALIASES = {
    "calf_raise": ("panturrilha", "panturrilhas", "calf raise", "elevação de panturrilha"),
    "glute_bridge": ("glute bridge", "gluteos", "glúteos", "gluteo", "glúteo", "ponte de glúteos", "hip thrust"),
    "back_row": ("costas", "remada", "back row", "row"),
    "shoulder_press": ("ombro", "ombros", "desenvolvimento", "shoulder press"),
    "shrug": ("trapézio", "trapezio", "encolhimento", "shrug"),
    "biceps_curl": ("bíceps", "biceps", "rosca", "biceps curl"),
    "triceps_extension": ("tríceps", "triceps", "extensão de tríceps", "triceps extension"),
    "chest_press": ("peito", "supino", "chest press", "pressão de peito"),
}


def normalize_exercise(value: str | None) -> str | None:
    text = str(value or "").strip().lower()
    if text in EXERCISES:
        return text
    for key, aliases in ALIASES.items():
        if text == key or any(alias in text for alias in aliases):
            return key
    return None


def _point(lm, name: str, aspect: float = 1.0):
    p = lm[LM[name]]
    return (float(p[0]) * aspect, float(p[1]))


def _visible(lm, *names: str) -> bool:
    try:
        return all(float(lm[LM[n]][2]) >= MIN_VISIBILITY for n in names)
    except (IndexError, KeyError, TypeError, ValueError):
        return False


def _angle(a, b, c) -> float:
    v1 = (a[0] - b[0], a[1] - b[1])
    v2 = (c[0] - b[0], c[1] - b[1])
    den = math.hypot(*v1) * math.hypot(*v2)
    if den < 1e-9:
        return 180.0
    dot = (v1[0] * v2[0] + v1[1] * v2[1]) / den
    return math.degrees(math.acos(max(-1.0, min(1.0, dot))))


def _mean_point(lm, left: str, right: str, aspect: float):
    pts = []
    for name in (left, right):
        if _visible(lm, name):
            pts.append(_point(lm, name, aspect))
    if not pts:
        return None
    return (sum(p[0] for p in pts) / len(pts), sum(p[1] for p in pts) / len(pts))


def guess_exercise(lm, aspect: float = 1.0) -> tuple[str | None, float, str]:
    """Best-effort stance classifier for auto mode; manual mode is more reliable.

    Pose alone cannot reliably distinguish every exercise (for example a curl
    from some triceps/press variations). The confidence is a heuristic score.
    """
    shoulder = _mean_point(lm, "left_shoulder", "right_shoulder", aspect)
    hip = _mean_point(lm, "left_hip", "right_hip", aspect)
    if shoulder is None or hip is None:
        return None, 0.0, "Mostre o tronco inteiro à câmera."
    dx, dy = abs(shoulder[0] - hip[0]), abs(shoulder[1] - hip[1])
    torso_tilt = math.degrees(math.atan2(dx, max(dy, 1e-6)))
    elbows = []
    wrists_above_head = False
    for side in ("left", "right"):
        if _visible(lm, side + "_shoulder", side + "_elbow", side + "_wrist"):
            sh = _point(lm, side + "_shoulder", aspect)
            el = _point(lm, side + "_elbow", aspect)
            wr = _point(lm, side + "_wrist", aspect)
            elbows.append(_angle(sh, el, wr))
            if _visible(lm, side + "_ear") and wr[1] < _point(lm, side + "_ear", aspect)[1]:
                wrists_above_head = True
    if torso_tilt > 65 and _visible(lm, "left_knee", "left_hip", "left_shoulder"):
        return "glute_bridge", 0.62, "Postura horizontal detectada; confirme se o exercício é ponte de glúteos."
    if torso_tilt > 25 and elbows:
        return "back_row", 0.60, "Tronco inclinado detectado; remada é a hipótese mais provável."
    if wrists_above_head and elbows:
        return "shoulder_press", 0.58, "Braços acima da cabeça; desenvolvimento é a hipótese mais provável."
    if _visible(lm, "left_ear", "left_shoulder", "right_ear", "right_shoulder") and not elbows:
        return "shrug", 0.52, "Ombros visíveis; encolhimento é apenas uma hipótese."
    if elbows and torso_tilt < 25:
        return "biceps_curl", 0.52, "Postura ereta; rosca é a hipótese mais provável."
    if _visible(lm, "left_heel", "right_heel", "left_ankle", "right_ankle"):
        return "calf_raise", 0.50, "Pés visíveis; elevação de panturrilhas é uma hipótese."
    return None, 0.0, "Não consegui sugerir o exercício. Selecione-o manualmente."


class MuscleRepCounter:
    """Counts a full movement cycle using simple visible joint-angle/position ranges."""
    def __init__(self, exercise: str):
        if exercise not in EXERCISES:
            raise ValueError(f"Exercício não suportado: {exercise}")
        self.exercise = exercise
        self.reps = 0
        self.good = 0
        self.position_ok = False
        self.feedback = EXERCISES[exercise]["hint"]
        self.angle = 0.0
        self.align = 0.0
        self.state = "waiting"
        self.rep_log: list[dict] = []
        self.issues: dict[str, int] = {}
        self._smooth = deque(maxlen=4)
        self._start = 0.0
        self._last_rep = 0.0
        self._extreme = None
        self._base_samples = deque(maxlen=25)
        self._shoulder_baseline = None

    def _measure(self, lm, aspect):
        ex = self.exercise
        if ex == "calf_raise":
            side = "left" if _visible(lm, "left_heel", "left_ankle") else "right"
            if not _visible(lm, side + "_heel", side + "_ankle"):
                return None, False, "Mostre os pés e tornozelos."
            ankle = _point(lm, side + "_ankle", aspect)
            heel = _point(lm, side + "_heel", aspect)
            return ankle[1] - heel[1], True, ""

        if ex == "glute_bridge":
            side = "left" if _visible(lm, "left_shoulder", "left_hip", "left_knee") else "right"
            names = (side + "_shoulder", side + "_hip", side + "_knee")
            if not _visible(lm, *names):
                return None, False, "Mostre ombro, quadril e joelho de lado."
            return _angle(*[_point(lm, n, aspect) for n in names]), True, ""

        if ex == "shrug":
            vals = []
            for side in ("left", "right"):
                if _visible(lm, side + "_ear", side + "_shoulder"):
                    ear = _point(lm, side + "_ear", aspect)
                    sh = _point(lm, side + "_shoulder", aspect)
                    vals.append(ear[1] - sh[1])
            if not vals:
                return None, False, "Mostre as orelhas e os ombros."
            return sum(vals) / len(vals), True, ""

        vals = []
        torso_angles = []
        wrists = []
        for side in ("left", "right"):
            if _visible(lm, side + "_shoulder", side + "_elbow", side + "_wrist"):
                sh = _point(lm, side + "_shoulder", aspect)
                el = _point(lm, side + "_elbow", aspect)
                wr = _point(lm, side + "_wrist", aspect)
                vals.append(_angle(sh, el, wr))
                wrists.append(wr)
                if _visible(lm, side + "_hip"):
                    hp = _point(lm, side + "_hip", aspect)
                    torso_angles.append(math.degrees(math.atan2(abs(sh[0] - hp[0]), max(abs(sh[1] - hp[1]), 1e-6))))
        if not vals:
            return None, False, "Mostre pelo menos um braço inteiro, do ombro ao punho."
        elbow_angle = sum(vals) / len(vals)
        torso_tilt = sum(torso_angles) / len(torso_angles) if torso_angles else 0.0

        if ex == "back_row" and torso_tilt < 18:
            return elbow_angle, False, "Incline o tronco de forma confortável para a remada e mantenha a coluna neutra."
        if ex == "biceps_curl" and torso_tilt > 35:
            return elbow_angle, False, "Fique mais ereto para a rosca; evite balançar o tronco."
        if ex == "chest_press" and torso_tilt < 55:
            return elbow_angle, False, "Para esta variação de pressão de peito, deite-se e mantenha os braços visíveis."
        if ex == "shoulder_press" and wrists and all(w[1] > 0.0 for w in wrists):
            # A rep is only accepted at the extended phase; wrist-over-head is an extra cue where visible.
            pass
        if ex == "triceps_extension":
            elbows_high = []
            for side in ("left", "right"):
                if _visible(lm, side + "_shoulder", side + "_elbow"):
                    sh = _point(lm, side + "_shoulder", aspect)
                    el = _point(lm, side + "_elbow", aspect)
                    elbows_high.append(el[1] <= sh[1] + 0.18)
            if elbows_high and not any(elbows_high):
                return elbow_angle, False, "Mantenha os cotovelos próximos à posição escolhida, sem abrir excessivamente."
        return elbow_angle, True, ""

    def update(self, lm, aspect: float = 1.0, now: float | None = None):
        now = time.time() if now is None else now
        metric, visible, hint = self._measure(lm, aspect)
        if not visible or metric is None:
            self.position_ok = False
            self.feedback = hint or "Ajuste o enquadramento para mostrar as articulações."
            return None
        self.position_ok = True
        self._smooth.append(float(metric))
        value = sum(self._smooth) / len(self._smooth)
        self.angle = value
        ex = self.exercise

        # Thresholds are broad starting points, not medical or individualized form standards.
        if ex == "calf_raise":
            start_ok, active, return_ok = value < 0.035, value > 0.065, value < 0.04
            direction = "raise"
        elif ex == "glute_bridge":
            start_ok, active, return_ok = value < 118, value > 145, value < 125
            direction = "raise"
        elif ex == "shrug":
            self._base_samples.append(value)
            baseline = sorted(self._base_samples)[len(self._base_samples) // 2]
            start_ok, active, return_ok = value <= baseline + 0.012, value >= baseline + 0.035, value <= baseline + 0.018
            direction = "raise"
        elif ex in ("biceps_curl", "back_row"):
            start_ok, active, return_ok = value >= 145, value <= 105, value >= 140
            direction = "bend"
        else:  # shoulder press, triceps extension and chest press start bent, then extend and return.
            start_ok, active, return_ok = value <= 112, value >= 150, value <= 120
            direction = "extend"

        if self.state == "waiting":
            if start_ok:
                self.state = "ready"
                self.feedback = "Posição inicial identificada. Faça o movimento sem pressa."
            else:
                self.feedback = hint or "Ajuste a posição inicial indicada."
            return None

        if self.state == "ready" and active:
            self.state = "moving"
            self._start = now
            self._extreme = value
            self.feedback = "Movimento detectado. Retorne devagar à posição inicial."
            return None

        if self.state == "moving":
            if direction in ("raise", "extend"):
                self._extreme = max(float(self._extreme), value)
            else:
                self._extreme = min(float(self._extreme), value)
            if return_ok:
                duration = now - self._start
                self.state = "ready"
                if duration < 0.45 or now - self._last_rep < 0.45:
                    self.feedback = "Faça a repetição de forma controlada e com amplitude confortável."
                    return None
                self.reps += 1
                self.good += 1
                self._last_rep = now
                self.rep_log.append({"n": self.reps, "seconds": round(duration, 2),
                                     "metric_extreme": round(float(self._extreme), 3), "good": True, "issues": []})
                self.feedback = f"Repetição {self.reps} registrada. Continue com controle."
                return self.feedback
        return None

    def miss(self, now: float | None = None):
        self.position_ok = False
        self.state = "waiting"
        self._smooth.clear()
        self.feedback = "Não encontrei o corpo inteiro; ajuste a câmera."

    def reset_state(self):
        self.state = "waiting"
        self._smooth.clear()
        self.feedback = EXERCISES[self.exercise]["hint"]

    def chains(self, lm):
        if self.exercise in ("calf_raise",):
            ids = [23, 25, 27, 29, 31]
        elif self.exercise == "glute_bridge":
            ids = [11, 23, 25, 27]
        elif self.exercise == "shrug":
            ids = [7, 11, 12, 8]
        else:
            ids = [11, 13, 15, 12, 14, 16]
        return [(ids, "good" if self.position_ok else "dim")]

    def summary(self):
        n = len(self.rep_log)
        return {"reps": self.reps, "good_reps": self.good,
                "avg_rep_seconds": round(sum(x["seconds"] for x in self.rep_log) / n, 2) if n else 0,
                "issues": self.issues}
