# <img src="icon.png" width="36" height="36" alt=""> Omarchy Mesh

Use o mesmo mouse, teclado e área de transferência no PC e no notebook. Passe o cursor de uma tela pra outra, cole o que acabou de copiar ou envie um arquivo ou link pela barra do Omarchy.

[Ver demonstração de 24 segundos em inglês](https://github.com/Brunovski3/omarchy-mesh/raw/refs/heads/main/docs/mesh-demo.mp4) · [Marketplace do Omarchy](https://plugins.omarchy.org/plugin.html?id=bsantos.mesh) · [English](README.md)

[![Demonstração do Mesh com um PC e um notebook de exemplo](docs/intro.gif)](https://github.com/Brunovski3/omarchy-mesh/raw/refs/heads/main/docs/mesh-demo.mp4)

## Conectar dois computadores

Rode este comando **nos dois computadores**, dentro da sessão gráfica do Omarchy.

```sh
omarchy plugin add https://github.com/Brunovski3/omarchy-mesh --enable
```

1. Adicione o widget à barra nos dois PCs. Escolha a rede e clique em **Instalar e conectar** em cada PC para iniciar a configuração. Se faltarem pacotes, o Omarchy abre um terminal para pedir autorização. Você não precisa digitar comandos.
2. Se aparecer mais de um PC, selecione o endereço do outro. Compare o código completo nas duas telas e clique em **Parear** em ambas somente se os códigos forem iguais. Isso permite que o outro PC controle o mouse e o teclado.
3. O Mesh salva as autorizações, escolhe bordas opostas e inicia o compartilhamento. Ajuste a posição em **Telas**. Com a reconexão ligada, o Mesh retoma o compartilhamento ao iniciar o widget, a menos que você o tenha desligado.

A descoberta dura até 90 segundos. Para repetir, abra o assistente nos dois PCs. Para redes diferentes, cancele a busca local, selecione **Tailscale** e faça login na mesma rede privada. Se já tiver um perfil, pause o compartilhamento e use **Telas → Refazer configuração → Parear** nos dois PCs.

O pareamento usa UDP e TCP na porta 42429. A descoberta por broadcast exige a mesma sub-rede IPv4. O Lan Mouse usa UDP 4242. O Mesh mantém a chave privada em `omarchy-mesh-public/mesh.pem` na pasta de configuração. Se o endereço ou a identidade mudar, refaça o pareamento.

Passe o mouse pela borda e digite em um editor no outro computador. Pra voltar, passe pela borda oposta.

![Assistente, visão geral e posição das telas com dispositivos de exemplo](docs/screenshots.png)

## Usar o Mesh pela barra

- **Posicionar as telas.** Abra **Telas** e arraste um monitor ou use as setas. Se o Lan Mouse tiver dificuldade pra identificar o dispositivo, pause o compartilhamento antes de mudar a posição.
- **Enviar arquivos, links e texto.** Pareie os dispositivos no KDE Connect e escolha o destino em **Visão geral**. Se o outro computador não aparecer, use **Adicionar IP ao KDE Connect**.
- **Sincronizar texto.** Ative a área de transferência no KDE Connect dos dois lados e clique em **Sincronizar texto**. O Mesh exclui conteúdo marcado como senha, mas alguns aplicativos copiam senhas sem essa marcação.
- **Conferir a conexão.** Abra ou atualize o painel pra ver a latência. Com a reconexão ligada, o Mesh verifica a conexão quando o computador volta da suspensão.

## Atualizações

Rode `omarchy plugin update bsantos.mesh` pra revisar as mudanças no terminal e confirmar a instalação. A partir da 1.5.8, o Mesh só consulta o GitHub se você ativar essa opção com `omarchy bar set bsantos.mesh checkForUpdates true --json`. Pra desativar, troque `true` por `false`.

O Mesh compara seu commit com o do repositório oficial no máximo uma vez a cada seis horas. Ele pula instalações com alterações locais, forks e sessões com mouse e teclado compartilhados. Se os commits forem diferentes, **Revisar atualização** abre o mesmo comando interativo do Omarchy. Você pode cancelar depois de ler as mudanças.

**Atualização de pacote anterior à versão 1.6** — instale o pacote 1.6 uma vez em cada PC. O atualizador offline antigo não inclui o módulo de pareamento. Instalações Git usam o comando de atualização do Omarchy.

Se baixou um pacote, extraia e rode `bash install.sh` na pasta extraída. O instalador preserva os perfis existentes. As [dependências e opções de instalação](README.md#updates-and-dependencies) estão no guia em inglês.

## Sincronizar as posições das telas

1. Nos dois PCs, abra **Telas → Sincronização do Mesh**. Se ainda não estiverem pareados, use **Copiar meu ID** em um PC e **Adicionar outro PC** no outro. No primeiro, abra **Adicionar outro PC** para confirmar o pedido detectado. Se ainda não aparecer, informe o ID do segundo PC.
2. Em um dos computadores, clique em **Enviar convite** e escolha o outro PC.
3. No computador que recebeu, clique em **Aceitar convite**. Se ainda não apareceu, espere alguns segundos e tente novamente.

O Mesh cria `~/MeshSync` nos dois lados e ativa a sincronização. Você pode deixar os registros antigos em `~/Work` onde estão. Sem sincronização, configure as bordas opostas manualmente.

**Outro PC** mostra a última versão do widget informada pelo Syncthing. Se o outro computador estiver offline, esse dado pode estar desatualizado. Se aparecer **versão desconhecida**, atualize o Mesh para a 1.5.8 ou mais recente nos dois computadores e espere a sincronização. Pra conferir a versão em uso em cada um, rode `omarchy-shell bsantos.mesh uiVersion` nele.

**Desativar só no Mesh** interrompe a aplicação de posições e a busca por pacotes assinados nessa pasta. A consulta opcional ao GitHub tem uma configuração própria. O Syncthing pode continuar transferindo arquivos em `~/MeshSync`. Para interromper as transferências, clique em **Gerenciar pasta no Syncthing**, encontre **MeshSync** e use **Pausar** ou **Editar → Remover**. Repita no outro computador se quiser pausar ou remover o compartilhamento lá também.

Escolha uma das seis cores em **Telas**, abra a paleta para personalizar ou clique em **Tema** para seguir o Omarchy. A preferência fica neste computador.

Se você ainda usa uma versão com Ed25519, instale manualmente a 1.5.0 ou mais recente nos dois computadores para ativar as assinaturas ML-DSA-65. A chave Ed25519 anterior dá lugar a uma nova chave, com impressão digital SHA-384. Compare a chave exibida no computador de origem com a chave recebida antes de aceitar. Os detalhes de assinatura, permissões, recursos opcionais do agente e remoção estão no [guia completo](README.md).

## Remover o plugin

Desligue o compartilhamento de teclado e mouse e a sincronização de texto. Depois, rode `omarchy plugin remove bsantos.mesh`. Os aplicativos, perfis, pareamentos e serviços ficam no computador.
