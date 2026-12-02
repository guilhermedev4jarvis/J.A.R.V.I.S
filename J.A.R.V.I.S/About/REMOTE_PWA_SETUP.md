# J.A.R.V.I.S. — acesso remoto PWA (MARK LXI)

## Diagnóstico do fluxo atual

A inicialização principal da cópia analisada é:

```text
py -m main
  -> main/__main__.py
  -> main/lifecycle.py
  -> main/app.py:main()
  -> JarvisLive(ui)
  -> JarvisLive.run()
```

O runtime usa uma única sessão (`self.session`) que pode ser Gemini Live ou `providers.engine_pipeline.PipelineEngine`:

- **Texto:** a UI chama `JarvisLive._on_text_command()`, que agenda `session.send_client_content(...)` no loop principal.
- **Áudio:** `main.app._listen_audio()` captura PCM16 mono 16 kHz; `out_queue` alimenta `_send_realtime()`, que chama `session.send_realtime_input(...)`.
- **Resposta:** `_receive_audio()` consome `session.receive()`, separa transcrição, áudio e tool calls. `_play_audio()` envia o PCM16 mono 24 kHz para os alto-falantes.
- **Actions:** `core.action_loader.discover_actions()` descobre módulos `actions/**.py` com `TOOL`; `JarvisLive._execute_tool()` aplica os gates e executa `ActionRegistry.run()` em executor.
- **Visão:** `actions/desktop/screen_processor.py` já fornece `_capture_screen()` e `_capture_camera()`; as imagens podem ser injetadas na mesma sessão multimodal.
- **Dashboard antigo:** `dashboard/server.py` já fornece um servidor FastAPI separado, pareamento e filas de áudio/comandos. A PWA nova não o substitui; acrescenta um painel com token dedicado.

## Arquitetura implementada

```text
Android / iPhone — PWA HUD
  ├─ Chat / WebSocket / PCM16 16 kHz
  ├─ Telemetria / snapshots / aprovações
  └─ Service Worker (somente shell estático; nunca APIs)
                 │ HTTPS privado + Bearer token
                 ▼
server/app.py — FastAPI /ws :8765
  ├─ server/security.py — token .env/.env.env
  ├─ server/bridge.py — clientes e eventos
  ├─ server/confirmation.py — gate core.confirm + aprovação PWA
  ├─ actions/desktop/live_vision.py — captura sob demanda
  └─ actions/ai_core/swarm_executor.py — pool de tasks allowlisted
                 │ mesma instância JarvisLive
                 ▼
main.app.JarvisLive
  ├─ session.send_client_content (texto / imagem)
  ├─ out_queue -> send_realtime_input (microfone celular)
  ├─ receive -> transcrição / PCM TTS / tool calls
  └─ core.action_loader -> actions/**
```

## Instalação e início

1. Extraia o patch ZIP na raiz do projeto, mantendo a estrutura de pastas.
2. Preserve seu `.env` atual. A configuração remota não precisa de uma API key nova.
3. Instale as dependências base existentes (`fastapi`, `uvicorn[standard]`, `psutil`, `numpy` já estão no `requirements.txt`).
4. Execute o J.A.R.V.I.S. pelo ponto de entrada principal:

```powershell
py -m main
```

O servidor remoto será iniciado automaticamente depois da autenticação inicial da UI, na porta `8765`, por padrão ligado apenas a `127.0.0.1`. Se `JARVIS_ACCESS_TOKEN` não existir em variável de ambiente, `.env` ou `.env.env`, será gerado um token aleatório de 48 bytes de entropia, salvo localmente e exibido no terminal **uma única vez, na geração**. O terminal também informa a URL local.

`py -m server` é um alias que inicia o mesmo `main.app.main()` e, portanto, o mesmo runtime com UI, áudio e PWA. Não inicia um segundo motor.

## Acesso pelo celular

Navegadores móveis exigem contexto seguro (HTTPS) para microfone e instalação PWA. Para acesso por celular, use uma VPN privada / túnel HTTPS (por exemplo, Tailscale Serve ou reverse proxy local com certificado válido). Não faça encaminhamento da porta 8765 diretamente para a internet.

Para que o servidor aceite conexões no endereço da VPN/LAN, acrescente ao `.env`:

```env
JARVIS_REMOTE_HOST=0.0.0.0
JARVIS_REMOTE_PORT=8765
```

A porta continua protegida por token. O token não vai em URL nem query string: o login envia por POST e o WebSocket autentica na primeira mensagem. O navegador guarda o token em `sessionStorage` apenas na sessão atual.

- Android: abra o endereço HTTPS no Chrome/Edge e escolha **Instalar aplicativo** / **Adicionar à tela inicial**.
- iPhone: abra no Safari e use **Compartilhar → Adicionar à Tela de Início**.
- A PWA não armazena respostas de API/telemetria/áudio/câmeras no cache offline.

## Áudio

A PWA usa Web Audio para converter microfone do celular em PCM16 mono 16 kHz e envia os frames binários pelo `/ws`. O runtime encaminha esses mesmos frames para `out_queue`, a mesma fila usada pelo microfone local. O STT/LLM/Actions continuam no motor principal. O PCM de resposta recebido por `_receive_audio()` também é publicado aos clientes autenticados como 24 kHz mono.

Push-to-talk envia `audio_start`, blocos binários e `audio_end`; o servidor fecha o turno com silêncio PCM para acionar o detector de fim de fala. O modo contínuo mantém o stream aberto enquanto habilitado.

## Visão e eventos de segurança

`POST /api/vision` captura `screen` ou `webcam` somente quando clicado/solicitado. O evento `vision.remote_snapshot` é publicado no `core.event_bus` com metadados (fonte, tipo MIME, tamanho), nunca com imagem bruta. A aba da PWA mostra eventos `security.*` e `vision.*` já registrados pelo EventBus. Não há gravação contínua nem execução automática de ação de segurança ao capturar.

## Aprovação humana

As operações `compras_assistidas` (adicionar ao carrinho / selecionar endereço ou entrega / fluxo de visão), `bloqueador_intruso_rede` (quarantine / release) e `powershell_cmd` passam por `core.confirm.request`. O patch também cria o adaptador público `actions/system/powershell_cmd.py` para o helper privado `_powershell_cmd_impl.py`; comandos classificados como destrutivos continuam exigindo o OwnerGate existente. O mesmo popup é apresentado na UI desktop e espelhado na PWA. A aprovação remota está vinculada ao ID exato da solicitação; IDs antigos são recusados. O owner gate/senha existente permanece ativo e não é contornado.

## Swarm executor

`swarm_executor` executa skills de leitura e pesquisa em um pool de até três workers. A allowlist exclui shell, rede, compras, automação destrutiva e controle físico. `list/status` consulta missões e `cancel` cancela somente tarefa ainda na fila. Isso é paralelismo de skills existentes, não um conjunto de agentes LLM independentes.

## Wake-word e comparação de locutor

Opcional:

```powershell
py -m pip install -r requirements-voice.txt
```

Defina `JARVIS_WAKEWORD_BACKEND=openwakeword` e `JARVIS_WAKEWORD_MODEL_PATH` para um arquivo ONNX/TFLite local. Ao ativar Wake Word na UI desktop, esse backend reutiliza os frames do microfone principal; não abre outro microfone. O módulo `voice/wake_and_auth.py` também expõe `listen_local()`, `enroll_from_wav()`, `record_recent_audio()` e `verify_recent_speaker()`. O cadastro aceita WAV PCM16 mono/estéreo em 16 kHz:

```powershell
py -m voice.wake_and_auth --enroll caminho\perfil.wav --label owner
```

Para ativar a verificação adicional antes de ações críticas, configure `JARVIS_SPEAKER_AUTH_ENABLED=true` e cadastre um WAV local do proprietário. A comparação espectral é aproximada e pode ser enganada por reprodução de voz; por padrão fica desativada, não autoriza ações sozinha e não substitui token, senha ou aprovação humana. Com a opção ativa, comandos críticos sem uma amostra recente suficiente são recusados.

## Variáveis remotas

| Variável | Padrão | Finalidade |
|---|---|---|
| `JARVIS_REMOTE_ENABLED` | `true` | liga/desliga o servidor PWA |
| `JARVIS_REMOTE_HOST` | `127.0.0.1` | endereço de bind |
| `JARVIS_REMOTE_PORT` | `8765` | porta do servidor |
| `JARVIS_ACCESS_TOKEN` | gerado se ausente | segredo Bearer |
| `JARVIS_WAKEWORD_BACKEND` | `legacy` | `openwakeword` usa o backend local opcional |
| `JARVIS_WAKEWORD_MODEL_PATH` | vazio | caminho do modelo ONNX/TFLite local |
| `JARVIS_WAKEWORD_THRESHOLD` | `0.55` | limiar de wake-word |
| `JARVIS_SPEAKER_THRESHOLD` | `0.90` | limiar aproximado de locutor |
| `JARVIS_SPEAKER_AUTH_ENABLED` | `false` | exige comparação vocal local antes do HITL de ações sensíveis |

## Limitações e validação necessária

- A integração foi validada por sintaxe e testes de contrato. É necessário testar microfone, alto-falantes, webcam e tela no Windows real.
- O browser exige HTTPS para áudio/câmera em dispositivos móveis fora de `localhost`.
- A porta padrão está em localhost; o usuário precisa configurar `0.0.0.0` e túnel privado HTTPS para acessar externamente.
- O SDK openWakeWord e o modelo não são instalados pelo pacote base.
- A biometria vocal é heurística e não é mecanismo de autenticação forte.
- O servidor FastAPI remoto e o dashboard legado são dois serviços distintos (8765 e 8000); o motor principal e o contexto de conversa são compartilhados.
