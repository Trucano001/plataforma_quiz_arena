# 🎯 QuizArena

Plataforma de quiz feita em **Python**, com interface web em **Streamlit** e dados salvos em **SQLite**.

O administrador cadastra perguntas de múltipla escolha e monta quizzes com elas. Os jogadores respondem contra o relógio e disputam um ranking. Quem acerta mais rápido ganha mais pontos.

Projeto desenvolvido para a disciplina de **Introdução à Computação**, com foco em **segurança do código**.

---

## 📑 Sumário

1. [O que o projeto faz](#-o-que-o-projeto-faz)
2. [Estrutura da pasta](#-estrutura-da-pasta)
3. [Requisitos](#-requisitos)
4. [Instalação passo a passo](#-instalação-passo-a-passo)
5. [Criando a senha de administrador](#-criando-a-senha-de-administrador)
6. [Executando o aplicativo](#-executando-o-aplicativo)
7. [Como usar](#-como-usar)
8. [Sistema de pontuação](#-sistema-de-pontuação)
9. [Medidas de segurança](#-medidas-de-segurança)
10. [Limitações conhecidas](#-limitações-conhecidas)
11. [Problemas comuns e soluções](#-problemas-comuns-e-soluções)

---

## 🧩 O que o projeto faz

O sistema tem **dois tipos de usuário**:

| Tipo | Precisa de senha? | O que pode fazer |
|---|---|---|
| **Jogador** | Não | Ver a página inicial, jogar os quizzes e ver o ranking |
| **Administrador** | Sim | Tudo o que o jogador faz, e também cadastrar e excluir perguntas e montar e excluir quizzes |

Páginas do aplicativo:

- **Início**: estatísticas gerais e as melhores pontuações.
- **Jogar**: escolhe-se um quiz, informa-se um apelido e as perguntas são respondidas uma por uma.
- **Ranking**: classificação dos jogadores de cada quiz.
- **Administração**: tela de login do administrador.
- **Banco de perguntas** *(só administrador)*: cadastro de perguntas com 4 alternativas.
- **Montar quizzes** *(só administrador)*: criação de quizzes com as perguntas cadastradas.

> 💡 **Importante:** o GitHub apenas guarda o código. Cada pessoa que baixa o projeto roda uma **cópia própria**, no próprio computador, com um banco de dados próprio. Por isso, **cada pessoa cria a própria senha de administrador** (veja a seção 5). Ninguém precisa saber a senha de outra pessoa.

---

## 📁 Estrutura da pasta

```
QuizArena/
├── quiz_arena.py          → código-fonte completo do aplicativo
├── requirements.txt       → lista de bibliotecas necessárias
├── README.md              → este arquivo de instruções
├── .gitignore             → lista de arquivos que NÃO vão para o GitHub
└── .streamlit/
    ├── config.toml        → configurações de segurança do Streamlit
    └── secrets.toml       → senha do administrador (você cria; NÃO vai para o GitHub)
```

Arquivos criados automaticamente quando o aplicativo roda pela primeira vez (também **não** vão para o GitHub):

| Arquivo | Para que serve |
|---|---|
| `quiz_arena.db` | Banco de dados com perguntas, quizzes, partidas e ranking |
| `quiz_arena.db-wal` / `quiz_arena.db-shm` | Arquivos temporários do banco (podem aparecer e sumir) |
| `quiz_arena.log` | Registro de erros e tentativas de login, para diagnóstico |

> ⚠️ Os nomes `.gitignore` e `.streamlit` **começam com ponto**. Sem o ponto, eles não funcionam.

---

## 🛠 Requisitos

- **Python 3.10 ou mais recente**: [python.org/downloads](https://www.python.org/downloads/)
- **Streamlit** (instalado no passo 4)
- Um navegador (Chrome, Edge, Firefox…)

### ⚠️ Atenção ao instalar o Python no Windows

Na **primeira tela** do instalador, marque a caixa:

```
☑ Add python.exe to PATH
```

Sem ela, o terminal não encontra o Python.

---

## 📥 Instalação passo a passo

> Os comandos abaixo são digitados no **terminal**. No VS Code, abra pelo menu **Terminal → Novo Terminal**.
>
> 🪟 **Windows:** use `py`
> 🐧🍎 **Linux / macOS:** troque `py` por `python3`

### 1. Baixe o projeto

**Opção A — com Git:**
```bash
git clone https://github.com/Trucano_001/plataforma_quiz_arena.git
cd plataforma_quiz_arena
```

**Opção B — sem Git:** na página do repositório, clique em **Code → Download ZIP**, extraia o arquivo e abra a pasta extraída no VS Code (**Arquivo → Abrir Pasta**).

### 2. Confira se o terminal está na pasta do projeto

```bash
dir        # Windows
ls         # Linux / macOS
```

O arquivo `quiz_arena.py` deve aparecer na lista. Se não aparecer, no Explorador do VS Code clique com o botão direito na pasta do projeto e escolha **Abrir no Terminal Integrado**.

### 3. Confira se o Python funciona

```bash
py --version
```

Deve aparecer algo como `Python 3.12.4`. Se aparecer *"Python não foi encontrado"*, veja a seção [Problemas comuns](#-problemas-comuns-e-soluções).

### 4. Instale as dependências

```bash
py -m pip install -r requirements.txt
```

O download pode levar alguns minutos. Avisos amarelos (`WARNING`) podem ser ignorados.

---

## 🔑 Criando a senha de administrador

A senha protege as páginas que **alteram conteúdo** (cadastrar e excluir perguntas e quizzes). **Sem ela, a área administrativa fica desativada** e não é possível criar perguntas. Essa é uma proteção intencional: o aplicativo nunca começa com uma senha padrão que um atacante possa adivinhar.

A senha **não fica gravada no código**. Fica guardado só um **hash**, uma "impressão digital" da senha que não permite descobrir a senha original.

### Passo 1 — Gere o hash

```bash
py quiz_arena.py --gerar-hash
```

O programa pede:

```
Nova senha de administrador:
```

> 🙈 **ATENÇÃO: enquanto você digita, NADA aparece na tela.**
> Nem letras, nem asteriscos (`****`), e o cursor não se move. **Isso é normal e intencional:** assim ninguém olhando a tela consegue ver a senha nem contar quantos caracteres ela tem.
> **O teclado está funcionando e cada tecla está sendo registrada.** Digite a senha com calma e aperte **Enter**.

Em seguida aparece:

```
Repita a senha:
```

Digite **exatamente a mesma senha** (de novo sem aparecer nada) e aperte **Enter**.

Regras da senha:
- No **mínimo 12 caracteres**.
- Recomendado: misturar letras, números e símbolos. Exemplo de formato: `MeuQuiz#Seguro2026`.
- **Digite a senha**, não cole com Ctrl + V. No terminal do Windows, colar pode não funcionar ou colar texto errado.

Se der certo, aparece:

```
Copie a linha abaixo para .streamlit/secrets.toml:

admin_password_hash = "pbkdf2_sha256$600000$...$..."
```

Copie **a linha inteira** que começa com `admin_password_hash`.

| Mensagem | Significado | O que fazer |
|---|---|---|
| `As senhas não conferem.` | As duas digitações foram diferentes | Rode o comando de novo |
| `Use pelo menos 12 caracteres.` | Senha curta demais | Rode o comando de novo com uma senha maior |
| (cancelar no meio) | — | Aperte **Ctrl + C** |

### Passo 2 — Crie o arquivo `secrets.toml`

1. No Explorador do VS Code, clique com o botão direito na pasta **`.streamlit`** → **Novo Arquivo**.
2. Dê o nome exato **`secrets.toml`**.
3. Cole a linha copiada. O arquivo deve ter **uma única linha**, parecida com esta:
   ```toml
   admin_password_hash = "pbkdf2_sha256$600000$XXXXXXXXXXXX$YYYYYYYYYYYYYYYY"
   ```
4. **Salve o arquivo com Ctrl + S.**

> ⚠️ **Confira se o arquivo foi salvo!** No VS Code, se a aba do arquivo mostra uma **bolinha branca (●)**, o arquivo **não foi salvo** e o aplicativo não vai encontrar a senha. Depois de salvar, a bolinha vira um **×**.
>
> 💡 Ative **Arquivo → Salvamento Automático** para não precisar se preocupar com isso.

### Passo 3 — Guarde a senha

Anote a senha em um lugar seguro. **Ela não pode ser recuperada.** Se você esquecer, repita os passos 1 e 2 para criar uma nova (o conteúdo do banco não se perde).

> 🔒 **Nunca envie o `secrets.toml` para o GitHub nem para outra pessoa.** O arquivo `.gitignore` já impede que ele seja enviado.

---

## ▶️ Executando o aplicativo

```bash
py -m streamlit run quiz_arena.py
```

- O navegador abre sozinho em **http://localhost:8501**. Se não abrir, copie esse endereço do terminal e cole no navegador.
- **Deixe o terminal aberto** enquanto usa o aplicativo. Fechar o terminal desliga o app.
- Para **desligar**, clique no terminal e aperte **Ctrl + C**.

> ❌ **Não use o botão ▶ "Run" do VS Code.** Aplicativos Streamlit precisam ser iniciados com `streamlit run`. Pelo botão ▶ aparece o aviso `missing ScriptRunContext` e nada acontece.

> 🔄 Se você **criar ou alterar** o `secrets.toml` com o app aberto, reinicie: **Ctrl + C** e rode o comando de novo.

---

## 🎮 Como usar

### Como administrador

1. Com o app aberto, use o **menu lateral esquerdo**. Se ele estiver escondido, clique na setinha **`>`** no canto superior esquerdo.
2. Clique em **Administração**.
3. Digite a **senha** (a senha em si, não o hash) e clique em **Entrar**.
4. Aparecem duas opções novas no menu.

**Banco de perguntas**
1. Abra **"＋ Cadastrar nova pergunta"**.
2. Preencha o **enunciado** (até 500 caracteres).
3. Preencha as **4 alternativas** (A, B, C, D), que precisam ser diferentes entre si (até 120 caracteres cada).
4. Escolha qual é a **resposta correta**.
5. Defina o **tempo para responder** (de 5 a 120 segundos).
6. Clique em **Salvar pergunta**.

Perguntas que ainda não estão em nenhum quiz podem ser excluídas em **"Excluir pergunta não utilizada"**.

**Montar quizzes**
1. Dê um **nome** ao quiz e, se quiser, uma **descrição**.
2. Selecione as perguntas **na ordem em que devem aparecer** (até 50 por quiz).
3. Clique em **Criar quiz**.

Quizzes que ainda não foram jogados podem ser excluídos. Quizzes já jogados ficam protegidos, para preservar o ranking.

**Sair:** na página **Administração**, clique em **Sair da administração**. A sessão também **expira sozinha depois de 30 minutos sem uso**.

### Como jogador

1. Clique em **Jogar**.
2. Escolha um quiz e digite um **apelido** (até 24 caracteres: letras, números, espaço, `.`, `-` ou `_`, começando com letra ou número).
3. Clique em **Iniciar partida**.
4. Para cada pergunta: escolha uma alternativa → **Confirmar resposta** → veja o resultado → **Próxima pergunta**.
5. No final, aparecem a pontuação, os acertos e o tempo total.
6. Veja sua posição em **Ranking**.

> 💡 Se você apertar **F5** ou fechar a aba no meio da partida, abra o mesmo endereço (com `?attempt=...&resume=...`) para continuar de onde parou. Partidas não concluídas são apagadas depois de 24 horas.

---

## 🏆 Sistema de pontuação

| Situação | Pontos |
|---|---|
| Resposta correta | **1.000 pontos** + bônus de velocidade de **até 500 pontos** |
| Resposta errada | 0 |
| Resposta enviada depois do tempo limite | 0 |

O bônus diminui conforme o tempo passa: responder na hora vale quase 1.500 pontos, e responder no último segundo vale cerca de 1.000.

**Desempate no ranking:** maior pontuação → menor tempo total → quem terminou primeiro.

O tempo é **medido no servidor**, não no navegador. Por isso, não dá para trapacear alterando o relógio do computador ou mexendo na página.

---

## 🔐 Medidas de segurança

| Ameaça | Proteção aplicada |
|---|---|
| **Acesso não autorizado** às funções de administração | Login por senha; as páginas de administração só aparecem e só funcionam com sessão ativa, e cada página verifica a sessão de novo |
| **Senha exposta no código ou no repositório** | A senha nunca fica no código. Fica só o hash **PBKDF2-SHA256** com 600.000 iterações e salt aleatório, num arquivo fora do Git (`secrets.toml`) |
| **Força bruta** na senha | Depois de 5 senhas erradas, o login fica bloqueado por 15 minutos. Comparação em tempo constante (`hmac.compare_digest`) |
| **Sessão esquecida aberta** | A sessão de administrador expira depois de 30 minutos sem uso |
| **Ausência de senha configurada** | A área administrativa fica desativada; não existe senha padrão |
| **SQL Injection** | Todas as consultas usam parâmetros (`?`); nenhum dado digitado é concatenado ao SQL |
| **Injeção de HTML/Markdown** (links falsos, imagens externas) | Textos do usuário são exibidos como texto puro (`st.text`) ou com escape de Markdown |
| **Injeção de fórmulas em CSV** (`=HYPERLINK(...)` no Excel) | Células que começam com `= + - @` são neutralizadas e os apelidos são validados por expressão regular |
| **Dados inválidos** | Tudo é validado duas vezes: na interface e na camada de dados (tamanho, tipo, faixa). O banco também tem restrições `CHECK`, `FOREIGN KEY` e `UNIQUE` |
| **Trapaça na partida** | Tempo medido no servidor; só se pode responder à pergunta atual, uma única vez, com uma alternativa daquela pergunta; a resposta correta nunca é enviada ao navegador antes da resposta |
| **Sequestro de partida** | Token de retomada aleatório (`secrets.token_urlsafe`), guardado só como hash e invalidado quando a partida termina |
| **Negação de serviço** (encher o banco) | Limites de 2.000 perguntas, 300 quizzes, 50 perguntas por quiz, 200 partidas em andamento e espera de 5 s entre partidas; limpeza automática de partidas abandonadas |
| **Vazamento de detalhes técnicos** | Erros aparecem ao usuário com mensagem neutra; os detalhes vão só para o log. O `config.toml` desativa stack traces no navegador |
| **Acesso de outras máquinas** | O servidor só aceita conexões do próprio computador (`localhost`) e tem proteção XSRF ativa |
| **Leitura do banco por outros usuários do PC** | Em Linux/macOS, o banco e o log são criados com permissão `600` (só o dono lê) |
| **Condições de corrida** (dois cliques simultâneos) | Transações `BEGIN IMMEDIATE` no SQLite com modo WAL |

---

## ⚠️ Limitações conhecidas

Nenhum software é totalmente livre de riscos. Estas são as limitações conhecidas, que foram **aceitas conscientemente** por causa do escopo do projeto:

1. **O bloqueio de login é global.** Alguém pode errar a senha 5 vezes de propósito e travar o login do administrador por 15 minutos. Isso foi escolhido porque, sem contas de usuário, não há como identificar cada visitante com segurança.
2. **O link de retomada fica na URL.** Ele pode aparecer no histórico do navegador. O link só vale enquanto a partida está em andamento.
3. **A espera entre partidas é por sessão.** Quem abrir várias abas consegue contorná-la; o limite global de 200 partidas ativas segura o abuso.
4. **Os apelidos não são verificados.** Qualquer pessoa pode jogar com qualquer nome. Resolver isso exigiria um sistema de contas.
5. **Não há HTTPS.** O aplicativo foi feito para uso local (`localhost`). Para publicá-lo na internet seria necessário um proxy reverso com HTTPS.
6. **Existe um único administrador.** Não há vários perfis nem permissões diferentes.

---

## 🧯 Problemas comuns e soluções

| Problema | Causa | Solução |
|---|---|---|
| `Python não foi encontrado; executar sem argumentos para instalar do Microsoft Store...` | O comando `python` abre um atalho da Microsoft Store | Use `py` em vez de `python`. Se `py` também falhar, instale o Python pelo site marcando **"Add python.exe to PATH"** e desative os atalhos em **Configurações → Aplicativos → Configurações avançadas de aplicativos → Aliases de execução de aplicativo** |
| `[Errno 2] No such file or directory` | O terminal está em outra pasta, ou o arquivo tem outro nome (ex.: `quiz_arena (1).py`) | Renomeie para `quiz_arena.py` e confira com `dir` se o arquivo aparece |
| `No module named streamlit` | O Streamlit não foi instalado | `py -m pip install -r requirements.txt` |
| `missing ScriptRunContext` | O app foi rodado pelo botão ▶ do VS Code | Rode `py -m streamlit run quiz_arena.py` |
| Nada aparece ao digitar a senha | Comportamento normal de segurança | Digite mesmo assim e aperte Enter |
| "A área administrativa está desativada" | O app não encontrou a senha | Confira se: o arquivo está em `.streamlit/secrets.toml`; está **salvo** (sem ● na aba); não se chama `secrets.toml.txt`; a linha começa com `admin_password_hash = "`. Depois reinicie o app |
| "Senha incorreta" | Senha digitada errada | Lembre-se: é a **senha**, não o hash. Se esqueceu, gere outra com `--gerar-hash` |
| "Muitas tentativas incorretas" | 5 erros seguidos | Aguarde 15 minutos |
| `streamlit` não é reconhecido como comando | O Streamlit não está no PATH | Use sempre `py -m streamlit run quiz_arena.py` |
| A porta 8501 já está em uso | Outro app Streamlit está aberto | Feche o outro terminal ou use `py -m streamlit run quiz_arena.py --server.port 8502` |
| Quero apagar todos os dados e começar do zero | — | Desligue o app e apague `quiz_arena.db` (e `-wal`/`-shm`, se existirem). Um banco vazio é criado na próxima execução |

---

## 🧰 Tecnologias

- **Python 3** — linguagem
- **Streamlit** — interface web
- **SQLite** (módulo `sqlite3`, já incluso no Python) — banco de dados
- Bibliotecas padrão do Python para segurança: `hashlib`, `hmac`, `secrets`
