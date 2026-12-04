# J.A.R.V.I.S. — Android 11 / Termux

Este pacote adiciona um ponto de entrada Android separado do `main.py` de desktop. Ele reaproveita o HUD existente (`dashboard/static/jarvis_app.html`) e o `DashboardServer`, mas não importa PyQt6, Torch, `sounddevice`, PyAudio, pywin32, keyboard, mouse, pyautogui, pycaw, comtypes ou winsdk.

## O que fica operacional

- Dashboard HTTPS local em `https://127.0.0.1:8000/`.
- Abertura automática do HUD pelo `termux-open-url` ou por intent Android.
- Sessão automática por token aleatório na URL; o token é removido da barra de endereço após a conexão.
- Chat de texto pelo WebSocket `/ws`, com fila de comandos do dashboard e resposta Gemini.
- Endpoint existente `/api/command` permanece autenticado por Bearer token.
- Comandos locais Android: `/status`, `/hora`, `/bateria`, `/abrir https://...`.
- Microfone pelo navegador Android (`getUserMedia`) e Gemini Live via WebSocket quando uma credencial Live compatível estiver configurada.
- Saída de áudio: FFmpeg + PulseAudio quando o sink é detectado (prioriza `AAudio_sink`); a saída de áudio do próprio HUD é fallback.
- Se não existir dispositivo/sink de áudio, o servidor continua funcionando para chat de texto.

Este é um runtime Android dedicado. Ele não carrega automaticamente as 132+ ações e integrações do runtime desktop, pois várias dependem de Windows, PyQt, sensores ou serviços que não existem no Termux. As ações Android explícitas acima funcionam; mensagens livres são respondidas pelo Gemini.

## Limitação importante da chave AQ.

A chave `AQ.` do Vertex AI Express Mode autentica o chat pelo SDK assim:

```python
from google import genai
client = genai.Client(vertexai=True, api_key="AQ.SUA_CHAVE")
```

Mas a documentação do Express Mode lista somente modelos de geração de conteúdo e informa que os modelos Gemini Live não estão disponíveis nesse modo. Portanto:

- `gemini_api_key`: sua chave `AQ.` existente; habilita chat e respostas de texto.
- `gemini_live_api_key`: chave separada da Gemini Developer API (ou outro método de autenticação Live compatível); habilita o Live WebSocket. Se `gemini_api_key` não começar com `AQ.`, o runtime pode reutilizá-la para Live.

Não há parâmetro do SDK que transforme uma chave `AQ.` em uma credencial Live. O aplicativo informa isso e mantém o chat de texto ativo.

Adicione a chave Live ao objeto existente em `config/api_keys.json`, sem apagar os outros campos:

```json
{
  "gemini_api_key": "AQ.SUA_CHAVE_VERTEX_EXPRESS",
  "gemini_live_api_key": "SUA_CHAVE_GEMINI_LIVE"
}
```

Não publique esse arquivo no GitHub. O launcher aplica permissão `0600` quando pede/salva uma chave nova.

## Instalação

1. Baixe `JARVIS_ANDROID_TERMUX_PATCH.zip` no navegador do Android e deixe-o em `~/storage/downloads/`.
2. Abra o Termux, permita acesso ao armazenamento quando solicitado e rode a linha única fornecida na conversa. Ela clona o repositório, extrai o patch, aplica as alterações e instala o atalho `jarvis`.
3. Rode `jarvis` nas próximas inicializações.

Se o projeto já estiver clonado em outro local, informe esse caminho ao instalador:

```bash
bash android/install_termux.sh "$HOME/caminho/J.A.R.V.I.S/Jarvis Clean Slate Protocol"
```

## Primeiro acesso HTTPS / microfone

O dashboard gera o certificado autoassinado localmente em `config/certs/`. O Android/Chrome pode mostrar um aviso de certificado na primeira abertura. Confirme que o endereço é exatamente `https://127.0.0.1:8000/` e aceite o certificado local somente para esse serviço. O uso do microfone depende de o navegador considerar a origem HTTPS segura e da permissão de microfone concedida ao navegador.

O botão de microfone do HUD exige um toque do usuário. O Termux não pode conceder a permissão de microfone ao navegador em nome do usuário.

Para consultar a bateria pelo comando `/bateria`, instale também o aplicativo Termux:API da mesma origem do seu Termux. Sem ele, o chat continua funcionando.

## Testes após a instalação

O instalador executa a compilação dos arquivos Python modificados e testa os imports principais. Depois:

```bash
cd "$HOME/J.A.R.V.I.S/Jarvis Clean Slate Protocol"
python -m py_compile run_android.py core/gemini.py dashboard/server.py
python -c "from dashboard.server import DashboardServer; from core.gemini import client; print('IMPORTS OK')"
jarvis
```

No HUD, envie uma mensagem de texto. Com uma credencial Live separada, toque em **CONVERSAR POR VOZ** para iniciar o canal de áudio bidirecional.

## Reversão

O script de patch salva backups com sufixo `.pre-android` nos quatro arquivos modificados. Para restaurar um arquivo, copie o respectivo backup de volta. O `run_android.py` é adicionado na raiz e pode ser removido sem afetar a inicialização Windows (`py -m main`).
