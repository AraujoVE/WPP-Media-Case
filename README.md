# Como executar

Para executar o programa utilizando Conda, basta criar e ativar o ambiente com os seguintes comandos:

```bash
conda env create -f environment.yml
conda activate wpp
```

Alternativamente, é possível utilizar uma instalação do Python 3 com as bibliotecas `requests` e `pandas`:

```bash
pip install requests pandas
```

O código requer SQLite 3.39.0 ou superior, devido à utilização de `FULL OUTER JOIN`.

É necessário disponibilizar o arquivo `credenciais.json` no diretório do projeto. Por conter informações sensíveis, esse arquivo não foi incluído no repositório.

O arquivo `planejado.csv` foi disponibilizado previamente para facilitar a reprodução do teste, uma vez que não contém informações sensíveis. Em um cenário real envolvendo dados confidenciais, esse arquivo também seria omitido do repositório.

Para executar o programa, basta rodar:

```bash
python3 main.py
```

# Escolhas e considerações

As decisões de implementação foram tomadas com base nos requisitos do teste e na estrutura dos dados disponibilizados.

## Linguagem e tecnologias

Optou-se pela utilização do Python com Conda para facilitar a reprodução do ambiente. O arquivo `environment.yml` permite centralizar as dependências e suas respectivas versões.

A escolha do SQLite segue o mesmo princípio: permitir a execução local do pipeline sem a necessidade de provisionar infraestrutura adicional, configurar servidores de banco de dados ou utilizar ferramentas de conteinerização, como Docker.

Caso a interface de linha de comando do SQLite esteja instalada, o banco de dados gerado pode ser acessado com:

```bash
sqlite3 wpp.db
```

A partir daí, é possível executar consultas SQL para inspecionar os resultados.

## Escolha dos dias de processamento

A extração dos dados é realizada com base na data de execução do programa. O intervalo compreende os 60 dias anteriores à data atual, excluindo o dia em andamento para evitar a captura de dados potencialmente incompletos.

A cada execução, esse intervalo é reprocessado, enquanto as restrições de unicidade do banco evitam a duplicação dos registros.

Na consolidação das transações e dos produtos, foi utilizada uma margem adicional de um dia para acomodar possíveis diferenças entre o horário local utilizado pelo Python e o horário UTC utilizado pelo SQLite. Também foi criado um índice sobre a coluna `date` da tabela `transactions` para otimizar a filtragem temporal.

Na segunda parte do teste, os dados de `media_performances` foram filtrados para o período de 2026-10-26 a 2026-11-24, inclusive, por corresponder ao intervalo presente no arquivo `planejado.csv`. Dessa forma, a análise fica restrita ao período de planejamento disponibilizado.

## Chaves primárias e idempotência

Na tabela `transactions`, a chave primária é definida por `transaction_id`. Na tabela `products`, utiliza-se uma chave primária composta por `transaction_id` e `SKU`, permitindo que um mesmo produto esteja associado a diferentes transações.

Para a tabela `media_performances`, foi definida uma restrição de unicidade composta pelas colunas `date`, `platform` e `campaign_name`.

As tabelas `transaction_product` e `planejado` também possuem restrições de unicidade adequadas às respectivas granularidades.

Para garantir a idempotência das inserções, foi utilizada a cláusula `ON CONFLICT ... DO NOTHING`. Essa abordagem permite reprocessar os dados sem duplicar registros previamente armazenados.

Uma estratégia de atualização com `DO UPDATE` também seria possível. Entretanto, diante da ausência de informações sobre eventuais alterações retroativas nos dados de origem, optou-se por preservar os registros já armazenados.

Durante os testes de reprocessamento, observou-se que a geração de novos relatórios para um mesmo período retorna transações com os mesmos atributos, mas com identificadores distintos. Esse comportamento também afeta as tabelas `products` e `transaction_product`, uma vez que suas chaves de unicidade incluem o `transaction_id`.

Optou-se por preservar os identificadores fornecidos pela API, pois, sem conhecimento adicional das regras de negócio, a definição de uma chave alternativa poderia resultar no descarte de transações legítimas.

Dessa forma, a implementação garante a idempotência das inserções para uma mesma entrada, mas a idempotência entre relatórios distintos depende da estabilidade dos identificadores fornecidos pela API. As demais tabelas e views mantiveram suas contagens e métricas inalteradas durante os testes de reprocessamento.

Portanto, o banco de dados disponibilizado foi gerado a partir de uma única execução do `main.py`. Em novas execuções para o mesmo período, poderão ocorrer duplicações semânticas nas tabelas de transações e produtos, devido à geração de diferentes valores de `transaction_id` pela API.

Para reproduzir o teste nas mesmas condições iniciais, recomenda-se excluir o arquivo `wpp.db` e executar novamente o `main.py`, permitindo a reconstrução do banco de dados.

## Transformação e cruzamento dos dados

A view final apresenta as dimensões compartilhadas e as métricas `clicks`, `clicks_planejado`, `receita` e `receita_planejado`.

Quanto à nomenclatura das tabelas e colunas, foram preservados os idiomas utilizados nas respectivas partes do enunciado, mantendo a correspondência com os requisitos apresentados.

## Tratamento de erros

As requisições HTTP possuem timeout e verificação dos códigos de resposta da API.

O pipeline também implementa um limite de tentativas de verificação da disponibilidade do relatório.

As operações de inserção são confirmadas ao final do processamento. Em caso de exceção, é realizado um `rollback` das alterações não confirmadas, evitando a persistência parcial dos dados. A conexão com o banco é encerrada independentemente do resultado da execução.

## Tabelas e views

São geradas cinco tabelas e duas views no banco de dados `wpp.db`.

| Tabela | Descrição |
|---|---|
| `transactions` | Dados de transações recuperados da API. |
| `products` | Produtos associados às transações. |
| `media_performances` | Dados de desempenho das campanhas recuperados da API. |
| `transaction_product` | Consolidação dos dados de transações e produtos. |
| `planejado` | Dados de planejamento distribuídos diariamente a partir do arquivo CSV. |

| View | Descrição |
|---|---|
| `realizado` | Dados de desempenho com as dimensões extraídas da coluna `campaign_name`. |
| `cruzamento` | Comparação entre as métricas realizadas e planejadas. |

## Process ID

Para referência, o identificador abaixo corresponde ao relatório utilizado durante o desenvolvimento, abrangendo o período de 2026-10-07 a 2026-12-05:

```text
90ea2288-f56a-42da-80d4-a9dbaf5dac08
```