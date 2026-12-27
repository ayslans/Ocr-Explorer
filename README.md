<a id="readme-top"></a>

<div align="center">

<h1 align="center">Ocr-Explorer</h1>

  <p align="center">
    API que transcreve documentos médicos em PDF, protege os dados pessoais e devolve o resultado cifrado.
    <br />
    <br />
    <a href="#uso"><strong>Ver como usar »</strong></a>
    <br />
    <br />
    <a href="https://github.com/ayslans/Ocr-Explorer/issues/new">Relatar problema</a>
    &middot;
    <a href="https://github.com/ayslans/Ocr-Explorer/issues/new">Sugerir melhoria</a>
  </p>
</div>

<details>
  <summary>Sumário</summary>
  <ol>
    <li><a href="#sobre-o-projeto">Sobre o projeto</a>
      <ul>
        <li><a href="#como-funciona">Como funciona</a></li>
        <li><a href="#tecnologias">Tecnologias</a></li>
      </ul>
    </li>
    <li><a href="#primeiros-passos">Primeiros passos</a>
      <ul>
        <li><a href="#pré-requisitos">Pré-requisitos</a></li>
        <li><a href="#instalação">Instalação</a></li>
        <li><a href="#configuração">Configuração</a></li>
      </ul>
    </li>
    <li><a href="#uso">Uso</a>
      <ul>
        <li><a href="#autenticação">Autenticação</a></li>
        <li><a href="#extrair-um-laudo-post-extract">Extrair um laudo: <code>POST /extract</code></a></li>
        <li><a href="#verificar-a-qualidade-get-quality">Verificar a qualidade: <code>GET /quality</code></a></li>
      </ul>
    </li>
    <li><a href="#limitações-conhecidas">Limitações conhecidas</a></li>
    <li><a href="#próximos-passos">Próximos passos</a></li>
    <li><a href="#contribuição">Contribuição</a>
      <ul>
        <li><a href="#estrutura">Estrutura</a></li>
      </ul>
    </li>
    <li><a href="#licença">Licença</a></li>
    <li><a href="#contato">Contato</a></li>
    <li><a href="#agradecimentos">Agradecimentos</a></li>
  </ol>
</details>

## Sobre o projeto

O Ocr-Explorer recebe um laudo em PDF, transcreve o conteúdo com um modelo da OpenAI, trata os dados pessoais e devolve o resultado cifrado.

O projeto foi desenhado com a LGPD e a ISO/IEC 27004:2016 como referências: pseudonimização, retenção limitada, trilha de auditoria e indicadores. Isso não equivale a uma certificação de conformidade.

### Como funciona

```mermaid
flowchart LR
    A[PDF em POST /extract] --> B[Autenticação JWT e validação]
    B --> C[Transcrição pela OpenAI]
    C --> D[Pseudonimização]
    D --> E[Texto tratado em data/sanitized]
    E --> F[Remoção do PDF]
    F --> G[Resposta cifrada com Fernet]
```

1. A API confere o token JWT, a extensão `.pdf` e descarta qualquer pasta presente no nome do arquivo.
2. O PDF é enviado à OpenAI, que devolve a transcrição em Markdown e a lista de nomes, endereços, documentos e datas de nascimento citados. Se alguma página não tiver números em texto embutido, como nas digitalizadas, o documento é transcrito duas vezes para comparação. Transcrições vazias ou interrompidas são recusadas.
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

### Tecnologias

* [![Python][Python-shield]][Python-url]
* [![FastAPI][FastAPI-shield]][FastAPI-url]
* [![OpenAI][OpenAI-shield]][OpenAI-url]
* [![Pydantic][Pydantic-shield]][Pydantic-url]
* [![Docker][Docker-shield]][Docker-url]
* [![Caddy][Caddy-shield]][Caddy-url]
* [![Pytest][Pytest-shield]][Pytest-url]

<p align="right">(<a href="#readme-top">voltar ao topo</a>)</p>

## Primeiros passos

### Pré-requisitos

* Docker com Compose. No Windows, use o Docker Desktop ou o Docker na WSL
* Uma chave da [API da OpenAI](https://platform.openai.com/api-keys). Sem ela, a API responde com um laudo fictício, útil para testar o fluxo

### Instalação

1. Clone o repositório. Ele é privado, portanto use uma conta com acesso:
   ```bash
   git clone https://github.com/ayslans/Ocr-Explorer.git
   cd Ocr-Explorer
   ```
2. Copie `.env.example` para `.env` e construa a imagem:
   ```bash
   docker compose build
   ```
3. Preencha o `.env`, conforme a [configuração](#configuração). Sem `JWT_SECRET`, a API não inicia.
4. Inicie a API. Use o mesmo comando para aplicar mudanças no código ou no `.env`:
   ```bash
   docker compose up -d --build
   ```

A API fica em `https://localhost`, atrás do Caddy, e a porta 8000 não é publicada. O certificado local é emitido pelo próprio Caddy, e o cliente precisa confiar nele. Para exportá-lo:

```bash
docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt caddy-root.crt
```

Para uso em rede, defina `API_DOMAIN` com um domínio público. Com as portas 80 e 443 acessíveis pela internet, o Caddy obtém e renova um certificado válido, sem essa etapa.

Para abrir a documentação interativa em `https://localhost/docs`, defina `ENABLE_DOCS=true`.

### Configuração

| Variável | Função | Se ficar vazia |
|---|---|---|
| `JWT_SECRET` | Assina os tokens de acesso (mínimo de 32 caracteres) | A API não inicia |
| `OPENAI_API_KEY` | Transcrição dos PDFs | Laudo fictício |
| `OPENAI_MODEL` | Modelo usado na transcrição | Informe um modelo; o padrão é `gpt-6.2-sol` |
| `OPENAI_SECOND_MODEL` | Modelo da segunda leitura de digitalizados | Usa o `OPENAI_MODEL` |
| `CRYPTO_KEY` | Chave Fernet da resposta | Chave temporária, e o cliente não decifra a resposta |
| `ANONYMIZATION_SALT` | Segredo dos pseudônimos | Pseudônimos previsíveis |
| `ENABLE_DOCS` | Com `true`, abre `/docs` sem exigir token | Documentação fechada |
| `AIKIDO_API_KEY` | Varredura da imagem Docker | Etapa ignorada |

Para as demais variáveis, mantenha os valores do `.env.example`. `DATA_RETENTION_DAYS` precisa ser no mínimo 1. A aplicação avisa na inicialização quando falta `OPENAI_API_KEY`, `CRYPTO_KEY` ou `ANONYMIZATION_SALT`.

Para gerar os segredos:

```bash
# CRYPTO_KEY
docker compose run --rm --no-deps --entrypoint python ocr_extractor -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
# JWT_SECRET e ANONYMIZATION_SALT (um valor para cada)
docker compose run --rm --no-deps --entrypoint python ocr_extractor -c "import secrets; print(secrets.token_urlsafe(32))"
```

<p align="right">(<a href="#readme-top">voltar ao topo</a>)</p>

## Uso

### Autenticação

Todas as rotas exigem um token JWT no cabeçalho `Authorization: Bearer`. Com a API em execução, emita um token por operador, no computador que tem o `.env`:

```bash
docker compose exec ocr_extractor python scripts/create_token.py ana               # válido por 8 horas
docker compose exec ocr_extractor python scripts/create_token.py ana --hours 720   # válido por 30 dias
```

O nome informado identifica o operador na auditoria. Tokens ausentes, inválidos, expirados ou revogados recebem `401`.

O comando também exibe o identificador do token. Guarde-o para revogar o acesso antes do prazo, com efeito imediato:

```bash
docker compose exec ocr_extractor python scripts/revoke_token.py <identificador>
```

Sem o identificador, troque o `JWT_SECRET`, o que invalida todos os tokens. Guarde o `JWT_SECRET` apenas no servidor e entregue aos clientes somente o token.

### Extrair um laudo: `POST /extract`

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

O conteúdo decifrado traz `sanitized_text`, `pii_occurrences_pseudonymized`, `review_required`, `unverified_lines`, `unverified_numbers`, `verification_method` e `timestamp`. O texto tratado também fica em `data/sanitized/<document_id>.txt`.

**Se `review_required` for `true`, confira o documento inteiro com o original.** Isso ocorre quando há divergência, omissão, trecho `[ILEGÍVEL]` ou nenhuma conferência. O valor `false` não garante ausência de erro.

O campo `verification_method` informa como os números foram conferidos:

| Valor | Significado |
|---|---|
| `"pdf_text"` | Comparação com o texto embutido no PDF |
| `"second_reading"` | Comparação entre duas transcrições do documento. É menos confiável, pois as duas podem repetir o mesmo erro |
| `null` | Sem conferência: laudo fictício, usado quando falta `OPENAI_API_KEY` |

O campo `unverified_lines` lista as linhas de `sanitized_text` cujas palavras, unidades e números não aparecem na mesma sequência no texto do PDF ou na segunda leitura. Uma linha omitida na transcrição não entra na lista, mas ativa `review_required`.

O campo `unverified_numbers` lista os números a conferir no original:

| Valor | Significado |
|---|---|
| `[]` | Nenhuma diferença encontrada |
| `["4,05", "6,05"]` | Números do PDF ausentes na transcrição ou diferentes entre as duas leituras |
| `null` | Sem conferência |

Para receber o texto original em `raw_text`, acrescente `?include_raw=true` ao endereço. Ele não é gravado em disco.

### Verificar a qualidade: `GET /quality`

Executa Bandit, detect-secrets, Black, Ruff, Vulture, Mypy e a suíte de testes sobre o próprio projeto e devolve um relatório. A consulta levou cerca de 40 segundos, portanto não serve como verificação de disponibilidade. Configure o cliente com um tempo limite maior.

A varredura do Aikido usa o comando `docker`, ausente dentro do contêiner. Para fazê-la, rode `python scripts/security_scan.py` na máquina hospedeira, com Python e o pacote `python-dotenv`.

<p align="right">(<a href="#readme-top">voltar ao topo</a>)</p>

## Limitações conhecidas

- **Dados enviados a terceiros:** o PDF completo segue para a OpenAI antes da pseudonimização. A API pede que a resposta não fique armazenada (`store=False`), mas isso não elimina os registros de monitoramento de abuso, mantidos por até 30 dias. A retenção zero depende de aprovação da OpenAI e, mesmo com ela, um arquivo sinalizado na varredura de conteúdo de abuso infantil pode ser retido. O endereço regional (`OPENAI_BASE_URL`) exige elegibilidade e um projeto criado na região, com acréscimo de 10% nos modelos lançados desde 05/03/2026. O Brasil não consta entre as regiões. Consulte a [política de dados da OpenAI](https://developers.openai.com/api/docs/guides/your-data).
- **Transcrição por modelo generalista:** pode haver erros ou omissões. A conferência aponta divergências, sem dizer qual versão está certa, e pode alertar sem necessidade quando o PDF tem parágrafos em duas colunas. Em digitalizados, a segunda leitura acrescenta o custo de outra transcrição e pode repetir o erro da primeira. Em cinco laudos fictícios quase ilegíveis, com 7 resultados errados, `unverified_lines` apontou 3 com `gpt-6.2-sol` nas duas leituras. Com `gpt-6-luna` na segunda, apontou os 7, porque esse modelo marcou quase tudo como ilegível e levou quase todas as linhas para a lista: ele sinaliza a imagem ruim, não o erro específico. Nos dois casos, `review_required` foi `true` nos cinco laudos e `false` nos cinco legíveis, sem erros. A amostra é pequena. Confira o documento inteiro quando `review_required` for `true` e recuse imagens em que uma pessoa tenha dificuldade de ler os dígitos.
- **Detecção de dados pessoais:** dados sem rótulo dependem de o modelo reconhecê-los, exceto o RG no formato `12.345.678-9` e as colunas de tabela com cabeçalho `Paciente`, `Médico`, `Endereço`, `RG`, `CPF`, `CNS`, `Cartão SUS` ou `Nascimento`. Nomes em tabela só são reconhecidos assim quando têm duas palavras ou mais e há outra dessas colunas. Um nome de uma só palavra pode coincidir com um termo clínico escrito com inicial maiúscula e ocultá-lo, salvo ferro, cobre, chumbo, zinco e prata seguidos de resultado em µg/dL fora de tabelas. Em `unverified_numbers`, pode aparecer um número pessoal que o modelo transcreveu errado, se diferir do original no formato ou em três dígitos ou mais. Na linha de um endereço com rótulo, um resultado sem dois-pontos e sem unidade (`Glicose 99`) pode ser ocultado. Revise o resultado antes de compartilhá-lo.

<p align="right">(<a href="#readme-top">voltar ao topo</a>)</p>

## Próximos passos

- [ ] Validar a transcrição e a proteção de dados com laudos variados, inclusive manuscritos e de baixa qualidade

Consulte as [issues abertas](https://github.com/ayslans/Ocr-Explorer/issues) para outras propostas e problemas conhecidos.

<p align="right">(<a href="#readme-top">voltar ao topo</a>)</p>

## Contribuição

A `main` é protegida: toda alteração passa por um pull request.

1. Crie uma branch (`git checkout -b feat/minha-alteracao`)
2. Faça a alteração, com testes
3. Execute as verificações abaixo
4. Envie a branch (`git push -u origin feat/minha-alteracao`)
5. Abra um pull request

```bash
docker compose up -d --build

# testes, com cobertura mínima de 60%
docker compose exec ocr_extractor python -m pytest

# todas as verificações; Black e Ruff alteram os arquivos de app/
docker compose run --rm --no-deps -v ./app:/app/app --entrypoint python ocr_extractor -m scripts.quality_check
```

Para depurar, pare a API e inicie o servidor que aguarda o depurador na porta 5678:

```bash
docker compose stop ocr_extractor
docker compose run --rm --service-ports --use-aliases --entrypoint python ocr_extractor scripts/debug_server.py
```

Os testes usam uma pasta temporária e não chamam a OpenAI.

### Estrutura

| Caminho | Conteúdo |
|---|---|
| `app/main.py` | Rotas e retenção |
| `app/auth.py` | Validação do token JWT |
| `app/extractor.py` | Transcrição pela OpenAI |
| `app/privacy.py` | Detecção e tratamento de dados pessoais |
| `app/verification.py` | Conferência da transcrição |
| `app/crypto.py` | Cifragem Fernet |
| `app/monitor.py` | Auditoria e indicadores. A contagem de versões antigas, em dobro, é guardada em `logs/iso_metrics.anterior.json` |
| `app/config.py` | Leitura das variáveis de ambiente |
| `scripts/` | Emissão e revogação de tokens, verificações de qualidade e segurança, depuração |
| `tests/` | Testes automatizados |

<p align="right">(<a href="#readme-top">voltar ao topo</a>)</p>

## Licença

Nenhuma licença foi definida. Sem autorização do autor, o código não pode ser reutilizado nem distribuído.

<p align="right">(<a href="#readme-top">voltar ao topo</a>)</p>

## Contato

Ayslan: [@ayslans](https://github.com/ayslans)

Projeto: [github.com/ayslans/Ocr-Explorer](https://github.com/ayslans/Ocr-Explorer)

<p align="right">(<a href="#readme-top">voltar ao topo</a>)</p>

## Agradecimentos

* [Best-README-Template](https://github.com/othneildrew/Best-README-Template), modelo deste documento

<p align="right">(<a href="#readme-top">voltar ao topo</a>)</p>

<!-- Selos -->
[Python-shield]: https://img.shields.io/badge/Python_3.11-3776AB?style=for-the-badge&logo=python&logoColor=white
[Python-url]: https://www.python.org/
[FastAPI-shield]: https://img.shields.io/badge/FastAPI-009688?style=for-the-badge&logo=fastapi&logoColor=white
[FastAPI-url]: https://fastapi.tiangolo.com/
[OpenAI-shield]: https://img.shields.io/badge/OpenAI-412991?style=for-the-badge
[OpenAI-url]: https://platform.openai.com/docs
[Pydantic-shield]: https://img.shields.io/badge/Pydantic-E92063?style=for-the-badge&logo=pydantic&logoColor=white
[Pydantic-url]: https://docs.pydantic.dev/
[Docker-shield]: https://img.shields.io/badge/Docker-2496ED?style=for-the-badge&logo=docker&logoColor=white
[Docker-url]: https://www.docker.com/
[Caddy-shield]: https://img.shields.io/badge/Caddy-1F88C0?style=for-the-badge&logo=caddy&logoColor=white
[Caddy-url]: https://caddyserver.com/
[Pytest-shield]: https://img.shields.io/badge/Pytest-0A9EDC?style=for-the-badge&logo=pytest&logoColor=white
[Pytest-url]: https://docs.pytest.org/
