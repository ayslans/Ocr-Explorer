# Documentação de Contexto - OpenAI OCR Extractor API

## 1. Visão Geral
A aplicação `OCR_LAB_v1` é uma API construída com o framework **FastAPI** projetada para realizar a extração de textos em documentos PDF, com foco em relatórios médicos, utilizando um modelo da OpenAI. A arquitetura do sistema é fortemente voltada à segurança, operando em conformidade com as diretrizes da **LGPD (Lei Geral de Proteção de Dados)** e padrões de segurança de **ISO 27004/2016**.

## 2. Principais Funcionalidades

### 2.1. Extração de Texto (OCR)
- Integra-se de forma assíncrona ao modelo definido em `OPENAI_MODEL` para ler documentos PDF e convertê-los em texto em formato Markdown (`app/extractor.py`).

### 2.2. Conformidade e Privacidade (LGPD)
O módulo `app/privacy.py` garante que dados sensíveis não trafeguem ou sejam armazenados indevidamente:
- **Pseudonimização:** CPFs e Nomes de Pacientes são substituídos por um token hash seguro gerado a partir de um _salt_ determinístico (`ANONYMIZATION_SALT`).
- **Redação (Ocultação):** Endereços de Email e Números de Telefone são mascarados (ex: `[EMAIL_REDACTED]`).
- **Minimização de Dados:** O PDF original recebido pelo usuário é excluído do sistema assim que a extração termina com sucesso.
- **Controle de Retenção:** Rotinas que limpam dados brutos e arquivos armazenados há mais dias do que o estipulado pela variável `DATA_RETENTION_DAYS`.

### 2.3. Segurança e Criptografia
- A resposta final (payload com texto higienizado, metadados e, sob pedido, o texto bruto) é cifrada com **Fernet (AES-128-CBC / HMAC-SHA256)** pelo módulo `app/crypto.py` antes de ser devolvida via API ao cliente (garantindo proteção no trânsito para sistemas overlay).

### 2.4. Monitoramento e Auditoria (ISO 27004/2016)
O sistema acompanha métricas cruciais (`app/monitor.py`):
- Registra Logs de Auditoria (Audit Trail) para todas as ações significativas (quem acessou, qual arquivo foi acessado, falhas, tempo de resposta e sanitizações realizadas).
- Salva o balanço de métricas em JSON (`logs/iso_metrics.json`), rastreando a quantidade de sucesso, prevenção de vazamentos e contagem de incidentes de PII.

## 3. Endpoints da API

- `GET /quality`: Rota de "saúde do sistema" extremamente rigorosa que não checa apenas os serviços, mas engatilha ferramentas de análise no código do projeto:
  - **Identificação de Credenciais Expostas** (detect-secrets e possivelmente Bandit no processo).
  - **Análise de Vulnerabilidade no Contêiner** (via ferramenta de imagem Aikido Security Local Scanner).
  - **Linter e Formatação** (Black, Ruff, Vulture para dead code).
  - **Debug e Tipagem** (Pytest + Mypy).
- `POST /extract`: Endpoint principal. Recebe um _UploadFile_ (.pdf) e identifica o operador pelo token JWT. Ele processa a OCR, limpa e pseudonimiza as informações pessoais, escreve os arquivos de log e texto e retorna o texto criptografado.

## 4. Estrutura de Diretórios e Arquivos Relevantes
- `app/main.py`: Orquestrador principal da API FastAPI. Contém as regras de rotas.
- `app/auth.py`: Validação do token JWT exigido em todas as rotas.
- `app/extractor.py`: Classe `OpenAIOCRExtractor` responsável por envolver as chamadas da biblioteca do SDK da OpenAI, tratando dados e mockups de ambiente.
- `app/privacy.py`: Ferramentas baseadas em Regex e Hashes SHA-256 para filtrar o texto bruto.
- `app/config.py`: Ponto único de validação de dependências e mapeamento do arquivo `.env` para uso nas outras classes.
- `app/crypto.py`: Engrenagem de cifragem simétrica (Fernet).
- `app/monitor.py`: Ferramentas de logs e rastreamento de métricas ISO.
- `tests/`: Suíte de testes unitários da aplicação para validar os requisitos definidos.
- `scripts/`: Scripts adicionais para suporte a infraestrutura ou linting customizado (`credential_scan.py` e whitelist do Vulture).

## 5. Tecnologias Empregadas
- **Linguagem**: Python 3.11+
- **Framework Web**: FastAPI com Uvicorn
- **Inteligência Artificial**: OpenAI (`openai`)
- **Segurança**: Criptografia em Python (`cryptography`), detecção de segredos (`detect-secrets`, `bandit`)
- **Verificadores de Código**: Pytest, Mypy, Ruff, Black, Vulture
