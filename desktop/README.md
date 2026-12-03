# Sol AI Desktop

Primeira base desktop da Sol AI. O aplicativo usa Electron/JavaScript na interface e um agente Python local para conversar com o chat.py existente.

## Requisitos

- BigLinux / Linux com ambiente gráfico.
- Node.js e npm.
- Projeto Sol AI com ambiente .venv e dependências já instaladas.
- Checkpoint models/sol-nano-a-ie-v5.pt.
- Para captura de tela: grim ou KDE Spectacle.

## Instalação

Na raiz do repositório:

    cd desktop/electron
    npm install

## Executar

Na raiz do repositório:

    bash desktop/start.sh

O aplicativo abre uma janela Electron e inicia o agente Python local automaticamente. Se preferir executar o agente no navegador, rode:

    .venv/bin/python desktop/agent.py

Depois abra o endereço SOL_DESKTOP_READY exibido no terminal. Esse endereço contém um token temporário de sessão; não compartilhe.

## O que já funciona

- Janela desktop independente.
- Interface de conversa com tema escuro e amarelo.
- Integração com o chat existente chat.py, preservando os comandos de aprendizado local e Supabase.
- Captura de tela somente quando o usuário pressiona o botão.
- Agente limitado a 127.0.0.1, com token aleatório por execução.
- A interface não envia capturas para a nuvem automaticamente.

## Limitações desta primeira versão

- O modelo precisa estar treinado e o checkpoint esperado precisa existir.
- Captura de tela requer grim ou spectacle.
- Ainda não há controle de mouse/teclado nem execução de comandos do sistema pela interface.
- A captura de tela é exibida localmente; não existe conexão automática entre esta janela e uma conversa do ChatGPT na web.

## Segurança

O servidor escuta somente em 127.0.0.1; não o exponha à rede. A API exige um token aleatório gerado a cada execução. Não coloque chaves do Supabase no código do desktop. O agente não oferece endpoint para executar comandos arbitrários.
