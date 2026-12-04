# J.A.R.V.I.S. — Interface Holográfica (`/holo`)

Integrada ao dashboard FastAPI existente (`dashboard/server.py`). **Não há servidor Node**: o projeto é Python,
então o backend novo é `dashboard/holographic.py` (registrado no servidor atual; backup em `backups/holographic_20261204/`).

## Instalar / iniciar
1. Nenhuma dependência Python nova (usa `fastapi`, `google-genai` já em `requirements.txt`).
2. Inicie o J.A.R.V.I.S. normalmente (`python main.py` ou o atalho existente). O dashboard sobe na porta 8000 com HTTPS.
3. Abra `https://localhost:8000/holo` (ou `iniciar_holografico.bat`). Aceite o certificado autoassinado na primeira vez.
   O servidor usa **uma única porta (8000) com HTTPS**; `http://localhost:8000` não funciona enquanto `JARVIS_TLS` estiver ligado (padrão). Do celular use `https://IP_DO_PC:8000/holo`.
   Problemas de acesso: `python scripts/diagnostico_holo.py` (com o J.A.R.V.I.S. aberto).
4. Login: reutiliza o token do dashboard; sem token, informe o código de pareamento exibido pelo J.A.R.V.I.S.
5. Opcional (offline): `python scripts/vendor_holo_libs.py` baixa Three.js e MediaPipe para `static/holographic/vendor/`.
   Sem isso, as bibliotecas vêm do CDN jsDelivr (versões fixas: three 0.160.0, tasks-vision 0.10.14).

## Chave Gemini
Usa a chave já configurada em `config/api_keys.json` (campo `gemini_api_key`). Ela **fica só no servidor**: o navegador fala
com `/ws/holo`, e o servidor abre a sessão Gemini Live. Modelo: o mesmo do J.A.R.V.I.S. (`LIVE_MODEL`); para trocar,
defina `JARVIS_HOLO_MODEL`.

## Android 11+
- Defina `JARVIS_BIND_HOST=0.0.0.0` (já suportado pelo servidor) e abra `https://IP_DO_PC:8000/holo` no Chrome Android
  (HTTPS é obrigatório para câmera/microfone). Menu ⋮ → "Instalar app" cria o PWA.
- Compartilhamento de tela não existe no Chrome Android: o botão 🖥 abre o seletor de imagem (alternativa real).
- Termux: o servidor continua sendo o mesmo; o navegador roda fora do Termux.

## Controles
| Gesto | Ação |
|---|---|
| Indicador apontado (0,5 s) | Seleciona painel |
| Pinça sobre painel / botão | Agarra e arrasta / clica |
| Duas mãos afastando / aproximando | Expande (abre seções) / recolhe |
| Palma aberta (0,7 s) | Mostra/oculta menu |
| Punho (0,6 s) | Minimiza painel selecionado |
| Movimento lateral da mão aberta | Descarta painel (reversível: ↶ / Ctrl+Z) |
| Mão parada (1,8 s) | Pausa gestos até mover |
Teclado: `M` microfone · `Shift+S` compartilhar tela · `F` tela cheia · `Ctrl+Z` restaurar painel · `Esc` sai da música.
Mouse/toque funcionam em todos os painéis. Ajustes ⚙: volumes, microfone, saída, instrumento, calibração, palmas.

## Segurança
- Ferramentas do Gemini: lista fechada, validada e limitada em tamanho (`validate_tool_call`). O conteúdo é exibido via `textContent`/SVG; HTML da IA nunca é executado.
- `ask_jarvis` (ação no computador) exige confirmação explícita no diálogo; sem resposta em 45 s = recusado.
- Máx. 2 sessões simultâneas, 1 h por sessão. Vídeo das mãos é processado localmente. Quadros de tela só são enviados ao Gemini por clique do usuário.

## Testes
```
node tests/test_gestures.mjs && node tests/test_diagram.mjs
python -m unittest tests.test_holographic -v
```

## Estado
**Testado automaticamente (ambiente sem navegador/câmera/rede):** máquina de gestos (9 testes), layout de diagramas,
validação de ferramentas, proteção contra path traversal, fluxo da sessão com Gemini **simulado** (áudio nos dois sentidos,
function calling, confirmação). Sintaxe de todos os módulos JS verificada.

**Implementado, NÃO testado em hardware/navegador real:** renderização Three.js e painéis CSS 3D, MediaPipe com webcam,
Gemini Live real (nome do modelo, formato de áudio), captura de tela, modo música/palmas, PWA, Android.
Use a lista abaixo para validar:
1. `/holo` abre, painel de boas-vindas aparece, arrastar/redimensionar com mouse.
2. ✋ liga a câmera; esqueleto aparece; calibrar em ⚙.
3. 🎙 e falar; resposta em áudio; pedir "crie um diagrama de…".
4. 🖥 / Shift+S; 🎵 e passar o dedo nas cordas.
5. Android: repetir 1–4 pelo Chrome.

**Pendente / limitações:** sessão Gemini Live não é compartilhada com a conversa de voz desktop do J.A.R.V.I.S. (são sessões separadas;
a memória de longo prazo e o prompt principal não são injetados); `ask_jarvis` usa a fila de comandos existente, sem retorno do resultado ao Gemini;
sincronização de memória/configurações com o Android não foi implementada; deteção de palmas é heurística simples.
