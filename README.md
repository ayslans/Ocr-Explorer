# Ocr-Explorer

API em FastAPI que extrai o texto de documentos médicos em PDF com um modelo da OpenAI, protege os dados pessoais encontrados e devolve o resultado cifrado.

O projeto foi desenhado com a LGPD e a ISO/IEC 27004:2016 como referências: pseudonimização, retenção limitada, trilha de auditoria e indicadores. Isso não equivale a uma certificação de conformidade.

## Como funciona

```mermaid
flowchart LR
    A[PDF em POST /extract] --> B[Autenticação JWT e validação]
    B --> C[Transcrição pela OpenAI]
    C --> D[Pseudonimização]
    D --> E[Textos em data/]
    E --> F[Remoção do PDF]
    F --> G[Resposta cifrada com Fernet]
```

1. A API confere o token JWT, a extensão `.pdf` e descarta qualquer pasta presente no nome do arquivo.
2. O PDF é enviado à OpenAI, que devolve a transcrição em Markdown e a lista de nomes, endereços, documentos e datas de nascimento citados. Transcrições vazias ou interrompidas são recusadas.
3. Os dados pessoais são tratados conforme a tabela abaixo.
4. Somente o texto tratado é gravado, em `data/sanitized`, com um identificador único por documento. O PDF é apagado.
5. O resultado volta cifrado. Cada etapa fica registrada em `logs/audit.log`.

Ao iniciar e a cada 24 horas, a API remove os arquivos de `data/` mais antigos que `DATA_RETENTION_DAYS`, inclusive os textos de versões anteriores em `data/raw`.

| Dado | Tratamento |
|---|---|
| CPF, RG e Cartão SUS (CNS) | Pseudônimo `PSEUDO_…`, igual para o mesmo valor e o mesmo salt |
| Nomes reconhecidos pelo modelo ou após rótulos como `Paciente:` | Pseudônimo `PSEUDO_…` |
| E-mail | `[EMAIL_REDACTED]` |
| Telefone | `[TELEPHONE_REDACTED]` |
| Datas de nascimento reconhecidas pelo modelo ou com rótulo | `[BIRTHDATE_REDACTED]` |
| Endereços reconhecidos pelo modelo ou com rótulo, e CEP | `[ADDRESS_REDACTED]` |

## Como rodar

Copie `.env.example` para `.env` e preencha os valores. `JWT_SECRET` é obrigatório: sem ele, a API não inicia. Sem `OPENAI_API_KEY`, a API responde com um laudo fictício, útil para testar o fluxo.

**Docker**

```bash
docker compose up -d --build
```

A API fica em `https://localhost`, atrás do Caddy, e a porta 8000 não é publicada. O certificado local é emitido pelo próprio Caddy, e o cliente precisa confiar nele. Para exportá-lo:

```bash
docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt caddy-root.crt
```

Para uso em rede, defina `API_DOMAIN` com um domínio público. Com as portas 80 e 443 acessíveis pela internet, o Caddy obtém e renova um certificado válido, sem essa etapa.

**Python 3.11 ou superior**

```bash
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --port 8000
```

No Windows, `start_app.ps1` tenta o Docker e, se ele não estiver disponível, usa o Python.

Nesse modo, a API fica em `http://localhost:8000`, sem HTTPS. Para abrir a documentação interativa em `/docs`, defina `ENABLE_DOCS=true`.

## Configuração

| Variável | Função | Se ficar vazia |
|---|---|---|
| `JWT_SECRET` | Assina os tokens de acesso (mínimo de 32 caracteres) | A API não inicia |
| `OPENAI_API_KEY` | Transcrição dos PDFs | Laudo fictício |
| `OPENAI_MODEL` | Modelo usado na transcrição | Informe um modelo; o padrão é `gpt-6.2-sol` |
| `CRYPTO_KEY` | Chave Fernet da resposta | Chave temporária, e o cliente não decifra a resposta |
| `ANONYMIZATION_SALT` | Segredo dos pseudônimos | Pseudônimos previsíveis |
| `ENABLE_DOCS` | Com `true`, abre `/docs` sem exigir token | Documentação fechada |
| `AIKIDO_API_KEY` | Varredura da imagem Docker | Etapa ignorada |

Para as demais variáveis, mantenha os valores do `.env.example`. `DATA_RETENTION_DAYS` precisa ser no mínimo 1. A aplicação avisa na inicialização quando falta `OPENAI_API_KEY`, `CRYPTO_KEY` ou `ANONYMIZATION_SALT`.

Para gerar os segredos:

```bash
# CRYPTO_KEY
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
# JWT_SECRET e ANONYMIZATION_SALT (um valor para cada)
python -c "import secrets; print(secrets.token_urlsafe(32))"
```

## Autenticação

Todas as rotas exigem um token JWT no cabeçalho `Authorization: Bearer`. Emita um token por operador, no computador que tem o `.env`:

```bash
python scripts/create_token.py ana               # válido por 8 horas
python scripts/create_token.py ana --hours 720   # válido por 30 dias
```

No Docker: `docker compose exec ocr_extractor python scripts/create_token.py ana`.

O nome informado identifica o operador na auditoria. Tokens ausentes, inválidos, expirados ou revogados recebem `401`.

O comando também exibe o identificador do token. Guarde-o para revogar o acesso antes do prazo, com efeito imediato:

```bash
python scripts/revoke_token.py <identificador>
```

No Docker: `docker compose exec ocr_extractor python scripts/revoke_token.py <identificador>`.

Sem o identificador, troque o `JWT_SECRET`, o que invalida todos os tokens. Guarde o `JWT_SECRET` apenas no servidor e entregue aos clientes somente o token.

## Endpoints

### `POST /extract`

Recebe o PDF no campo `file`, com até 50 MB. Arquivos maiores recebem `413`.

```bash
curl --cacert caddy-root.crt -H "Authorization: Bearer $TOKEN" \
  -F "file=@laudo.pdf" https://localhost/extract -o resposta.json
```

```json
{
  "status": "SUCCESS",
  "document_id": "3f2b...",
  "filename": "laudo.pdf",
  "encrypted_data": "gAAAAA...",
  "encryption_protocol": "Fernet Symmetric Encryption (AES-128-CBC / HMAC-SHA256)"
}
```

Para ler o conteúdo, use a mesma `CRYPTO_KEY` do servidor:

```python
import json, os
from cryptography.fernet import Fernet

resposta = json.load(open("resposta.json"))
fernet = Fernet(os.environ["CRYPTO_KEY"])
dados = json.loads(fernet.decrypt(resposta["encrypted_data"]))
print(dados["sanitized_text"])
```

O conteúdo decifrado traz `sanitized_text`, `pii_occurrences_pseudonymized`, `unverified_numbers` e `timestamp`. O texto tratado também fica em `data/sanitized/<document_id>.txt`.

O campo `unverified_numbers` ajuda na conferência da transcrição:

| Valor | Significado |
|---|---|
| `[]` | Todos os números do texto embutido no PDF aparecem na transcrição |
| `["13,5"]` | Números do PDF ausentes na transcrição. Confira-os no original |
| `null` | Documento digitalizado, sem texto embutido para comparar |

Para receber o texto original em `raw_text`, acrescente `?include_raw=true` ao endereço. Ele não é gravado em disco.

### `GET /quality`

Executa Bandit, detect-secrets, Black, Ruff, Vulture, Mypy e a suíte de testes sobre o próprio projeto e devolve um relatório. Leva alguns segundos, portanto não serve como verificação de disponibilidade frequente.

A varredura do Aikido usa o comando `docker`, ausente dentro do contêiner. Nesse caso, rode `python scripts/security_scan.py` na máquina hospedeira.

## Desenvolvimento

```bash
python -m pytest                    # testes, com cobertura mínima de 60%
python -m scripts.quality_check     # todas as verificações; Black e Ruff alteram arquivos
python scripts/debug_server.py      # servidor com depurador na porta 5678
```

Os testes usam uma pasta temporária e não chamam a OpenAI.

| Caminho | Conteúdo |
|---|---|
| `app/main.py` | Rotas e retenção |
| `app/auth.py` | Validação do token JWT |
| `app/extractor.py` | Transcrição pela OpenAI |
| `app/privacy.py` | Detecção e tratamento de dados pessoais |
| `app/verification.py` | Conferência dos números da transcrição |
| `app/crypto.py` | Cifragem Fernet |
| `app/monitor.py` | Auditoria e indicadores |
| `app/config.py` | Leitura das variáveis de ambiente |
| `scripts/` | Emissão e revogação de tokens, verificações de qualidade e segurança, depuração |
| `tests/` | Testes automatizados |

## Limitações conhecidas

- **Dados enviados a terceiros:** o PDF completo segue para a OpenAI antes da pseudonimização. A API pede que a resposta não fique armazenada (`store=False`), mas a política de retenção da OpenAI continua valendo.
- **Transcrição por modelo generalista:** pode haver erros ou omissões. `unverified_numbers` não avalia palavras, unidades nem a posição dos números, portanto confira o conteúdo com o PDF original.
- **Detecção de dados pessoais:** dados sem rótulo, como os de tabelas, dependem de o modelo reconhecê-los. Um nome de uma só palavra pode coincidir com um termo clínico escrito com inicial maiúscula. Em `unverified_numbers`, pode aparecer um número pessoal que o modelo transcreveu errado. Na linha de um endereço com rótulo, um resultado escrito sem dois-pontos (`Glicose 99`) pode ser ocultado. Revise o resultado antes de compartilhá-lo.
- **Indicadores antigos:** extrações feitas antes da correção da contagem continuam em dobro em `logs/iso_metrics.json`. Renomeie o arquivo para reiniciar os indicadores.
- **Transporte:** a execução direta em Python não oferece HTTPS. Use-a somente na própria máquina.
