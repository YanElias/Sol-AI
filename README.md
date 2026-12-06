# Sol AI — configuração da nuvem

A interface em `site.html` usa Supabase Auth, Database e Storage. A chave `sb_publishable` incluída no navegador é uma chave pública; a proteção dos dados depende das políticas RLS do banco e do Storage. Nunca coloque uma chave `sb_secret` ou `service_role` no frontend.

## Configuração necessária no painel Supabase

Projeto: `kfuuoyxtsudrtwrhvjmg`

1. Abra **Project Settings → API → Data API** (ou **Integrations → Data API**, conforme o painel).
2. Em **Exposed schemas**, confirme que `public` está incluído. O app consulta as tabelas `sol_conversations`, `sol_messages` e `sol_files`.
3. Abra **Authentication → URL Configuration**.
4. Defina a URL publicada do GitHub Pages como **Site URL** e adicione também a URL da página `site.html` em **Redirect URLs**. Exemplo de formato: `https://SEU-USUARIO.github.io/Sol-AI/site.html`.
5. Em **Authentication → Providers → Email**, deixe Email habilitado. O cadastro pode exigir confirmação por e-mail.

## O que já foi conectado

- Cadastro e login por e-mail e senha.
- Histórico de conversas em `sol_conversations`.
- Mensagens em `sol_messages`.
- Upload privado de arquivos no bucket `sol-files` (máximo 25 MB).
- Metadados dos arquivos em `sol_files`.
- RLS e políticas por usuário nas tabelas e no Storage.

## Limitação atual

Esta etapa salva conversas e arquivos na nuvem. Ela ainda não envia mensagens ao modelo Ollama/Python nem faz análise automática dos arquivos. Isso exige um backend seguro para conversar com o modelo local; não exponha a chave secreta do Supabase nem a porta do Ollama no navegador.

## Publicação

O arquivo `index.html` encaminha para `site.html`. Se o GitHub Pages estiver habilitado para a branch `main` e a pasta raiz, o endereço-base do repositório abrirá a interface.
