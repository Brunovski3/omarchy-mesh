# <img src="icon.png" width="32" height="32" alt=""> Omarchy Mesh 1.5.7

Rode no PC e no notebook, dentro da sessão do Omarchy.

```sh
omarchy plugin add https://github.com/Brunovski3/omarchy-mesh --enable
```

O Mesh abre o assistente ao ser habilitado pela primeira vez em um computador sem conexão configurada. Escolha a rede e clique em **Instalar e conectar** para instalar as dependências que faltam e selecionar o outro computador. Pra retomar depois, clique no ícone do Mesh na barra.

- **Rede local** funciona quando os dois estão no mesmo Wi-Fi ou na mesma rede por cabo. Digite o IP mostrado no outro computador. Não precisa de conta.
- **Tailscale** conecta computadores em redes diferentes. Entre na mesma rede privada nos dois e escolha a outra máquina.

O Omarchy pode pedir sua senha para instalar programas. Se baixou o pacote de uma release, extraia e rode `bash install.sh` dentro da pasta.

A partir da 1.5.7, o Mesh instalado pelo catálogo busca e aplica atualizações do GitHub a cada seis horas pelo Omarchy. O painel precisa estar fechado e o compartilhamento de mouse e teclado inativo. Quem já tem uma versão anterior roda `omarchy plugin update bsantos.mesh` uma vez. Pra desligar as atualizações automáticas, rode `omarchy bar set bsantos.mesh autoUpdate false --json`.

Abra o Lan Mouse nos dois computadores, confira as impressões digitais, autorize o par, salve e feche o aplicativo. Ligue o KVM no painel. Para compartilhar arquivos e textos, pareie os dispositivos no KDE Connect. Evite copiar senhas com a sincronização de texto ligada.

## Sincronizar as posições das telas

1. Nos dois PCs, abra **Telas → Sincronização do Mesh**. Se ainda não estiverem pareados, use **Copiar meu ID** em um PC e **Adicionar outro PC** no outro. No primeiro, abra **Adicionar outro PC** para confirmar o pedido detectado. Se ainda não aparecer, informe o ID do segundo PC.
2. Em um dos computadores, clique em **Enviar convite** e escolha o outro PC.
3. No computador que recebeu, clique em **Aceitar convite**. Se ainda não apareceu, espere alguns segundos e tente novamente.

O Mesh cria `~/MeshSync` nos dois lados e ativa a sincronização. Você pode deixar os registros antigos em `~/Work` onde estão. Sem sincronização, configure as bordas opostas manualmente.

**Desativar só no Mesh** interrompe a aplicação de posições e a busca de atualizações. O Syncthing pode continuar transferindo arquivos em `~/MeshSync`. Para interromper as transferências, clique em **Gerenciar pasta no Syncthing**, encontre **MeshSync** e use **Pausar** ou **Editar → Remover**. Repita no outro computador se quiser pausar ou remover o compartilhamento lá também.

Escolha uma das seis cores em **Telas**, abra a paleta para personalizar ou clique em **Tema** para seguir o Omarchy. A preferência fica neste computador.

Instale a 1.5.0 manualmente nos dois lados para ativar as assinaturas ML-DSA-65. A chave Ed25519 anterior dá lugar a uma nova chave, com impressão digital SHA-384. Compare a chave exibida no computador de origem com a chave recebida antes de aceitar. Os detalhes de assinatura, permissões, recursos opcionais do agente e remoção estão no [guia completo](README.md).
