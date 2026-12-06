# Roteiro de Narração e Ficha de Entrega

**Unidade curricular:** Projeto Aplicado I, Centro Universitário UniSENAI Santa Catarina
**AV 05:** Pitch Técnico-Comercial e Demonstração Executiva em Vídeo
**Empresa parceira:** Schulz S.A.
**Solução:** Schulz Calibração (`Schulz_Calibracao.exe`)
**Equipe:** Otávio Modolon Neto e Thiago Neves Gomes
**Docentes:** Prof. MSc. Hugo Menezes Barra e Prof. Rodrigo Losina

## 1. Links da entrega

| Item | Link |
|---|---|
| Vídeo demonstrativo no YouTube (Não Listado) | [inserir link do vídeo Não Listado] |
| Repositório GitHub final (AV 01 a AV 05) | https://github.com/ModolOff/Projeto-Aplicado-I---AV2---Modelagem-e-Estruturacao-do-Banco-de-Dados |

Antes do envio, o link do vídeo deve ser testado em janela anônima do navegador para confirmar que abre sem login.

## 2. Divisão de papéis

| Integrante | Papel na apresentação | Slides | Partes do vídeo |
|---|---|---|---|
| Otávio Modolon Neto | Abertura, problema, solução e estrutura do repositório | 1 a 5 | 1 e 2 |
| Thiago Neves Gomes | Arquitetura, demonstração do executável, resultados, ganhos e roadmap | 6 a 11 | 3, 4 e 5 |

## 3. Roteiro resumido do pitch

| Slide | Tópico | Mensagem principal |
|---|---|---|
| 1 | Capa | Schulz Calibração: emissão automatizada de certificados de calibração |
| 2 | O problema | 600 a 700 calibrações por mês passam por uma planilha de 11 abas preenchida à mão |
| 3 | Custo da ineficiência | Limite inferior invertido, padrão vencido em uso, nulos de 6 formas e 121 células em erro viram risco em auditoria ISO 9001 |
| 4 | A solução | Planilha bruta, saneamento, banco SQLite e certificado do executável, em um fluxo só |
| 5 | Proposta de valor | Tempo para a Engenharia, regra fixa para a Qualidade e solução sem dependências para a TI |
| 6 | Arquitetura de dados | Regras de higienização da AV 01 e as tabelas `tecnico`, `equipamento` e `medicao` |
| 7 | POO e algoritmo | `nominal + tol_inf ≤ medido ≤ nominal + tol_sup`; uma medição fora reprova a calibração |
| 8 | Executável em operação | 25 registros gravados, 8 linhas recusadas com motivo e 148 correções |
| 9 | Certificados | 00091/2026 REPROVADO (POSICAO_FURO_2) e 00092/2026 APROVADO |
| 10 | Antes vs. depois | Cerca de 150 h/mês liberadas, com premissa de 15 min manuais por certificado |
| 11 | Roadmap | Integração ERP/MES, assinatura digital e dashboard gerencial |

## 4. Roteiro de narração do vídeo (cerca de 8 minutos)

Gravação de tela com áudio. Antes de gravar, apagar o `certificados.db` e a pasta `certificados_emitidos` ao lado do executável, para a demonstração começar do zero.

### Parte 1: Abertura e problema (0:00 a 1:30) · Otávio
Tela: slides 1 a 3.

> Olá, somos Otávio Modolon Neto e Thiago Neves Gomes, do Projeto Aplicado I da UniSENAI. A Schulz S.A. faz de 600 a 700 calibrações por mês no laboratório de metrologia, e cada certificado é montado copiando dados entre planilhas, em uma planilha de onze abas. No levantamento da AV 01 encontramos 34 anomalias nesse processo, como o limite inferior calculado ao contrário, padrão vencido em uso e o dado ausente escrito de seis jeitos diferentes. Tudo isso é retrabalho e risco em auditoria. A nossa solução é o Schulz Calibração.

### Parte 2: Estrutura do projeto e repositório (1:30 a 2:45) · Otávio
Tela: slides 4 a 7 e depois o repositório no GitHub.

> No repositório estão as cinco entregas. O `03_banco.sql` cria as três tabelas do SQLite. O `04_classes.py` tem as classes `Tecnico`, `Equipamento` e `Medicao`, que aplicam a regra de tolerância. O `07_gerador_certificado.py` junta tudo: lê a planilha, limpa os dados, grava no banco e emite o certificado. O `build_exe.bat` gera o executável.

### Parte 3: Execução do aplicativo (2:45 a 3:30) · Thiago
Tela: Explorador de Arquivos, pasta `executavel`.

1. Dar dois cliques em `Schulz_Calibracao.exe`.
2. Mostrar a janela com a lista vazia e o caminho do banco no topo.

> O programa é um arquivo só. Não precisa instalar Python nem abrir terminal. O banco é criado na primeira execução.

### Parte 4: Ingestão da planilha e saneamento no SQLite (3:30 a 6:00) · Thiago
Tela: Excel, depois o executável, depois o DB Browser for SQLite.

1. Abrir `planilha_entrada_exemplo.xlsx` e apontar a sujeira: código `500.011`, `---`, `Não consta`, data `13/08/2026`, `20,4°`, `Posição furo 2`, `#VALUE!` e `00/00/0000`.
2. No programa, clicar em **1. Importar planilha...** e escolher o arquivo.
3. Ler o relatório no quadro de mensagens: 25 gravados, 8 recusados e 148 correções. Ler dois motivos de recusa (padrão vencido e `#VALUE!`).
4. Abrir o `certificados.db` no DB Browser for SQLite e rodar na aba "Executar SQL":

```sql
SELECT codigo, tag, denominacao, data_prox_calibracao FROM equipamento;

SELECT caracteristica, data_execucao, temperatura_c, num_certificado, valor_medido
  FROM medicao ORDER BY data_execucao, caracteristica;
```

> No banco, o código ficou `500011`, sem ponto. A data está em AAAA-MM-DD, a temperatura é número, a característica ficou `POSICAO_FURO_2` e o certificado `00091/2026`. As linhas com padrão vencido e valor em erro não entraram.

### Parte 5: Emissão APROVADO e REPROVADO (6:00 a 8:00) · Thiago
Tela: executável e certificados abertos no navegador.

1. Selecionar a calibração 7031208 e clicar em **2. Emitir certificado**. Mostrar o 00091/2026 com POSICAO_FURO_2 em vermelho (0,1146 e 0,1139 mm, limite 0,100 mm) e o resultado REPROVADO.
2. Selecionar a calibração 7031377 e emitir. Mostrar o 00092/2026 APROVADO e a medição de 25,0200 mm, exatamente no limite superior, aprovada.
3. Mostrar a lista em vermelho e verde e os PDFs na pasta `certificados_emitidos`.
4. Voltar aos slides 10 e 11 para fechar.

> Uma única medição fora reprova o certificado inteiro, e o status é calculado pelo sistema, nunca digitado. Estimamos cerca de 150 horas de metrologista liberadas por mês. Os próximos passos são integrar com o software de gestão e a máquina de medição, assinar o certificado digitalmente e criar um painel gerencial. Obrigado.
