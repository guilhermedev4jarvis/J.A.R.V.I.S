# Patch J.A.R.V.I.S. — verificador muscular + mapa 3D

Este patch adiciona os dois verificadores musculares e o editor 3D. Ele não substitui `actions/pushup_counter.py`, `core/workout_counters.py`, `core/workout_stats.py` nem o restante da interface.

## Instalação recomendada (corrige o problema de caminho)

1. Extraia **todo o conteúdo do ZIP** diretamente em `C:\Jarvis`.
2. Abra o PowerShell e execute:

```powershell
cd C:\Jarvis
Set-ExecutionPolicy -Scope Process Bypass
.\instalar_mapa_3d.ps1
```

O instalador procura a pasta real que contém `actions\pushup_counter.py` e `core\workout_counters.py`. Assim ele funciona tanto quando a raiz do código está em `C:\Jarvis` quanto quando está em `C:\Jarvis\Jarvis Clean Slate Protocol`. Ele copia os módulos para os diretórios certos, cria backup de arquivos que já existirem, adiciona uma integração pequena ao `dashboard/server.py` e executa `compileall`.

Se preferir copiar manualmente, use os caminhos dentro de `Jarvis Clean Slate Protocol\` e coloque-os na raiz que já contém as pastas `actions`, `core` e `dashboard`.

## Abrir o mapa 3D

1. Inicie o J.A.R.V.I.S. como de costume e entre no dashboard com sua autenticação normal.
2. No mesmo navegador e na mesma sessão, abra:

`http://127.0.0.1:8000/virtual-home-3d`

A página usa a sessão autenticada já criada pelo dashboard. Não compartilhe o endereço com pessoas fora da sua rede nem remova a autenticação.

### Recursos da tela 3D

- Cena 3D com câmera orbital: girar, aproximar, afastar e vista superior.
- Cadastro de cômodos com dimensões em metros.
- Posicionamento dos cômodos no mapa por coordenadas X/Z.
- Modelos 3D básicos para sofá, cama, mesa, cadeira, armário, TV, planta, obstáculos e objetos genéricos.
- Upload de fotos JPG, PNG ou WebP para cada objeto; as fotos aparecem na inspeção lateral e como marcador visual sobre o modelo.
- Marcador virtual J.A.R.V.I.S. com passos de 25 cm e bloqueio de objetos marcados como obstáculos.
- Dados persistidos em `memory\virtual_home_map.json`; fotos em `memory\virtual_home_assets\`.

Para melhor resultado, cadastre cômodos com medidas aproximadas e coloque os móveis nas coordenadas medidas a partir do canto inferior esquerdo de cada cômodo.

## Limitações reais

O mapa registra posições virtuais e comandos de movimentação. Ele não sabe onde uma pessoa ou robô está fisicamente. Para localização real em ambientes internos, será necessário acrescentar sensores e calibração (por exemplo UWB/BLE com pontos fixos ou um dispositivo que envie coordenadas). As fotos dos objetos são referências visuais; não são reconstrução 3D automática de móveis.

A página 3D carrega Three.js 0.187.0 e OrbitControls pelo CDN oficial jsDelivr; é necessária conexão à internet para baixar a biblioteca quando abrir a página pela primeira vez. A documentação do Three.js recomenda módulos ES e importar os addons da mesma versão/CDN. Referências: https://threejs.org/manual/pages/installation.html e https://www.npmjs.com/package/three.

## Verificador muscular

A ação `muscle_verifier` usa a webcam e MediaPipe para registrar movimento/repetições dos seguintes exercícios: elevação de panturrilhas, ponte de glúteos, remada, desenvolvimento de ombros, encolhimento de ombros, rosca de bíceps, extensão de tríceps e pressão de peito. Modo manual é mais confiável; o modo automático apenas sugere uma categoria pela postura.

A câmera avalia pontos visíveis, movimento e amplitude aproximada; ela não mede ativação muscular, peso de halteres ou força aplicada. Use movimentos controlados e amplitude confortável. Pare se houver dor ou desconforto.

O histórico novo fica separado em `memory\muscle_workouts.json`; o histórico atual do contador antigo permanece preservado.

## Teste de compilação manual

Depois da instalação, o terminal estará na raiz efetiva do projeto. Execute:

```powershell
py -m compileall actions\muscle_verifier.py core\muscle_verifier.py actions\virtual_home_map.py core\virtual_home_map.py dashboard\virtual_home_routes.py
```

`compileall` verificar apenas sintaxe Python; não testa a webcam, autenticação, CDN ou renderização WebGL. Teste o mapa primeiro e depois teste o verificador com a webcam.
