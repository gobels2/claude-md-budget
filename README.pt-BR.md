# claude-md-budget

Uma checagem para quem usa o Claude Code todo dia: ela falha quando o `CLAUDE.md` passa do seu limite, ou quando um arquivo de regra para de carregar com os arquivos de que ele trata.

English: [README.md](README.md)

![Dois resultados, um acima do outro: um CLAUDE.md longo falha na checagem, e um CLAUDE.md curto com arquivos de regra passa](assets/cover.png)

Aponte para um projeto e ela vai:

1. **Contar.** Ela soma os caracteres que carregam em toda sessão: o `CLAUDE.md`, os imports `@path` dele e cada regra sem `paths`.
2. **Testar as regras.** Ela lê o `paths` de cada arquivo em `.claude/rules/` e compara cada padrão com os arquivos do projeto.
3. **Falhar com um motivo.** Ela mostra o arquivo, o número e o limite, e sai com o código 1.

Um arquivo Python. Nenhum pacote para instalar. Sem rede. Sem modelo, então rodar não tem custo.

## Por que isso existe

O Claude Code [lê o `CLAUDE.md` no começo de toda sessão](https://code.claude.com/docs/en/memory#claude-md-files), então cada linha nova usa contexto em todo o seu trabalho. O padrão que eu uso tem duas partes: um `CLAUDE.md` pequeno para o que vale sempre, e um arquivo de regra em `.claude/rules/` para cada parte do código.

Sem um teste, o padrão se perde. O arquivo raiz cresce de novo. Uma regra perde o frontmatter e carrega em toda sessão. Uma pasta muda de nome, e o padrão de uma regra não encontra mais nada. Nada disso aparece como erro no seu código. Eu fiz isso para o commit falhar quando uma dessas coisas acontece.

### Isso é o `/doctor prompt-audit`?

Não. O [`/doctor prompt-audit`](https://code.claude.com/docs/en/memory#audit-your-instruction-files) é um comando dentro de uma sessão do Claude Code. O Claude lê seus arquivos de instrução, procura conteúdo antigo ou em conflito e propõe mudanças. Use para melhorar o texto.

Esta ferramenta é uma checagem fixa para o CI e para um hook de pre-commit. Ela não tem modelo, dá a mesma resposta toda vez e não julga o que as suas regras dizem. As duas funcionam bem juntas.

## O que o Claude Code carrega, e quando

Li estes fatos na documentação oficial em 2026-12-21. Vários dependem da versão, então siga os links (as páginas estão em inglês).

| Fato | Fonte |
|---|---|
| O `CLAUDE.md` da pasta de trabalho e das pastas acima dela carrega no começo. O de uma subpasta carrega quando o Claude trabalha com um arquivo de lá. | [How CLAUDE.md files load](https://code.claude.com/docs/en/memory#how-claude-md-files-load) |
| O arquivo do projeto pode ser `CLAUDE.md` ou `.claude/CLAUDE.md`. O `CLAUDE.local.md` guarda as suas notas pessoais do projeto e também carrega no começo. | [Choose where to put CLAUDE.md files](https://code.claude.com/docs/en/memory#choose-where-to-put-claude-md-files) |
| Um arquivo importado com `@path` carrega junto com o arquivo que o importa. Ele organiza o texto e não economiza contexto. | [Write effective instructions](https://code.claude.com/docs/en/memory#write-effective-instructions) |
| Os imports vão até quatro saltos. Um import dentro de código (entre crases ou em bloco) é ignorado. No Windows, um import com barra invertida entre as pastas não carrega. | [Import additional files](https://code.claude.com/docs/en/memory#import-additional-files) |
| Um arquivo de regra sem `paths` carrega no começo. | [Set up rules](https://code.claude.com/docs/en/memory#set-up-rules) |
| Uma regra com `paths` carrega quando o Claude usa a ferramenta Read, Write ou Edit em um arquivo que combina, ou quando ele vê o arquivo com um comando Bash como `cat`. Uma mudança feita com um comando como `sed -i` não carrega a regra. | [Path-specific rules](https://code.claude.com/docs/en/memory#path-specific-rules) |
| Se o YAML de uma regra tem erro de leitura, a regra carrega como se não tivesse `paths`. | [Rule frontmatter reference](https://code.claude.com/docs/en/memory#rule-frontmatter-reference) |
| A meta é menos de 200 linhas em cada `CLAUDE.md`. | [Write effective instructions](https://code.claude.com/docs/en/memory#write-effective-instructions) |
| Com uma janela de contexto de 200K, o `/status` mostra um aviso a partir de 40.000 caracteres em um arquivo. Um segundo aviso trata da soma dos arquivos, e a página não dá um número para ele. | [My CLAUDE.md is too large](https://code.claude.com/docs/en/memory#my-claude-md-is-too-large) |
| Com a mesma janela, 40.000 caracteres também é o limite de um arquivo de regra que carrega sob demanda. O Claude recebe só o começo de um arquivo maior. Com uma janela de 1M, esse limite é de 200.000 caracteres no Claude Opus 4.6 e no Claude Sonnet 4.6, e de 150.000 nos modelos mais novos. | [Claude ignores the end of my subdirectory CLAUDE.md](https://code.claude.com/docs/en/memory#claude-ignores-the-end-of-my-subdirectory-claude-md) |
| Depois do `/compact`, o `CLAUDE.md` da raiz do projeto é lido de novo do disco. Uma regra com `paths` só volta sob demanda. | [What survives compaction](https://code.claude.com/docs/en/context-window#what-survives-compaction) |

A última linha é a razão do `must_stay_in_root`. Uma regra que precisa valer a qualquer momento ("nunca cobre um cartão") fica no arquivo raiz, e não em um arquivo que pode não estar carregado.

O `CLAUDE.md` é [contexto, e não uma configuração imposta](https://code.claude.com/docs/en/memory#write-effective-instructions). Esta checagem mantém o texto no lugar. Ela não faz o Claude obedecer.

## O padrão, antes e depois

A pasta [example](example) tem um pet shop inventado, com os textos em inglês. Os arquivos de código dele são só esboços curtos.

**Antes.** Um só [CLAUDE.md](example/before/CLAUDE.md) guarda as regras do checkout, do estoque e dos e-mails. Tudo carrega, mesmo quando você só corrige uma letra em um e-mail. O arquivo é curto para você conseguir ler aqui, e o exemplo usa um limite de 4000 caracteres para combinar.

```
python check_claude_md.py --root example/before --config example/after/claude-md-budget.toml
```

```
Loads in every session
    5220 chars   112 lines  CLAUDE.md
    5220 chars total, budget 4000

FAIL  TOTAL_OVER_BUDGET    5220 characters load in every session, the budget is 4000

9 checks passed, 1 failed, 0 off, 0 warnings
```

**Depois.** As mesmas regras, em quatro arquivos. O [arquivo raiz](example/after/CLAUDE.md) fica com os comandos, as pastas, o estilo e a lista "Never" (nunca). Cada outra parte é uma regra com o próprio `paths`:

```markdown
---
paths:
  - "src/checkout/**/*.py"
  - "tests/test_cart.py"
---

# Checkout
```

```
python check_claude_md.py --root example/after
```

```
Loads in every session
    1316 chars    34 lines  CLAUDE.md
    1316 chars total, budget 4000

Loads with a matching file
    1717 chars    37 lines  .claude/rules/checkout.md
    1161 chars    27 lines  .claude/rules/emails.md
    1354 chars    32 lines  .claude/rules/stock.md

10 checks passed, 0 failed, 0 off, 0 warnings
```

![As duas execuções em um terminal: a primeira termina com 1 failed, a segunda com 0 failed](assets/before-after.png)

## O que você precisa

- [Python 3.11](https://www.python.org/downloads/) ou mais novo
- [Git](https://git-scm.com/downloads), para a instalação abaixo
- Um projeto com um `CLAUDE.md`

## Instalação

```
git clone https://github.com/gobels2/claude-md-budget
cd claude-md-budget
python check_claude_md.py --root example/after
```

A última linha termina com `10 checks passed, 0 failed, 0 off, 0 warnings`.

Para usar em um projeto, copie o `check_claude_md.py` para dentro dele. É um arquivo só, sem dependência.

### Nunca usou um terminal?

**Windows**

1. Aperte a tecla Windows, digite `powershell` e aperte Enter.
2. Copie o bloco acima, clique com o botão direito na janela para colar e aperte Enter.
3. Espere aparecer uma nova linha vazia. Compare o texto com a frase acima.

**macOS**

1. Aperte Command e Espaço, digite `terminal` e aperte Enter.
2. Copie o bloco acima, aperte Command e V para colar e aperte Enter.
3. Espere aparecer uma nova linha vazia. Compare o texto com a frase acima. Se o `python` não for encontrado, escreva `python3`.

## Como usar

```
python check_claude_md.py [--root PASTA] [--config ARQUIVO] [--json]
```

Ela não pergunta nada e não muda nenhum arquivo. O resultado sai no terminal, em inglês. `--json` mostra o mesmo resultado para outro programa ler.

| Código de saída | Significado |
|---|---|
| 0 | Todas as checagens passaram. Um aviso não muda isso. |
| 1 | Uma checagem falhou. |
| 2 | A configuração tem erro, ou não existe nem `CLAUDE.md` nem `.claude/CLAUDE.md`. |

### No CI

Um passo para o GitHub Actions, depois do checkout e da instalação do Python:

```yaml
- run: python check_claude_md.py
```

### Antes de cada commit

Salve isto como `.git/hooks/pre-commit`. No macOS e no Linux, rode também `chmod +x .git/hooks/pre-commit`.

```sh
#!/bin/sh
python check_claude_md.py
```

### A configuração

Copie o [claude-md-budget.example.toml](claude-md-budget.example.toml) para a raiz do seu projeto com o nome `claude-md-budget.toml`. Cada chave é opcional.

| Chave | Padrão | O que faz |
|---|---|---|
| `max_file_chars` | `40000` | O limite de cada `CLAUDE.md`, import e arquivo de regra. Se o seu time só trabalha com a janela de 1M, coloque aqui o limite do seu modelo. |
| `max_total_chars` | `0` (desligado) | O limite de todo o texto que carrega em toda sessão. Comece com o seu número de hoje. |
| `warn_lines` | `200` | Acima deste número de linhas, um `CLAUDE.md` recebe um aviso. |
| `always_loaded` | `["CLAUDE.md"]` | Os arquivos de partida. O primeiro é o arquivo raiz. O `.claude/CLAUDE.md` entra quando existe. |
| `rules_dir` | `".claude/rules"` | A pasta dos arquivos de regra. Uma pasta escrita aqui precisa existir, ou o código de saída é 2. |
| `require_paths` | `true` | Uma regra sem `paths` falha. |
| `always_on_rules` | `[]` | Regras que carregam em toda sessão de propósito. Elas contam no total. |
| `must_stay_in_root` | `[]` | Títulos ou frases que o arquivo raiz precisa manter. |

### As checagens

| Id | Falha quando |
|---|---|
| `FILE_OVER_LIMIT` | Um arquivo tem mais caracteres que `max_file_chars`. |
| `TOTAL_OVER_BUDGET` | Os arquivos que carregam em toda sessão têm mais caracteres que `max_total_chars`. |
| `RULE_NO_PATHS` | Uma regra não tem `paths` e não está em `always_on_rules`. |
| `FRONTMATTER_INVALID` | O YAML de uma regra tem erro de leitura, ou esta ferramenta não consegue ler. Uma causa é `- **/*.py` sem aspas. |
| `DEAD_PATTERN` | Um padrão não encontra nenhum arquivo do projeto. |
| `ROOT_ANCHOR_MISSING` | Um título ou frase de `must_stay_in_root` saiu do arquivo raiz. |
| `IMPORT_NOT_FOUND` | Um import `@path` aponta para um arquivo que não existe, ou as maiúsculas estão erradas. |
| `IMPORT_BACKSLASH` | Um import tem barra invertida entre as pastas. |
| `IMPORT_TOO_DEEP` | Um import está a mais de quatro saltos. |
| `NOT_UTF8` | Um arquivo não é texto UTF-8. Ele não é contado nem checado. |

Mais três linhas são avisos:

- `FILE_LONG`: um arquivo tem mais linhas que `warn_lines`.
- `IMPORT_OUTSIDE`: um import sai do projeto ou tem um caminho completo, como `@~/.claude/mine.md`. A ferramenta não lê esse arquivo e não conta os caracteres dele.
- `LOCAL_NOT_COUNTED`: existe um `CLAUDE.local.md`, e ele não está em `always_loaded`.

Escreva o nome de um pacote, como `@types/node`, entre crases. Sem as crases ele tem a forma de um import, porque [a leitura de imports pula o que está em código](https://code.claude.com/docs/en/memory#import-additional-files), e a checagem falha com `IMPORT_NOT_FOUND`.

## O que ela não faz

- Ela conta caracteres, e não tokens.
- Ela vê um projeto. Ela não vê os seus arquivos de usuário em `~/.claude`, um arquivo de política da empresa ou um `CLAUDE.md` em uma pasta acima.
- Ela não conta o `CLAUDE.local.md`, porque o CI não tem esse arquivo pessoal. Ela mostra um aviso. Para contar no seu computador, coloque o arquivo em `always_loaded`. Onde o arquivo não existe, essa configuração dá o código de saída 2.
- Ela não procura um `CLAUDE.md` ou um `.claude/rules/` em subpastas. Para esses, rode de novo com outro `--root`.
- Ela não segue imports dentro de uma regra que tem `paths`.
- Ela não segue uma pasta em `.claude/rules/` que é um link simbólico.
- Ela não lê o YAML inteiro. Ela lê mapas, listas, texto entre aspas e texto em bloco. Em outra forma, ela falha com "this tool cannot read" (esta ferramenta não consegue ler), mesmo quando o YAML é válido. Exemplos:
  - Uma âncora, uma tag, a chave de junção `<<`, uma chave complexa (`? chave`), ou uma chave repetida.
  - Um item de lista na linha depois do `-`, um texto entre aspas em mais de uma linha, ou um escape entre aspas duplas, como `\n` ou `\x41`.
  - Texto sem aspas em mais de uma linha com uma linha em branco no meio, um tab dentro de um texto em bloco ou de um comentário, ou um cabeçalho de bloco com número, como `|2`.
  - Dentro de `[ ]` ou `{ }`: um comentário, um valor em mais de uma linha, um `chave: valor` em uma lista, um valor que começa com `-` sem aspas, uma entrada de mapa sem valor (`{a, b}`), um mapa sem espaço depois dos dois-pontos (`{"a":1}`), ou uma linha que não tem mais recuo que o nome do campo. O `]` ou `}` que fecha pode ter o mesmo recuo do campo.
- Ela não sabe se o Claude carregou uma regra. O [hook `InstructionsLoaded`](https://code.claude.com/docs/en/hooks#instructionsloaded) registra isso.
- Alguns detalhes não estão documentados. A ferramenta escolhe uma leitura, e o Claude Code pode ser diferente:
  - Um padrão que só diz o nome de uma pasta, como `src/api`, não encontra nenhum arquivo. Escreva `src/api/**/*`.
  - Um padrão com `./` no começo não encontra nenhum arquivo. Escreva `src/**/*.ts`, e não `./src/**/*.ts`.
  - Maiúsculas e minúsculas precisam ser iguais, nos padrões, nos imports e no nome `CLAUDE.md`. Windows e Linux dão a mesma resposta.
  - Um import só conta no começo de uma linha ou depois de um espaço. Um ponto ou vírgula no fim dele é ignorado.
  - Um import dentro de um comentário HTML é seguido. O arquivo dele entra na conta, e um arquivo que não existe faz a checagem falhar.

## Como funciona

A conta é de caracteres decodificados, sem o BOM e com cada CRLF contado como LF, então Windows e Linux dão o mesmo número. O frontmatter e os comentários HTML entram na conta. O Claude Code [remove os comentários HTML em bloco](https://code.claude.com/docs/en/memory#how-claude-md-files-load) do `CLAUDE.md`, e o [frontmatter de uma regra](https://code.claude.com/docs/en/memory#rule-frontmatter-reference), antes de o Claude ver o texto. Então o total pode ser maior do que o que o Claude recebe.

Os arquivos do projeto vêm do `git ls-files`, então um arquivo que o git não conhece não mantém um padrão vivo. Um arquivo que o git conhece e que saiu do disco também não conta. Sem git, a ferramenta percorre a pasta e pula `.git` e `node_modules`.

Um padrão começa na pasta que contém o `.claude`. Um padrão sem barra, como `*.md`, vale em qualquer nível, como na [documentação](https://code.claude.com/docs/en/memory#path-specific-rules).

Os testes estão em [tests](tests). Rode com `python -m unittest discover tests`. Um deles compara as duas saídas deste README com uma execução real.

## Créditos e licença

MIT. Veja [LICENSE](LICENSE).

- [Documentação do Claude Code](https://code.claude.com/docs/en/memory): a fonte de cada fato sobre o carregamento. Este projeto é independente e não é feito pela Anthropic.

O nome Ohna, a marca e a arte da capa não fazem parte da licença MIT.

Feito por [Leo Göbel](https://github.com/gobels2) com Claude Code · [ohna.net](https://ohna.net)
