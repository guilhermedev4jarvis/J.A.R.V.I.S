# Iniciar o JARVIS no Windows

## Instalação do zero

Instale Python 3.11 de 64 bits e abra o PowerShell nesta pasta:

    cd C:\Users\overp\Downloads\JarvisPackageWork
    py -3.11 -m venv .venv
    .\.venv\Scripts\Activate.ps1
    python -m pip install --upgrade pip
    pip install -r requirements.txt
    python setup.py

Inicie a aplicação:

    py -m main

O projeto já inclui NumPy, sounddevice, Vosk, OpenCV, MediaPipe e PyAutoGUI no requirements.txt. A interface e a conexão móvel existentes são preservadas.

## Ativação por fala

O código usa o microfone que o JARVIS já abre. Baixe um modelo Vosk em português brasileiro e extraia-o para:

    models\vosk-model-small-pt-0.3

Em config\api_keys.json, ajuste wake_vosk_model para esse caminho. O gatilho aceita Olá Jarvis e Acorda Jarvis. A alternativa existente Hey Jarvis continua dependente do recurso de palavra de ativação já configurado.

Duas palmas são reconhecidas pelo nível de pico. Se houver falsos disparos, ajuste o limiar em core\ambient_triggers.py.

Quando um gatilho é detectado, o JARVIS tenta abrir favorite_music.mp3. Se o arquivo falhar, executa Win+R e abre favorite_music_url.

## Streaming do áudio de saída

O streaming fica desligado por padrão. Em config\api_keys.json, configure audio_stream_enabled como true e escolha audio_loopback_device. Para listar dispositivos:

    py -c "import sounddevice as sd; print(sd.query_devices())"

Escolha um dispositivo de saída WASAPI compatível com loopback. Na primeira inicialização, um token é criado em audio_stream_token. O endpoint protegido fica em http://IP_DO_PC:8765/audio, com o cabeçalho Authorization: Bearer TOKEN. Permita a porta somente na rede privada do Windows; não a encaminhe para a internet.

## Gestos e início sem terminal

O JARVIS já inclui o Espaço Gestual e a página de gestos da interface; use Configurações > Gestos para habilitar a câmera, escolher ações e selecionar o dispositivo. A câmera fica desligada até a opção ser ativada.

Para iniciar sem console, crie um atalho com o pythonw.exe do ambiente .venv e main.py como argumento. O atalho pode ser colocado em shell:startup. A janela do JARVIS continua visível para indicar o estado do assistente e da câmera.
