# Base local de conhecimento

## Inteligência artificial

Inteligência artificial é a área da computação que desenvolve sistemas capazes de executar tarefas associadas a percepção, linguagem, previsão, planejamento e decisão. Um sistema de IA não precisa ter consciência: ele transforma entradas em resultados usando regras, modelos estatísticos ou uma combinação dos dois.

Aprendizado de máquina é uma parte da inteligência artificial em que um modelo ajusta seus parâmetros a partir de exemplos. No aprendizado supervisionado, cada exemplo inclui a resposta esperada; no não supervisionado, o algoritmo procura estruturas sem rótulos; no aprendizado por reforço, um agente melhora uma política por meio de recompensas e penalidades.

Redes neurais são modelos compostos por camadas de operações matemáticas. Durante o treinamento, a retropropagação calcula como cada parâmetro contribuiu para o erro e um otimizador atualiza os pesos. Uma rede pode generalizar padrões, mas também pode memorizar os exemplos; dados de validação ajudam a detectar sobreajuste.

Modelos de linguagem estimam sequências de tokens a partir de padrões aprendidos. Eles podem produzir texto plausível sem garantir que cada afirmação seja verdadeira. Respostas importantes devem ser confrontadas com fontes verificáveis, e um sistema local pode reduzir exposição de dados sem eliminar erros de inferência.

## Recuperação de informação e busca

Uma base de conhecimento armazena documentos em unidades recuperáveis, como parágrafos ou trechos. Recuperação aumentada por geração, conhecida como RAG, primeiro busca trechos relacionados à pergunta e depois os usa como evidência para compor uma resposta. A qualidade depende da cobertura, da segmentação e da relevância dos trechos recuperados.

BM25 é uma função de ranqueamento lexical. Ela aumenta a relevância quando termos da consulta aparecem em um documento, dá peso maior a termos raros e normaliza a contagem pela extensão do documento. BM25 é útil para nomes e conceitos exatos, mas não entende sinônimos por si só.

Similaridade de cosseno compara a direção de dois vetores e não sua magnitude. Em vetores de texto, valores maiores indicam padrões mais parecidos. Vetores de palavras ou n-gramas podem aproximar variações de escrita, mas uma representação compacta por hashing pode colidir e não equivale à compreensão humana.

TF-IDF pondera termos pela frequência no documento e pela raridade no conjunto de documentos. Termos comuns recebem menos peso; termos específicos recebem mais. Normalizar o vetor evita que documentos longos vençam apenas por conterem mais palavras.

## Programação Python

Python é uma linguagem de alto nível com tipagem dinâmica e uma biblioteca padrão ampla. Uma função é declarada com `def`, módulos podem ser importados, e exceções permitem sinalizar falhas tratáveis. Anotações de tipo documentam contratos e podem ser verificadas por ferramentas estáticas, embora não alterem a execução por padrão.

Exceções devem ser capturadas no limite em que o programa consegue se recuperar ou acrescentar contexto útil. Capturar todas as exceções e ignorá-las pode transformar uma falha em sucesso aparente. Recursos como arquivos e conexões devem ser gerenciados com `with` para garantir fechamento mesmo quando ocorre um erro.

Ambientes virtuais isolam dependências de um projeto. Um arquivo de dependências registra versões ou limites de versão e permite reproduzir a instalação. Dependências opcionais devem ser importadas somente no caminho que as utiliza, para que recursos não essenciais não impeçam a inicialização.

## Programação C++17

C++17 é um padrão da linguagem C++ que inclui recursos como `std::optional`, `std::variant`, structured bindings e `if constexpr`. A biblioteca padrão fornece contêineres, algoritmos, strings e utilitários de concorrência sem exigir uma biblioteca externa para tarefas comuns.

RAII associa a vida de um recurso à vida de um objeto. Construtores adquirem recursos e destruidores os liberam, reduzindo vazamentos em caminhos de exceção. `std::vector` e `std::string` gerenciam memória automaticamente; ponteiros brutos devem ser usados apenas quando a propriedade e o tempo de vida são claros.

Uma biblioteca compartilhada expõe uma interface binária para outros programas. Em uma fronteira C e Python via ctypes, funções exportadas devem usar tipos simples e contratos explícitos de tamanho e retorno. Buffers recebidos devem ser validados, e strings C precisam terminar em NUL.

## Estatística e método científico

Média, mediana e quantis resumem distribuições de maneiras diferentes. A média é sensível a valores extremos; a mediana representa o ponto central robusto; o percentil 98 é um limiar abaixo do qual estão aproximadamente 98 por cento das observações de uma amostra ordenada.

Correlação mede associação, não demonstra causalidade. Uma variável de confusão pode afetar as duas variáveis observadas. Experimentos controlados, hipóteses explícitas e repetição ajudam a distinguir uma relação causal de uma coincidência.

Um detector de anomalias aprende ou estima o comportamento esperado e calcula o quanto uma observação se afasta dele. Um limiar deve ser calibrado com dados representativos e sua taxa de falsos positivos deve ser monitorada. Mudanças no ambiente podem exigir nova calibração.

## Sistemas, segurança e privacidade

Um sistema operacional gerencia processos, memória, arquivos e dispositivos. Interfaces nativas variam entre Windows, macOS e Linux; aplicações portáveis devem selecionar implementações por plataforma e evitar pressupor caminhos ou comandos exclusivos de um sistema.

O princípio do menor privilégio concede a cada componente apenas as permissões necessárias. Dados sensíveis devem ser minimizados, protegidos em repouso e não registrados em logs sem necessidade. Segredos de API não devem ser incluídos no código-fonte nem em arquivos versionados.

Uma DLL do Windows é uma biblioteca compartilhada carregada em tempo de execução. Enquanto um processo mantém a DLL carregada, o arquivo pode ficar bloqueado para substituição. Atualizações seguras descarregam a biblioteca, gravam uma nova cópia temporária e fazem a troca de forma controlada.

TCP (Transmission Control Protocol) é um protocolo de transporte orientado a conexão que oferece entrega confiável e ordenada de bytes, com retransmissão de segmentos perdidos. É adequado quando a aplicação precisa confirmar que os dados chegaram na ordem esperada.

UDP (User Datagram Protocol) é um protocolo de transporte sem conexão que envia datagramas sem garantir entrega, retransmissão ou ordenação. Ele tem menos mecanismos de controle que TCP e pode ser útil quando a aplicação prefere baixa latência e trata perdas por conta própria.

Um buraco negro é uma região do espaço-tempo cuja gravidade é tão intensa que nada que atravesse o horizonte de eventos consegue escapar, nem mesmo a luz. Buracos negros podem se formar pelo colapso gravitacional de estrelas massivas; sua descrição física é associada à relatividade geral.

## Produtividade e aprendizagem

Uma tarefa grande fica mais previsível quando é dividida em etapas pequenas com um resultado verificável para cada etapa. Priorizar a próxima ação concreta reduz o custo de começar e facilita identificar bloqueios antes que se acumulem.

Prática de recuperação consiste em tentar lembrar uma ideia sem consultar a resposta e depois verificar o resultado. Revisões espaçadas distribuem essas tentativas ao longo do tempo, fortalecendo a retenção mais do que uma única sessão longa de releitura.

Um plano de estudos eficaz alterna fundamentos, exemplos guiados, prática independente e revisão. Cada módulo deve terminar com um exercício observável, como explicar um conceito, resolver um problema ou construir uma pequena aplicação.
