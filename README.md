# Consulta de processos TJRJ via Datajud

Script Python para ler processos de um arquivo (`CSV` ou `JSON`), consultar o endpoint publico do TJRJ no Datajud e exportar os andamentos mais recentes.

## Requisitos

- Python 3.10+.
- API Key do Datajud em variavel de ambiente.

## Configurar API Key

PowerShell:

```powershell
$env:DATAJUD_API_KEY="cDZHYzlZa0JadVREZDJCendQbXY6SkJlTzNjLV9TRENyQk1RdnFKZGRQdw=="
```

## Formatos de entrada

### CSV

Arquivo em `inputs/processos.csv` com uma coluna de numero de processo.
Colunas aceitas: `numero_processo`, `numeroProcesso`, `npu`, `processo`.

Exemplo:

```csv
numero_processo
0000000-00.0000.0.00.0000
```

### JSON

Arquivo em `inputs/processos.json` aceitando:

- lista de strings;
- lista de objetos com as chaves `numero_processo`, `numeroProcesso`, `npu` ou `processo`;
- objeto raiz com chave `processos`.

## Execucao

Exemplo com CSV:

```powershell
python scripts/consultar_tjrj_datajud.py --input inputs/processos.csv --output outputs/andamentos_tjrj.csv
```

Exemplo com JSON:

```powershell
python scripts/consultar_tjrj_datajud.py --input inputs/processos.json --output outputs/andamentos_tjrj.csv
```

## Saida

O arquivo de saida CSV contem:

- `numero_processo_consultado`
- `status_consulta` (`encontrado`, `nao_encontrado`, `erro`)
- `numero_processo_retorno`
- `classe`
- `assunto`
- `orgao_julgador`
- `qtd_andamentos`
- `andamentos_json` (lista de andamentos mais recentes em JSON)
- `erro`
- `consultado_em`

## Observacoes tecnicas

- Endpoint utilizado: `https://api-publica.datajud.cnj.jus.br/api_publica_tjrj/_search`.
- Header de autenticacao: `Authorization: APIKey <SUA_CHAVE>`.
- O cliente aplica retentativas automaticas para erros transitórios (`408`, `429`, `5xx`) e falhas de rede.
