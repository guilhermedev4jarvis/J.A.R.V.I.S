import numpy as np
from pathlib import Path

try:
    import librosa
except ImportError:
    librosa = None

class ClapVerifier:
    def __init__(self, reference_path: str, threshold: float = 0.80, sr: int = 16000):
        self.threshold = threshold
        self.sr = sr
        self.ref_audio = None
        
        path = Path(reference_path)
        if path.is_file() and librosa is not None:
            try:
                # Carrega o arquivo mp3 de referência e converte para a taxa de amostragem do mic
                self.ref_audio, _ = librosa.load(str(path), sr=self.sr)
                self.ref_audio = librosa.util.normalize(self.ref_audio)
            except Exception as e:
                print(f"[ClapVerifier] Erro ao carregar arquivo de referência: {e}")

    def verify(self, indata) -> bool:
        if self.ref_audio is None or librosa is None:
            return False
        try:
            # Converte os dados do microfone (int16) para float e normaliza
            samples = np.frombuffer(indata, dtype=np.int16).astype(np.float32)
            if samples.size == 0:
                return False
            
            mic_norm = librosa.util.normalize(samples)
            
            # Se o áudio capturado for menor que a referência, não dá para cruzar
            if len(mic_norm) < len(self.ref_audio):
                return False

            # Correlação cruzada normalizada
            correlacao = np.correlate(mic_norm, self.ref_audio, mode='valid')
            if len(correlacao) > 0:
                score = float(np.max(correlacao))
                if score >= self.threshold:
                    return True
        except Exception as e:
            print(f"[ClapVerifier] Erro na verificação: {e}")
        return False