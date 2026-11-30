# Documentação Final do MVP e Manual do Usuário

**Unidade curricular:** Projeto Aplicado I, Centro Universitário UniSENAI Santa Catarina
**AV 04:** Finalização da Construção do MVP e Geração do Executável
**Empresa parceira:** Schulz S.A.
**Grupo:** Otávio Modolon Neto, Thiago Neves Gomes, Lucas Antunes Severino
**Docentes:** Prof. MSc. Hugo Menezes Barra e Prof. Rodrigo Losina

## 1. Objetivo

A AV 01 levantou o processo de emissão de certificados do laboratório de metrologia da Schulz S.A. e definiu as regras de higienização. A AV 02 criou o banco SQLite com as tabelas `tecnico`, `equipamento` e `medicao`, e a AV 03 escreveu as classes em Python que validam e gravam esses dados. Nesta entrega as três partes viram uma aplicação só: o técnico abre o programa, escolhe a planilha de entrada, e o programa limpa os dados, grava no banco, consulta a calibração e emite o certificado com o resultado APROVADO ou REPROVADO.

O programa é distribuído como `Schulz_Calibracao.exe`. Quem usa não precisa abrir terminal, VS Code nem instalar Python.

| Arquivo | Conteúdo |
|---|---|
| `07_gerador_certificado.py` | Ingestão da planilha (ETL), higienização, motor de emissão de certificados e interface de operação |
| `build_exe.bat` | Script que gera o executável, testa e monta o ZIP da entrega |
| `08_mvp_final_manual.md` | Este documento |
| `planilhas_teste/` | Planilha de entrada usada nos testes e planilha com aba faltando |
| `resultados_testes/` | Certificados emitidos, relatórios de importação e saída dos casos de teste |

## 2. Arquitetura final integrada

### 2.1 Componentes

O `07_gerador_certificado.py` não repete o que já existia. Ele importa o `04_classes.py` da AV 03 e usa o `03_banco.sql` da AV 02 para criar o banco. O que é novo nesta entrega está nas classes abaixo.

| Classe | Responsabilidade | Origem |
|---|---|---|
| `LeitorXlsx` | Abre o .xlsx (que é um zip de arquivos XML) e devolve as linhas de cada aba, sem biblioteca externa | AV 04 |
| `Higienizacao` | Aplica as regras de saneamento da AV 01 em cada célula e conta as correções feitas | AV 04, regras da AV 01 |
| `ImportadorPlanilha` | Lê as abas na ordem certa (técnicos, equipamentos, medições), monta os objetos e grava; linha com erro é recusada sem parar a importação | AV 04 |
| `RelatorioImportacao` | Total de linhas lidas, gravadas, já cadastradas e recusadas, com o motivo de cada recusa | AV 04 |
| `GeradorCertificado` | Consulta a calibração com JOIN, recalcula o status, numera o certificado e gera o HTML e o PDF | AV 04 |
| `Aplicacao` e `JanelaPrincipal` | Ligam tudo e oferecem a janela de operação; sem janela, o mesmo arquivo funciona pelo terminal | AV 04 |
| `Tecnico`, `Equipamento`, `Medicao`, `BancoDados` | Validação de domínio, regra de tolerância, vigência do padrão e comandos SQL | AV 03 |
| `03_banco.sql` | Estrutura das três tabelas, chaves e restrições | AV 02 |

A leitura da planilha foi feita só com `zipfile` e `xml` da biblioteca padrão. Com isso o executável não depende de nenhum pacote instalado na máquina do técnico, e o código continua rodando no VS Code com o Python puro, como na AV 03.

### 2.2 Fluxo ponta a ponta

![Fluxo ponta a ponta](imagens/fluxo_ponta_a_ponta.png)

```mermaid
flowchart LR
    U([Técnico]) --> I[Interface: janela ou terminal]
    I --> P[/Planilha de entrada .xlsx/]
    P --> L[LeitorXlsx]
    L --> H[Higienizacao: regras da AV 01]
    H --> M[ImportadorPlanilha]
    M --> C[04_classes.py: validação e vigência do padrão]
    M -.linhas recusadas.-> R[/Relatório de importação .txt/]
    C --> B[BancoDados: INSERT em transação]
    B --> D[(certificados.db)]
    D --> G[GeradorCertificado: SELECT com JOIN e recálculo do status]
    G --> N[UPDATE do nº do certificado]
    G --> E[/Certificado HTML e PDF/]
    E --> S{{APROVADO ou REPROVADO}}
    S --> I
```

Em texto, o caminho de uma calibração é este:

1. O técnico escolhe a planilha na janela do programa.
2. O `LeitorXlsx` encontra as abas Tecnicos, Equipamentos e Medicoes e localiza a linha de cabeçalho de cada uma.
3. Cada célula passa pela `Higienizacao`. Marcador de ausência vira nulo, código perde a pontuação, data vira AAAA-MM-DD, vírgula decimal vira ponto.
4. O `ImportadorPlanilha` monta os objetos da AV 03. Se o objeto não pode existir (nome vazio, tolerância invertida, padrão vencido), a linha é recusada e o motivo vai para o relatório.
5. O `BancoDados` grava cada linha em transação. O banco ainda confere chave estrangeira, domínio e duplicidade.
6. Na emissão, o `GeradorCertificado` busca as medições com JOIN entre `medicao`, `equipamento` (instrumento e padrão) e `tecnico` (executante e solicitante).
7. O status de cada medição é recalculado pela classe `Medicao` a partir dos valores gravados. A calibração só é APROVADA se todas as medições estiverem aprovadas.
8. Se a calibração ainda não tem número, o próximo número do ano é gravado com UPDATE em todas as linhas dela.
9. O certificado é salvo em HTML e em PDF na pasta `certificados_emitidos`, aberto na tela, e o resultado aparece na janela em verde ou vermelho.

### 2.3 Regras de higienização aplicadas na ingestão

| Regra | Exemplo na planilha | Gravado no banco | Anomalia da AV 01 |
|---|---|---|---|
| Marcadores de ausência viram nulo | `---`, `------`, `00/00/0000`, `Não consta`, `Não informado`, `Não se aplica`, célula com espaço | `NULL` | A01 |
| Erro de fórmula não é dado | `#VALUE!`, `#NAME?` | `NULL` (e a linha é recusada se o campo for obrigatório) | Células em erro nas abas Registro e Incerteza |
| Código só com dígitos | `500.011`, `703.1208` | `500011`, `7031208` | A13 |
| Data em formato único | `13/08/2026`, data do Excel | `2026-08-13` | A12 |
| Temperatura numérica | `20,4°` | `20.4` | A25 |
| Vírgula decimal | `0,01240` | `0.0124` | |
| Nomenclatura da característica | `Posição furo 2` | `POSICAO_FURO_2` | |
| Caracteres inválidos e espaços | espaço inseparável, caractere de controle, espaços duplos | removidos | |
| Número do certificado | `91/2026` | `00091/2026` | |
| Limite inferior | `nominal + tol. inferior` (tolerância com sinal) | regra da classe `Medicao` | Limite invertido na planilha |
| Padrão vigente | padrão com validade anterior à data da medição | linha recusada | Padrão vencido em uso |

### 2.4 Motor de emissão de certificados

A consulta junta as três tabelas. A tabela `equipamento` entra duas vezes (instrumento e padrão) e a tabela `tecnico` também (executante e solicitante):

```sql
SELECT inst.codigo, inst.tag, inst.denominacao,
       pad.denominacao, pad.num_certificado_padrao, pad.data_prox_calibracao,
       exe.nome, exe.matricula, sol.nome, m.*
  FROM medicao m
  JOIN equipamento inst ON inst.id = m.equipamento_id
  JOIN equipamento pad  ON pad.id  = m.padrao_id
  JOIN tecnico exe      ON exe.id  = m.tecnico_id
 LEFT JOIN tecnico sol  ON sol.id  = m.solicitante_id
 WHERE m.equipamento_id = ? AND m.data_execucao = ?
 ORDER BY m.caracteristica, m.sequencia_medicao;
```

Três decisões valem destacar:

- **O status é recalculado.** Cada linha volta como objeto `Medicao` e o status sai da propriedade `status` da AV 03, não da coluna gravada. O certificado sempre segue a regra metrológica.
- **A calibração é reprovada por uma única medição fora.** É a leitura mais conservadora para um documento que libera ou bloqueia um instrumento na produção.
- **O número do certificado é sequencial por ano.** Se a planilha já traz o número, ele é mantido. Se não traz, o programa pega o maior número do ano e soma um. Emitir de novo a mesma calibração não gera número novo.

O certificado sai em HTML, que qualquer computador abre. Se o Edge ou o Chrome estiverem instalados (o Edge vem com o Windows), o programa também salva o PDF, usando o navegador em modo invisível.

## 3. Guia de geração do executável (build)

### 3.1 Requisitos

- Windows 10 ou 11.
- Python 3.8 ou superior, instalado pelo python.org com a opção "Add python.exe to PATH" marcada.
- Conexão com a internet na primeira vez, para o `pip` baixar o PyInstaller.

### 3.2 Passo a passo

1. Abrir a pasta do repositório no Explorador de Arquivos.
2. Dar dois cliques em `build_exe.bat`.
3. Aguardar as cinco etapas. A terceira leva de um a três minutos.

O script faz o seguinte:

| Etapa | O que acontece |
|---|---|
| 1. Localizar o Python | Procura `python` e, se não achar, `py` |
| 2. Instalar o PyInstaller | `python -m pip install --upgrade pyinstaller` |
| 3. Gerar o executável | `PyInstaller --onefile --windowed`, incluindo o `03_banco.sql` e o `04_classes.py` dentro do .exe |
| 4. Testar o executável | Roda o próprio .exe com a planilha de exemplo, emite os dois certificados e grava `executavel/evidencia_build.txt` |
| 5. Montar o ZIP | Gera o `Entrega_04_PA_I.zip` com o PDF, a pasta `executavel`, a pasta `resultados_testes` e o link do repositório |

O comando do PyInstaller, se for preciso rodar à mão:

```bat
python -m PyInstaller --noconfirm --clean --onefile --windowed ^
    --name Schulz_Calibracao ^
    --hidden-import 04_classes ^
    --add-data "03_banco.sql;." ^
    --add-data "04_classes.py;." ^
    07_gerador_certificado.py
```

`--onefile` junta tudo em um único arquivo. `--windowed` esconde a janela preta do console. O `04_classes.py` vai duas vezes, como módulo e como arquivo, porque o nome começa com número e o import é feito pelo `importlib`; se o PyInstaller não o reconhecer como módulo, o programa carrega o arquivo.

### 3.3 Estrutura gerada

```
executavel/
├── Schulz_Calibracao.exe          aplicação completa
├── planilha_entrada_exemplo.xlsx  modelo para o técnico preencher
├── evidencia_build.txt            versão do Python, do PyInstaller e arquivos emitidos no teste
└── teste_build/                   certificados emitidos pelo .exe durante o build
```

Na primeira execução, o programa cria ao lado do .exe o `certificados.db` e a pasta `certificados_emitidos`. O banco fica na pasta do .exe, e não na pasta temporária onde o PyInstaller descompacta os arquivos, para que os dados não se percam ao fechar o programa.

### 3.4 Problemas comuns

| Situação | O que fazer |
|---|---|
| "Python não encontrado" | Instalar o Python pelo python.org marcando "Add python.exe to PATH" e rodar o script de novo |
| O Windows mostra "O Windows protegeu o computador" | O executável não tem assinatura digital. Clicar em "Mais informações" e "Executar assim mesmo" |
| O antivírus coloca o .exe em quarentena | Acontece com executáveis do PyInstaller sem assinatura. Liberar o arquivo ou gerar de novo fora da pasta do OneDrive |
| Só o HTML foi gerado, sem PDF | Não há Edge nem Chrome na máquina. O HTML pode ser impresso em PDF por qualquer navegador |

## 4. Manual do usuário

Este capítulo é para o técnico de metrologia que vai operar o programa.

### 4.1 Primeiro uso

1. Copiar a pasta `executavel` para o computador, por exemplo em `C:\Schulz\Calibracao`.
2. Dar dois cliques em `Schulz_Calibracao.exe`.
3. A janela "Emissão de Certificados de Calibração" abre com a lista de calibrações vazia. O banco é criado sozinho.

A janela tem quatro partes, de cima para baixo:

- **Botões:** "1. Importar planilha...", "2. Emitir certificado", "Atualizar lista" e, à direita, "Abrir pasta de certificados".
- **Calibrações gravadas no banco:** uma linha por calibração, com código, TAG, instrumento, data de execução, número de medições, quantas estão reprovadas, situação e número do certificado. A situação aparece em verde (APROVADO) ou vermelho (REPROVADO).
- **Resultado:** depois de emitir, mostra o número do certificado e o resultado em letra grande.
- **Mensagens:** o relatório de cada importação e o resumo de cada certificado emitido.

No menu "Banco", a opção "Criar banco novo" apaga todos os dados e começa do zero. O programa pede confirmação antes.

### 4.2 Preparar a planilha de entrada

A planilha precisa de três abas com os nomes Tecnicos, Equipamentos e Medicoes (com ou sem acento). A primeira linha de cada aba é o cabeçalho. A ordem das colunas pode mudar, o nome não. O arquivo `planilha_entrada_exemplo.xlsx`, que acompanha o executável, serve de modelo.

![Aba Tecnicos](imagens/planilha_aba_tecnicos.png)

| Aba | Colunas | Obrigatórias |
|---|---|---|
| Tecnicos | `matricula`, `nome`, `setor`, `funcao` (executante, solicitante ou signatário), `pode_assinar` (sim ou não) | `nome`, `funcao` |
| Equipamentos | `codigo`, `tag`, `denominacao`, `tipo` (instrumento ou padrão), `fabricante`, `modelo`, `num_serie`, `resolucao_mm`, `num_certificado_padrao`, `data_ult_calibracao`, `data_prox_calibracao` | `codigo`, `denominacao`, `tipo` |
| Medicoes | `codigo_instrumento`, `codigo_padrao`, `matricula_executante`, `solicitante`, `data_execucao`, `hora`, `temperatura`, `caracteristica`, `sequencia`, `valor_nominal`, `tol_superior`, `tol_inferior`, `valor_medido`, `num_certificado` | todas menos `solicitante`, `hora`, `temperatura`, `sequencia` e `num_certificado` |

![Aba Equipamentos](imagens/planilha_aba_equipamentos.png)

O técnico não precisa limpar a planilha antes. Códigos com ponto, `---`, `Não consta`, datas no formato brasileiro e vírgula decimal são tratados pelo programa. Duas coisas precisam estar certas:

- A tolerância inferior vai com o sinal. Para 45,000 ± 0,050, a tolerância superior é `0,05` e a inferior é `-0,05`.
- O padrão da medição precisa ter a data da próxima calibração preenchida. Padrão sem validade ou vencido bloqueia a medição.

![Aba Medicoes](imagens/planilha_aba_medicoes.png)

### 4.3 Importar a planilha

1. Clicar em **1. Importar planilha...**.
2. Escolher o arquivo .xlsx ou .xlsm.
3. Ler a mensagem com o total gravado e o total recusado.

O relatório completo aparece no quadro de mensagens e fica salvo na pasta `certificados_emitidos`, com o nome `Importacao_AAAAMMDD_HHMMSS.txt`. Exemplo do relatório da planilha de teste:

```
Aba             Lidas  Gravadas  Já cadastradas  Recusadas
tecnicos            7         5               1          1
equipamentos        6         4               1          1
medicoes           22        16               0          6

Linhas recusadas:
  medicoes, linha 18: padrão 500020 vencido em 2026-06-30; medição de 2026-08-20 bloqueada
  medicoes, linha 20: campo obrigatório sem valor: valor medido
```

Importar a mesma planilha duas vezes não duplica nada. Técnicos e equipamentos já cadastrados são reconhecidos pela matrícula e pelo código, e as medições repetidas são recusadas pelo banco.

### 4.4 Emitir o certificado

1. Clicar na calibração na lista.
2. Clicar em **2. Emitir certificado** (ou dar dois cliques na linha).
3. O certificado abre no navegador e o resultado aparece na janela.

Os arquivos ficam em `certificados_emitidos`, com o nome `Certificado_NNNNN-AAAA_CODIGO.pdf` (e `.html`). O botão "Abrir pasta de certificados" abre essa pasta.

![Certificado reprovado](imagens/certificado_00091-2026_7031208.png)

No certificado 00091/2026, a característica POSICAO_FURO_2 foi medida 0,1146 e 0,1139 mm, acima do limite de 0,100 mm. As duas linhas ficam em vermelho e a calibração sai REPROVADA, mesmo com as outras oito medições aprovadas.

![Certificado aprovado](imagens/certificado_00092-2026_7031377.png)

No certificado 00092/2026 todas as seis medições estão dentro dos limites. A medição de COMPRIMENTO_UTIL com 25,0200 mm está exatamente no limite superior e é aprovada, porque o limite faz parte da faixa.

### 4.5 Linhas recusadas: o que fazer

| Mensagem | Causa | Correção na planilha |
|---|---|---|
| `campo obrigatório sem valor: ...` | Célula vazia, com `---`, `Não consta` ou erro de fórmula | Preencher o valor |
| `padrão ... vencido em ...` | A validade do padrão é anterior à data da medição | Usar outro padrão ou atualizar a calibração do padrão na aba Equipamentos |
| `instrumento ... não cadastrado` | O código não existe na aba Equipamentos | Cadastrar o instrumento ou corrigir o código |
| `executante de matrícula ... não cadastrado` | A matrícula não existe na aba Tecnicos | Cadastrar o técnico ou corrigir a matrícula |
| `tolerância inferior ... maior que a superior` | Tolerâncias trocadas ou sem sinal | Conferir as colunas `tol_superior` e `tol_inferior` |
| `... já está gravada (registro duplicado)` | A medição já foi importada | Nada a fazer; se for outra execução, usar outra `sequencia` |
| `função inválida` | Função fora da lista | Usar executante, solicitante ou signatário |

Depois de corrigir, basta importar a planilha de novo. O que já estava gravado é ignorado.

## 5. Plano de testes realizados

Os testes foram executados com a planilha `planilhas_teste/planilha_entrada_exemplo.xlsx`, montada com os dois casos de calibração e com as falhas encontradas na AV 01. A saída completa de cada caso está em `resultados_testes/execucao_testes.txt`. Os dados são de teste: o caso 00091/2026 segue o certificado analisado na Entrega 01, e matrículas, nomes e valores medidos são fictícios.

| Caso | Objetivo | Entrada | Esperado | Obtido | Situação |
|---|---|---|---|---|---|
| CT01 | Criar o banco | `--novo-banco` | Tabelas do `03_banco.sql` criadas | Banco criado | Passou |
| CT02 | Importar a planilha completa | Planilha de exemplo | 25 registros gravados, 8 linhas recusadas com motivo | 5 técnicos, 4 equipamentos e 16 medições gravados; 8 recusas | Passou |
| CT03 | Higienizar os dados | Mesma planilha | Marcadores, códigos, datas, vírgulas e nomenclaturas corrigidos | 148 correções registradas no relatório | Passou |
| CT04 | Emitir calibração com medição fora | Instrumento 7031208, 13/08/2026 | REPROVADO, número 00091/2026 da planilha mantido | REPROVADO, 2 de 10 medições fora | Passou |
| CT05 | Emitir calibração dentro da tolerância | Instrumento 7031377, 14/08/2026 | APROVADO, número gerado 00092/2026, valor no limite aprovado | APROVADO, 6 de 6 medições | Passou |
| CT06 | Bloquear padrão vencido | Medição com o padrão 500020 (vencido em 30/06/2026) | Linha recusada | Recusada | Passou |
| CT07 | Bloquear medição duplicada | POSICAO_FURO_2 #1 repetida | Linha recusada | Recusada | Passou |
| CT08 | Reimportar a mesma planilha | Planilha de exemplo, segunda vez | Nenhum registro novo | 0 gravados | Passou |
| CT09 | Arquivo que não é planilha | `06_mvp_parte1.md` | Mensagem de erro, sem travar | "não é uma planilha .xlsx válida" | Passou |
| CT10 | Reemitir certificado | Instrumento 7031377 de novo | Mesmo número 00092/2026 | 00092/2026 | Passou |
| CT11 | Planilha sem uma das abas | `planilha_sem_aba_medicoes.xlsx` | Mensagem indicando a aba faltando | "faltando: medicoes" | Passou |
| CT12 | Calibração inexistente | 7031208 em 01/01/2026 | Mensagem de erro | "nenhuma calibração do instrumento" | Passou |

Recusas esperadas e obtidas no CT02:

| Aba e linha | Situação provocada | Motivo informado pelo programa |
|---|---|---|
| Tecnicos, 9 | Nome `Não informado` e função `estagiário` | nome do técnico é obrigatório |
| Equipamentos, 7 | Código `Não consta` | campo obrigatório sem valor: código do equipamento |
| Medicoes, 18 | Padrão vencido | padrão 500020 vencido em 2026-06-30 |
| Medicoes, 19 | Linha repetida | registro duplicado |
| Medicoes, 20 | Valor medido `#VALUE!` | campo obrigatório sem valor: valor medido |
| Medicoes, 21 | Instrumento `999.9999` | instrumento 9999999 não cadastrado |
| Medicoes, 22 | Tolerância inferior maior que a superior | tolerância inferior maior que a superior |
| Medicoes, 23 | Data `00/00/0000` | campo obrigatório sem valor: data de execução |

Resultado das medições por calibração:

| Certificado | Característica | Limites (mm) | Medido (mm) | Status |
|---|---|---|---|---|
| 00091/2026 | DIAMETRO_FURO_1 | 12,000 a 12,018 | 12,0092 e 12,0088 | APROVADO |
| 00091/2026 | DISTANCIA_A_B | 44,950 a 45,050 | 44,9612 e 44,9605 | APROVADO |
| 00091/2026 | PLANICIDADE_REF | 0,000 a 0,020 | 0,0124 e 0,0131 | APROVADO |
| 00091/2026 | POSICAO_FURO_1 | 0,000 a 0,100 | 0,0873 e 0,0891 | APROVADO |
| 00091/2026 | POSICAO_FURO_2 | 0,000 a 0,100 | 0,1146 e 0,1139 | **REPROVADO** |
| 00092/2026 | COMPRIMENTO_UTIL | 24,980 a 25,020 | 25,0064 e 25,0200 | APROVADO |
| 00092/2026 | DIAMETRO_NAO_PASSA | 10,010 a 10,015 | 10,0128 e 10,0131 | APROVADO |
| 00092/2026 | DIAMETRO_PASSA | 10,000 a 10,005 | 10,0021 e 10,0024 | APROVADO |

O executável passa pelo mesmo teste durante o build (etapa 4 do `build_exe.bat`): ele importa a planilha de exemplo, emite os dois certificados e o resultado fica em `executavel/teste_build` e em `executavel/evidencia_build.txt`.

## 6. Conclusões

O MVP cobre o caminho que, na Schulz, dependia da planilha de onze abas preenchida à mão: o dado entra, é limpo, fica guardado em um banco com regras, e o certificado sai com o resultado calculado. Os problemas que a AV 01 encontrou na planilha não chegam ao certificado. O limite inferior invertido foi corrigido na classe `Medicao`, o padrão vencido bloqueia a medição, os vários jeitos de escrever "vazio" viram um só, e o mesmo equipamento não aparece com dois códigos. O status não é digitado em nenhum momento.

O ciclo das quatro entregas ficou assim:

| Entrega | Resultado | Usado no MVP final |
|---|---|---|
| AV 01 | 34 anomalias catalogadas e regras de higienização | Classe `Higienizacao` |
| AV 02 | Banco SQLite com 3 tabelas | `03_banco.sql`, executado na criação do banco |
| AV 03 | Classes POO com validação e persistência | `04_classes.py`, importado sem alteração |
| AV 04 | Ingestão, emissão de certificado e executável | `07_gerador_certificado.py` e `Schulz_Calibracao.exe` |

Limitações que ficam registradas para uma próxima etapa:

- **Entrada pela planilha padronizada.** O programa lê a planilha de entrada com as três abas. A leitura direta do relatório TXT da máquina de medição Zeiss, sem passar pela planilha, não foi implementada.
- **Incerteza de medição.** O certificado traz erro e conformidade, mas não calcula a incerteza expandida (U) nem o fator de abrangência (k), que na planilha atual ficam na aba Incerteza.
- **Entidade calibração.** Número do certificado, data e temperatura continuam repetidos em cada linha da tabela `medicao`, limitação já apontada na AV 02.
- **Signatário.** O certificado usa o primeiro signatário autorizado cadastrado. A escolha do signatário na hora da emissão ficaria para uma versão seguinte.
- **Assinatura digital.** O executável não é assinado, então o Windows pode exibir o aviso de proteção na primeira execução.

Mesmo com esses pontos, o MVP já mostra o ganho que a Schulz apontou como prioridade na reunião de alinhamento: emitir o certificado sem montar a planilha à mão, em poucos cliques, a partir de dados conferidos.
