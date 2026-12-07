# Rotina agendada econômica (script no ambiente + prompt mínimo)

Resultado na French Stripes: de US$ 0,27 para **US$ 0,09 por execução** (8 s, ~210 tokens de saída).
O custo que sobra (~40 mil tokens de abertura de sessão, quase todo em cache) é fixo e não cai mais.

---

## 1. Texto para colar em outra conversa

> Quero reduzir ao máximo o custo da rotina agendada desta conversa. Faça assim:
>
> 1. **Script único**: junte tudo o que a rotina faz em UM script Python que roda sozinho, sem você pensar a cada execução. Ele deve buscar os dados de todas as APIs que a rotina usa hoje e gravar direto na planilha pela Google Sheets API (`values:batchUpdate`, `valueInputOption` RAW), só nas células de dados e nunca nas de fórmula. Antes de gravar, ele confere se a aba tem o layout esperado (por exemplo, os textos da coluna C) e não grava se não tiver. Depois de gravar, lê de volta e compara. A saída é só `OK`, ou uma linha `ERRO: ...` com código de saída 1. As credenciais vêm das variáveis e dos segredos do ambiente; nada fica escrito no script. Se faltar uma biblioteca, o próprio script instala em silêncio. Teste aqui: uma rodada sem gravar (`--dry-run`) e uma gravando.
> 2. **Script no ambiente, não no prompt**: comprima o script (gzip + base64, linhas de até 180 caracteres) e salve como *setup script* do ambiente (no máximo 100 linhas de 200 bytes), gravando em `/opt/rotina.py`. Antes de salvar, rode o setup script aqui e confira se o arquivo gerado é idêntico ao original (`cmp`) e roda com OK.
> 3. **Tarefa nova**: crie uma tarefa agendada com `create_new_session_on_fire = true`, no mesmo horário da atual, com push ativado e exatamente este prompt:
>    ```
>    Tarefa automática silenciosa. Não escreva análise, resumo nem comentários.
>    Rode exatamente um comando: python3 /opt/rotina.py 2>&1 | tail -1 || echo "ERRO: /opt/rotina.py ausente"
>    Se a saída for OK, responda apenas: OK. Caso contrário, responda apenas com a linha de saída. Não tente corrigir nem rodar de novo. Não use nenhuma outra ferramenta.
>    ```
>    Pause a tarefa antiga (`enabled = false`), sem apagar.
> 4. **Teste**: dispare a tarefa nova uma vez, confira se terminou com OK e me diga o custo da execução (`total_cost_usd` no evento `result` da sessão).
>
> Se o script mudar no futuro, atualize também o setup script do ambiente.

---

## 2. Como gerar o setup script a partir do `rotina.py`

Comando que monta o setup script (rodar no Linux da sessão):

```bash
{ echo "pip install -q google-auth requests >/dev/null 2>&1 || true"; echo "base64 -d > /tmp/rotina.py.gz <<'EOF'"; gzip -9c rotina.py | base64 -w 180; echo "EOF"; echo "gunzip -c /tmp/rotina.py.gz > /opt/rotina.py && chmod 755 /opt/rotina.py"; } > setup.sh
```

Teste antes de salvar no ambiente:

```bash
bash setup.sh && cmp /opt/rotina.py rotina.py && python3 /opt/rotina.py --dry-run
```

Formato final do setup script:

```
pip install -q google-auth requests >/dev/null 2>&1 || true
base64 -d > /tmp/rotina.py.gz <<'EOF'
<linhas base64 do script comprimido>
EOF
gunzip -c /tmp/rotina.py.gz > /opt/rotina.py && chmod 755 /opt/rotina.py
```

---

## 3. Referência: o script da French Stripes

`scripts/rotina.py` neste repositório. Use como modelo de estrutura; as abas, as linhas, os IDs e as fontes de cada marca são diferentes.
- `http()`: faz as chamadas e transforma erro HTTP em mensagem curta.
- `google_token()`: gera um token da conta de serviço com os escopos Sheets, Analytics e Ads.
- Funções de coleta: `ga4()`, `nuvem()`, `gads()` e `meta()`.
- Verificações: `LABELS` (textos esperados na coluna C), cabeçalho de dia na linha 6, e recusa em gravar em células com fórmula.
- Gravação: `batchUpdate` RAW e, em seguida, leitura de volta com `UNFORMATTED_VALUE` para comparar.
