# J.A.R.V.I.S — Android 11 / Termux (base mínima)

Esta é a documentação do runtime Android enxuto. O chat usa Vertex AI Express Mode pela chave AQ.; o código é baixado por sparse checkout e não traz os modelos locais de visão nem a música do projeto desktop.

## Uso de armazenamento

O recorte mínimo atual do GitHub (main.py, run_android.py, core/gemini.py e dashboard/) soma **0,481 MiB** de arquivos versionados. A pasta completa `Jarvis Clean Slate Protocol/` soma **61,63 MiB**, dos quais **50,21 MiB** são modelos de visão de computador e **3,80 MiB** é um arquivo de música — ambos ficam de fora.

Com Termux já instalado, reserve aproximadamente **120–220 MB adicionais** para Python, Git e bibliotecas. É uma estimativa, não uma medição no aparelho; varia por arquitetura e pacotes que já existem. Não são baixados pesos de IA: o modelo roda online na API, então o tráfego varia conforme o uso.

## Recursos desta base

- HUD web local em `http://127.0.0.1:8000/`.
- Chat de texto com `gemini-3.8-flash` pelo Vertex AI Express Mode.
- Atalho `jarvis` no Termux.
- Comandos básicos Android `/status`, `/hora`, `/bateria` (requer Termux:API) e `/abrir URL`.

Não é a conversão completa do J.A.R.V.I.S desktop. O runtime não carrega PyQt, Torch, automações Windows nem todas as 132+ ações do PC.

## Chave AQ.

A chave colada na conversa deve ser **revogada e substituída** antes de usar. O ZIP não contém chaves. Na primeira execução, `jarvis` solicita uma chave nova com entrada oculta e grava o segredo em `config/api_keys.json`, com permissão local `0600`. Não faça commit desse arquivo.

A credencial AQ. permite chat de texto em Express Mode; ela não autentica Gemini Live. Voz ao vivo exige uma credencial Live separada, compatível com esse serviço.

## Instalação

Extraia o pacote e execute `INSTALL_TERMUX.sh`. O bootstrap instala apenas Python, Git e Termux Tools e faz sparse checkout dos arquivos do HUD/runtime. Depois, execute `jarvis`.

Para bateria, instale o app Termux:API e rode `pkg install termux-api`. Isso é opcional.
