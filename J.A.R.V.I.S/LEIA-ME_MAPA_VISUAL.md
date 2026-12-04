# J.A.R.V.I.S. — atualização do mapa visual 3D

## O que muda

- Móveis e objetos deixam de ser desenhados como cubos/modelos geométricos genéricos: passam a ser imagens 2D em placas/billboards dentro da cena 3D.
- Upload de fotos JPG, PNG e WebP continua protegido pela autenticação já existente e pelo limite de 8 MB.
- Se o usuário não enviar foto, o mapa cria uma placa visual com o nome do objeto; assim não volta a desenhar móveis como cubos.
- Cômodos passam a aceitar contornos poligonais livres, incluindo formatos em L e recortes, com paredes em cada segmento do contorno.
- Cômodos antigos sem `polygon` continuam sendo interpretados como retângulos, sem apagar os dados existentes.
- A API valida vértices e impede que móveis sejam salvos fora do contorno do cômodo.

## Instalação

1. Extraia o ZIP em uma pasta temporária (não extraia por cima de `C:\Jarvis`).
2. Abra o PowerShell.
3. Execute:

```powershell
Set-Location C:\caminho\onde\extraiu\o\patch
Set-ExecutionPolicy -Scope Process Bypass
.\instalar_mapa_visual.ps1
```

O instalador copia somente `dashboard\virtual_home_routes.py` e `dashboard\static\virtual_home_3d.html` para `C:\Jarvis`, criando backups com extensão `.pre_mapa_visual_DATA_HORA.bak`. Não altera `dashboard\server.py`, tokens, autenticação, dados do mapa ou imagens já armazenadas.

Depois, reinicie a instância existente do J.A.R.V.I.S. Não inicie uma segunda instância na porta 8000.

## Criar cômodos com mais partes

No painel direito, em **Contorno do cômodo**, informe os vértices no sentido horário ou anti-horário, separados por `;`. Cada vértice usa `X,Z` em metros, medidos a partir do canto superior/esquerdo do cômodo. O campo usa as dimensões máximas informadas ao criar o cômodo.

Exemplo de contorno em L para um cômodo de 4 m × 5 m:

```text
0,0; 4,0; 4,3; 2,3; 2,5; 0,5
```

- Use pelo menos 3 e no máximo 64 vértices.
- Todos os vértices precisam ficar dentro das dimensões máximas do cômodo.
- O botão **Salvar formato e posição** aplica o contorno e redesenha o piso e as paredes.
- Para voltar ao retângulo, apague o campo e salve.

## Imagens dos objetos

Ao adicionar um objeto, envie uma foto JPG, PNG ou WebP. O tamanho informado controla a área de seleção/ocupação e o tamanho visual da placa. A imagem é plana e acompanha a câmera; não é um modelo 3D volumétrico. Para móveis tridimensionais reais, seria necessário importar modelos GLB/GLTF.

## Observações e limitações

- A autenticação permanece exigida nas rotas de mapa e imagens. O patch não move tokens para `localStorage` nem enfraquece `_auth`.
- Abra o mapa pela mesma origem e na mesma aba em que fez login para que `sessionStorage` mantenha o token.
- O marcador continua sendo uma posição virtual/manual, não rastreamento físico dentro da casa.
- O teste de compilação Python verifica a sintaxe das rotas; o teste final de renderização precisa ser feito no navegador com WebGL habilitado.
