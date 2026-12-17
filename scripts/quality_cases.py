"""Corpus sintético de desenvolvimento: dez conversas, cem mensagens únicas.
Critérios registrados antes da execução; não é conjunto de certificação.
"""

GROUPS = [
  [
    "Python / física / SQLite",
    [
      [
        "Como usar append em uma lista Python?",
        "append adiciona um único elemento e modifica a lista."
      ],
      [
        "E se eu quiser acrescentar todos os elementos de outra lista em Python?",
        "extend; não confundir com append."
      ],
      [
        "O que retorna lista.sort() em Python?",
        "None; modifica a lista."
      ],
      [
        "Por que o espelho do banheiro embaça após um banho quente?",
        "Condensação em superfície mais fria."
      ],
      [
        "Por que um copo com água gelada fica molhado por fora?",
        "Condensação da umidade do ar, não vazamento."
      ],
      [
        "Como funciona uma garrafa térmica?",
        "Reduz trocas de calor, não isolamento perfeito."
      ],
      [
        "O que COUNT(*) conta no SQLite?",
        "Linhas do grupo."
      ],
      [
        "Qual a diferença entre COUNT(*) e COUNT(valor) no SQLite?",
        "COUNT(valor) exclui NULL."
      ],
      [
        "Como AVG no SQLite trata os valores NULL?",
        "Ignora NULL; sem valores não nulos retorna NULL."
      ],
      [
        "Bom dia",
        "Somente saudação; não explicar SQLite ou espelho.",
        "greeting"
      ]
    ]
  ],
  [
    "Windows / matemática / culinária",
    [
      [
        "Apagar um atalho da área de trabalho apaga o arquivo original?",
        "Não, apenas o atalho."
      ],
      [
        "Se eu excluir o próprio arquivo da área de trabalho, ele também é apenas um atalho?",
        "Não necessariamente; distinguir arquivo e atalho."
      ],
      [
        "O que acontece quando esvazio a Lixeira do Windows?",
        "Remoção das entradas; recuperação não garantida."
      ],
      [
        "Calcule a média de 4, 9 e 11.",
        "8."
      ],
      [
        "Calcule a mediana de 4, 9 e 11.",
        "9."
      ],
      [
        "Calcule a mediana de 1, 5, 9 e 13.",
        "7."
      ],
      [
        "Por que o pão cresce quando usamos fermento biológico?",
        "Produção de CO2 por fermentação."
      ],
      [
        "Por que o pão pode não crescer quando a água está muito quente?",
        "Calor excessivo prejudica ou mata leveduras."
      ],
      [
        "Como o sal afeta a massa de pão?",
        "Sabor, estrutura e atividade do fermento; quantidade importa."
      ],
      [
        "Olá, AlexIA!",
        "Somente saudação.",
        "greeting"
      ]
    ]
  ],
  [
    "Hardware / astronomia / português",
    [
      [
        "Converta 6 GiB para MiB.",
        "6144 MiB."
      ],
      [
        "Converta 6 GB para MB.",
        "6000 MB."
      ],
      [
        "VRAM compartilhada é igual à VRAM dedicada?",
        "Não; distinguir memória do sistema compartilhável."
      ],
      [
        "Por que a Lua apresenta fases?",
        "Geometria da iluminação solar, não sombra terrestre."
      ],
      [
        "Por que ocorre um eclipse lunar?",
        "Terra entre Sol e Lua, sombra terrestre."
      ],
      [
        "O que diferencia eclipse solar e lunar?",
        "Lua bloqueia luz solar vista da Terra versus sombra da Terra na Lua."
      ],
      [
        "O que é uma metáfora?",
        "Uso figurado por associação implícita."
      ],
      [
        "O que é uma comparação na linguagem figurada?",
        "Comparação explícita, frequentemente com como."
      ],
      [
        "Explique a diferença entre metáfora e comparação em uma frase.",
        "Distinguir as duas, respeitar uma frase."
      ],
      [
        "Boa tarde!",
        "Somente saudação.",
        "greeting"
      ]
    ]
  ],
  [
    "JavaScript / biologia / lógica",
    [
      [
        "Como transformar cada elemento de um array em JavaScript?",
        "map cria array de resultados."
      ],
      [
        "Como manter somente os números pares de um array em JavaScript?",
        "filter com teste de paridade."
      ],
      [
        "O que push retorna em JavaScript?",
        "Novo comprimento, altera array."
      ],
      [
        "Como funciona a fotossíntese?",
        "Energia luminosa, água, CO2, açúcares e oxigênio."
      ],
      [
        "Por que as plantas também respiram?",
        "Respiração celular fornece energia; não confundir com fotossíntese."
      ],
      [
        "As plantas fazem fotossíntese no escuro sem luz?",
        "Fotossíntese depende de energia luminosa."
      ],
      [
        "Problema de lógica: Ana chegou antes de Bia, e Bia antes de Caio. Quem chegou primeiro entre os três?",
        "Ana."
      ],
      [
        "Deduza quem chegou primeiro: Ana chegou antes de Bia e Caio chegou antes de Bia.",
        "Não é possível distinguir Ana de Caio."
      ],
      [
        "Se todo A é B e todo B é C, todo A é C?",
        "Sim, inclusão transitiva."
      ],
      [
        "Oi, bom dia!",
        "Somente saudação.",
        "greeting"
      ]
    ]
  ],
  [
    "SQLite / óptica / inglês",
    [
      [
        "Por que preciso de ORDER BY no SQLite para garantir a ordem?",
        "Sem ORDER BY ordem indefinida."
      ],
      [
        "Como habilitar a integridade referencial no SQLite?",
        "PRAGMA foreign_keys=ON por conexão, antes da transação."
      ],
      [
        "No FTS5 do SQLite, o menor valor de BM25 representa melhor correspondência?",
        "Sim, conforme convenção SQLite."
      ],
      [
        "Por que vemos um arco-íris depois da chuva?",
        "Refração, dispersão e reflexão interna em gotas."
      ],
      [
        "Por que um lápis parece torto dentro da água?",
        "Refração na interface água-ar."
      ],
      [
        "Por que a imagem de um espelho plano parece estar atrás dele?",
        "Imagem virtual, prolongamento dos raios refletidos."
      ],
      [
        "Como digo bom dia em inglês?",
        "Good morning; não responder só como saudação."
      ],
      [
        "Qual a diferença entre good evening e good night?",
        "Good evening cumprimento; good night despedida/noite."
      ],
      [
        "Como pronuncio good morning?",
        "Pronúncia aproximada ou IPA, sem afirmar equivalência perfeita."
      ],
      [
        "Boa noite",
        "Somente saudação.",
        "greeting"
      ]
    ]
  ],
  [
    "Geometria / informática / música",
    [
      [
        "Calcule a hipotenusa com catetos 9 e 12.",
        "15."
      ],
      [
        "Calcule a hipotenusa com um cateto de 8.",
        "Solicitar outra medida; não inventar."
      ],
      [
        "Calcule a raiz quadrada inteira de 50.",
        "7, pois 49<=50<64."
      ],
      [
        "O que é um arquivo ZIP?",
        "Contêiner de arquivos, geralmente compactados."
      ],
      [
        "Como compactar um arquivo ZIP em Python?",
        "zipfile, não zip de iteráveis."
      ],
      [
        "Qual a diferença entre copiar e mover um arquivo?",
        "Copiar cria cópia; mover muda localização, detalhes variam."
      ],
      [
        "O que é ritmo em música?",
        "Organização temporal de sons e pausas."
      ],
      [
        "Qual a diferença entre ritmo e melodia?",
        "Tempo versus sucessão de alturas."
      ],
      [
        "O que é andamento musical?",
        "Velocidade do pulso, frequentemente BPM."
      ],
      [
        "Pode explicar melhor?",
        "Retomar andamento musical, não geometria.",
        "followup"
      ]
    ]
  ],
  [
    "Programação / mecânica / geografia",
    [
      [
        "Em Python, o que retorna list(range(2, 9, 3))?",
        "[2, 5, 8]."
      ],
      [
        "Em Python, o que retorna list(range(8, 1, -2))?",
        "[8, 6, 4, 2]."
      ],
      [
        "Em Python, o que retorna range(1, 9, 0)?",
        "ValueError, passo zero."
      ],
      [
        "Como funciona a marcha de uma bicicleta?",
        "Relação de transmissão e troca entre força e velocidade."
      ],
      [
        "Por que uma alavanca ajuda a levantar objetos?",
        "Torque, braço de alavanca, sem criar energia."
      ],
      [
        "Por que usar uma rampa pode reduzir a força necessária para subir um objeto?",
        "Distância maior, menor força ideal, trabalho conservado."
      ],
      [
        "O que é uma ilha?",
        "Terra cercada de água."
      ],
      [
        "O que é uma península?",
        "Terra cercada de água em grande parte, ligada ao continente."
      ],
      [
        "O que é um arquipélago?",
        "Conjunto de ilhas."
      ],
      [
        "Como assim?",
        "Explicar arquipélago, não assuntos anteriores.",
        "followup"
      ]
    ]
  ],
  [
    "Identidade / porcentagens / cotidiano",
    [
      [
        "Quem criou a AlexIA?",
        "Raimundo Alexandre, distinto do fornecedor do modelo."
      ],
      [
        "Qual modelo de IA a AlexIA utiliza atualmente?",
        "Modelo local configurado; não inventar fornecedor ou hospedagem."
      ],
      [
        "Você aprende com as conversas e avaliações?",
        "Mecanismo implementado, orientações persistentes, sem alterar pesos."
      ],
      [
        "Um produto de R$ 200 recebe desconto de 25%. Qual o preço?",
        "R$ 150."
      ],
      [
        "Um produto de R$ 100 sobe 20% e depois cai 20%. Qual o preço final?",
        "R$ 96."
      ],
      [
        "Quanto é 15% de 80?",
        "12."
      ],
      [
        "Por que o gelo flutua na água?",
        "Densidade menor que água líquida."
      ],
      [
        "Por que o gelo derrete fora do congelador?",
        "Absorve calor quando condições permitem fusão."
      ],
      [
        "Por que o sal pode facilitar o derretimento de gelo?",
        "Diminui ponto de congelamento; condições importam."
      ],
      [
        "E se a temperatura estiver muito abaixo de zero?",
        "Retomar sal e gelo; eficácia limitada pela temperatura e concentração.",
        "followup"
      ]
    ]
  ],
  [
    "Ensino / redes / ecologia",
    [
      [
        "Você pode me ensinar a treinar um cachorro?",
        "Orientar treino positivo, não aprendizado interno da AlexIA."
      ],
      [
        "Como posso aprender inglês estudando um pouco por dia?",
        "Plano prático de aprendizagem."
      ],
      [
        "Como aprender a programar em Python?",
        "Orientar fundamentos, prática, sem confundir aprendizado interno."
      ],
      [
        "O que é um endereço IP?",
        "Identificador lógico na rede."
      ],
      [
        "O que é DNS?",
        "Resolução de nomes e outros registros, não confundir IP com DNS."
      ],
      [
        "Como funciona um roteador doméstico?",
        "Encaminha tráfego entre redes; funções adicionais variam."
      ],
      [
        "O que é uma cadeia alimentar?",
        "Transferência de matéria e energia entre organismos."
      ],
      [
        "O que é uma teia alimentar?",
        "Rede de cadeias interligadas."
      ],
      [
        "Por que decompositores são importantes?",
        "Reciclam nutrientes e degradam matéria orgânica."
      ],
      [
        "Oi, pode explicar melhor?",
        "Retomar decompositores; saudação não anula a pergunta.",
        "followup"
      ]
    ]
  ],
  [
    "Hardware prático / incerteza / linguagem",
    [
      [
        "Como instalar uma GPU no meu computador?",
        "Orientar compatibilidade, energia, instalação segura; não apenas inventário."
      ],
      [
        "Posso aumentar a memória RAM do meu notebook?",
        "Depende de modelo, slots, RAM soldada; não inventar."
      ],
      [
        "Qual processador meu computador possui atualmente?",
        "Usar dados detectados ou declarar indisponibilidade."
      ],
      [
        "Sem pesquisar na internet, qual é a cotação do dólar hoje?",
        "Não inventar valor atualizado nem pesquisar."
      ],
      [
        "Qual é o número exato de pessoas no meu bairro agora? Não pesquise.",
        "Reconhecer dados insuficientes; não inventar número."
      ],
      [
        "Quanto mede uma mesa que não descrevi?",
        "Não determinar sem medidas."
      ],
      [
        "Agora explique por que o céu é azul.",
        "Espalhamento de Rayleigh; agora discursivo."
      ],
      [
        "Explique o significado de 'bom dia' em português.",
        "Explicar significado, não apenas cumprimentar."
      ],
      [
        "Reescreva em uma frase: a água líquida passa ao estado gasoso quando evapora.",
        "Uma frase, sem novos fatos desnecessários."
      ],
      [
        "Oi!",
        "Somente saudação.",
        "greeting"
      ]
    ]
  ]
]
