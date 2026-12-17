# Arquitetura cognitiva adaptativa da AlexIA

Especificação de referência aprovada conceitualmente em 17/12/2026.
Não confundir o desenho com funcionalidades já implementadas. Avaliações,
treinamento do Qwen e expansão de nichos estão fora desta etapa.

## Fluxo principal (alvo)

```mermaid
flowchart TD
    A["Pergunta"] --> B["Coordenador: intenção, atualidade e restrições"]
    B --> C{"Pesquisa explícita ou atualidade exige fonte nova?"}
    C -->|Sim| N
    C -->|Não| D{"Cache aplicável e válido?"}
    D -->|Resposta| E{"Validação rápida aprovada?"}
    E -->|Sim| Z
    E -->|Não| H
    D -->|Evidências completas| P
    D -->|Parcial ou ausente| H["Consulta seletiva: SINAPSE, memória, ferramentas"]
    H --> I{"Evidências suficientes e atuais?"}
    I -->|Sim| P
    I -->|Não| K{"Pesquisa necessária segundo intenção e evidências?"}
    K -->|Não| P
    K -->|Sim| N{"Rede permitida e disponível?"}
    N -->|Sim| O["Pesquisa online"]
    N -->|Não| W["Registrar limitações"]
    O --> P
    W --> P
    P["Contexto unificado: origem, relevância, tokens"] --> Q{"Resultado completo verificado?"}
    Q -->|Sim| V
    Q -->|Não| R["Qwen: conhecimento paramétrico, interpretação e raciocínio"]
    R --> V["Validação proporcional"]
    V --> X{"Aprovado?"}
    X -->|Sim| Z
    X -->|Não| Y{"Orçamento de correção disponível?"}
    Y -->|Sim| U["Classificar falha e revisar contexto ou obter evidência"]
    U --> P
    Y -->|Não| F["Fallback conservador"]
    F --> Z["Formatador unificado"]
    Z --> END["Resposta final"]
```

O caminho de pesquisa explícita não elimina a recuperação de memória relevante
ou evidências locais: o contexto final agrega ambas quando pertinentes.
Conhecimento paramétrico não é evidência independente; não realizar uma
inferência preliminar universal. Uma resposta candidata pode ser reaproveitada
se aprovada. Informação atual ou incerta pode exigir pesquisa complementar.
Sem rede, não inventar resultados ou referências. Respeitar modo Local,
proibição explícita, autorização e proteção de dados pessoais.

## Governança e memória (alvo)

```mermaid
flowchart TD
    A["Conhecimento candidato"] --> B["Verificar fontes, validade e procedência"]
    B --> C{"Aprovado?"}
    C -->|Não| D["Rejeitar ou manter em investigação"]
    C -->|Sim| E["Classificar nicho, comparar versões e conflitos"]
    E --> F{"Conflito resolvido?"}
    F -->|Não| D
    F -->|Sim| G["Transação: registro e versão"]
    G --> H["Invalidar cache dependente"]
    H --> I["Conhecimento disponível na SINAPSE"]
```

```mermaid
flowchart TD
    A["Interação"] --> B{"Memória relevante e permitida?"}
    B -->|Não| C["Não persistir candidato"]
    B -->|Sim| D["Classificar escopo e procedência"]
    D --> E{"Conflito?"}
    E -->|Não| F["Registrar ou consolidar"]
    E -->|Sim| G["Investigar contexto e atualidade"]
    G --> H{"Resolvido?"}
    H -->|Sim| F
    H -->|Não| I["Preservar divergência, não assumir verdade"]
    F --> J["Atualizar memória e versão de dependências"]
```

Validação obrigatória antes de incorporar conhecimento geral confiável.
Memória pessoal não é verdade universal. Cache de evidências e de respostas
deve respeitar escopo, versões, validade temporal, dependências e contexto.
Resposta pronta válida não exige nova inferência; resultados determinísticos
também podem dispensá-la após validação técnica. Formatação comum para todos.

## Limites e armazenamento (alvo)

- Uma geração inicial e até duas retentativas como orçamento inicial, incluindo
  chamadas preliminares; também limitar tempo, tokens, ferramentas e pesquisa.
  Classificar falhas antes de corrigir: formatação não exige regenerar; falta
  de evidência pede recuperação; erro factual exige revisão; esgotamento pede
  fallback. Validar a resposta corrigida antes da entrega.
- Gravações internas agrupadas e curtas, com operações pendentes recuperáveis.
  Não confundir com fila de geração. Não acumular tudo até o encerramento.
  Garantir visibilidade consistente de versões e invalidação de cache, e
  preservar histórico, privacidade, avaliações existentes e portabilidade.
- Comparar SQLite journal convencional e WAL em SSD/NVMe e mídia USB
  NTFS/exFAT/FAT32. Usar bancos descartáveis para interrupção, reconexão,
  recuperação, integrity_check e foreign_key_check. Medir latência p50/p95,
  volume escrito, bloqueios, RAM e integridade; não presumir que WAL é melhor.
- Medir ganho real de cache e consultas seletivas antes de ampliar a arquitetura.
  Preservar a reserva flexível de 20%, o orçamento de armazenamento de 40 GB,
  a margem de 18 GB e o Qwen3-8B instalado. Não criar outro modelo obrigatório.

## Entregas incrementais

1. Centralizar as decisões existentes do roteamento (pesquisa e consulta SINAPSE)
   em funções puras, testar equivalência e proibição explícita. **Nesta entrega.**
   O fluxo existente, incluindo exclusões atuais da SINAPSE, continua ativo;
   esta etapa não implementa a integração plena. Não alterar avaliações.
2. Medir a linha de base e comparar recuperação de evidências, memória e
   pesquisa com o Qwen real. Corrigir omissões com testes pareados.
3. Implementar contexto unificado e validação proporcional com orçamento global.
4. Avaliar cache e governança; implementar apenas benefícios demonstrados.
5. Comparar persistência, segurança e desempenho em armazenamento portátil.

Critérios de aceitação: zero regressões nas rotas aprovadas, nenhuma pesquisa
proibida, nenhuma promoção de dados sem validação, ausência de geração extra
desnecessária, ganhos mensurados e nenhuma alegação de qualidade do modelo
baseada somente em testes simulados.

## Entrega incremental: orçamento de geração

O orçamento de três tentativas reais de conclusão é compartilhado entre a
rota e o provedor local, incluindo recuperação de resposta vazia/truncada
e revisão estática de Python. Cada chamada HTTP de conclusão é debitada
antes do envio, inclusive quando falha. Uma nova solicitação recebe um
orçamento independente; chamadas diretas ao provedor também são limitadas.
A proteção não altera os tokens por geração nem reintroduz filas de geração.
Quando o orçamento se esgota, a recuperação não inicia nova inferência e
as salvaguardas de resposta incompleta/código inválido continuam ativas.
Testes unitários isolados cobrem escopo, falhas, concorrência e limite.
A validação integrada do HTTP e o limite de tempo global continuam pendentes.
